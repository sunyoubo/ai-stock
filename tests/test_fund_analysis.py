from datetime import datetime
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.fund import EquityFund, FundAdjustment, FundHolding
from app.models.stock import Stock
from app.models.user import User
from app.services.fund_service import FundService
from app.tasks.sync_funds import _collect_fund_rows, _scale_yi


def test_fund_list_links_holdings_to_watched_companies(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'fund.db'}")
    Base.metadata.create_all(engine); db = sessionmaker(bind=engine)()
    try:
        company = AnalyzedCompany(company_name="示例股份"); db.add(company); db.flush()
        db.add(CompanyListing(company_id=company.id, stock_code="600001", stock_name="示例股份", exchange="上交所", listing_status="listed"))
        db.add(Stock(id=100, stock_code="600001", stock_name="示例股份", market="sh", status="normal",
                     total_market_cap=500, circulating_market_cap=250))
        db.add(CompanyWatch(user_id=9, company_id=company.id))
        db.add_all([User(id=9, name="用户9"), User(id=10, name="用户10")])
        fund = EquityFund(fund_code="000001", fund_name="示例指数基金", market="A股基金", fund_type="指数型", return_6m=12.3,
                          return_since_inception=50, source_updated_at=datetime.utcnow()); db.add(fund); db.flush()
        db.add(FundHolding(fund_id=fund.id, report_period="2026年2季度", stock_code="600001", stock_name="示例股份", holding_ratio=8.5, market_value_10k=5000))
        db.add(FundAdjustment(fund_id=fund.id, report_period="2026年2季度", stock_code="600001", stock_name="示例股份", action="increase", ratio_change=1.2, current_ratio=8.5))
        db.add(EquityFund(fund_code="000002", fund_name="未披露持仓基金", market="A股基金", source_updated_at=datetime.utcnow()))
        db.commit()
        result = FundService(db).get_list(9)
        disclosed = next(item for item in result["items"] if item["fund_code"] == "000001")
        assert disclosed["holdings"][0]["is_watched"] is True
        assert disclosed["adjustments"][0]["action"] == "increase"
        assert disclosed["holding_count"] == 1
        assert disclosed["fund_type"] == "指数型"
        assert result["fund_types"] == ["指数型"]
        assert FundService(db).get_list(9, fund_type="指数型")["total"] == 1
        assert FundService(db).get_list(9, holdings_status="public")["total"] == 1
        assert FundService(db).get_list(9, holdings_status="none")["total"] == 1
        assert FundService(db).get_list(9, company="示例")["total"] == 1
        assert FundService(db).get_list(9, company="600001")["total"] == 1
        assert FundService(db).get_list(9, company="不存在公司")["total"] == 0
        stock_result = FundService(db).get_stock_analysis(company="示例")
        assert stock_result["items"][0]["company_market_cap"] == 500
        assert stock_result["items"][0]["circulating_market_cap"] == 250
        assert stock_result["items"][0]["fund_count"] == 1
        assert stock_result["items"][0]["fund_holding_market_value"] == 0.5
        assert stock_result["items"][0]["holding_funds"][0]["fund_name"] == "示例指数基金"
        assert stock_result["items"][0]["holding_funds"][0]["market_value_yi"] == 0.5
        assert stock_result["items"][0]["holding_funds"][0]["fund_type"] == "指数型"
        assert stock_result["items"][0]["holding_to_circulating_pct"] == 0.2
        assert stock_result["items"][0]["holding_to_total_pct"] == 0.1
        assert stock_result["items"][0]["change_summary"]["increase"] == 1
        assert stock_result["items"][0]["latest_actions"] == ["increase"]
        assert stock_result["items"][0]["changes"][0]["fund_type"] == "指数型"
        assert FundService(db).get_stock_analysis(latest_action="decrease")["total"] == 0
        FundService(db).set_stock_pin(9, "600001", True)
        assert FundService(db).get_stock_analysis(user_id=9)["items"][0]["is_pinned"] is True
        assert FundService(db).get_stock_analysis(user_id=10)["items"][0]["is_pinned"] is False
        import pandas as pd
        class FakeAk:
            @staticmethod
            def stock_individual_info_em(symbol): return None
        market_frame = pd.DataFrame({"item": ["股票简称", "总市值", "流通市值"],
                                     "value": ["示例股份", 60000000000, 30000000000]})
        monkeypatch.setattr("app.data_sources.akshare_client._get_ak", lambda: FakeAk())
        monkeypatch.setattr("app.data_sources.akshare_client.safe_call", lambda func, **kwargs: market_frame)
        refreshed = FundService(db).refresh_stock_market_cap("600001")
        assert refreshed["company_market_cap"] == 600
        assert refreshed["circulating_market_cap"] == 300
        persisted = FundService(db).get_stock_analysis(company="600001")["items"][0]
        assert persisted["company_market_cap"] == 600
        assert persisted["circulating_market_cap"] == 300
    finally:
        db.close(); engine.dispose()


def test_fund_scale_units_are_normalized_to_yi():
    assert _scale_yi("12.5亿元") == Decimal("12.5")
    assert _scale_yi("3000万元") == Decimal("0.3")


def test_index_and_exchange_rankings_are_deduplicated():
    import pandas as pd
    index_frame = pd.DataFrame([{"基金代码": "510300", "基金简称": "沪深300ETF"}])
    exchange_frame = pd.DataFrame([{"基金代码": "510300", "基金简称": "沪深300ETF", "类型": "ETF"}])
    rows = _collect_fund_rows([
        ("A股基金", "指数型", index_frame),
        ("A股基金", "场内基金", exchange_frame),
    ])
    assert len(rows) == 1
    assert rows[0][0:3] == ("A股基金", "510300", "沪深300ETF")
    assert rows[0][4] == "指数型"
