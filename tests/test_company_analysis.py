from datetime import date, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch, SystemConfig
from app.models.high_risk import HighRiskCompany
from app.models.fund import EquityFund, FundHolding, FundAdjustment
from app.models.stock import Stock
from app.services.company_analysis_service import CompanyAnalysisService, _derive_risk_level
from app.services.system_config_service import SystemConfigService
from app.tasks import update_unlisted_companies as unlisted_task
from app.tasks import update_listed_companies as listed_task
import pytest


def _db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'company.db'}")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def _ai_result():
    return {
        "company_name": "示例科技股份有限公司", "core_business": "人工智能软件",
        "industry_position": "行业领先企业", "risk_info": "技术迭代风险",
        "latest_info": "2026-08-02：发布最新产品",
        "beneficiary_companies": [
            {"company_name": "受益股份", "stock_code": "000001", "reason": "提供核心设备"},
        ],
        "ai_estimated_valuation": 500, "recent_positive": "获得新订单",
        "recent_negative": "竞争加剧", "ai_model": "test-model",
        "listings": [
            {"stock_code": "600001", "stock_name": "示例科技", "exchange": "上交所", "listing_status": "listed", "dynamic_pe": 20, "dynamic_pb": 3, "current_market_cap": 420, "current_price": 10, "ai_estimated_price": 12, "ai_target_reason": "按未来盈利和行业平均估值推导，主要风险为订单不及预期"},
            {"stock_code": "09999", "stock_name": "示例科技", "exchange": "港交所", "listing_status": "listed", "dynamic_pe": 18, "dynamic_pb": 2.5, "current_market_cap": 400, "current_price": 9, "ai_estimated_price": 11, "ai_target_reason": "按港股同业估值折价推导，主要风险为市场流动性"},
        ],
    }


def _sync_threads(monkeypatch):
    """让 ai_upsert 的后台 AI 线程同步执行，保证测试确定性且不落真实库。

    后台线程使用绑定临时 SQLite 引擎的独立会话（session_factory），这里把
    threading.Thread 替换为启动即同步执行 target 的桩，从而在测试进程中同步
    完成 AI 补齐，便于断言。
    """
    class _SyncThread:
        def __init__(self, target=None, args=(), kwargs=None, **kw):
            self._target = target
            self._args = args
            self._kwargs = kwargs or {}
        def start(self):
            self._target(*self._args, **self._kwargs)
    monkeypatch.setattr("app.services.company_analysis_service.threading.Thread", _SyncThread)


def _expire_all(db):
    """后台线程用独立会话写库，主测试会话需清除身份映射后重新读取。"""
    db.expire_all()


def test_company_template_safely_linkifies_long_ai_fields():
    template = __import__("pathlib").Path("app/templates/company_analysis/list.html").read_text(encoding="utf-8")
    assert "renderRich($el,item.latest_info)" in template
    assert "link.textContent=match[1]||'查看来源'" in template
    assert "document.createTextNode" in template
    assert "x-html" not in template


def test_company_information_is_shared_but_notes_are_private(tmp_path, monkeypatch):
    engine, db = _db(tmp_path)
    analyze_calls = []
    def analyze_once(self, name, **kwargs):
        analyze_calls.append(name)
        return _ai_result()
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", analyze_once)
    _sync_threads(monkeypatch)
    try:
        service = CompanyAnalysisService(db)
        created = service.ai_upsert(1, "示例科技", "用户一备注")
        reused = service.ai_upsert(2, "示例科技", "用户二备注")
        _expire_all(db)

        assert analyze_calls == ["示例科技"]
        assert created["reused_existing"] is False
        assert reused["reused_existing"] is True
        assert db.query(AnalyzedCompany).count() == 1
        assert db.query(CompanyListing).count() == 2
        assert db.query(CompanyWatch).count() == 2
        first = service.get_list(1)["items"][0]
        second = service.get_list(2)["items"][0]
        assert len(first["listings"]) == 2
        assert first["beneficiary_companies"][0]["stock_code"] == "000001"
        assert first["beneficiary_companies"][0]["reason"] == "提供核心设备"
        assert first["listings"][0]["ai_target_reason"]
        assert first["personal_note"] == "用户一备注"
        assert second["personal_note"] == "用户二备注"
    finally:
        db.close()
        engine.dispose()


