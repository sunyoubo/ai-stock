import logging
import os
import time
from datetime import datetime, timedelta
from logging.handlers import BaseRotatingHandler
from pathlib import Path

from app.core.timezone import SHANGHAI_TZ


class ShanghaiFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):  # noqa: N802
        value = datetime.fromtimestamp(record.created, SHANGHAI_TZ)
        if datefmt:
            return value.strftime(datefmt)
        return f"{value:%Y-%m-%d %H:%M:%S},{value.microsecond // 1000:03d}"


class SizeAndTimeRotatingFileHandler(BaseRotatingHandler):
    """Rotate at midnight or size limit, then remove files older than retention."""

    def __init__(
        self,
        filename: str,
        max_bytes: int,
        retention_days: int,
        encoding: str = "utf-8",
    ):
        self.max_bytes = max(1, int(max_bytes))
        self.retention_days = max(1, int(retention_days))
        self.rollover_at = self._next_midnight()
        super().__init__(filename, mode="a", encoding=encoding, delay=False)
        self.cleanup_expired_files()

    @staticmethod
    def _next_midnight() -> float:
        now = datetime.now()
        return (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()

    def shouldRollover(self, record: logging.LogRecord) -> bool:  # noqa: N802
        if time.time() >= self.rollover_at:
            return True
        if self.stream is None:
            self.stream = self._open()
        message = f"{self.format(record)}{self.terminator}"
        self.stream.seek(0, os.SEEK_END)
        return self.stream.tell() + len(message.encode(self.encoding or "utf-8")) > self.max_bytes

    def doRollover(self) -> None:  # noqa: N802
        if self.stream:
            self.stream.close()
            self.stream = None

        source = Path(self.baseFilename)
        if source.exists() and source.stat().st_size:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            sequence = 1
            while True:
                target = source.with_name(f"{source.name}.{stamp}.{sequence:03d}")
                if not target.exists():
                    source.replace(target)
                    break
                sequence += 1

        self.rollover_at = self._next_midnight()
        self.stream = self._open()
        self.cleanup_expired_files()

    def cleanup_expired_files(self) -> None:
        source = Path(self.baseFilename)
        cutoff = time.time() - self.retention_days * 86400
        for candidate in source.parent.glob(f"{source.name}.*"):
            try:
                if candidate.is_file() and candidate.stat().st_mtime < cutoff:
                    candidate.unlink()
            except OSError:
                logging.getLogger(__name__).warning(
                    "Failed to remove expired log file %s", candidate, exc_info=True,
                )


def configure_logging(log_dir: Path, max_bytes: int, retention_days: int) -> Path:
    """Attach one rotating file handler to application and Uvicorn loggers."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "ai-stock.log"
    formatter = ShanghaiFormatter(
        "%(asctime)s - %(process)d - %(name)s - %(levelname)s - %(message)s"
    )

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    existing = next(
        (handler for handler in root.handlers if getattr(handler, "name", None) == "ai_stock_file"),
        None,
    )
    if existing is None:
        file_handler = SizeAndTimeRotatingFileHandler(
            str(log_path), max_bytes=max_bytes, retention_days=retention_days,
        )
        file_handler.name = "ai_stock_file"
        file_handler.setLevel(logging.INFO)
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    else:
        file_handler = existing

    # Uvicorn installs non-propagating loggers before importing the application.
    # uvicorn.error propagates to uvicorn; attaching there as well would duplicate lines.
    for logger_name in ("uvicorn", "uvicorn.access"):
        target = logging.getLogger(logger_name)
        if not any(getattr(handler, "name", None) == "ai_stock_file" for handler in target.handlers):
            target.addHandler(file_handler)

    return log_path
