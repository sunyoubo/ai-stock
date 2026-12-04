from datetime import date, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.daily_quote import DailyQuote
from app.models.prediction import IndexPrediction, Prediction, PredictionIndex
from app.models.ai_knowledge import AIKnowledge
from app.models.event import HistoricalEvent
from app.models.ipo import IPOCompany
from app.models.user import User, UserPin
from app.services.ai_knowledge_service import AIKnowledgeService
from app.services.prediction_service import PredictionService
from app.services.dashboard_service import DashboardService, _strip_non_ipo_note
from app.tasks import run_predictions as prediction_task
from app.tasks import evaluate_predictions as evaluation_task


def _factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'predictions.db'}")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)


def test_index_configuration_controls_prediction_pool(tmp_path):
    engine, factory = _factory(tmp_path)
    db = factory()
    try:
        service = PredictionService(db)
        added = service.add_index("000001", "上证指数")
        assert service.get_indices()[0]["enabled"] is True
        service.remove_index(added["id"])
        assert service.get_indices()[0]["enabled"] is False
    finally:
        db.close()
        engine.dispose()


def test_daily_ai_predictions_only_use_analyzed_companies_and_enabled_indices(tmp_path, monkeypatch):
    engine, factory = _factory(tmp_path)
    db = factory()
    company = AnalyzedCompany(company_name="公司分析示例股份有限公司")
    db.add(company)
    db.flush()
    db.add(CompanyListing(
        company_id=company.id, stock_code="600001", stock_name="分析示例",
        exchange="上交所", listing_status="listed",
    ))
    db.add(DailyQuote(
        id=1, stock_code="600001", trade_date=date(2026, 8, 3), open=10, high=11,
        low=9.8, close=10.5, volume=1000, amount=10000,
    ))
    db.add_all([
        PredictionIndex(index_code="000001", index_name="上证指数", enabled=True),
        PredictionIndex(index_code="399001", index_name="深证成指", enabled=False),
    ])
    db.commit()
    db.close()

    calls = []
    monkeypatch.setattr(prediction_task, "SessionLocal", factory)
    monkeypatch.setattr(prediction_task, "get_trading_day_status", lambda: "open")

    def fake_predict(self, security_type, name, code, prediction_date, target_date, market_data=None):
        calls.append((security_type, name, code))
        return {
            "opening_value": 10 if security_type == "stock" else 3500,
            "latest_close_value": 10.5 if security_type == "stock" else 3520,
            "direction": "up", "predicted_change_min": 0.5, "predicted_change_max": 1.5,
            "predicted_value_min": 10.05 if security_type == "stock" else 3517,
            "predicted_value_max": 10.15 if security_type == "stock" else 3552,
            "one_month_change_min": -3.5, "one_month_change_max": 8.2,
            "one_month_value_min": 9.5 if security_type == "stock" else 3400,
            "one_month_value_max": 11.3 if security_type == "stock" else 3800,
            "confidence": "medium", "confidence_score": 0.6,
            "reasons": ["联网证据：https://example.com"], "risk_note": "预测存在不确定性",
            "ai_model": "deepseek-v4-flash",
        }

    monkeypatch.setattr("app.services.prediction_ai_service.PredictionAIService.predict", fake_predict)
    result = prediction_task.run_daily_predictions()

    verify = factory()
    try:
        assert result["stock_updated"] == 1 and result["index_updated"] == 1
        assert calls == [
            ("stock", "公司分析示例股份有限公司", "600001"),
            ("index", "上证指数", "000001"),
        ]
        stock = verify.query(Prediction).one()
        assert stock.stock_name == "公司分析示例股份有限公司"
        assert stock.target_date == date.today()
        assert float(stock.opening_price) == 10
        assert float(stock.predicted_price_min) == 10.05
        assert float(stock.one_month_change_max) == 8.2
        assert float(stock.one_month_value_max) == 11.3
        index_prediction = verify.query(IndexPrediction).one()
        assert index_prediction.index_name == "上证指数"
        assert float(index_prediction.one_month_change_min) == -3.5
        assert float(index_prediction.one_month_value_max) == 3800
        service = PredictionService(verify)
        assert service.get_predictions(company_name="公司分析", correctness="pending")["total"] == 1
        assert service.get_predictions(company_name="不存在")["total"] == 0
        assert service.get_index_predictions(index_id=index_prediction.index_id, correctness="pending")["total"] == 1
        assert service.get_index_predictions(correctness="wrong")["total"] == 0

        second = prediction_task.run_daily_predictions()
        assert second["stock_updated"] == 0 and second["stock_skipped"] == 1
        assert second["index_updated"] == 0 and second["index_skipped"] == 1
        assert len(calls) == 2
        assert verify.query(Prediction).count() == 1
        assert verify.query(IndexPrediction).count() == 1
    finally:
        verify.close()
        engine.dispose()


