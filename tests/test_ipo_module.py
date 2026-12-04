import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.ipo import IPOBeneficiary, IPOCompany
from app.models.user import User, UserPin
from app.services.ipo_service import IPOService, STANDARD_EXCHANGES
from app.services.ipo_beneficiary_ai_service import IPOBeneficiaryAIService
from app.services.ipo_tracking_ai_service import IPOTrackingAIService
from app.data_sources.ipo_data import _fetch_hk_ipo_info
from app.core.schema_migrations import migrate_ipo_fields
from app.tasks import sync_ipo_data
from app.tasks.sync_ipo_data import normalize_ipo_row


def _sync_threads(monkeypatch):
    """把后台 AI 线程替换为同步执行，保证测试确定性且不落真实库。"""
    class _SyncThread:
        def __init__(self, target=None, args=(), kwargs=None, **kw):
            self._target, self._args, self._kwargs = target, args, kwargs or {}
        def start(self):
            self._target(*self._args, **self._kwargs)
    monkeypatch.setattr("app.services.ipo_tracking_ai_service.threading.Thread", _SyncThread)


@pytest.fixture()
def db(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_normalize_ipo_row_maps_listing_fields_and_stage():
    row = pd.Series({
        "企业名称": "示例科技股份有限公司",
        "股票简称": "示例科技",
        "拟上市地点": "上交所科创板",
        "预计上市日期": "2026-08-18",
        "最新状态": "提交注册",
        "披露日期": "2026/07/20",
        "受理日期": "2026-06-01",
        "上会日期": "2026-07-15",
        "招股说明书": "https://example.com/prospectus.pdf",
        "拟融资额(元)": "913413900",
    })

    result = normalize_ipo_row(row)

    assert result["listing_board"] == "科创板"
    assert result["stock_name"] == "示例科技"
    assert result["exchange"] == "上海证券交易所"
    assert result["expected_listing_date"] == date(2026, 8, 18)
    assert result["disclosure_date"] == date(2026, 7, 20)
    assert result["accepted_date"] == date(2026, 6, 1)
    assert result["meeting_date"] == date(2026, 7, 15)
    assert result["prospectus_url"] == "https://example.com/prospectus.pdf"
    assert float(result["planned_raise"]) == pytest.approx(9.134139)
    assert result["stage"] == "registered"


def test_sync_creates_then_updates_existing_record(db, monkeypatch):
    session_factory = sessionmaker(bind=db.get_bind())
    monkeypatch.setattr(sync_ipo_data, "SessionLocal", session_factory)
    monkeypatch.setattr(sync_ipo_data, "fetch_ipo_info", lambda: pd.DataFrame([{
        "公司名称": "每日更新股份有限公司",
        "交易所": "深圳证券交易所",
        "上市板块": "创业板",
        "预计上市时间": "2026-09-01",
        "最新状态": "已受理",
    }]))

    first = sync_ipo_data.sync_ipo()
    assert first == {"success": True, "new": 1, "updated": 0, "tracked_updated": 0, "tracked_failed": 0}

    monkeypatch.setattr(sync_ipo_data, "fetch_ipo_info", lambda: pd.DataFrame([{
        "公司名称": "每日更新股份有限公司",
        "上市板块": "创业板",
        "预计上市时间": "2026-09-08",
        "最新状态": "问询回复",
    }]))
    second = sync_ipo_data.sync_ipo()

    db.expire_all()
    ipo = db.query(IPOCompany).one()
    assert second == {"success": True, "new": 0, "updated": 1, "tracked_updated": 0, "tracked_failed": 0}
    assert ipo.exchange == "深圳证券交易所"  # Empty provider values never erase data.
    assert ipo.stage == "inquiry"
    assert ipo.expected_listing_date == date(2026, 9, 8)


def test_list_filters_by_exchange_and_board(db):
    db.add_all([
        IPOCompany(company_name="公司A", exchange="上海证券交易所", listing_board="科创板",
                   stage="accepted", status="active"),
        IPOCompany(company_name="公司B", exchange="深圳证券交易所", listing_board="创业板",
                   stage="inquiry", status="active"),
    ])
    db.commit()

    result = IPOService(db).get_ipo_list(
        exchange="深圳证券交易所", listing_board="创业板"
    )

    assert result["total"] == 1
    assert result["items"][0]["company_name"] == "公司B"
    assert result["filter_options"]["exchanges"] == STANDARD_EXCHANGES
    assert IPOService(db).get_ipo_list(company_name="公司B")["total"] == 1
    assert IPOService(db).get_ipo_list(company_name="公司")["total"] == 2
    assert IPOService(db).get_ipo_list(company_name="不存在")["total"] == 0


def test_list_pagination_supports_page_sizes(db):
    db.add_all([
        IPOCompany(company_name=f"分页公司{i:03d}", exchange="香港交易所", listing_board="港股主板",
                   stage="pre_disclosure", status="active", latest_update_date=date(2026, 7, 30))
        for i in range(45)
    ])
    db.commit()

    first = IPOService(db).get_ipo_list(page=1, page_size=20)
    last = IPOService(db).get_ipo_list(page=3, page_size=20)

    assert first["total"] == 45
    assert first["total_pages"] == 3
    assert len(first["items"]) == 20
    assert first["has_previous"] is False and first["has_next"] is True
    assert len(last["items"]) == 5
    assert last["has_previous"] is True and last["has_next"] is False


def test_ipo_pins_are_private_and_sort_first(db):
    db.add_all([User(id=1, name="用户1"), User(id=2, name="用户2")])
    older = IPOCompany(company_name="置顶公司", stage="accepted", status="active", latest_update_date=date(2026, 1, 1))
    newer = IPOCompany(company_name="最新公司", stage="accepted", status="active", latest_update_date=date(2026, 8, 1))
    db.add_all([older, newer]); db.commit()
    IPOService(db).set_pin(1, older.id, True)
    user1 = IPOService(db).get_ipo_list(user_id=1)
    user2 = IPOService(db).get_ipo_list(user_id=2)
    assert user1["items"][0]["company_name"] == "置顶公司"
    assert user1["items"][0]["is_pinned"] is True
    assert user2["items"][0]["company_name"] == "最新公司"
    assert all(not item["is_pinned"] for item in user2["items"])


def test_ipo_ai_top3_persists_holding_ratio_and_sources(db, monkeypatch):
    ipo = IPOCompany(company_name="拟上市科技", stage="accepted", status="active")
    db.add(ipo); db.flush()
    db.add(IPOBeneficiary(ipo_id=ipo.id, stock_code="000999", stock_name="旧结果",
                          benefit_type="peer", benefit_score=50, benefit_rank=1))
    db.commit()
    monkeypatch.setattr(
        "app.services.ipo_beneficiary_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: {"base_url": "https://api.example.com", "model": "deepseek-v4-flash", "api_key": "test"},
    )
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"output": [
                {"type": "web_search_call", "status": "completed"},
                {"type": "message", "content": [{"type": "output_text", "text": json.dumps({"beneficiaries": [
                    {"stock_code": f"60000{i}", "stock_name": f"受益公司{i}", "benefit_type": "direct_holding" if i == 1 else "upstream", "benefit_score": 90-i, "benefit_reason": "公告披露的具体关系", "holding_ratio": 2.5 if i == 1 else None, "source_url": f"https://example.com/{i}"}
                    for i in range(1, 4)
                ]}, ensure_ascii=False)}]},
            ]}
    monkeypatch.setattr("app.services.ipo_beneficiary_ai_service.httpx.post", lambda *args, **kwargs: Response())
    result = IPOBeneficiaryAIService(db).analyze(ipo.id)
    assert len(result["beneficiaries"]) == 3
    assert result["beneficiaries"][0]["holding_ratio"] == 2.5
    assert result["beneficiaries"][0]["source_url"] == "https://example.com/1"
    assert db.query(IPOBeneficiary).filter_by(ipo_id=ipo.id, stock_code="000999").count() == 0