def test_existing_unlisted_company_is_shared_without_ai_and_notes_stay_private(tmp_path, monkeypatch):
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(
            company_name="共享未上市科技有限公司",
            core_business="共享的未上市公司业务",
            latest_info="共享的上市进展",
        )
        db.add(company)
        db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, exchange="未上市", listing_status="unlisted"),
            CompanyWatch(user_id=1, company_id=company.id, personal_note="用户一私有备注"),
        ])
        db.commit()
        monkeypatch.setattr(
            "app.services.company_ai_service.CompanyAIService.analyze",
            lambda *args, **kwargs: pytest.fail("已有共享公司不应调用 AI"),
        )

        result = CompanyAnalysisService(db).ai_upsert(
            2, "共享未上市科技有限公司", "用户二私有备注", watch_limit=1,
        )

        assert result["reused_existing"] is True
        assert result["core_business"] == "共享的未上市公司业务"
        assert db.query(AnalyzedCompany).count() == 1
        first = CompanyAnalysisService(db).get_list(1, market_type="unlisted")["items"][0]
        second = CompanyAnalysisService(db).get_list(2, market_type="unlisted")["items"][0]
        assert first["personal_note"] == "用户一私有备注"
        assert second["personal_note"] == "用户二私有备注"
    finally:
        db.close()
        engine.dispose()


