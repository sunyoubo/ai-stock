"""Financial data fetching from AKShare."""
import logging
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


def fetch_financial_indicators(stock_code: str) -> Optional[dict]:
    """Fetch key financial indicators for a stock."""
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return None

    try:
        # Use individual stock financial data
        df = safe_call(ak.stock_financial_abstract_ths, symbol=stock_code, indicator="按报告期")
        if df is not None and not df.empty:
            latest = df.iloc[0]
            return {
                "report_date": str(latest.get("报告期", "")),
                "pe_ttm": _safe_float(latest.get("市盈率")),
                "roe": _safe_float(latest.get("净资产收益率")),
                "revenue_yoy": _safe_float(latest.get("营业总收入同比增长率")),
                "profit_yoy": _safe_float(latest.get("净利润同比增长率")),
                "debt_ratio": _safe_float(latest.get("资产负债率")),
            }
    except Exception as e:
        logger.warning(f"Failed to fetch financial data for {stock_code}: {e}")

    # Fallback: try alternative source
    try:
        df = safe_call(ak.stock_individual_info_em, symbol=stock_code)
        if df is not None and not df.empty:
            info = dict(zip(df['item'], df['value']))
            return {
                "pe_ttm": _safe_float(info.get("市盈率(动态)")),
                "pb": _safe_float(info.get("市净率")),
                "total_market_cap": _safe_float(info.get("总市值")),
            }
    except Exception as e:
        logger.warning(f"Fallback financial data failed for {stock_code}: {e}")

    return None


def _safe_float(value) -> Optional[float]:
    """Safely convert value to float."""
    if value is None or value == "" or value == "--" or value == "nan":
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None
