"""APScheduler registration with persistent execution status."""
import json
import logging
from datetime import datetime
from functools import wraps
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.database import SessionLocal
from app.models.scheduled_task import ScheduledTask
from app.tasks.task_metadata import TASK_AI_USAGE

logger = logging.getLogger(__name__)
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
scheduler = BackgroundScheduler(timezone=SHANGHAI_TZ)

TASK_DEFINITIONS = {
    "sync_ipo": ("IPO监测更新", "发现并更新待上市公司；联网刷新全部手动跟踪及用户置顶公司的上市进展和最新消息", "每天 08:00"),
    "sync_high_risk": ("高风险监测", "检测ST、退市及处罚/违规/立案等监管公告", "每天 08:00"),
    "update_unlisted_companies": ("未上市公司动态更新", "AI联网更新关注公司的最新信息、IPO阶段、IPO风险及更新时间", "每天 08:00"),
    "update_listed_companies": ("上市公司盘前信息更新", "交易日盘前联网更新最新信息、近期利好和近期利空", "交易日 08:00"),
    "sync_stock_list": ("股票列表更新", "同步沪深京股票基础信息", "每天 08:00"),
    "sync_daily_quotes": ("日行情更新", "同步交易日收盘行情", "周一至周五 20:00"),
    "run_predictions": ("今日走势预测", "仅在交易日开盘前为上市公司及已配置指数生成一条不可覆盖的AI预测快照", "交易日 07:50"),
    "evaluate_predictions": ("预测结果复盘", "每天更新个股和指数预测结果及结果分析，错误时结合AI预测理由分析原因", "每天 20:00"),
    "run_industry_analysis": ("行业价值分析", "生成申万行业及科技主题TOP3", "周一至周五 20:00"),
    "sync_equity_funds": ("基金分析更新", "同步股票型、指数型、场内及港股基金的最新公开持仓与调仓变化", "每天 08:00"),
    "sync_market_top3": ("市场事件Top3", "AI联网分析当日对股市影响最大的Top3最新事件并写入市场事件，供今日一览展示", "每天 08:00"),
}


def _upsert_task_definitions():
    db = SessionLocal()
    try:
        for job_id, (name, content, schedule_text) in TASK_DEFINITIONS.items():
            task = db.query(ScheduledTask).filter(ScheduledTask.job_id == job_id).first()
            if not task:
                task = ScheduledTask(job_id=job_id, enabled=True)
                db.add(task)
            task.task_name = name
            task.task_content = content
            task.schedule_text = schedule_text
            task.uses_ai = TASK_AI_USAGE[job_id]
        db.commit()
    finally:
        db.close()


def _tracked(job_id, func):
    @wraps(func)
    def wrapper():
        db = SessionLocal()
        try:
            task = db.query(ScheduledTask).filter(ScheduledTask.job_id == job_id).first()
            if not task or not task.enabled:
                logger.info("Scheduled task %s skipped: disabled or unregistered", job_id)
                return {"success": True, "skipped": True, "reason": "disabled"}
            if task:
                task.last_started_at = datetime.now(SHANGHAI_TZ).replace(tzinfo=None)
                task.last_status = "running"
                task.last_error = None
                db.commit()
        finally:
            db.close()

        try:
            result = func()
            success = not isinstance(result, dict) or result.get("success", True)
            status = "success" if success else "failed"
            error = result.get("reason") if isinstance(result, dict) and not success else None
        except Exception as exc:
            logger.exception("Scheduled task %s failed: %s", job_id, exc)
            result, status, error = None, "failed", str(exc)

        db = SessionLocal()
        try:
            task = db.query(ScheduledTask).filter(ScheduledTask.job_id == job_id).first()
            if task:
                task.last_finished_at = datetime.now(SHANGHAI_TZ).replace(tzinfo=None)
                task.last_status = status
                task.last_result = json.dumps(result, ensure_ascii=False, default=str) if result is not None else None
                task.last_error = error
                job = scheduler.get_job(job_id)
                task.next_run_time = job.next_run_time.replace(tzinfo=None) if task.enabled and job and job.next_run_time else None
                db.commit()
        finally:
            db.close()
        return result
    return wrapper


