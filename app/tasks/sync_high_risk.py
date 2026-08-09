"""Synchronize current and historical high-risk company events."""
import hashlib
import logging
import re
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import func, text

from app.core.database import SessionLocal
from app.data_sources.risk_data import (
    fetch_current_st,
    fetch_company_profile,
    fetch_delisted_companies,
    fetch_regulatory_announcements,
    fetch_sz_name_changes,
)
from app.models.high_risk import HighRiskCompany

logger = logging.getLogger(__name__)
RISK_KEYWORDS = ("处罚", "违规", "立案", "纪律处分", "监管措施")
NEGATIVE_PATTERNS = ("未被处罚", "未受到处罚", "不存在处罚", "没有受到处罚", "无违规", "不存在违规")


def _clean(value):
    if value is None or pd.isna(value):
        return None
    text = re.sub(r"<[^>]+>", "", str(value)).strip()
    return text if text and text.lower() not in {"nan", "none", "-", "--"} else None


def _date(value, fallback=None):
    parsed = pd.to_datetime(value, errors="coerce")
    return parsed.date() if not pd.isna(parsed) else (fallback or date.today())


def _first(row, *names):
    for name in names:
        value = _clean(row.get(name))
        if value:
            return value
    return None


def _key(*parts):
    return hashlib.sha256("|".join(str(part or "") for part in parts).encode("utf-8")).hexdigest()


def _company_identity(code, source_name, profiles, allow_fetch=True):
    """返回法定公司名称和证券简称；资料源失败时保留来源简称，不推测公司全称。"""
    if code not in profiles and allow_fetch and not profiles.get("__source_unavailable__"):
        profile = fetch_company_profile(code)
        profiles[code] = profile
        # 同一批任务中首次资料请求失败后立即降级，避免代理异常导致逐只股票重试。
        if profile.get("source_unavailable"):
            profiles["__source_unavailable__"] = True
    profile = profiles.get(code) or {}
    stock_name = _clean(profile.get("stock_name")) or source_name or code
    company_name = _clean(profile.get("company_name")) or source_name or code
    return company_name, stock_name


def _upsert(db, values, records_by_key):
    record = records_by_key.get(values["source_key"])
    if record:
        changed = False
        for field, value in values.items():
            if value is not None and getattr(record, field) != value:
                setattr(record, field, value)
                changed = True
        return "updated" if changed else "skipped"
    record = HighRiskCompany(**values)
    db.add(record)
    records_by_key[values["source_key"]] = record
    return "created"


def _risk_type(title):
    if "立案" in title:
        return "立案调查", "high"
    if "处罚" in title:
        return "行政处罚", "high"
    if "纪律处分" in title:
        return "纪律处分", "medium"
    if "违规" in title:
        return "违法违规", "high"
    return "监管措施", "medium"


def _sync_regulatory(db, frames, stats, records_by_key, profiles, allow_profile_fetch=True):
    for frame in frames:
        for _, row in frame.iterrows():
            title = _clean(row.get("公告标题"))
            code = _clean(row.get("代码"))
            if not title or not code or any(pattern in title for pattern in NEGATIVE_PATTERNS):
                continue
            risk_type, level = _risk_type(title)
            url = _clean(row.get("公告链接"))
            code = code.zfill(6)
            disclosed_at = _date(row.get("公告时间"))
            source_name = _clean(row.get("简称"))
            company_name, stock_name = _company_identity(
                code, source_name, profiles, allow_fetch=allow_profile_fetch
            )
            values = {
                "stock_code": code,
                "company_name": company_name,
                "stock_name": stock_name,
                "risk_level": level,
                "risk_type": risk_type,
                "risk_reason": f"{company_name}于 {disclosed_at} 披露《{title}》，系统据公告标题识别为{risk_type}风险；具体事实、责任主体及处理结果请以公告正文为准。",
                "source": "巨潮资讯",
                "source_url": url,
                "source_key": _key("cninfo", url or "", code, title),
                "discovered_at": disclosed_at,
                "status": "active",
            }
            stats[_upsert(db, values, records_by_key)] += 1


