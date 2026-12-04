import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import RedirectResponse

from app.config import get_settings
from app.core.database import engine
from app.core.exceptions import AppException, app_exception_handler, generic_exception_handler
from app.core.logging_config import configure_logging
from app.core.security import verify_token
from app.models.base import Base

settings = get_settings()

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = PROJECT_DIR / "static"
LOG_DIR = Path(settings.LOG_DIR)
if not LOG_DIR.is_absolute():
    LOG_DIR = PROJECT_DIR / LOG_DIR
LOG_FILE = configure_logging(LOG_DIR, settings.LOG_MAX_BYTES, settings.LOG_RETENTION_DAYS)
logger = logging.getLogger(__name__)
logger.info(
    "Logging initialized: file=%s max_bytes=%s retention_days=%s",
    LOG_FILE, settings.LOG_MAX_BYTES, settings.LOG_RETENTION_DAYS,
)


def create_app() -> FastAPI:
    app = FastAPI(
        title="智能股市分析系统",
        description="基于AI和大数据的股市分析与预测平台",
        version="1.0.0",
    )

    # Static files
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Templates
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    app.state.templates = templates

    # Exception handlers
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(Exception, generic_exception_handler)

    # Middleware: inject user into request state
    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        request.state.user = None
        token = request.cookies.get("access_token")
        if not token:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                token = auth_header[7:]
        if token:
            payload = verify_token(token)
            if payload:
                request.state.user = payload
        response = await call_next(request)
        return response

    # Register routers
    from app.routers import auth, pages, api_dashboard, api_prediction, api_industry, api_ipo, api_high_risk, api_event, api_admin, api_scheduled_task, api_company_analysis, api_fund, api_task_plan, api_trading_rule
    app.include_router(auth.router)
    app.include_router(pages.router)
    app.include_router(api_dashboard.router, prefix="/api/v1")
    app.include_router(api_prediction.router, prefix="/api/v1")
    app.include_router(api_industry.router, prefix="/api/v1")
    app.include_router(api_ipo.router, prefix="/api/v1")
    app.include_router(api_high_risk.router, prefix="/api/v1")
    app.include_router(api_event.router, prefix="/api/v1")
    app.include_router(api_admin.router, prefix="/api/v1")
    app.include_router(api_scheduled_task.router, prefix="/api/v1")
    app.include_router(api_company_analysis.router, prefix="/api/v1")
    app.include_router(api_fund.router, prefix="/api/v1")
    app.include_router(api_task_plan.router, prefix="/api/v1")
    app.include_router(api_trading_rule.router, prefix="/api/v1")

    @app.on_event("startup")
    async def startup():
        logger.info("Creating database tables...")
        Base.metadata.create_all(bind=engine)
        from app.core.schema_migrations import migrate_scheduled_task_controls
        migrate_scheduled_task_controls(engine)
        from app.core.schema_migrations import migrate_user_registration, migrate_ipo_fields, migrate_high_risk_fields, migrate_company_analysis_fields, migrate_prediction_fields, migrate_industry_ai_analysis, migrate_fund_analysis, migrate_stock_market_caps, migrate_event_fields, migrate_ipo_progress_fields, migrate_trading_rules
        migrate_user_registration(engine)
        migrate_ipo_fields(engine)
        migrate_high_risk_fields(engine)
        migrate_company_analysis_fields(engine)
        migrate_prediction_fields(engine)
        migrate_industry_ai_analysis(engine)
        migrate_fund_analysis(engine)
        migrate_stock_market_caps(engine)
        migrate_event_fields(engine)
        migrate_ipo_progress_fields(engine)
        migrate_trading_rules(engine)
        logger.info("Database tables created.")

        # Initialize seed data
        from scripts.seed_data import seed_roles_and_admin
        from app.core.database import SessionLocal
        db = SessionLocal()
        try:
            seed_roles_and_admin(db)
        finally:
            db.close()

        # Start scheduler
        from app.tasks.scheduler import start_scheduler
        start_scheduler()
        logger.info("Scheduler started.")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=settings.APP_HOST, port=settings.APP_PORT, reload=settings.APP_DEBUG)