@pytest.mark.parametrize(
    ("market_type", "expected_exchange"),
    [("listed", "待核实"), ("unlisted", "未上市")],
)
def test_company_and_private_note_are_committed_before_ai_failure(
    tmp_path, monkeypatch, market_type, expected_exchange,
):
    engine = create_engine(f"sqlite:///{tmp_path / f'fallback-{market_type}.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db = factory()

    def fail_after_checking_persisted_data(self, name, **kwargs):
        observer = factory()
        try:
            saved = observer.query(AnalyzedCompany).filter_by(company_name=name).one()
            watch = observer.query(CompanyWatch).filter_by(user_id=9, company_id=saved.id).one()
            listing = observer.query(CompanyListing).filter_by(company_id=saved.id).one()
            assert watch.personal_note == "模型失败也要保留"
            assert listing.exchange == expected_exchange
        finally:
            observer.close()
        raise RuntimeError("simulated model outage")

    monkeypatch.setattr(
        "app.services.company_ai_service.CompanyAIService.analyze",
        fail_after_checking_persisted_data,
    )
    _sync_threads(monkeypatch)
    try:
        result = CompanyAnalysisService(db).ai_upsert(
            9, f"模型失败{market_type}公司", "模型失败也要保留",
            watch_limit=1, requested_market_type=market_type,
        )

        # 异步非阻塞：占位公司先落库并立即返回，AI 失败在后台被吞掉、不报错。
        assert result["ai_analysis_succeeded"] is True
        assert result["ai_pending"] is True
        assert result["reused_existing"] is False
        assert result["personal_note"] == "模型失败也要保留"
        assert result["listings"][0]["exchange"] == expected_exchange
        page = CompanyAnalysisService(db).get_list(9, market_type=market_type)
        assert page["total"] == 1
        assert page["items"][0]["company_name"] == f"模型失败{market_type}公司"
    finally:
        db.close()
        engine.dispose()


def test_company_watch_limit_is_enforced_per_market_type(tmp_path, monkeypatch):
    engine, db = _db(tmp_path)
    result = _ai_result()
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", lambda self, name, **kwargs: result)
    _sync_threads(monkeypatch)
    try:
        service = CompanyAnalysisService(db)
        service.ai_upsert(1, "示例科技", watch_limit=1)
        second = _ai_result()
        second["company_name"] = "第二科技股份有限公司"
        second["listings"] = [{**second["listings"][0], "stock_code": "600002", "stock_name": "第二科技"}]
        monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", lambda self, name, **kwargs: second)
        with pytest.raises(ValueError, match="最多可添加 1 个上市公司"):
            service.ai_upsert(1, "第二科技", watch_limit=1)
        assert db.query(CompanyWatch).filter_by(user_id=1).count() == 1
    finally:
        db.close()
        engine.dispose()


def test_ai_api_key_is_encrypted_and_masked(tmp_path):
    engine, db = _db(tmp_path)
    try:
        result = SystemConfigService(db).save_ai_config({
            "base_url": "https://api.deepseek.com", "model": "deepseek-v4-flash", "api_key": "sk-secret-1234",
        }, user_id=1)
        stored = db.query(SystemConfig).filter_by(config_key="ai_api_key").one()
        assert stored.config_value != "sk-secret-1234"
        assert result["api_key_masked"] == "****1234"
        assert "api_key" not in result
        assert SystemConfigService(db).get_ai_config(reveal_secret=True)["api_key"] == "sk-secret-1234"
        assert result["web_search_provider"] == "deepseek"
    finally:
        db.close()
        engine.dispose()


def test_partial_ai_refresh_only_updates_selected_fields(tmp_path, monkeypatch):
    engine, db = _db(tmp_path)
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", lambda self, name, **kwargs: _ai_result())
    _sync_threads(monkeypatch)
    try:
        service = CompanyAnalysisService(db)
        created = service.ai_upsert(1, "示例科技", "私有备注")

        refreshed = _ai_result()
        refreshed["core_business"] = "不应覆盖的业务"
        refreshed["risk_info"] = "最新监管风险"
        refreshed["listings"][0]["current_price"] = 15
        monkeypatch.setattr(
            "app.services.company_ai_service.CompanyAIService.analyze",
            lambda self, name, fields=None, instruction=None, **kwargs: refreshed,
        )
        result = service.refresh(
            1, created["id"], mode="selected", fields=["risk_info", "current_price"],
            instruction="关注最新公告",
        )
        assert result["ai_pending"] is True
        _expire_all(db)
        watch = db.query(CompanyWatch).filter_by(user_id=1, company_id=created["id"]).first()
        result = service._format(watch)

        assert result["core_business"] == "人工智能软件"
        assert result["risk_info"] == "最新监管风险"
        sh_listing = next(row for row in result["listings"] if row["exchange"] == "上交所")
        assert sh_listing["current_price"] == 15
        assert result["personal_note"] == "私有备注"
    finally:
        db.close()
        engine.dispose()


def test_ai_target_reason_can_be_updated_independently(tmp_path, monkeypatch):
    engine, db = _db(tmp_path)
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", lambda self, name, **kwargs: _ai_result())
    _sync_threads(monkeypatch)
    try:
        service = CompanyAnalysisService(db)
        created = service.ai_upsert(1, "示例科技")
        refreshed = _ai_result()
        refreshed["listings"][0]["ai_target_reason"] = "基于最新业绩预测重新推导"
        refreshed["listings"][0]["ai_estimated_price"] = 99
        monkeypatch.setattr(
            "app.services.company_ai_service.CompanyAIService.analyze",
            lambda self, name, fields=None, instruction=None, **kwargs: refreshed,
        )

        service.refresh(1, created["id"], mode="selected", fields=["ai_target_reason"])
        _expire_all(db)
        watch = db.query(CompanyWatch).filter_by(user_id=1, company_id=created["id"]).first()
        result = service._format(watch)
        sh_listing = next(row for row in result["listings"] if row["exchange"] == "上交所")
        assert sh_listing["ai_target_reason"] == "基于最新业绩预测重新推导"
        assert sh_listing["ai_estimated_price"] == 12
    finally:
        db.close()
        engine.dispose()


def test_selected_refresh_requires_at_least_one_supported_field(tmp_path):
    engine, db = _db(tmp_path)
    try:
        service = CompanyAnalysisService(db)
        try:
            service._resolve_refresh_fields("selected", [])
            assert False, "expected validation error"
        except ValueError as exc:
            assert "至少选择一个" in str(exc)
        try:
            service._resolve_refresh_fields("selected", ["personal_note"])
            assert False, "expected validation error"
        except ValueError as exc:
            assert "不支持" in str(exc)
    finally:
        db.close()
        engine.dispose()


def test_unlisted_company_daily_task_updates_latest_progress(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'unlisted.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    try:
        company = AnalyzedCompany(company_name="未上市示例科技")
        db.add(company)
        db.flush()
        db.add(CompanyListing(company_id=company.id, exchange="未上市", listing_status="unlisted"))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(unlisted_task, "SessionLocal", factory)
    monkeypatch.setattr(
        "app.services.system_config_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: {"api_key": "test-key"},
    )
    monkeypatch.setattr(
        "app.services.company_ai_service.CompanyAIService.analyze",
        lambda self, name, fields=None, instruction=None, **kwargs: {
            "company_name": name, "latest_info": "2026-08-02：已完成上市辅导备案",
            "ipo_stage": "辅导备案", "risk_info": "IPO风险：上市时间仍不确定",
            "listings": [{"exchange": "未上市", "listing_status": "unlisted"}], "ai_model": "test-model",
        },
    )

    result = unlisted_task.update_unlisted_companies()
    verify_db = factory()
    try:
        saved = verify_db.query(AnalyzedCompany).one()
        assert result["success"] is True and result["updated"] == 1
        assert "上市辅导备案" in saved.latest_info
        assert saved.ipo_stage == "辅导备案"
        assert "IPO风险" in saved.risk_info
        assert saved.latest_info_updated_at is not None
    finally:
        verify_db.close()
        engine.dispose()


def test_company_update_times_are_serialized_as_shanghai_time(tmp_path):
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(
            company_name="时区测试公司",
            latest_info="测试信息",
            latest_info_updated_at=datetime(2026, 8, 9, 10, 0, 0),
            ai_updated_at=datetime(2026, 8, 9, 10, 5, 0),
        )
        db.add(company)
        db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, exchange="上交所", stock_code="600000", listing_status="listed"),
            CompanyWatch(company_id=company.id, user_id=1),
        ])
        db.commit()

        item = CompanyAnalysisService(db).get_list(1, market_type="listed")["items"][0]

        assert item["latest_info_updated_at"] == "2026-08-09 18:00:00"
        assert item["ai_updated_at"] == "2026-08-09 18:05:00"
    finally:
        db.close()
        engine.dispose()


