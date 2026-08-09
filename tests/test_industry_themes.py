from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.data_sources.industry_data import TECH_THEME_BY_CODE, TECH_THEME_INDUSTRIES
from app.models.base import Base
from app.models.industry import Industry, IndustryAIAnalysis
from app.services.industry_service import IndustryService
from app.services.industry_ai_service import IndustryAIService


def test_required_technology_themes_are_defined():
    names = {item["name"] for item in TECH_THEME_INDUSTRIES}
    assert {"机器人", "商业航天", "AI医疗", "AI眼镜"}.issubset(names)
    for item in TECH_THEME_INDUSTRIES:
        assert 0 <= item["potential_score"] <= 100
        assert item["source_names"]
        assert item["potential_summary"]


def test_top5_template_uses_database_id_for_unlisted_company_rows():
    template = __import__("pathlib").Path("app/templates/industry/list.html").read_text(encoding="utf-8")
    assert 'x-for="item in aiItems" :key="item.id"' in template
    assert 'x-for="item in aiItems" :key="item.stock_code"' not in template


def test_theme_industries_are_prioritized_and_filterable(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'industry.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    try:
        db.add_all([
            Industry(code="801060", name="电子", level=1),
            Industry(code="THEME_ROBOTICS", name="机器人", level=2),
        ])
        db.commit()

        all_result = IndustryService(db).get_industries()
        theme_result = IndustryService(db).get_industries(category="theme")
        shenwan_result = IndustryService(db).get_industries(category="shenwan")

        assert all_result["industries"][0]["code"] == "THEME_ROBOTICS"
        assert all_result["industries"][0]["potential_score"] == TECH_THEME_BY_CODE["THEME_ROBOTICS"]["potential_score"]
        assert [item["code"] for item in theme_result["industries"]] == ["THEME_ROBOTICS"]
        assert [item["code"] for item in shenwan_result["industries"]] == ["801060"]
    finally:
        db.close()
        engine.dispose()


def test_industry_ai_analysis_requires_web_search_and_is_idempotent(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'industry-ai.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(Industry(code="THEME_AI_MEDICAL", name="AI医疗", level=2))
    db.commit()
    monkeypatch.setattr(
        "app.services.industry_ai_service.SystemConfigService.get_ai_config",
        lambda self, reveal_secret=False: {
            "base_url": "https://api.deepseek.example", "model": "deepseek-v4-flash", "api_key": "test-key"
        },
    )

    companies = [{
        "rank": rank, "company_name": f"公司{rank}", "stock_code": f"00000{rank}", "exchange": "深交所",
        "selection_reason": "行业需求增长且盈利质量可核验", "profit_model": "产品销售与服务收入",
        "industry_position": "细分领域领先", "core_moat": "数据、技术和渠道积累",
        "current_price": 10 + rank, "current_market_cap": 100 + rank,
        "estimated_price_min_1y": 11 + rank, "estimated_price_max_1y": 15 + rank,
        "price_date": "2026-08-04", "risk_note": "行业竞争及估值波动风险",
        "beneficiary_top3": [
            {"company_name": f"国内受益公司{i}", "stock_code": f"6000{i:02d}",
             "reason": f"为公司{rank}提供关键供应链环节{i}", "source_url": f"https://example.com/benefit/{rank}/{i}"}
            for i in range(1, 4)
        ],
        "sources": [f"https://example.com/{rank}"],
    } for rank in range(1, 6)]
    companies[4]["company_name"] = "全球未上市公司"
    companies[4]["stock_code"] = None
    companies[4]["exchange"] = "未上市"
    companies[4]["current_price"] = None

    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"output": [
                {"type": "web_search_call", "status": "completed"},
                {"type": "message", "content": [{"type": "output_text", "text": __import__("json").dumps({"companies": companies})}]},
            ]}

    monkeypatch.setattr("app.services.industry_ai_service.httpx.post", lambda *args, **kwargs: Response())
    try:
        first = IndustryAIService(db).analyze("THEME_AI_MEDICAL")
        second = IndustryAIService(db).analyze("THEME_AI_MEDICAL")
        assert len(first["items"]) == 5
        assert first["items"][0]["id"]
        assert first["items"][4]["company_name"] == "全球未上市公司"
        assert first["items"][4]["stock_code"] is None
        assert len(first["items"][0]["beneficiary_top3"]) == 3
        assert first["items"][0]["beneficiary_top3"][0]["stock_code"] == "600001"
        assert second["items"][0]["company_name"] == "公司1"
        assert db.query(IndustryAIAnalysis).count() == 5

        adjusted = list(reversed(second["items"]))
        manual = IndustryAIService(db).update_latest("THEME_AI_MEDICAL", adjusted)
        assert manual["items"][0]["company_name"] == "全球未上市公司"
        assert [item["rank"] for item in manual["items"]] == [1, 2, 3, 4, 5]

        refreshed_company = {**companies[4], "company_name": "全球未上市公司（更新）", "selection_reason": "联网重分析后的理由"}
        class CompanyResponse(Response):
            def json(self):
                return {"output": [
                    {"type": "web_search_call", "status": "completed"},
                    {"type": "message", "content": [{"type": "output_text", "text": __import__("json").dumps({"company": refreshed_company})}]},
                ]}
        monkeypatch.setattr("app.services.industry_ai_service.httpx.post", lambda *args, **kwargs: CompanyResponse())
        refreshed = IndustryAIService(db).analyze_company("THEME_AI_MEDICAL", manual["items"][0]["id"])
        assert refreshed["items"][0]["company_name"] == "全球未上市公司（更新）"
        assert refreshed["items"][0]["rank"] == 1
    finally:
        db.close()
        engine.dispose()
