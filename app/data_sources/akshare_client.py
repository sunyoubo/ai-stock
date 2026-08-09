"""AKShare client wrapper with rate limiting and retry."""
import logging
import time
from typing import Optional

import pandas as pd
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

# Rate limiting: track last request time
_last_request_time = 0
_min_interval = 0.5  # seconds between requests

_ak = None


def _get_ak():
    """Lazy import akshare to allow app startup without it."""
    global _ak
    if _ak is None:
        try:
            import akshare as ak
            _ak = ak
        except ImportError:
            logger.warning("akshare not installed. Data fetching will be unavailable.")
            return None
    return _ak


def _rate_limit():
    global _last_request_time
    now = time.time()
    elapsed = now - _last_request_time
    if elapsed < _min_interval:
        time.sleep(_min_interval - elapsed)
    _last_request_time = time.time()


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def safe_call(func, *args, **kwargs) -> Optional[pd.DataFrame]:
    """Call AKShare function with rate limiting and retry."""
    _rate_limit()
    try:
        result = func(*args, **kwargs)
        return result
    except Exception as e:
        logger.error(f"AKShare call failed: {func.__name__}, error: {e}")
        raise