def test_unlisted_refresh_supports_ipo_stage_but_listed_refresh_rejects_it(tmp_path):
    engine, db = _db(tmp_path)
    try:
        service = CompanyAnalysisService(db)
        assert "ipo_stage" in service._resolve_refresh_fields("all", None, "unlisted")
        try:
            service._resolve_refresh_fields("selected", ["ipo_stage"], "listed")
            assert False, "expected validation error"
        except ValueError as exc:
            assert "不支持" in str(exc)
    finally:
        db.close()
        engine.dispose()


def test_exchange_aliases_are_merged_as_one_listing(tmp_path):
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(company_name="张江高科股份有限公司")
        db.add(company)
        db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, stock_code="600895", stock_name="张江高科", exchange="上交所", listing_status="listed"),
            CompanyListing(company_id=company.id, stock_code="600895", stock_name="张江高科", exchange="上海证券交易所", listing_status="listed", current_price=22.13, dynamic_pe=35.2),
            CompanyListing(company_id=company.id, stock_code="600895", stock_name="张江高科", exchange="上海证券交易所（SSE）", listing_status="unlisted", current_market_cap=1000),
        ])
        db.add(CompanyWatch(user_id=1, company_id=company.id))
        db.commit()

        item = CompanyAnalysisService(db).get_list(1)["items"][0]

        assert len(item["listings"]) == 1
        assert item["listings"][0]["exchange"] == "上交所"
        assert item["listings"][0]["current_price"] == 22.13
        assert item["listings"][0]["dynamic_pe"] == 35.2
        assert item["listings"][0]["current_market_cap"] == 1000
        assert item["listings"][0]["listing_status"] == "listed"
    finally:
        db.close()
        engine.dispose()


