from datetime import datetime, timezone
from zoneinfo import ZoneInfo


UTC = timezone.utc
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")


def as_shanghai(value: datetime | None, *, naive_is_utc: bool = True) -> datetime | None:
    """Convert a persisted timestamp to Asia/Shanghai without changing the database value."""
    if value is None:
        return None
    if value.tzinfo is None:
        source_tz = UTC if naive_is_utc else SHANGHAI_TZ
        value = value.replace(tzinfo=source_tz)
    return value.astimezone(SHANGHAI_TZ)


def format_shanghai(value: datetime | None, *, naive_is_utc: bool = True) -> str | None:
    converted = as_shanghai(value, naive_is_utc=naive_is_utc)
    return converted.strftime("%Y-%m-%d %H:%M:%S") if converted else None
