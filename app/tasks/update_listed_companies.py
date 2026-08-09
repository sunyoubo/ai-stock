"""交易日盘前更新关注的上市公司最新消息。"""
import logging

from sqlalchemy import text

from app.core.database import SessionLocal
from app.models.company_analysis import AnalyzedCompany, CompanyListing
from app.services.company_ai_service import CompanyAIService
from app.services.company_analysis_service import CompanyAnalysisService
from app.services.system_config_service import SystemConfigService
from app.tasks.trading_calendar import get_trading_day_status

logger = logging.getLogger(__name__)


def update_listed_companies_before_open():
    """仅在已确认的 A 股交易日更新上市公司盘前动态，单家公司失败不影响整批。"""
    calendar_status = get_trading_day_status()
    stats = {"success": True, "updated": 0, "failed": 0, "skipped": 0}
    if calendar_status == "closed":
        return {**stats, "reason": "non_trading_day"}
    if calendar_status != "open":
        return {**stats, "success": False, "reason": "trading_calendar_unavailable"}

    db = SessionLocal()
    lock_connection = None
    lock_acquired = False
    try:
        config = SystemConfigService(db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            return {**stats, "success": False, "reason": "AI助手密钥未配置"}
        if db.bind.dialect.name == "mysql":
            lock_connection = db.bind.connect()
            lock_acquired = bool(lock_connection.execute(
                text("SELECT GET_LOCK('ai_stock_update_listed_companies_v1', 0)")
            ).scalar())
            if not lock_acquired:
                return {**stats, "reason": "already_running"}

        companies = (
            db.query(AnalyzedCompany)
            .join(CompanyListing)
            .filter(CompanyListing.listing_status == "listed", CompanyListing.exchange != "未上市")
            .distinct()
            .all()
        )
        service = CompanyAnalysisService(db)
        fields = {"latest_info", "recent_positive", "recent_negative", "risk_info"}
        for company in companies:
            try:
                data = CompanyAIService(db).analyze(
                    company.company_name, fields=sorted(fields),
                    instruction="这是交易日盘前更新。重点查询截至当前时点的公告、新闻、政策影响、近期利好和近期利空；必须注明日期和可核验来源。",
                )
                service._apply_ai(company, data, selected_fields=fields)
                db.commit()
                stats["updated"] += 1
            except Exception as exc:
                db.rollback()
                stats["failed"] += 1
                logger.warning("Failed to update listed company %s before open: %s", company.id, exc)
        stats["success"] = stats["failed"] == 0
        return stats
    except Exception as exc:
        db.rollback()
        logger.exception("Listed-company pre-open update failed: %s", exc)
        return {**stats, "success": False, "reason": str(exc)}
    finally:
        if lock_acquired:
            try:
                lock_connection.execute(text("SELECT RELEASE_LOCK('ai_stock_update_listed_companies_v1')"))
            except Exception:
                logger.warning("Failed to release listed-company task lock", exc_info=True)
        if lock_connection is not None:
            lock_connection.close()
        db.close()
