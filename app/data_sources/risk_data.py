"""Public data sources used by high-risk company monitoring."""
import logging
from datetime import date

import pandas as pd

logger = logging.getLogger(__name__)


def fetch_company_profile(stock_code: str) -> dict:
    """获取证券简称和公司法定全称；失败时返回空字典，由调用方安全降级。"""
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return {}
    # 巨潮资料与监管公告同源，优先使用其明确的公司名称和 A 股简称字段。
    try:
        frame = safe_call(ak.stock_profile_cninfo, symbol=stock_code)
        if frame is not None and not frame.empty:
            row = frame.iloc[0]
            return {"company_name": row.get("公司名称"), "stock_name": row.get("A股简称")}
        # 退市或过早期证券可能没有公司资料；空结果不是网络故障，也无需请求备用源。
        return {}
    except Exception as exc:
        logger.warning("Failed to fetch CNINFO company profile for %s: %s", stock_code, exc)

    try:
        frame = safe_call(ak.stock_individual_info_em, symbol=stock_code)
        if frame is not None and not frame.empty and {"item", "value"}.issubset(frame.columns):
            info = dict(zip(frame["item"], frame["value"]))
            return {"company_name": info.get("公司名称"), "stock_name": info.get("股票简称")}
    except Exception as exc:
        logger.warning("Failed to fetch Eastmoney company profile for %s: %s", stock_code, exc)
    return {"source_unavailable": True}


def fetch_current_st() -> pd.DataFrame:
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return pd.DataFrame()
    try:
        frame = safe_call(ak.stock_zh_a_st_em)
        return frame if frame is not None else pd.DataFrame()
    except Exception as exc:
        logger.warning("Failed to fetch current ST stocks: %s", exc)
        return pd.DataFrame()


def fetch_delisted_companies() -> list[pd.DataFrame]:
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return []
    frames = []
    for func, kwargs in (
        (ak.stock_info_sh_delist, {"symbol": "全部"}),
        (ak.stock_info_sz_delist, {"symbol": "终止上市公司"}),
    ):
        try:
            frame = safe_call(func, **kwargs)
            if frame is not None and not frame.empty:
                frames.append(frame)
        except Exception as exc:
            logger.warning("Failed to fetch delisted companies: %s", exc)
    return frames


def fetch_sz_name_changes() -> pd.DataFrame:
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return pd.DataFrame()
    try:
        frame = safe_call(ak.stock_info_sz_change_name, symbol="简称变更")
        return frame if frame is not None else pd.DataFrame()
    except Exception as exc:
        logger.warning("Failed to fetch historical name changes: %s", exc)
        return pd.DataFrame()


def fetch_regulatory_announcements(start_date: date, end_date: date, keywords: tuple[str, ...]) -> list[pd.DataFrame]:
    from app.data_sources.akshare_client import _get_ak, safe_call
    ak = _get_ak()
    if ak is None:
        return []
    frames = []
    for keyword in keywords:
        try:
            frame = safe_call(
                ak.stock_zh_a_disclosure_report_cninfo,
                symbol="", market="沪深京", keyword=keyword,
                start_date=start_date.strftime("%Y%m%d"), end_date=end_date.strftime("%Y%m%d"),
            )
            if frame is not None and not frame.empty:
                frame = frame.copy()
                frame["监测关键词"] = keyword
                frames.append(frame)
        except Exception as exc:
            logger.warning("Failed to fetch regulatory keyword %s: %s", keyword, exc)
    return frames
