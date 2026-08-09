import logging
from datetime import datetime, timezone

from app.core.logging_config import ShanghaiFormatter
from app.core.timezone import as_shanghai, format_shanghai


def test_naive_utc_timestamp_is_displayed_in_shanghai_time():
    value = datetime(2026, 8, 9, 10, 30, 45)

    assert format_shanghai(value) == "2026-08-09 18:30:45"


def test_aware_timestamp_is_converted_to_shanghai_time():
    value = datetime(2026, 8, 9, 10, 30, 45, tzinfo=timezone.utc)

    converted = as_shanghai(value)

    assert converted.utcoffset().total_seconds() == 8 * 3600
    assert format_shanghai(value) == "2026-08-09 18:30:45"


def test_shanghai_local_naive_timestamp_is_not_shifted_twice():
    value = datetime(2026, 8, 9, 18, 30, 45)

    assert format_shanghai(value, naive_is_utc=False) == "2026-08-09 18:30:45"


def test_log_formatter_uses_shanghai_timezone():
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "message", (), None)
    record.created = datetime(2026, 8, 9, 10, 30, 45, tzinfo=timezone.utc).timestamp()

    rendered = ShanghaiFormatter("%(asctime)s %(message)s").format(record)

    assert rendered.startswith("2026-08-09 18:30:45,000 message")
