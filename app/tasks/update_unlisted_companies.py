"""每天更新用户关注的未上市公司最新上市进度和市场消息。"""
import logging

from sqlalchemy import text

from app.core.database import SessionLocal
from app.models.company_analysis import AnalyzedCompany, CompanyListing
from app.services.company_ai_service import CompanyAIService
from app.services.company_analysis_service import CompanyAnalysisService
from app.services.system_config_service import SystemConfigService

logger = logging.getLogger(__name__)


def update_unlisted_companies():
    """逐家公司更新，单家公司失败不影响其他公司，并使用 MySQL 锁防止重复执行。"""
    db = SessionLocal()
    lock_connection = None
    lock_acquired = False
    stats = {"success": True, "updated": 0, "failed": 0, "skipped": 0}
    try:
        config = SystemConfigService(db).get_ai_config(reveal_secret=True)
        if not config.get("api_key"):
            return {**stats, "success": False, "reason": "AI助手密钥未配置"}
        if db.bind.dialect.name == "mysql":
            lock_connection = db.bind.connect()
            lock_acquired = bool(lock_connection.execute(
                text("SELECT GET_LOCK('ai_stock_update_unlisted_companies_v1', 0)")
            ).scalar())
            if not lock_acquired:
                return {**stats, "reason": "already_running"}

        companies = (
            db.query(AnalyzedCompany)
            .join(CompanyListing)
            .filter(CompanyListing.listing_status == "unlisted")
            .filter(~AnalyzedCompany.listings.any(
                (CompanyListing.listing_status == "listed") & (CompanyListing.exchange != "未上市")
            ))
            .distinct()
            .all()
        )
        service = CompanyAnalysisService(db)
        fields = {"latest_info", "ipo_stage", "risk_info", "listing_info"}
        for company in companies:
            try:
                data = CompanyAIService(db).analyze(
                    company.company_name, fields=sorted(fields),
                    instruction=(
                        "这是每日未上市公司动态更新。联网核实截至当前日期的上市申请、辅导、递表、受理、问询、上会、注册、发行或终止进度，"
                        "更新最新信息和当前IPO阶段；风险信息只记录IPO相关风险，包括审核中止/终止、合规、经营、融资及上市时间不确定性。"
                        "所有结论注明日期和可核验来源；没有可靠新进展时明确说明。"
                    ),
                )
                service._apply_ai(company, data, selected_fields=fields)
                db.commit()
                stats["updated"] += 1
            except Exception as exc:
                db.rollback()
                stats["failed"] += 1
                logger.warning("Failed to update unlisted company %s: %s", company.id, exc)
        stats["success"] = stats["failed"] == 0
        return stats
    except Exception as exc:
        db.rollback()
        logger.exception("Unlisted company update failed: %s", exc)
        return {**stats, "success": False, "reason": str(exc)}
    finally:
        if lock_acquired:
            try:
                lock_connection.execute(text("SELECT RELEASE_LOCK('ai_stock_update_unlisted_companies_v1')"))
            except Exception:
                logger.warning("Failed to release unlisted-company task lock", exc_info=True)
        if lock_connection is not None:
            lock_connection.close()
        db.close()
