import logging
import os
import time

from app.core.logging_config import SizeAndTimeRotatingFileHandler


def test_log_handler_rotates_when_file_reaches_size_limit(tmp_path):
    log_file = tmp_path / "ai-stock.log"
    handler = SizeAndTimeRotatingFileHandler(
        str(log_file), max_bytes=80, retention_days=30,
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("test.size_rotating_log")
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    try:
        for index in range(8):
            logger.info("line-%s-abcdefghijklmnop", index)
    finally:
        handler.close()
        logger.handlers = []

    files = list(tmp_path.glob("ai-stock.log*"))
    assert len(files) >= 2
    assert all(path.stat().st_size <= 80 for path in files)


def test_log_handler_removes_rotated_files_older_than_retention(tmp_path):
    expired = tmp_path / "ai-stock.log.20260101-000000.001"
    expired.write_text("expired", encoding="utf-8")
    old_time = time.time() - 31 * 86400
    os.utime(expired, (old_time, old_time))

    handler = SizeAndTimeRotatingFileHandler(
        str(tmp_path / "ai-stock.log"), max_bytes=100, retention_days=30,
    )
    handler.close()

    assert not expired.exists()
