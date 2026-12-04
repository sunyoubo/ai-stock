from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.task_plan import TaskPlan
from app.services.task_plan_service import TaskPlanService


def _make_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'task.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), engine


def test_create_and_list_task_plan_with_filters(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = TaskPlanService(db)
        created = svc.create("优化持仓分析页面", description="降低 JSON 体积", status="todo",
                             priority="high", due_date="2026-08-20", created_by=1)
        assert created["status"] == "todo"
        assert created["priority"] == "high"
        assert created["due_date"] == "2026-08-20"
        # 新增一条低优先级待办和一条已完成
        svc.create("整理研究报告", priority="low", status="doing")
        done = svc.create("旧任务清理", status="completed", created_by=1)
        assert done["completed_at"] is not None

        full = svc.get_list()["items"]
        assert len(full) == 3
        # 按状态筛选
        assert svc.get_list(status="completed")["total"] == 1
        assert svc.get_list(status="todo")["total"] == 1
        assert svc.get_list(status="doing")["total"] == 1
        # 按优先级筛选
        assert svc.get_list(priority="high")["total"] == 1
        # 空标题应报错
        import pytest
        with pytest.raises(ValueError):
            svc.create("   ")
        with pytest.raises(ValueError):
            svc.create("非法状态", status="bogus")
    finally:
        db.close(); engine.dispose()


def test_update_status_records_completion_time_and_validates(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = TaskPlanService(db)
        created = svc.create("编写回归测试", priority="medium")
        tid = created["id"]

        # 标记完成 -> 记录完成时间
        done = svc.update(tid, {"status": "completed"})
        assert done["status"] == "completed"
        assert done["completed_at"] is not None

        # 回到待办 -> 清除完成时间
        reopened = svc.update(tid, {"status": "todo"})
        assert reopened["status"] == "todo"
        assert reopened["completed_at"] is None

        # 更新标题与优先级
        updated = svc.update(tid, {"title": "编写回归测试(更新)", "priority": "high"})
        assert updated["title"] == "编写回归测试(更新)"
        assert updated["priority"] == "high"

        # 非法更新
        import pytest
        with pytest.raises(ValueError):
            svc.update(tid, {"status": "invalid"})
        with pytest.raises(ValueError):
            svc.update(tid, {"title": "  "})
        with pytest.raises(ValueError):
            svc.update(99999, {"status": "completed"})  # 不存在
    finally:
        db.close(); engine.dispose()


def test_delete_task_plan(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = TaskPlanService(db)
        created = svc.create("临时任务")
        assert svc.get_list()["total"] == 1
        svc.delete(created["id"])
        assert svc.get_list()["total"] == 0
        import pytest
        with pytest.raises(ValueError):
            svc.delete(created["id"])
    finally:
        db.close(); engine.dispose()


def test_created_by_persisted_but_not_used_for_isolation(tmp_path):
    """任务系统共享：created_by 仅作审计，不隔离查询结果。"""
    db, engine = _make_db(tmp_path)
    try:
        TaskPlanService(db).create("任务A", created_by=1)
        TaskPlanService(db).create("任务B", created_by=2)
        items = TaskPlanService(db).get_list()["items"]
        assert len(items) == 2
        assert {i["created_by"] for i in items} == {1, 2}
    finally:
        db.close(); engine.dispose()