def test_daily_predictions_fail_closed_when_calendar_unknown(monkeypatch):
    monkeypatch.setattr(prediction_task, "get_trading_day_status", lambda: "unknown")
    result = prediction_task.run_daily_predictions()
    assert result["success"] is False
    assert "交易日历不可用" in result["reason"]


def test_evening_review_records_ai_error_reason_for_wrong_predictions(tmp_path, monkeypatch):
    engine, factory = _factory(tmp_path)
    db = factory()
    index = PredictionIndex(index_code="000001", index_name="上证指数", enabled=True)
    db.add(index); db.flush()
    db.add(Prediction(
        stock_code="600001", stock_name="示例公司", prediction_date=date(2026, 8, 2),
        target_date=date.today(), direction="up", confidence="medium", reasons=["订单增长"],
    ))
    db.add(IndexPrediction(
        index_id=index.id, index_name=index.index_name, prediction_date=date(2026, 8, 2),
        target_date=date.today(), direction="up", confidence="medium", reasons=["政策利好"],
        is_correct=1,
    ))
    db.commit(); db.close()
    monkeypatch.setattr(evaluation_task, "SessionLocal", factory)
    monkeypatch.setattr(
        "app.services.prediction_ai_service.PredictionAIService.evaluate",
        lambda self, *args, **kwargs: {
            "market_closed": True, "actual_open": 100, "actual_close": 98,
            "actual_change_pct": -2.35,
            "result_analysis": "实际资金流出导致当日下跌，原利好未兑现。",
            "error_reason": "原预测高估订单与政策催化，目标日资金流出。来源：https://example.com/review",
        },
    )

    result = evaluation_task.evaluate_prediction_results()
    verify = factory()
    try:
        stock, index_prediction = verify.query(Prediction).one(), verify.query(IndexPrediction).one()
        assert result["verified"] == 2 and result["wrong_analyzed"] == 2
        assert stock.is_correct == 0 and "高估" in stock.prediction_error_reason
        assert float(stock.actual_change) == -2.35
        assert "资金流出" in stock.prediction_result_analysis
        assert index_prediction.is_correct == 0 and "来源" in index_prediction.prediction_error_reason
        assert float(index_prediction.actual_change) == -2.35
        assert "资金流出" in index_prediction.prediction_result_analysis
        assert verify.query(AIKnowledge).filter_by(source_type="ai_iteration").count() == 2
    finally:
        verify.close(); engine.dispose()


def test_manual_knowledge_is_available_to_matching_ai_scope(tmp_path):
    engine, factory = _factory(tmp_path)
    db = factory()
    try:
        service = AIKnowledgeService(db)
        service.create_manual({
            "title": "政策利好兑现经验", "category": "政策事件",
            "applicable_scope": "stock_prediction",
            "content": "政策公布后需核实订单和资金流，避免只按标题判断。",
            "optimization": "增加成交量和公告兑现度校验。",
        }, user_id=None)
        assert "成交量" in service.context_for("stock_prediction")
        assert "政策利好" not in service.context_for("company")
    finally:
        db.close(); engine.dispose()


