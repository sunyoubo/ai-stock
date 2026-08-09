"""Trading calendar utility."""
import logging
from datetime import date, timedelta
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


def get_trading_day_status(d: Optional[date] = None) -> str:
    """联网核实 A 股交易日，返回 open/closed/unknown；失败时不猜测开市。"""
    target = d or date.today()
    if target.weekday() >= 5:
        return "closed"
    try:
        from app.data_sources.akshare_client import _get_ak, safe_call
        ak = _get_ak()
        if ak is None:
            return "unknown"
        frame = safe_call(ak.tool_trade_date_hist_sina)
        if frame is None or frame.empty or "trade_date" not in frame.columns:
            return "unknown"
        dates = set(pd.to_datetime(frame["trade_date"], errors="coerce").dt.date.dropna())
        return "open" if target in dates else "closed"
    except Exception as exc:
        logger.warning("Failed to verify trading calendar for %s: %s", target, exc)
        return "unknown"

# Simplified trading day check: weekdays only (excludes Chinese holidays in production)
def is_trading_day(d: Optional[date] = None) -> bool:
    """Check if a date is a trading day (simplified: weekdays only)."""
    if d is None:
        d = date.today()
    return d.weekday() < 5  # Monday=0, Friday=4


def get_last_trading_day(d: Optional[date] = None) -> date:
    """Get the most recent trading day."""
    if d is None:
        d = date.today()
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def get_next_trading_day(d: Optional[date] = None) -> date:
    """Get the next trading day."""
    if d is None:
        d = date.today()
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d