def test_hk_codes_with_and_without_leading_zero_merge_as_one(tmp_path):
    # 三花智控：港交所 02050 与 2050 是同一只港股，两种写法应合并为一条，并规范为 02050
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(company_name="三花智控")
        db.add(company); db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, stock_code="002050", exchange="深交所", listing_status="listed", current_price=39.7),
            CompanyListing(company_id=company.id, stock_code="02050", exchange="港交所", listing_status="listed", current_price=26.5),
            CompanyListing(company_id=company.id, stock_code="2050", exchange="港交所", listing_status="listed", current_price=26.6),
            CompanyWatch(user_id=1, company_id=company.id),
        ])
        db.commit()
        listings = CompanyAnalysisService(db).get_list(1)["items"][0]["listings"]
        assert len(listings) == 2  # 深交所 + 港交所（02050/2050 合并）
        by_exchange = {row["exchange"]: row["stock_code"] for row in listings}
        assert by_exchange["港交所"] == "02050"
        assert by_exchange["深交所"] == "002050"
    finally:
        db.close(); engine.dispose()


def test_fund_activity_reports_fund_count_and_holding_ratio(tmp_path):
    # 持仓基金数量 / 占总市值比例 与基金分析·持仓股分析口径一致（每基金最新报告期 + 市值汇总）
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(company_name="三花智控")
        db.add(company); db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, stock_code="002050", exchange="深交所", listing_status="listed", current_market_cap=420.0),
            CompanyWatch(user_id=1, company_id=company.id),
        ])
        f1 = EquityFund(fund_code="F001", fund_name="基金一", market="A股基金")
        f2 = EquityFund(fund_code="F002", fund_name="基金二", market="A股基金")
        db.add_all([f1, f2]); db.flush()
        # 两只基金最新报告期持仓
        db.add_all([
            FundHolding(fund_id=f1.id, report_period="2026Q2", stock_code="002050", holding_ratio=1.5, market_value_10k=21000),
            FundHolding(fund_id=f2.id, report_period="2026Q2", stock_code="002050", holding_ratio=2.0, market_value_10k=31500),
            # 基金二的旧报告期必须被忽略（每基金取最新报告期）
            FundHolding(fund_id=f2.id, report_period="2026Q1", stock_code="002050", holding_ratio=0.3, market_value_10k=9000),
        ])
        db.commit()

        item = CompanyAnalysisService(db).get_list(1)["items"][0]
        fa = item["fund_activity"]
        # 最新报告期持股市值 = (21000+31500)/10000 = 5.25 亿
        assert fa["fund_count"] == 2
        assert abs(fa["fund_holding_market_value"] - 5.25) < 0.001
        # cap = 420 亿, pct = 5.25/420*100
        assert fa["holding_to_total_pct"] == round(5.25 / 420 * 100, 4)
    finally:
        db.close(); engine.dispose()


def test_real_cross_market_listings_are_kept_separately(tmp_path):
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(company_name="跨市场示例股份有限公司")
        db.add(company); db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, stock_code="600001", exchange="上海证券交易所（SSE）", listing_status="listed", current_price=10),
            CompanyListing(company_id=company.id, stock_code="00001", exchange="香港联合交易所（HKEX）", listing_status="listed", current_price=9),
            CompanyWatch(user_id=1, company_id=company.id),
        ])
        db.commit()
        listings = CompanyAnalysisService(db).get_list(1)["items"][0]["listings"]
        assert len(listings) == 2
        assert {row["exchange"] for row in listings} == {"上交所", "港交所"}
    finally:
        db.close(); engine.dispose()


