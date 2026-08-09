"""IPO data from AKShare."""
import logging
from datetime import date
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


def _fetch_hk_ipo_info(ak, safe_call) -> Optional[pd.DataFrame]:
    """Fetch upcoming HKEX listings, rejecting misrouted A-share responses."""
    try:
        frame = safe_call(ak.stock_ipo_hk_ths)
        if frame is None or frame.empty or "股票代码" not in frame.columns:
            return None

        # HKEX stock codes are represented as five digits.  AkShare/THS has
        # occasionally returned the A-share page for this endpoint; never
        # import those records as Hong Kong listings.
        codes = frame["股票代码"].astype(str).str.strip().str.zfill(5)
        valid = codes.str.fullmatch(r"\d{5}") & ~codes.str.fullmatch(r"\d{6}")
        frame = frame.loc[valid].copy()
        if frame.empty:
            logger.warning("HK IPO endpoint returned no valid five-digit HKEX codes; response ignored.")
            return None

        frame["股票代码"] = codes.loc[valid]
        if "上市日期" in frame.columns:
            listing_dates = pd.to_datetime(frame["上市日期"], errors="coerce")
            frame = frame.loc[listing_dates.isna() | (listing_dates.dt.date >= date.today())].copy()
        frame["数据源交易所"] = "香港交易所"
        frame["数据源上市板块"] = "港股主板"
        frame["数据源状态"] = "预披露"
        return frame
    except Exception as exc:
        logger.warning("Failed to fetch HKEX IPO data: %s", exc)
        return None


def fetch_ipo_info() -> Optional[pd.DataFrame]:
    """Fetch active IPO registrations and upcoming listing information."""
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return None

    frames = []

    try:
        registrations = safe_call(ak.stock_register_all_em)
        if registrations is not None and not registrations.empty:
            terminal = registrations["最新状态"].astype(str).str.contains("终止|撤回", na=False)
            frames.append(registrations.loc[~terminal].copy())
    except Exception as e:
        logger.warning("Failed to fetch IPO registration details: %s", e)

    # Review data enriches stock code, board, financing amount and listing date.
    try:
        reviews = safe_call(ak.stock_ipo_review_em)
        if reviews is not None and not reviews.empty:
            listing_dates = pd.to_datetime(reviews.get("上市日期"), errors="coerce")
            pending = listing_dates.isna() | (listing_dates.dt.date >= date.today())
            rejected = reviews["审核状态"].astype(str).str.contains("否决|取消|终止", na=False)
            frames.append(reviews.loc[pending & ~rejected].copy())
    except Exception as e:
        logger.warning("Failed to fetch IPO review details: %s", e)

    hk_ipos = _fetch_hk_ipo_info(ak, safe_call)
    if hk_ipos is not None and not hk_ipos.empty:
        frames.append(hk_ipos)

    if frames:
        return pd.concat(frames, ignore_index=True, sort=False)

    # Minimal fallback still discovers company names if the detail APIs fail.
    try:
        return safe_call(ak.stock_register_db)
    except Exception as e:
        logger.warning("Minimal IPO fallback failed: %s", e)
    return None


def fetch_new_stock_info() -> Optional[pd.DataFrame]:
    """Fetch new stock listing information."""
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return None
    try:
        df = safe_call(ak.stock_new_gh_cninfo)
        return df
    except Exception as e:
        logger.warning(f"Failed to fetch new stock info: {e}")
    return None