def _add_job(job_id, func, trigger, run_on_start=False):
    options = {
        "id": job_id, "replace_existing": True, "misfire_grace_time": 1800,
        "max_instances": 1, "coalesce": True,
    }
    with SessionLocal() as db:
        task = db.query(ScheduledTask).filter_by(job_id=job_id).first()
        enabled = bool(task and task.enabled)
    if not enabled:
        options["next_run_time"] = None
    elif run_on_start:
        options["next_run_time"] = datetime.now(SHANGHAI_TZ)
    scheduler.add_job(_tracked(job_id, func), trigger, **options)


def _refresh_next_run_times():
    db = SessionLocal()
    try:
        for job in scheduler.get_jobs():
            task = db.query(ScheduledTask).filter(ScheduledTask.job_id == job.id).first()
            if task:
                task.next_run_time = job.next_run_time.replace(tzinfo=None) if task.enabled and job.next_run_time else None
        db.commit()
    finally:
        db.close()


def sync_task_enabled(job_id, enabled):
    """Apply a persisted switch to the current process without running the job now."""
    if not scheduler.running or not scheduler.get_job(job_id):
        return None
    job = scheduler.resume_job(job_id) if enabled else scheduler.pause_job(job_id)
    return job.next_run_time.replace(tzinfo=None) if job and job.next_run_time else None


def start_scheduler():
    if scheduler.running:
        logger.info("Scheduler already running; duplicate startup ignored.")
        return

    from app.tasks.sync_stock_data import sync_stock_list
    from app.tasks.sync_daily_quotes import sync_daily_quotes
    from app.tasks.run_predictions import run_daily_predictions
    from app.tasks.evaluate_predictions import evaluate_prediction_results
    from app.tasks.run_industry_analysis import run_industry_analysis
    from app.tasks.sync_ipo_data import sync_ipo
    from app.tasks.sync_high_risk import sync_high_risk
    from app.tasks.update_unlisted_companies import update_unlisted_companies
    from app.tasks.update_listed_companies import update_listed_companies_before_open
    from app.tasks.sync_funds import sync_equity_funds
    from app.tasks.market_events import sync_market_top3

    _upsert_task_definitions()
    _add_job("sync_ipo", sync_ipo, CronTrigger(hour=8, minute=0, timezone=SHANGHAI_TZ))
    _add_job("sync_high_risk", sync_high_risk, CronTrigger(hour=8, minute=0, timezone=SHANGHAI_TZ))
    _add_job("update_unlisted_companies", update_unlisted_companies, CronTrigger(hour=8, minute=0, timezone=SHANGHAI_TZ))
    _add_job("update_listed_companies", update_listed_companies_before_open, CronTrigger(hour=8, minute=0, day_of_week="mon-fri", timezone=SHANGHAI_TZ))
    _add_job("sync_stock_list", sync_stock_list, CronTrigger(hour=8, minute=0, timezone=SHANGHAI_TZ))
    _add_job("sync_daily_quotes", sync_daily_quotes, CronTrigger(hour=20, minute=0, day_of_week="mon-fri", timezone=SHANGHAI_TZ))
    _add_job("run_predictions", run_daily_predictions, CronTrigger(hour=7, minute=50, day_of_week="mon-fri", timezone=SHANGHAI_TZ))
    _add_job("evaluate_predictions", evaluate_prediction_results, CronTrigger(hour=20, minute=0, timezone=SHANGHAI_TZ))
    _add_job("run_industry_analysis", run_industry_analysis, CronTrigger(hour=20, minute=0, day_of_week="mon-fri", timezone=SHANGHAI_TZ))
    _add_job("sync_equity_funds", sync_equity_funds, CronTrigger(hour=8, minute=0, timezone=SHANGHAI_TZ))
    _add_job("sync_market_top3", sync_market_top3, CronTrigger(hour=8, minute=0, timezone=SHANGHAI_TZ))
    scheduler.start()
    _refresh_next_run_times()
    logger.info("Scheduler started with %s tasks.", len(TASK_DEFINITIONS))
