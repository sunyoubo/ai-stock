"""Sync IPO data from AKShare."""
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

from app.core.database import SessionLocal
from app.data_sources.ipo_data import fetch_ipo_info
from app.models.ipo import IPOCompany
from app.models.user import UserPin
from app.analysis.ipo_dedup import find_existing_ipo, normalize_ipo_name

logger = logging.getLogger(__name__)


def _refresh_tracked_companies(db):
    """联网更新全部手动跟踪及任一用户置顶的 IPO 公司，单家公司失败不影响其余记录。"""
    from app.services.ipo_tracking_ai_service import IPOTrackingAIService
    pin_ids = set()
    for key, in db.query(UserPin.item_key).filter(UserPin.item_type == "ipo").distinct().all():
        try: pin_ids.add(int(key))
        except (TypeError, ValueError): continue
    query = db.query(IPOCompany)
    if pin_ids:
        query = query.filter((IPOCompany.manually_tracked.is_(True)) | (IPOCompany.id.in_(pin_ids)))
    else:
        query = query.filter(IPOCompany.manually_tracked.is_(True))
    stats = {"tracked_updated": 0, "tracked_failed": 0}
    service = IPOTrackingAIService(db)
    for row in query.order_by(IPOCompany.id).all():
        try:
            service.refresh(row); stats["tracked_updated"] += 1
        except Exception as exc:
            db.rollback(); stats["tracked_failed"] += 1
            logger.warning("Tracked IPO AI refresh failed for %s: %s", row.company_name, exc)
    return stats

FIELD_ALIASES = {
    "company_name": ("公司名称", "企业名称", "申报企业", "股票简称"),
    "stock_name": ("股票简称", "证券简称"),
    "stock_code": ("股票代码", "证券代码"),
    "industry": ("行业", "所属行业"),
    "exchange": ("数据源交易所", "交易所", "上市交易所", "拟上市交易所"),
    "listing_board": ("数据源上市板块", "上市板块", "拟上市地点", "拟上市板块", "申报板块", "板块"),
    "sponsor": ("保荐机构", "保荐人", "保荐券商", "主承销商"),
    "planned_raise": ("拟募资金额", "拟募集资金", "募集资金", "预计募集资金", "拟融资额(元)"),
    "accepted_date": ("受理日期",),
    "meeting_date": ("上会日期", "上市委会议日期", "发审会日期"),
    "prospectus_url": ("招股说明书", "招股书链接", "招股说明书链接"),
    "disclosure_date": ("披露日期", "预披露日期", "公告日期", "招股日期", "申购日期"),
    "expected_listing_date": ("预计上市时间", "预计上市日期", "预计发行日期", "上市日期"),
    "stage": ("数据源状态", "审核状态", "最新状态", "当前状态", "进度", "状态"),
}

STAGE_KEYWORDS = (
    (("终止", "撤回", "撤材料"), "pre_disclosure", "withdrawn"),
    (("已发行", "发行上市", "上市"), "issued", "completed"),
    (("注册生效", "提交注册", "已注册", "注册"), "registered", "active"),
    (("上市委", "上会", "通过", "暂缓审议"), "committee", "active"),
    (("问询", "回复"), "inquiry", "active"),
    (("受理",), "accepted", "active"),
    (("预披露", "辅导"), "pre_disclosure", "active"),
)


def _value(row, field):
    for name in FIELD_ALIASES[field]:
        value = row.get(name)
        if value is not None and not pd.isna(value):
            text = str(value).strip()
            if text and text.lower() not in {"nan", "none", "nat", "-", "--"}:
                return text
    return None


def _parse_date(value):
    if not value:
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    if isinstance(parsed, datetime):
        return parsed.date()
    return parsed.to_pydatetime().date()


def _parse_decimal(value):
    if not value:
        return None


def _parse_planned_raise(row):
    """Normalize financing amounts to CNY 100 million (亿元)."""
    for name in FIELD_ALIASES["planned_raise"]:
        raw = row.get(name)
        if raw is None or pd.isna(raw):
            continue
        text = str(raw).strip().replace(",", "")
        if not text or text.lower() in {"nan", "none", "-", "--"}:
            continue
        try:
            number = Decimal(text.replace("亿元", "").replace("万元", "").replace("亿", "").replace("万", ""))
        except (InvalidOperation, ValueError):
            continue
        if "(元)" in name or name.endswith("（元）"):
            return number / Decimal("100000000")
        if "万" in text:
            return number / Decimal("10000")
        if "亿" in text:
            return number
        # Provider fields without an explicit unit are normally already 亿元.
        return number
    return None