def test_manual_ipo_add_queries_and_persists_latest_news(db, monkeypatch):
    monkeypatch.setattr(
        "app.services.ipo_tracking_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: {"base_url": "https://api.example.com", "model": "deepseek-v4-flash", "api_key": "test"},
    )
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"output": [
                {"type": "web_search_call", "status": "completed"},
                {"type": "message", "content": [{"type": "output_text", "text": json.dumps({
                    "company_name": "手动跟踪科技股份有限公司", "stock_name": None, "stock_code": None,
                    "industry": "人工智能", "exchange": "上海证券交易所", "listing_board": "科创板",
                    "stage": "inquiry", "status": "active", "sponsor": "示例证券",
                    "accepted_date": "2026-07-01", "meeting_date": None, "expected_listing_date": None,
                    "prospectus_url": "https://example.com/prospectus", "planned_raise": 10.5,
                    "latest_news": "2026-08-09 公司处于问询阶段。",
                    "latest_news_source_url": "https://example.com/news",
                })}]},
            ]}
    monkeypatch.setattr("app.services.ipo_tracking_ai_service.httpx.post", lambda *args, **kwargs: Response())
    _sync_threads(monkeypatch)
    row = IPOTrackingAIService(db).add_manual("手动跟踪科技股份有限公司")
    assert row.manually_tracked is True
    db.expire_all()
    saved = db.query(IPOCompany).filter_by(company_name="手动跟踪科技股份有限公司").one()
    assert saved.stage == "inquiry"
    assert saved.latest_news.startswith("2026-08-09")
    assert IPOService(db).get_ipo_list(company_name="手动跟踪")["items"][0]["latest_news_source_url"] == "https://example.com/news"