def test_company_list_separates_listed_and_unlisted_pages(tmp_path):
    engine, db = _db(tmp_path)
    try:
        listed = AnalyzedCompany(company_name="上市示例公司")
        unlisted = AnalyzedCompany(company_name="未上市示例公司")
        db.add_all([listed, unlisted])
        db.flush()
        db.add_all([
            CompanyListing(company_id=listed.id, stock_code="600100", exchange="上交所", listing_status="listed"),
            CompanyListing(company_id=unlisted.id, exchange="未上市", listing_status="unlisted"),
            CompanyWatch(user_id=1, company_id=listed.id), CompanyWatch(user_id=1, company_id=unlisted.id),
        ])
        db.commit()

        service = CompanyAnalysisService(db)
        listed_result = service.get_list(1, market_type="listed")
        unlisted_result = service.get_list(1, market_type="unlisted")

        assert listed_result["total"] == 1
        assert listed_result["items"][0]["company_name"] == "上市示例公司"
        assert unlisted_result["total"] == 1
        assert unlisted_result["items"][0]["company_name"] == "未上市示例公司"
    finally:
        db.close()
        engine.dispose()


def test_company_risk_level_is_derived_from_risk_information():
    assert _derive_risk_level("公司因财务造假被立案调查") == "high"
    assert _derive_risk_level("存在重大诉讼和现金流压力") == "medium"
    assert _derive_risk_level("行业竞争可能影响盈利") == "low"
    assert _derive_risk_level("") is None


def test_ai_refresh_fields_are_limited_by_company_page():
    service = CompanyAnalysisService(None)
    listed = service._resolve_refresh_fields("all", None, "listed")
    unlisted = service._resolve_refresh_fields("all", None, "unlisted")
    listed_dynamic = service._resolve_refresh_fields("dynamic", None, "listed")
    unlisted_dynamic = service._resolve_refresh_fields("dynamic", None, "unlisted")

    assert "recent_positive" in listed and "current_price" in listed
    assert "beneficiary_companies" not in listed
    assert "beneficiary_companies" in unlisted
    assert "recent_positive" not in unlisted and "current_price" not in unlisted
    assert "current_price" in listed_dynamic
    assert "listing_info" in unlisted_dynamic and "recent_negative" not in unlisted_dynamic


def test_company_risk_info_includes_high_risk_monitoring_records(tmp_path):
    engine, db = _db(tmp_path)
    try:
        company = AnalyzedCompany(company_name="风险示例股份有限公司", risk_info="行业竞争风险", risk_level="low")
        db.add(company)
        db.flush()
        db.add_all([
            CompanyListing(company_id=company.id, stock_code="600666", exchange="上交所", listing_status="listed"),
            CompanyWatch(user_id=1, company_id=company.id),
            HighRiskCompany(
                stock_code="600666", company_name="*ST风险示例", risk_level="high",
                risk_type="立案调查", risk_reason="公司收到证监会立案告知书", source="巨潮资讯",
                discovered_at=date(2026, 8, 1), status="active",
            ),
        ])
        db.commit()

        item = CompanyAnalysisService(db).get_list(1, market_type="listed")["items"][0]

        assert item["risk_level"] == "high"
        assert item["risk_level_label"] == "高风险"
        assert "行业竞争风险" in item["risk_info"]
        assert "高风险监测补充" in item["risk_info"]
        assert "证监会立案告知书" in item["risk_info"]
        assert item["high_risk_records"][0]["risk_type"] == "立案调查"
    finally:
        db.close()
        engine.dispose()