def _parse_url(value):
    if value and value.lower().startswith(("http://", "https://")):
        return value
    return None
    try:
        normalized = value.replace(",", "").replace("亿元", "").replace("亿", "")
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _normalize_stage(value):
    if not value:
        return None, None
    if "未上会" in value:
        return "inquiry", "active"
    for keywords, stage, status in STAGE_KEYWORDS:
        if any(keyword in value for keyword in keywords):
            return stage, status
    return "pre_disclosure", "active"


def _infer_exchange(exchange, listing_board):
    if exchange or not listing_board:
        return exchange
    if any(keyword in listing_board for keyword in ("上海", "上交所", "沪市", "科创")):
        return "上海证券交易所"
    if any(keyword in listing_board for keyword in ("深圳", "深交所", "深市", "创业")):
        return "深圳证券交易所"
    if any(keyword in listing_board for keyword in ("北京", "北交所")):
        return "北京证券交易所"
    if any(keyword in listing_board for keyword in ("香港", "港交所", "港股")):
        return "香港交易所"
    return None


def _normalize_board(value):
    if not value:
        return None
    for board in ("港股创业板", "港股主板", "科创板", "创业板", "北交所", "上海主板", "深圳主板", "沪市主板", "深市主板", "主板"):
        if board in value:
            return board
    return value


def normalize_ipo_row(row):
    """Convert provider-specific columns into stable IPO model fields."""
    company_name = _value(row, "company_name")
    if not company_name:
        return None
    stage, status = _normalize_stage(_value(row, "stage"))
    raw_listing_board = _value(row, "listing_board")
    exchange = _infer_exchange(_value(row, "exchange"), raw_listing_board)
    listing_board = _normalize_board(raw_listing_board)
    return {
        "company_name": company_name,
        "stock_name": _value(row, "stock_name"),
        "stock_code": _value(row, "stock_code"),
        "industry": _value(row, "industry"),
        "exchange": exchange,
        "listing_board": listing_board,
        "stage": stage,
        "status": status,
        "sponsor": _value(row, "sponsor"),
        "accepted_date": _parse_date(_value(row, "accepted_date")),
        "meeting_date": _parse_date(_value(row, "meeting_date")),
        "prospectus_url": _parse_url(_value(row, "prospectus_url")),
        "planned_raise": _parse_planned_raise(row),
        "disclosure_date": _parse_date(_value(row, "disclosure_date")),
        "expected_listing_date": _parse_date(_value(row, "expected_listing_date")),
    }


def sync_ipo():
    """Sync IPO information to database."""
    logger.info("Starting IPO data sync...")
    db = SessionLocal()
    try:
        tracked_stats = _refresh_tracked_companies(db)
        df = fetch_ipo_info()
        if df is None or df.empty:
            logger.warning("No IPO data fetched.")
            return {"success": False, "new": 0, "updated": 0, **tracked_stats, "reason": "empty_data"}

        created_count = 0
        updated_count = 0
        # 批次内去重：同一批数据里可能重复出现同一公司（首个尚未 commit，DB 查不到），
        # 用归一化名称/代码在内存记录，避免同一批次内再次新建。
        seen_keys = set()
        for _, row in df.iterrows():
            values = normalize_ipo_row(row)
            if not values:
                continue

            norm = normalize_ipo_name(values["company_name"])
            code = values.get("stock_code")
            key = ("code", code) if code else ("name", norm)
            if key in seen_keys:
                continue
            seen_keys.add(key)

            existing = find_existing_ipo(
                db, company_name=values["company_name"], stock_code=values.get("stock_code"),
            )
            if not existing:
                values["stage"] = values["stage"] or "pre_disclosure"
                values["status"] = values["status"] or "active"
                ipo = IPOCompany(**values, latest_update_date=date.today())
                db.add(ipo)
                created_count += 1
            else:
                changed = False
                for field, value in values.items():
                    if field == "company_name" or value is None:
                        continue
                    if getattr(existing, field) != value:
                        setattr(existing, field, value)
                        changed = True
                existing.latest_update_date = date.today()
                if changed:
                    updated_count += 1

        db.commit()
        logger.info(
            "IPO sync completed. %s new records, %s updated records.",
            created_count,
            updated_count,
        )
        return {"success": tracked_stats["tracked_failed"] == 0, "new": created_count,
                "updated": updated_count, **tracked_stats}
    except Exception as e:
        db.rollback()
        logger.exception(f"IPO sync failed: {e}")
        return {"success": False, "new": 0, "updated": 0, "reason": str(e)}
    finally:
        db.close()