def _sync_current_st(db, frame, stats, records_by_key, profiles):
    current_codes = set()
    for _, row in frame.iterrows():
        code = _clean(row.get("代码"))
        name = _clean(row.get("名称"))
        if not code or not name:
            continue
        code = code.zfill(6)
        current_codes.add(code)
        company_name, stock_name = _company_identity(code, name, profiles)
        values = {
            "stock_code": code, "company_name": company_name, "stock_name": stock_name,
            "risk_level": "high", "risk_type": "ST风险警示",
            "risk_reason": f"{stock_name}（{code}）于 {date.today()} 被数据源列入交易所 ST/*ST 风险警示名单；该状态表示公司存在退市风险警示或其他风险警示，具体触发原因以公司及交易所公告为准。",
            "source": "东方财富风险警示板", "source_url": None,
            "source_key": _key("current-st", code), "discovered_at": date.today(), "status": "active",
        }
        stats[_upsert(db, values, records_by_key)] += 1

    active_records = db.query(HighRiskCompany).filter(
        HighRiskCompany.risk_type == "ST风险警示",
        HighRiskCompany.source == "东方财富风险警示板",
        HighRiskCompany.status == "active",
    ).all()
    for record in active_records:
        if record.stock_code not in current_codes:
            record.status = "resolved"
            stats["updated"] += 1


def _sync_name_changes(db, frame, stats, records_by_key, profiles):
    for _, row in frame.iterrows():
        code = _first(row, "证券代码", "代码")
        old_name = _first(row, "变更前简称", "原证券简称", "变更前名称")
        new_name = _first(row, "变更后简称", "证券简称", "变更后名称")
        relevant_name = old_name or new_name
        if not code or not relevant_name or "ST" not in f"{old_name or ''}{new_name or ''}".upper():
            continue
        changed_at = _date(row.get("变更日期"))
        code = code.zfill(6)
        company_name, stock_name = _company_identity(code, new_name or old_name, profiles, allow_fetch=False)
        values = {
            "stock_code": code, "company_name": company_name, "stock_name": stock_name,
            "risk_level": "high", "risk_type": "历史ST",
            "risk_reason": f"{code} 于 {changed_at} 发生证券简称变更：{old_name or '-'} → {new_name or '-'}；变更前后简称包含 ST/*ST 标识，表明该证券历史上曾被实施风险警示。",
            "source": "深圳证券交易所", "source_url": None,
            "source_key": _key("historical-st", code, changed_at, old_name, new_name),
            "discovered_at": changed_at, "status": "resolved",
        }
        stats[_upsert(db, values, records_by_key)] += 1


def _sync_delisted(db, frames, stats, records_by_key, profiles):
    for frame in frames:
        for _, row in frame.iterrows():
            code = _first(row, "公司代码", "证券代码")
            name = _first(row, "公司简称", "证券简称")
            date_value = _first(row, "终止上市日期", "暂停上市日期")
            delist_date = _date(date_value)
            if not code:
                continue
            code = code.zfill(6)
            company_name, stock_name = _company_identity(code, name, profiles, allow_fetch=False)
            values = {
                "stock_code": code, "company_name": company_name, "stock_name": stock_name,
                "risk_level": "high", "risk_type": "退市",
                "risk_reason": f"{stock_name}（{code}）记录的终止或暂停上市日期为 {delist_date}；该证券已不处于正常上市交易状态，具体退市原因以交易所公告为准。",
                "source": "证券交易所", "source_url": None,
                "source_key": _key("delisted", code, delist_date),
                "discovered_at": delist_date, "status": "resolved",
            }
            stats[_upsert(db, values, records_by_key)] += 1