def test_dashboard_summary_returns_today_overview_structure(tmp_path):
    """今日一览：get_summary 返回 指数概览/关注公司/置顶IPO/今日事件 四大区块。"""
    engine, factory = _factory(tmp_path)
    db = factory()
    try:
        # 指数预测
        index = PredictionIndex(index_code="000001", index_name="查看指数", enabled=True)
        db.add(index); db.flush()
        db.add(IndexPrediction(
            index_id=index.id, index_name="查看指数", prediction_date=date.today(),
            target_date=date.today(), direction="up", opening_value=3000,
            predicted_change_min=-0.5, predicted_change_max=0.8,
            predicted_value_min=2980, predicted_value_max=3020,
            one_month_change_min=-3, one_month_change_max=4,
            one_month_value_min=2900, one_month_value_max=3120,
            confidence="medium",
        ))
        # 昨日记录
        db.add(IndexPrediction(
            index_id=index.id, index_name="查看指数", prediction_date=date.today() - timedelta(days=1),
            target_date=date.today() - timedelta(days=1), direction="down",
            opening_value=2980, actual_change=-1.2, confidence="low",
        ))
        # 用户 + 关注公司
        user = User(name="测试用户", status="active")
        db.add(user); db.flush()
        company = AnalyzedCompany(company_name="测试公司", latest_info="最新动态", risk_info="测试风险", risk_level="medium")
        db.add(company); db.flush()
        db.add(CompanyListing(company_id=company.id, stock_code="600001", stock_name="测试公司", exchange="上交所", listing_status="listed", current_price=10.5))
        db.add(CompanyWatch(user_id=user.id, company_id=company.id))
        # 未上市公司（公司分析 -> 合并到 IPO 视角）
        unlisted_company = AnalyzedCompany(company_name="未上市科技公司", ipo_stage="已问询", latest_info="未上市最新动态", risk_info="未上市风险", risk_level="high")
        db.add(unlisted_company); db.flush()
        db.add(CompanyListing(company_id=unlisted_company.id, stock_code=None, stock_name=None, exchange="未上市", listing_status="unlisted"))
        # 置顶 IPO
        ipo = IPOCompany(company_name="置顶IPO公司", stock_name="置顶IPO", stock_code="301001", stage="registered", status="active", latest_news="已注册")
        db.add(ipo); db.flush()
        db.add(UserPin(user_id=user.id, item_type="ipo", item_key=str(ipo.id)))
        # 今日事件
        db.add(HistoricalEvent(title="今日事件", event_date=date.today(), category="market",
                               description="今日市场事件描述", affected_industries=["汽车"]))

        summary = DashboardService(db).get_summary(user_id=user.id)
        assert summary["as_of"] == str(date.today())
        # 指数概览
        io = summary["index_overview"]
        assert io["has_data"] is True and io["index_name"] == "查看指数"
        assert io["today"]["direction"] == "up"
        assert io["today"]["predicted_change_min"] == -0.5
        assert io["today"]["one_month_value_min"] == 2900
        assert io["yesterday"]["opening_value"] == 2980
        assert io["yesterday"]["actual_change"] == -1.2
        # 关注公司
        w = summary["watched_companies"]
        assert len(w) == 1
        assert w[0]["company_name"] == "测试公司"
        assert w[0]["stock_code"] == "600001"
        assert w[0]["latest_info"] == "最新动态"
        assert w[0]["risk_info"] == "测试风险"
        # 置顶 IPO
        ip = summary["pinned_ipos"]
        assert len(ip) == 1 and ip[0]["company_name"] == "置顶IPO公司"
        assert ip[0]["stage_label"] == "已注册" and ip[0]["latest_news"] == "已注册"
        # 未上市公司（合并到 IPO 视角）
        un = summary["unlisted_companies"]
        assert len(un) == 1
        assert un[0]["company_name"] == "未上市科技公司"
        assert un[0]["ipo_stage"] == "已问询"
        assert un[0]["latest_info"] == "未上市最新动态"
        assert un[0]["risk_info"] == "未上市风险"
        # 今日事件
        ev = summary["today_events"]
        assert len(ev) == 1 and ev[0]["title"] == "今日事件"
        assert ev[0]["affected_industries"] == ["汽车"]
        # 无关注用户返回空
        assert DashboardService(db).get_summary(user_id=999)["watched_companies"] == []
        assert DashboardService(db).get_summary(user_id=999)["pinned_ipos"] == []
        assert DashboardService(db).get_summary(user_id=None)["watched_companies"] == []
    finally:
        db.close(); engine.dispose()


def test_strip_non_ipo_note_removes_ipo_risk_boilerplate():
    """今日一览风险信息去除非IPO冗余说明。"""
    assert "非IPO" not in _strip_non_ipo_note("（上市公司，非IPO主体，无IPO失败/中止/审核风险，主要风险如下）①业绩下滑")
    assert "非IPO" not in _strip_non_ipo_note("小米为港股已上市公司（非IPO阶段，无IPO失败/中止/审核风险），主要风险如下：①手机")
    assert "非IPO" not in _strip_non_ipo_note("已上市公司（2021年上市，非IPO阶段）。主要风险：")
    # 正常文本不受影响
    plain = "风险：毛利率下滑，客户集中度偏高。"
    assert _strip_non_ipo_note(plain) == plain
    assert _strip_non_ipo_note("") == ""
    assert _strip_non_ipo_note(None) is None


