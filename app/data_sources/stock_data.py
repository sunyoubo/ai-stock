"""Stock data fetching from AKShare."""
import logging
from typing import Optional, List
from datetime import date

import pandas as pd

logger = logging.getLogger(__name__)


def fetch_all_stocks() -> Optional[pd.DataFrame]:
    """Fetch all A-share stock list."""
    try:
        from app.data_sources.akshare_client import _get_ak, safe_call
        ak = _get_ak()
        if ak is None:
            return None
        df = safe_call(ak.stock_zh_a_spot_em)
        if df is not None and not df.empty:
            columns = [name for name in ['序号', '代码', '名称', '总市值', '流通市值'] if name in df.columns]
            return df[columns].rename(columns={
                '代码': 'stock_code',
                '名称': 'stock_name',
                '总市值': 'total_market_cap_yuan',
                '流通市值': 'circulating_market_cap_yuan',
            })
    except Exception as e:
        logger.error(f"Failed to fetch stock list: {e}")
    return None


def fetch_daily_quotes(stock_code: str, start_date: str = None, end_date: str = None) -> Optional[pd.DataFrame]:
    """
    Fetch daily OHLCV data for a stock.
    Date format: YYYYMMDD
    """
    try:
        from app.data_sources.akshare_client import _get_ak, safe_call
        ak = _get_ak()
        if ak is None:
            return None
        df = safe_call(
            ak.stock_zh_a_hist,
            symbol=stock_code,
            period="daily",
            start_date=start_date or "20240101",
            end_date=end_date or date.today().strftime("%Y%m%d"),
            adjust="qfq",
        )
        if df is not None and not df.empty:
            df = df.rename(columns={
                '日期': 'trade_date',
                '开盘': 'open',
                '最高': 'high',
                '最低': 'low',
                '收盘': 'close',
                '成交量': 'volume',
                '成交额': 'amount',
                '换手率': 'turnover_rate',
                '涨跌幅': 'change_pct',
            })
            return df
    except Exception as e:
        logger.error(f"Failed to fetch quotes for {stock_code}: {e}")
    return None


def fetch_stock_spot() -> Optional[pd.DataFrame]:
    """Fetch real-time spot data for all A-shares."""
    try:
        from app.data_sources.akshare_client import _get_ak, safe_call
        ak = _get_ak()
        if ak is None:
            return None
        df = safe_call(ak.stock_zh_a_spot_em)
        return df
    except Exception as e:
        logger.error(f"Failed to fetch spot data: {e}")
    return None
