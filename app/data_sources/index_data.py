"""Market index data from AKShare."""
import logging
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

INDEX_CODES = {
    "sh000001": "上证综指",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
    "sz399300": "沪深300",
}


def fetch_index_daily(symbol: str = "sh000001", start_date: str = None) -> Optional[pd.DataFrame]:
    """Fetch daily data for a market index."""
    try:
        from app.data_sources.akshare_client import _get_ak, safe_call
        ak = _get_ak()
        if ak is None:
            return None
        df = safe_call(ak.stock_zh_index_daily, symbol=symbol)
        if df is not None and not df.empty:
            df.columns = ['date', 'open', 'high', 'low', 'close', 'volume']
            if start_date:
                df = df[df['date'] >= start_date]
            return df
    except Exception as e:
        logger.warning(f"Failed to fetch index data for {symbol}: {e}")
    return None