def test_unlisted_dedup_when_same_company_also_pinned(tmp_path):
    """同一主体同时出现在 置顶IPO 与 未上市公司 时，今日一览仅展示一次。"""
    engine, factory = _factory(tmp_path)
    db = factory()
    try:
        user = User(name="去重用户", status="active")
        db.add(user); db.flush()
        # 置顶 IPO：全称
        ipo = IPOCompany(company_name="云深处科技股份有限公司", stock_name="云深处",
                         stock_code="A26119", stage="inquiry", status="active")
        db.add(ipo); db.flush()
        db.add(UserPin(user_id=user.id, item_type="ipo", item_key=str(ipo.id)))
        # 未上市公司：简称，同一主体
        unlisted = AnalyzedCompany(company_name="云深处", ipo_stage="已问询",
                                   latest_info="动态", risk_info="风险", risk_level="medium")
        db.add(unlisted); db.flush()
        db.add(CompanyListing(company_id=unlisted.id, stock_code=None, stock_name="云深处（云深处科技股份有限公司）",
                              exchange="未上市", listing_status="unlisted"))
        # 另加一家未上市但未置顶的公司，应保留
        other = AnalyzedCompany(company_name="蓝箭航天", ipo_stage="已问询",
                                latest_info="动态2", risk_info="风险2", risk_level="low")
        db.add(other); db.flush()
        db.add(CompanyListing(company_id=other.id, stock_code=None, stock_name="蓝箭航天",
                              exchange="未上市", listing_status="unlisted"))

        summary = DashboardService(db).get_summary(user_id=user.id)
        pinned = [x["company_name"] for x in summary["pinned_ipos"]]
        unlisted_names = [x["company_name"] for x in summary["unlisted_companies"]]
        # 置顶 IPO 正常返回
        assert pinned == ["云深处科技股份有限公司"]
        # 云深处（简称）因与置顶 IPO 同主体被去重，蓝箭航天保留
        assert "云深处" not in unlisted_names
        assert unlisted_names == ["蓝箭航天"]
    finally:
        db.close(); engine.dispose()


def test_prediction_dedup_same_hk_security_variants(tmp_path):
    """短期走势预测：同一港股的 02050/2050、02228/02228.HK 合并为一条；A+H 多地保留。"""
    engine, factory = _factory(tmp_path)
    db = factory()
    try:
        today = date.today()
        # 三花：A股 002050（深交所）+ H股 02050 与别名 2050（应为同一港股，合并为一条）
        db.add_all([
            Prediction(stock_code="002050", stock_name="三花智控", prediction_date=today, target_date=today,
                       direction="up", opening_price=39.15, predicted_change_min=-2.0, predicted_change_max=0.5,
                       confidence="low", confidence_score=0.3),
            Prediction(stock_code="02050", stock_name="三花智控", prediction_date=today, target_date=today,
                       direction="down", opening_price=39.0, predicted_change_min=-2.5, predicted_change_max=0.8,
                       confidence="low", confidence_score=0.5),
            Prediction(stock_code="2050", stock_name="三花智控", prediction_date=today, target_date=today,
                       direction="up", opening_price=39.0, predicted_change_min=-0.6, predicted_change_max=2.4,
                       confidence="low", confidence_score=0.5),
            # 晶泰控股：02228 与 02228.HK 为同一港股，合并为一条
            Prediction(stock_code="02228", stock_name="晶泰控股", prediction_date=today, target_date=today,
                       direction="down", opening_price=5.0, confidence="low", confidence_score=0.4),
            Prediction(stock_code="02228.HK", stock_name="晶泰控股", prediction_date=today, target_date=today,
                       direction="down", opening_price=None, confidence="low", confidence_score=0.4),
        ])
        db.commit()
        svc = PredictionService(db)
        res = svc.get_predictions()
        # 去重后应为 3 条：002050（A）、02050/2050 合并（H）、02228/02228.HK 合并（H）
        codes = [p["stock_code"] for p in res["predictions"]]
        print("deduped codes:", codes)
        assert res["total"] == 3
        assert "002050" in codes
        # 02050 和 2050 只出现一个，且择优保留标准 5 位代码 02050
        assert "02050" in codes and "2050" not in codes
        # 02228 与 02228.HK 只出现一个，择优保留标准 02228
        assert "02228" in codes and "02228.HK" not in codes
    finally:
        db.close(); engine.dispose()