def test_listed_company_pre_open_task_only_runs_on_confirmed_trading_day(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'listed-task.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    try:
        company = AnalyzedCompany(company_name="盘前示例股份有限公司")
        db.add(company)
        db.flush()
        db.add(CompanyListing(
            company_id=company.id, stock_code="600888", exchange="上交所", listing_status="listed"
        ))
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(listed_task, "SessionLocal", factory)
    monkeypatch.setattr(listed_task, "get_trading_day_status", lambda: "open")
    monkeypatch.setattr(
        "app.services.system_config_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: {"api_key": "ai-key"},
    )
    monkeypatch.setattr(
        "app.services.company_ai_service.CompanyAIService.analyze",
        lambda self, name, fields=None, instruction=None, **kwargs: {
            "latest_info": "2026-08-03：发布盘前公告", "recent_positive": "订单增长",
            "recent_negative": "原材料涨价", "risk_info": "成本上涨风险", "ai_model": "test-model",
        },
    )

    result = listed_task.update_listed_companies_before_open()
    verify_db = factory()
    try:
        saved = verify_db.query(AnalyzedCompany).one()
        assert result["success"] is True and result["updated"] == 1
        assert "盘前公告" in saved.latest_info
        assert saved.recent_positive == "订单增长"
    finally:
        verify_db.close()
        engine.dispose()


def test_listed_company_pre_open_task_skips_closed_market(monkeypatch):
    monkeypatch.setattr(listed_task, "get_trading_day_status", lambda: "closed")
    result = listed_task.update_listed_companies_before_open()
    assert result["success"] is True
    assert result["reason"] == "non_trading_day"


def test_ai_upsert_joins_list_recent_positive_negative_into_text(tmp_path, monkeypatch):
    """回归：DeepSeek 返回数组格式的近期利好/利空时，必须写入 TEXT 标量，
    否则 MySQL(PyMySQL) 会把列表展开成多列而报错 1241 Operand should contain 1 column(s)。"""
    engine, db = _db(tmp_path)
    result = _ai_result()
    result["recent_positive"] = ["2026-08-03：回购护盘", "2026-08-05：机器人订单落地"]
    result["recent_negative"] = ["高管减持", "原材料价格上涨"]
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", lambda self, name, **kwargs: result)
    _sync_threads(monkeypatch)
    try:
        created = CompanyAnalysisService(db).ai_upsert(1, "示例科技", watch_limit=1)
        assert created["reused_existing"] is False
        _expire_all(db)
        saved = db.query(AnalyzedCompany).one()
        assert saved.recent_positive == "2026-08-03：回购护盘\n2026-08-05：机器人订单落地"
        assert saved.recent_negative == "高管减持\n原材料价格上涨"
    finally:
        db.close()
        engine.dispose()


def test_ai_upsert_keeps_string_recent_positive_negative_unchanged(tmp_path, monkeypatch):
    """回归：AI 返回字符串格式时保持原样，兼容历史数据。"""
    engine, db = _db(tmp_path)
    result = _ai_result()
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", lambda self, name, **kwargs: result)
    _sync_threads(monkeypatch)
    try:
        CompanyAnalysisService(db).ai_upsert(1, "示例科技", watch_limit=1)
        _expire_all(db)
        saved = db.query(AnalyzedCompany).one()
        assert saved.recent_positive == "获得新订单"
        assert saved.recent_negative == "竞争加剧"
    finally:
        db.close()
        engine.dispose()


def test_list_format_dedups_duplicate_exchange_alias_listings(tmp_path):
    """公司分析上市列表：同一代码的交易所别名、港股 .HK 后缀不再重复展示。"""
    engine, db = _db(tmp_path)
    try:
        # 药石科技：深交所创业板 / 深交所 同代码，应只显示一条
        c1 = AnalyzedCompany(company_name="南京药石科技股份有限公司", risk_level="low")
        db.add(c1); db.flush()
        db.add(CompanyListing(company_id=c1.id, stock_code="300725", stock_name="药石科技",
                              exchange="深交所创业板", listing_status="listed"))
        db.add(CompanyListing(company_id=c1.id, stock_code="300725", stock_name=None,
                              exchange="深交所", listing_status="listed"))
        w1 = CompanyWatch(user_id=1, company_id=c1.id); db.add(w1)
        # 晶泰控股：香港交易所 02228 与 港交所 02228.HK 属同一证券，应只显示一条
        c2 = AnalyzedCompany(company_name="晶泰控股有限公司", risk_level="low")
        db.add(c2); db.flush()
        db.add(CompanyListing(company_id=c2.id, stock_code="02228", stock_name="晶泰控股",
                              exchange="香港交易所", listing_status="listed"))
        db.add(CompanyListing(company_id=c2.id, stock_code="02228.HK", stock_name=None,
                              exchange="港交所", listing_status="listed"))
        w2 = CompanyWatch(user_id=1, company_id=c2.id); db.add(w2)
        # 三花智控：深交所 002050 与 港交所 02050 属多地上市，应保留两条
        c3 = AnalyzedCompany(company_name="三花智控", risk_level="low")
        db.add(c3); db.flush()
        db.add(CompanyListing(company_id=c3.id, stock_code="002050", stock_name="三花智控",
                              exchange="深交所", listing_status="listed"))
        db.add(CompanyListing(company_id=c3.id, stock_code="02050", stock_name="三花智控-H",
                              exchange="港交所", listing_status="listed"))
        w3 = CompanyWatch(user_id=1, company_id=c3.id); db.add(w3)
        db.commit()

        svc = CompanyAnalysisService(db)
        l1 = svc._format(w1)["listings"]
        assert len(l1) == 1 and l1[0]["stock_code"] == "300725" and l1[0]["exchange"] == "深交所"
        l2 = svc._format(w2)["listings"]
        assert len(l2) == 1 and l2[0]["stock_code"] == "02228" and l2[0]["exchange"] == "港交所"
        l3 = svc._format(w3)["listings"]
        assert len(l3) == 2 and {x["stock_code"] for x in l3} == {"002050", "02050"}
    finally:
        db.close()
        engine.dispose()


def test_ai_refresh_writes_expected_listing_date_and_progress(tmp_path, monkeypatch):
    """AI 刷新后应写入预估上市时间与每日进展判断，并可通过 _format 回读。"""
    engine, db = _db(tmp_path)
    result = _ai_result()
    result["expected_listing_date"] = "2027-03-15"
    result["has_progress"] = True
    result["progress_reason"] = "已通过上会"
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze",
                        lambda self, name, fields=None, instruction=None, **kwargs: result)
    _sync_threads(monkeypatch)
    try:
        service = CompanyAnalysisService(db)
        created = service.ai_upsert(1, "示例科技")
        service.refresh(1, created["id"])
        _expire_all(db)
        saved = db.query(AnalyzedCompany).one()
        assert str(saved.expected_listing_date) == "2027-03-15"
        assert saved.latest_progress == "progress"
        assert saved.latest_progress_reason == "已通过上会"
    finally:
        db.close()
        engine.dispose()


def test_ai_refresh_no_progress_recorded(tmp_path, monkeypatch):
    """AI 判定无进展时应记录 no_progress。"""
    engine, db = _db(tmp_path)
    result = _ai_result()
    result["has_progress"] = False
    result.pop("progress_reason", None)
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze",
                        lambda self, name, fields=None, instruction=None, **kwargs: result)
    _sync_threads(monkeypatch)
    try:
        service = CompanyAnalysisService(db)
        created = service.ai_upsert(1, "示例科技")
        service.refresh(1, created["id"])
        _expire_all(db)
        saved = db.query(AnalyzedCompany).one()
        assert saved.latest_progress == "no_progress"
        assert saved.latest_progress_reason is None
    finally:
        db.close()
        engine.dispose()
