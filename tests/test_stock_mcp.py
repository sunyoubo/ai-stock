"""Offline contract, calculation, failure and official MCP client integration tests."""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.data_sources.stock_snapshot_data import StockSnapshotData, number
from app.models.base import Base
from app.models.stock import Stock
from app.services.stock_snapshot_service import StockSnapshotService, aggregate_flow


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'mcp.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(Stock(stock_code="600895", stock_name="张江高科", market="sh"))
        db.commit()
    yield factory
    engine.dispose()


class Provider:
    def search(self, query):
        return []

    def quote(self, stock):
        return {"status": "available", "price": 22.13, "stock_name": stock["stock_name"],
                "as_of": "2026-12-07T15:00:00+08:00", "currency": "CNY"}

    def fund_flow(self, stock):
        today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
        return [{"date": (today - timedelta(days=n)).isoformat(), "main_net_inflow_yuan": 10}
                for n in range(20)]


def test_flow_definition_precision_dedup_missing_future_and_insufficient():
    now = datetime(2026, 12, 7, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
    rows = [{"date": "2026-12-04", "main_net_inflow_yuan": 0.1},
            {"date": "2026-12-04", "main_net_inflow_yuan": 0.1},
            {"date": "2026-12-07", "main_net_inflow_yuan": -0.3},
            {"date": "2026-12-08", "main_net_inflow_yuan": 100}]
    result = aggregate_flow(rows, 5, now)
    assert result["status"] == "insufficient_history"
    assert result["actual_trading_days"] == 2
    assert result["net_inflow_yuan"] == -0.2
    assert result["positive_net_sum_yuan"] == 0.1
    assert result["negative_net_sum_yuan"] == 0.3
    assert result["may_include_intraday"]
    assert aggregate_flow([], 20, now)["status"] == "unavailable"


def test_resolve_codes_names_and_ambiguity(factory):
    with factory() as db:
        service = StockSnapshotService(db, Provider())
        assert service.resolve("600895.SH")[0]["market"] == "sh"
        assert service.resolve("hk00700")[0]["stock_code"] == "00700"
        assert service.resolve("700", "hk")[0]["stock_code"] == "00700"
        assert service.resolve("张江高科")[0]["stock_code"] == "600895"
        with pytest.raises(ValueError):
            service.resolve("600895", "sz")
        with pytest.raises(ValueError):
            service.resolve("   ")
        db.add(Stock(stock_code="600000", stock_name="张江示例", market="sh"))
        db.commit()
        assert service.get_snapshot("张江", include_news=False)["status"] == "ambiguous"
        assert service.get_snapshot("不存在示例", include_news=False)["status"] == "not_found"


def test_snapshot_hk_partial_failures_and_no_writes(factory, monkeypatch):
    with factory() as db:
        service = StockSnapshotService(db, Provider())
        result = service.get_snapshot("600895", include_news=False)
        assert result["status"] == "ok"
        assert result["main_fund_flow"]["week"]["net_inflow_yuan"] == 50
        assert result["main_fund_flow"]["month"]["net_inflow_yuan"] == 200
        assert result["news"]["status"] == "not_requested"
        assert service.get_snapshot("00700", include_news=False)["main_fund_flow"]["status"] == "unsupported"
        def failed(*args):
            raise RuntimeError("credential=DO_NOT_LEAK")
        monkeypatch.setattr(service.provider, "quote", failed)
        monkeypatch.setattr(service.provider, "fund_flow", failed)
        monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", failed)
        partial = service.get_snapshot("600895")
        assert partial["status"] == "partial"
        assert partial["quote"]["price"] is None
        assert partial["news"]["status"] == "unavailable"
        assert "DO_NOT_LEAK" not in str(partial)
        assert db.query(Stock).count() == 1
        assert not db.new and not db.dirty


def test_news_only_accepts_dated_http_sources_and_does_not_reuse_cache(factory, monkeypatch):
    captured = []
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    def analyze(self, name, **kwargs):
        captured.append(kwargs)
        return {"recent_positive": [
            {"title": "新订单", "url": "https://example.com/1", "published_at": today},
            {"title": "脚本", "url": "javascript:alert(1)", "published_at": today},
            {"title": "旧消息", "url": "https://example.com/2", "published_at": "2020-01-01"},
            {"title": "无日期", "url": "https://example.com/3"}], "recent_negative": []}
    monkeypatch.setattr("app.services.company_ai_service.CompanyAIService.analyze", analyze)
    with factory() as db:
        service = StockSnapshotService(db, Provider())
        for _ in range(2):
            news = service.get_snapshot("600895")["news"]
            assert len(news["positive"]) == 1 and news["discarded_items"] == 3
        assert len(captured) == 2
        assert captured[0]["fields"] == ["recent_positive", "recent_negative"]
        disabled = StockSnapshotService(db, Provider(), news_enabled=False).get_snapshot("600895")
        assert disabled["news"]["status"] == "disabled"
        assert len(captured) == 2


def test_adapter_normalization_and_provider_identity(monkeypatch):
    provider = StockSnapshotData()
    monkeypatch.setattr(provider, "_get", lambda *args: {"data": {
        "f57": "00700", "f58": "腾讯控股", "f43": "350.20", "f170": "1.25", "f86": 1796626800}})
    quote = provider.quote({"market": "hk", "stock_code": "00700", "stock_name": "腾讯"})
    assert quote["price"] == 350.2 and quote["change_pct"] == 1.25 and quote["currency"] == "HKD"
    assert quote["as_of"].endswith("+08:00")
    with pytest.raises(ValueError):
        provider.quote({"market": "sh", "stock_code": "600895"})
    monkeypatch.setattr(provider, "_get", lambda *args: {"data": {"klines": [
        "2026-12-01,100,0", "2026-12-02,-,0", "garbage", "2026-12-03,nan,0", "bad,123,0"]}})
    assert provider.fund_flow({"market": "sh", "stock_code": "600895"}) == [
        {"date": "2026-12-01", "main_net_inflow_yuan": 100.0}]
    assert number("Infinity") is None and number("-") is None


def test_remote_search_includes_hk_stocks_excludes_funds(monkeypatch):
    provider = StockSnapshotData()
    rows = [{"Code": "00700", "Name": "腾讯控股", "SecurityType": "19", "MktNum": "116"},
            {"Code": "510300", "Name": "ETF", "SecurityType": "2", "MktNum": "1"}]
    monkeypatch.setattr(provider, "_get", lambda *args: {"QuotationCodeTable": {"Data": rows}})
    assert provider.search("腾讯") == [{"stock_code": "00700", "stock_name": "腾讯控股", "market": "hk"}]


def test_failed_name_source_does_not_claim_stock_does_not_exist(factory, monkeypatch):
    provider = Provider()
    def failed(*args):
        raise RuntimeError("offline")
    monkeypatch.setattr(provider, "search", failed)
    with factory() as db:
        service = StockSnapshotService(db, provider)
        assert service.get_snapshot("未知名称")["status"] == "unavailable"
        assert service.get_snapshot("张江高科", include_news=False)["stock"]["stock_code"] == "600895"


def mcp_settings(**kwargs):
    return SimpleNamespace(MCP_API_KEY="x" * 40, MCP_HOST="127.0.0.1", MCP_PORT=8001,
                           MCP_ALLOWED_HOSTS="localhost,127.0.0.1", MCP_ALLOWED_ORIGINS="", MCP_NEWS_ENABLED=False, **kwargs)


def test_http_auth_fail_closed_and_host_origin_protection(factory):
    pytest.importorskip("mcp")
    from app.mcp_server import create_http_app
    settings = mcp_settings()
    settings.MCP_API_KEY = ""
    with pytest.raises(ValueError):
        create_http_app(settings, factory)
    settings.MCP_API_KEY = "x" * 40
    app = create_http_app(settings, factory)
    with TestClient(app, base_url="http://localhost:8001") as client:
        assert client.post("/mcp", json={}).status_code == 401
        auth = {"Authorization": "Bearer " + settings.MCP_API_KEY}
        assert client.post("/mcp", headers={**auth, "Host": "evil.example"}, json={}).status_code == 421
        assert client.post("/mcp", headers={**auth, "Origin": "https://evil.example"}, json={}).status_code == 403


def test_official_client_initialize_list_and_call(factory, monkeypatch):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from app.mcp_server import create_http_app
    monkeypatch.setattr("app.services.stock_snapshot_service.StockSnapshotData", Provider)
    settings = mcp_settings()
    app = create_http_app(settings, factory)
    async def run():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                    headers={"Authorization": "Bearer " + settings.MCP_API_KEY}) as http:
                async with streamable_http_client("http://localhost:8001/mcp", http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        initialized = await session.initialize()
                        assert initialized.serverInfo.name == "ai-stock"
                        tools = await session.list_tools()
                        assert [tool.name for tool in tools.tools] == ["get_stock_snapshot"]
                        assert tools.tools[0].annotations.readOnlyHint
                        result = await session.call_tool("get_stock_snapshot", {"query": "600895", "include_news": False})
                        assert not result.isError
                        assert result.structuredContent["quote"]["price"] == 22.13
                        invalid = await session.call_tool("get_stock_snapshot", {"query": "600895", "market": "us"})
                        assert invalid.isError
                        for _ in range(10):
                            result = await session.call_tool("get_stock_snapshot", {"query": "600895", "include_news": False})
                        assert result.structuredContent["status"] == "rate_limited"
    asyncio.run(run())


def test_stdio_entrypoint_is_protocol_clean_from_other_cwd(tmp_path):
    pytest.importorskip("mcp")
    import os
    import sys
    from pathlib import Path
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    entry = Path(__file__).resolve().parents[1] / "scripts" / "stock_mcp.py"
    async def run():
        params = StdioServerParameters(command=sys.executable, args=[str(entry)], cwd=str(tmp_path),
                     env={**os.environ, "DATABASE_URL": f"sqlite:///{tmp_path / 'no-write.db'}", "SQL_ECHO": "true"})
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                assert (await session.list_tools()).tools[0].name == "get_stock_snapshot"
                result = await session.call_tool("get_stock_snapshot", {"query": "123456", "include_news": False})
                assert result.structuredContent["status"] == "invalid_argument"
    asyncio.run(run())
    assert not (tmp_path / "no-write.db").exists()  # no startup create_all, migrations or scheduler