def _enrich_company_profiles(db, limit=50):
    """分批补充存量风险记录的法定公司全称，避免单次任务请求过多外部接口。"""
    candidates = (
        db.query(HighRiskCompany.stock_code)
        .filter(
            (HighRiskCompany.stock_name.is_(None))
            | (HighRiskCompany.company_name == HighRiskCompany.stock_name)
            | (HighRiskCompany.company_name == HighRiskCompany.stock_code)
        )
        .group_by(HighRiskCompany.stock_code)
        .order_by(func.max(HighRiskCompany.discovered_at).desc())
        .limit(limit)
        .all()
    )
    enriched_codes = 0
    enriched_records = 0
    for (code,) in candidates:
        profile = fetch_company_profile(code)
        if profile.get("source_unavailable"):
            # 两个资料源均发生网络故障时结束本批次，避免无效重试。
            break
        company_name = _clean(profile.get("company_name"))
        stock_name = _clean(profile.get("stock_name"))
        if not company_name:
            continue
        records = db.query(HighRiskCompany).filter(HighRiskCompany.stock_code == code).all()
        for record in records:
            record.company_name = company_name
            if stock_name:
                record.stock_name = stock_name
            enriched_records += 1
        enriched_codes += 1
    return {"profile_codes": enriched_codes, "profile_records": enriched_records}


def sync_high_risk(full_history=False, history_start_year=2000):
    """Daily incremental monitoring; optionally backfill historical announcements."""
    logger.info("Starting high-risk sync (full_history=%s)...", full_history)
    stats = {"created": 0, "updated": 0, "skipped": 0}
    db = SessionLocal()
    lock_connection = None
    lock_acquired = False
    try:
        if db.bind.dialect.name == "mysql":
            # Advisory locks are connection-scoped. Keep a dedicated connection
            # for the entire run so transaction commits cannot return it to the pool.
            lock_connection = db.bind.connect()
            lock_acquired = bool(lock_connection.execute(
                text("SELECT GET_LOCK('ai_stock_sync_high_risk_v2', 0)")
            ).scalar())
            if not lock_acquired:
                logger.info("High-risk sync skipped: another instance holds the database lock.")
                return {"success": True, **stats, "reason": "already_running"}

        records_by_key = {
            record.source_key: record
            for record in db.query(HighRiskCompany).filter(HighRiskCompany.source_key.isnot(None)).all()
        }
        profiles = {}
        _sync_current_st(db, fetch_current_st(), stats, records_by_key, profiles)
        _sync_name_changes(db, fetch_sz_name_changes(), stats, records_by_key, profiles)
        _sync_delisted(db, fetch_delisted_companies(), stats, records_by_key, profiles)

        today = date.today()
        if full_history:
            for year in range(history_start_year, today.year + 1):
                start = date(year, 1, 1)
                end = min(date(year, 12, 31), today)
                _sync_regulatory(
                    db, fetch_regulatory_announcements(start, end, RISK_KEYWORDS),
                    stats, records_by_key, profiles, allow_profile_fetch=False,
                )
                db.commit()
        else:
            _sync_regulatory(db, fetch_regulatory_announcements(today - timedelta(days=7), today, RISK_KEYWORDS), stats, records_by_key, profiles)

        stats.update(_enrich_company_profiles(db, limit=50))
        db.commit()
        result = {"success": True, **stats}
        logger.info("High-risk sync completed: %s", result)
        return result
    except Exception as exc:
        db.rollback()
        logger.exception("High-risk sync failed: %s", exc)
        return {"success": False, **stats, "reason": str(exc)}
    finally:
        if lock_acquired:
            try:
                lock_connection.execute(text("SELECT RELEASE_LOCK('ai_stock_sync_high_risk_v2')"))
            except Exception:
                logger.warning("Failed to release high-risk sync lock", exc_info=True)
        if lock_connection is not None:
            lock_connection.close()
        db.close()


def backfill_high_risk_history():
    return sync_high_risk(full_history=True)


def backfill_high_risk_company_profiles(batch_size=200):
    """手工分批补充历史记录公司全称，返回实际更新的代码和记录数。"""
    db = SessionLocal()
    try:
        result = _enrich_company_profiles(db, limit=batch_size)
        db.commit()
        return {"success": True, **result}
    except Exception as exc:
        db.rollback()
        logger.exception("High-risk company profile backfill failed: %s", exc)
        return {"success": False, "reason": str(exc)}
    finally:
        db.close()
