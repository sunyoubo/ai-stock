from datetime import datetime
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.fund import EquityFund, FundAdjustment, FundHolding
from app.models.stock import Stock
from app.models.user import User, UserPin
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


def test_stock_analysis_truncates_detail_but_keeps_full_stats(tmp_path, monkeypatch):
    """回归：持仓股分析对明细做 Top-N 截断（防 JSON 体积爆炸），
    但 fund_count / fund_holding_market_value / change_summary 必须基于完整明细统计。"""
    from app.services.fund_service import HOLDING_FUNDS_DETAIL_LIMIT, CHANGES_DETAIL_LIMIT
    engine = create_engine(f"sqlite:///{tmp_path / 'trunc.db'}")
    Base.metadata.create_all(engine); db = sessionmaker(bind=engine)()
    try:
        company = AnalyzedCompany(company_name="截断测试股份"); db.add(company); db.flush()
        db.add(CompanyListing(company_id=company.id, stock_code="600999", stock_name="截断测试股份",
                              exchange="上交所", listing_status="listed"))
        db.add(CompanyWatch(user_id=9, company_id=company.id))
        db.add(User(id=9, name="用户9"))
        funds = []
        for i in range(20):  # 20 只基金持有同一只股票
            f = EquityFund(fund_code=f"00{i:04d}", fund_name=f"测试基金{i}",
                           market="A股基金", fund_type="指数型",
                           source_updated_at=datetime.utcnow())
            db.add(f); db.flush(); funds.append(f)
        db.add_all([
            FundHolding(fund_id=f.id, report_period="2026年3季度", stock_code="600999",
                        stock_name="截断测试股份", holding_ratio=1.0 + i, market_value_10k=1000 * (i + 1))
            for i, f in enumerate(funds)
        ])
        db.add_all([
            FundAdjustment(fund_id=f.id, report_period="2026年3季度", stock_code="600999",
                           stock_name="截断测试股份", action="increase" if i % 2 == 0 else "decrease",
                           ratio_change=0.5, current_ratio=5)
            for i, f in enumerate(funds)
        ])
        db.commit()

        result = FundService(db).get_stock_analysis(user_id=9)
        assert result["total"] == 1
        item = result["items"][0]
        # 明细被截断到 Top-N
        assert len(item["holding_funds"]) == HOLDING_FUNDS_DETAIL_LIMIT
        assert len(item["changes"]) == CHANGES_DETAIL_LIMIT
        # 但完整总数保留
        assert item["holding_funds_total"] == 20
        assert item["changes_total"] == 20
        # 汇总统计精确（基于完整明细）
        assert item["fund_count"] == 20
        assert item["fund_holding_market_value"] == round(sum(1000 * (i + 1) for i in range(20)) / 10000, 4)
        assert item["change_summary"]["increase"] == 10
        assert item["change_summary"]["decrease"] == 10
        # 持仓明细按市值降序：市值最大(20000万=2亿)排最前
        assert item["holding_funds"][0]["fund_code"] == "000019"
        assert item["holding_funds"][0]["market_value_yi"] == 2.0
    finally:
        db.close(); engine.dispose()


def test_fund_stock_sort_by_fund_count_pins_first(tmp_path):
    # 持仓股分析：按持仓基金数量倒序，置顶始终最前
    engine = create_engine(f"sqlite:///{tmp_path/'f.db'}")
    Base.metadata.create_all(engine); db = sessionmaker(bind=engine)()
    try:
        # 3 只股票：000001 两基金、000002 三基金、000003 一基金；000003 置顶
        db.add(User(id=9, name="u"))
        for code, cap in [("000001",200.0),("000002",1000.0),("000003",900.0)]:
            co = AnalyzedCompany(company_name=code); db.add(co); db.flush()
            db.add(CompanyListing(company_id=co.id, stock_code=code, exchange="深交所", current_market_cap=cap))
        f1=EquityFund(fund_code="A1",fund_name="F1",market="A股基金")
        f2=EquityFund(fund_code="B1",fund_name="F2",market="A股基金")
        f3=EquityFund(fund_code="C1",fund_name="F3",market="A股基金")
        db.add_all([f1,f2,f3]); db.flush()
        def H(fid, code, mv): db.add(FundHolding(fund_id=fid, report_period="2026Q2", stock_code=code, market_value_10k=mv))
        H(f1.id,"000001",100); H(f2.id,"000001",100)           # count=2
        H(f1.id,"000002",500); H(f3.id,"000002",500); H(f2.id,"000002",500)  # count=3
        H(f1.id,"000003",900)                                   # count=1
        db.add(UserPin(user_id=9, item_type="fund_stock", item_key="000003"))
        db.commit()
        # 按持仓基金数量倒序：置顶 000003 最前，其余 000002(count3) > 000001(count2)
        r = FundService(db).get_stock_analysis(page=1, page_size=10, user_id=9, sort_by="fund_count")
        codes = [x["stock_code"] for x in r["items"]]
        assert codes == ["000003", "000002", "000001"]
    finally:
        db.close(); engine.dispose()
