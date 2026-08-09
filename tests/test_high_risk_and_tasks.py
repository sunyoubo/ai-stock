from datetime import date, datetime

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.high_risk import HighRiskCompany
from app.models.scheduled_task import ScheduledTask
from app.services.scheduled_task_service import ScheduledTaskService
from app.services.high_risk_service import HighRiskService
from app.tasks import sync_high_risk as risk_task


def _session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'risk.db'}")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)


def test_high_risk_sync_is_idempotent_and_filters_negative_announcements(tmp_path, monkeypatch):
    engine, factory = _session_factory(tmp_path)
    monkeypatch.setattr(risk_task, "SessionLocal", factory)
    monkeypatch.setattr(risk_task, "fetch_company_profile", lambda code: {
        "company_name": f"{code}股份有限公司", "stock_name": None,
    })
    monkeypatch.setattr(risk_task, "fetch_current_st", lambda: pd.DataFrame([
        {"代码": "000001", "名称": "*ST示例"},
    ]))
    monkeypatch.setattr(risk_task, "fetch_sz_name_changes", lambda: pd.DataFrame([
        {"证券代码": "000002", "变更前简称": "ST历史", "证券简称": "历史公司", "变更日期": "2020-01-02"},
    ]))
    monkeypatch.setattr(risk_task, "fetch_delisted_companies", lambda: [pd.DataFrame([
        {"证券代码": "000003", "证券简称": "退市公司", "终止上市日期": "2021-03-04"},
    ])])
    monkeypatch.setattr(risk_task, "fetch_regulatory_announcements", lambda *args, **kwargs: [pd.DataFrame([
        {"代码": "000004", "简称": "违规公司", "公告标题": "收到行政<em>处罚</em>决定书", "公告时间": "2022-05-06", "公告链接": "https://example.com/1"},
        {"代码": "000005", "简称": "无风险公司", "公告标题": "最近五年未被处罚的公告", "公告时间": "2022-05-06", "公告链接": "https://example.com/2"},
    ])])

    first = risk_task.sync_high_risk()
    second = risk_task.sync_high_risk()

    db = factory()
    try:
        records = db.query(HighRiskCompany).order_by(HighRiskCompany.stock_code).all()
        assert first["success"] is True and first["created"] == 4
        assert second["created"] == 0
        assert len(records) == 4
        assert {record.risk_type for record in records} == {"ST风险警示", "历史ST", "退市", "行政处罚"}
        assert all(record.stock_code != "000005" for record in records)
        assert all(record.company_name.endswith("股份有限公司") for record in records)
        assert records[0].stock_name == "*ST示例"
    finally:
        db.close()
        engine.dispose()


def test_scheduled_task_service_returns_execution_information(tmp_path):
    engine, factory = _session_factory(tmp_path)
    db = factory()
    try:
        db.add(ScheduledTask(
            job_id="sync_high_risk", task_name="高风险监测", task_content="检测违规和ST",
            schedule_text="每天 07:15", enabled=True, last_status="success",
            last_started_at=datetime(2026, 7, 30, 7, 15),
            last_finished_at=datetime(2026, 7, 30, 7, 16),
            next_run_time=datetime(2026, 7, 31, 7, 15),
        ))
        db.commit()

        result = ScheduledTaskService(db).get_tasks()["tasks"][0]

        assert result["task_name"] == "高风险监测"
        assert result["schedule_text"] == "每天 07:15"
        assert result["last_status_label"] == "成功"
        assert result["next_run_time"] == "2026-07-31 07:15:00"
    finally:
        db.close()
        engine.dispose()


def test_high_risk_service_paginates_and_exposes_company_identity(tmp_path):
    engine, factory = _session_factory(tmp_path)
    db = factory()
    try:
        for index in range(3):
            db.add(HighRiskCompany(
                stock_code=f"60000{index}", company_name=f"示例股份有限公司{index}",
                stock_name=f"*ST示例{index}", risk_level="high", risk_type="ST风险警示",
                risk_reason="交易所风险警示", source="测试", discovered_at=date(2026, 8, index + 1),
                status="active",
            ))
        db.commit()

        result = HighRiskService(db).get_list(page=2, page_size=2)

        assert result["total"] == 3
        assert result["total_pages"] == 2
        assert result["page"] == 2
        assert len(result["items"]) == 1
        assert result["items"][0]["company_name"].startswith("示例股份有限公司")
        assert result["items"][0]["stock_name"].startswith("*ST示例")
        assert result["items"][0]["disclosure_date"] == "2026-08-01"
    finally:
        db.close()
        engine.dispose()


def test_high_risk_service_searches_company_type_and_exact_stock_code(tmp_path):
    engine, factory = _session_factory(tmp_path)
    db = factory()
    try:
        db.add_all([
            HighRiskCompany(
                stock_code="600001", company_name="上海示例科技股份有限公司", stock_name="示例科技",
                risk_level="high", risk_type="立案调查", risk_reason="涉嫌信息披露违规",
                discovered_at=date(2026, 8, 1), status="active",
            ),
            HighRiskCompany(
                stock_code="600010", company_name="深圳测试实业股份有限公司", stock_name="测试实业",
                risk_level="medium", risk_type="行政处罚", risk_reason="收到行政处罚决定书",
                discovered_at=date(2026, 8, 2), status="active",
            ),
        ])
        db.commit()
        service = HighRiskService(db)

        assert service.get_list(company_name="示例")["total"] == 1
        assert service.get_list(risk_type="行政处罚")["items"][0]["stock_code"] == "600010"
        assert service.get_list(stock_code="600001")["total"] == 1
        assert service.get_list(stock_code="60001")["total"] == 0
        assert service.get_risk_types() == ["立案调查", "行政处罚"]
    finally:
        db.close()
        engine.dispose()