def test_daily_refresh_targets_manual_and_pinned_companies_once(db, monkeypatch):
    db.add(User(id=20, name="置顶用户"))
    manual = IPOCompany(company_name="手动公司", stage="accepted", status="active", manually_tracked=True)
    pinned = IPOCompany(company_name="置顶公司", stage="accepted", status="active")
    ordinary = IPOCompany(company_name="普通公司", stage="accepted", status="active")
    db.add_all([manual, pinned, ordinary]); db.flush()
    db.add(UserPin(user_id=20, item_type="ipo", item_key=str(pinned.id))); db.commit()
    refreshed = []
    monkeypatch.setattr(
        "app.services.ipo_tracking_ai_service.IPOTrackingAIService.refresh",
        lambda self, row: refreshed.append(row.company_name) or row,
    )
    stats = sync_ipo_data._refresh_tracked_companies(db)
    assert stats == {"tracked_updated": 2, "tracked_failed": 0}
    assert refreshed == ["手动公司", "置顶公司"]


def test_hk_ipo_source_accepts_only_five_digit_hk_codes():
    source = pd.DataFrame([
        {"股票代码": "00700", "股票简称": "港股示例", "上市日期": "2099-08-01"},
        {"股票代码": "600000", "股票简称": "误入A股", "上市日期": "2099-08-01"},
    ])

    result = _fetch_hk_ipo_info(SimpleNamespace(stock_ipo_hk_ths=lambda: source), lambda func: source)
    normalized = normalize_ipo_row(result.iloc[0])

    assert len(result) == 1
    assert normalized["company_name"] == "港股示例"
    assert normalized["stock_code"] == "00700"
    assert normalized["exchange"] == "香港交易所"
    assert normalized["listing_board"] == "港股主板"


def test_migrate_ipo_fields_adds_detail_columns_to_old_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE ipo_companies (id INTEGER PRIMARY KEY, planned_raise NUMERIC(18, 2))"
        ))

    migrate_ipo_fields(engine)

    columns = {column["name"] for column in inspect(engine).get_columns("ipo_companies")}
    assert {"stock_name", "accepted_date", "meeting_date", "prospectus_url"}.issubset(columns)
    engine.dispose()


def test_ipo_sort_by_planned_raise_pins_first(db):
    # IPO：按拟融资金额倒序，置顶始终最前；无 sort_by 时保持默认时间排序
    for name, amt, latest in [("甲", 10.0, "2026-08-01"), ("乙", 50.0, "2026-08-03"), ("丙", 5.0, "2026-08-02")]:
        db.add(IPOCompany(company_name=name, planned_raise=amt, status="active",
                          stage="accepted", latest_update_date=date.fromisoformat(latest)))
    db.flush()
    cj = db.query(IPOCompany).filter_by(company_name="丙").first()
    db.add(UserPin(user_id=9, item_type="ipo", item_key=str(cj.id)))
    db.commit()
    # 按拟融资金额倒序：置顶丙(5)最前，其余乙(50) > 甲(10)
    r = IPOService(db).get_ipo_list(page=1, page_size=10, user_id=9, sort_by="planned_raise")
    assert [x["company_name"] for x in r["items"]] == ["丙", "乙", "甲"]
    # 默认（无 sort_by）：置顶丙(8-02) 最前，其余按最新更新倒序 乙(8-03) > 甲(8-01)
    r2 = IPOService(db).get_ipo_list(page=1, page_size=10, user_id=9)
    assert [x["company_name"] for x in r2["items"]] == ["丙", "乙", "甲"]
