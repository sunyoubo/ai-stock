from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.company_analysis import AnalyzedCompany, CompanyListing
from app.models.daily_quote import DailyQuote
from app.models.prediction import IndexPrediction, Prediction, PredictionIndex
from app.models.ai_knowledge import AIKnowledge
from app.services.ai_knowledge_service import AIKnowledgeService
from app.services.prediction_service import PredictionService
from app.services.dashboard_service import DashboardService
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


def test_dashboard_stats_show_today_predictions_and_combined_accuracy(tmp_path):
    engine, factory = _factory(tmp_path)
    db = factory()
    try:
        index = PredictionIndex(index_code="000001", index_name="上证指数", enabled=True)
        db.add(index); db.flush()
        db.add(Prediction(
            stock_code="600001", stock_name="示例公司", prediction_date=date.today(),
            target_date=date.today(), direction="up", confidence="medium", is_correct=1,
        ))
        db.add(IndexPrediction(
            index_id=index.id, index_name=index.index_name, prediction_date=date.today(),
            target_date=date.today(), direction="up", confidence="medium", is_correct=0,
        ))
        db.commit()

        stats = DashboardService(db)._get_stats()
        assert stats["today_predictions"] == 2
        assert stats["prediction_accuracy"] == 50.0
        assert stats["verified_predictions"] == 2
        assert "total_stocks" not in stats
    finally:
        db.close(); engine.dispose()
