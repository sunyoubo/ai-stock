import pytest
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.core.schema_migrations import migrate_scheduled_task_controls
from app.core.security import create_access_token
from app.models.base import Base
from app.models.scheduled_task import ScheduledTask
from app.models.user import User, Role, UserRole
from app.routers.api_scheduled_task import router
from app.services.scheduled_task_service import ScheduledTaskService
from app.tasks import scheduler as module
from app.tasks.task_metadata import TASK_AI_USAGE


@pytest.fixture
def task_db(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'tasks.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    isolated_scheduler = BackgroundScheduler(timezone=module.SHANGHAI_TZ)
    monkeypatch.setattr(module, "SessionLocal", factory)
    monkeypatch.setattr(module, "scheduler", isolated_scheduler)
    try:
        yield engine, factory, isolated_scheduler
    finally:
        if isolated_scheduler.running:
            isolated_scheduler.shutdown(wait=False)
        engine.dispose()


def test_startup_preserves_disabled_switch_and_populates_ai_usage(task_db):
    _, factory, scheduler = task_db
    with factory() as db:
        db.add(ScheduledTask(job_id="sync_ipo", task_name="旧任务", task_content="旧描述", schedule_text="每天 08:00", enabled=False))
        db.commit()
    module._upsert_task_definitions()
    with factory() as db:
        rows = {task.job_id: task for task in db.query(ScheduledTask).all()}
        assert not rows["sync_ipo"].enabled
        assert {key: row.uses_ai for key, row in rows.items()} == TASK_AI_USAGE
        assert rows["run_industry_analysis"].uses_ai is False
    module._add_job("sync_ipo", lambda: pytest.fail("disabled job executed"), CronTrigger(hour=8))
    scheduler.start(paused=True)
    assert scheduler.get_job("sync_ipo").next_run_time is None


def test_disable_resume_and_execution_guard(task_db):
    _, factory, scheduler = task_db
    module._upsert_task_definitions()
    called = []
    module._add_job("sync_ipo", lambda: called.append(True), CronTrigger(hour=8))
    scheduler.start(paused=True)
    with factory() as db:
        service = ScheduledTaskService(db)
        disabled = service.set_enabled("sync_ipo", False)
        assert disabled["next_run_time"] is None
        assert scheduler.get_job("sync_ipo").next_run_time is None
        assert module._tracked("sync_ipo", lambda: called.append(True))()["reason"] == "disabled"
        assert called == []
        assert db.query(ScheduledTask).filter_by(job_id="sync_ipo").one().last_started_at is None
        enabled = service.set_enabled("sync_ipo", True)
        assert enabled["enabled"] is True
        assert enabled["next_run_time"] is not None
        assert scheduler.get_job("sync_ipo").next_run_time is not None
        assert called == []  # Enabling schedules the next trigger; no immediate execution.
        module._tracked("sync_ipo", lambda: called.append(True))()
        assert called == [True]


def test_migration_backfills_metadata_without_resetting_switch(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE scheduled_tasks (id INTEGER PRIMARY KEY, job_id VARCHAR(64), enabled BOOLEAN)"))
        conn.execute(text("INSERT INTO scheduled_tasks VALUES (1, 'sync_ipo', 0), (2, 'sync_high_risk', 1)"))
    migrate_scheduled_task_controls(engine)
    migrate_scheduled_task_controls(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT job_id, enabled, uses_ai FROM scheduled_tasks ORDER BY id")).all() == [
            ("sync_ipo", 0, 1), ("sync_high_risk", 1, 0),
        ]
    engine.dispose()


def test_admin_task_control_api_permissions_and_validation(task_db):
    _, factory, _ = task_db
    module._upsert_task_definitions()
    with factory() as db:
        db.add_all([Role(id=1, code="admin", name="管理员"), Role(id=2, code="user", name="用户")])
        db.add_all([User(id=1, name="admin", status="active"), User(id=2, name="user", status="active")])
        db.flush()
        db.add_all([UserRole(user_id=1, role_id=1), UserRole(user_id=2, role_id=2)])
        db.commit()
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    def isolated_db():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = isolated_db
    path = "/api/v1/scheduled-tasks/sync_ipo/enabled"
    with TestClient(app) as client:
        assert client.put(path, json={"enabled": False}).status_code == 401
        user_headers = {"Authorization": f"Bearer {create_access_token({'user_id': 2})}"}
        assert client.put(path, json={"enabled": False}, headers=user_headers).status_code == 403
        admin_headers = {"Authorization": f"Bearer {create_access_token({'user_id': 1})}"}
        result = client.put(path, json={"enabled": False}, headers=admin_headers)
        assert result.status_code == 200
        assert result.json()["enabled"] is False
        assert result.json()["uses_ai"] is True
        assert client.put(path, json={"enabled": "false"}, headers=admin_headers).status_code == 422
        assert client.put("/api/v1/scheduled-tasks/unknown/enabled", json={"enabled": True}, headers=admin_headers).status_code == 404
        assert client.get("/api/v1/scheduled-tasks", headers=admin_headers).status_code == 200
