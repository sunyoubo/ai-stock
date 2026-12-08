import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.base import Base
from app.models.company_analysis import SystemConfig
from app.models.user import User, Role, UserRole
from app.routers.api_admin import router
from app.routers.pages import router as pages_router
from app.services.mcp_access_service import MCPAccessService, CONFIG_KEY, client_ip, matches_ip, normalize_rules


@pytest.fixture
def access_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'access.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add_all([Role(id=1, code="admin", name="管理员"), Role(id=2, code="user", name="普通用户")])
        db.add_all([User(id=1, name="admin", status="active"), User(id=2, name="user", status="active")])
        db.flush()
        db.add_all([UserRole(user_id=1, role_id=1), UserRole(user_id=2, role_id=2)])
        db.commit()
    yield factory
    engine.dispose()


def test_rules_validation_and_ip_matching():
    assert normalize_rules([" 203.0.113.1 ", "203.0.113.1", "2001:0db8::1", "198.51.100.2/24"]) == [
        "203.0.113.1", "2001:db8::1", "198.51.100.0/24"]
    assert matches_ip("::ffff:203.0.113.1", ["203.0.113.1"])
    assert matches_ip("2001:db8::2", ["2001:db8::/32"])
    assert matches_ip("198.51.100.20", ["198.51.100.0/24"])
    assert not matches_ip("198.51.101.20", ["198.51.100.0/24"])
    assert matches_ip(None, [])  # Explicit empty policy permits all.
    assert not matches_ip(None, ["127.0.0.1"])
    for values in ([""], ["example.com"], ["1.2.3.4:8080"], ["*"], ["1.2.3.4/33"],
                   ["fe80::1%en0"], [1], "[]", ["1.2.3.4"] * 101):
        with pytest.raises(ValueError):
            normalize_rules(values)


def test_source_header_only_from_immediate_trusted_proxy():
    trusted = ["127.0.0.1/32", "::1/128"]
    scope = {"client": ("198.51.100.2", 1000), "headers": [(b"x-real-ip", b"203.0.113.1"),
             (b"x-forwarded-for", b"203.0.113.1")]}
    assert client_ip(scope, trusted) == "198.51.100.2"
    scope["client"] = ("127.0.0.1", 1000)
    assert client_ip(scope, trusted) == "203.0.113.1"
    scope["headers"] = [(b"x-forwarded-for", b"203.0.113.1")]
    assert client_ip(scope, trusted) is None
    scope["headers"] = [(b"x-real-ip", b"203.0.113.1, 198.51.100.2")]
    assert client_ip(scope, trusted) is None
    scope["headers"] = [(b"x-real-ip", b"203.0.113.1"), (b"x-real-ip", b"198.51.100.2")]
    assert client_ip(scope, trusted) is None
    assert client_ip(scope, []) == "127.0.0.1"  # Direct mode explicitly disables trusted proxies.


def test_settings_persist_update_in_place_and_do_not_overwrite_on_error(access_db):
    with access_db() as db:
        service = MCPAccessService(db)
        assert service.get_config() == {"allowed_ips": [], "allow_all": True}
        service.save_config(["203.0.113.1"], 1)
        with pytest.raises(ValueError):
            service.save_config(["bad"], 1)
        assert service.get_config()["allowed_ips"] == ["203.0.113.1"]
        service.save_config([], 1)
        assert service.get_config()["allow_all"]
        record = db.query(SystemConfig).filter_by(config_key=CONFIG_KEY).one()
        assert record.updated_by == 1 and record.config_value == "[]" and record.encrypted == "false"


def test_admin_api_and_page_require_current_active_admin(access_db):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.include_router(pages_router)
    app.state.templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "app/templates"))
    def get_test_db():
        with access_db() as db:
            yield db
    app.dependency_overrides[get_db] = get_test_db
    path = "/api/v1/admin/system/mcp-access"
    admin = {"Authorization": "Bearer " + create_access_token({"user_id": 1})}
    # Claiming admin in JWT must not elevate a normal user.
    ordinary = {"Authorization": "Bearer " + create_access_token({"user_id": 2, "roles": ["admin"]})}
    with TestClient(app) as client:
        for method in ("get", "put"):
            kwargs = {"json": {"allowed_ips": []}} if method == "put" else {}
            assert getattr(client, method)(path, **kwargs).status_code == 401
            assert getattr(client, method)(path, headers=ordinary, **kwargs).status_code == 403
        assert client.get("/admin/system/mcp", follow_redirects=False).headers["location"] == "/login"
        assert client.get("/admin/system/mcp", headers=ordinary, follow_redirects=False).headers["location"] == "/dashboard"
        page = client.get("/admin/system/mcp", headers=admin)
        assert page.status_code == 200 and 'id="mcp-allowed-ips"' in page.text and "MCP 访问配置" in page.text
        assert client.get(path, headers=admin).json()["allow_all"]
        response = client.put(path, headers=admin, json={"allowed_ips": ["203.0.113.1", "2001:db8::/32"]})
        assert response.status_code == 200 and not response.json()["allow_all"]
        for payload in ({}, {"allowed_ips": None}, {"allowed_ips": [123]}, {"allowed_ips": ["bad"]}):
            assert client.put(path, headers=admin, json=payload).status_code == 422
        with access_db() as db:
            user = db.get(User, 1)
            user.status = "disabled"
            db.commit()
        assert client.put(path, headers=admin, json={"allowed_ips": []}).status_code == 401
        assert client.get("/admin/system/mcp", headers=admin, follow_redirects=False).headers["location"] == "/login"


def test_mcp_requests_reload_policy_and_reject_spoofed_proxy_headers(access_db):
    pytest.importorskip("mcp")
    from app.mcp_server import create_http_app
    from types import SimpleNamespace
    import asyncio
    settings = SimpleNamespace(MCP_API_KEY="k" * 40, MCP_HOST="127.0.0.1", MCP_PORT=8001,
        MCP_ALLOWED_HOSTS="localhost", MCP_ALLOWED_ORIGINS="", MCP_NEWS_ENABLED=False)
    app = create_http_app(settings, access_db)
    async def check():
        async with app.router.lifespan_context(app):
            auth = {"Authorization": "Bearer " + settings.MCP_API_KEY,
                    "Accept": "application/json, text/event-stream"}
            init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 9000)),
                    base_url="http://localhost:8001") as client:
                assert (await client.post("/mcp", headers=auth, json=init)).status_code == 200
                with access_db() as db:
                    MCPAccessService(db).save_config(["203.0.113.1"], 1)
                assert (await client.post("/mcp", headers=auth, json=init)).status_code == 403
                assert (await client.post("/mcp", headers={**auth, "X-Real-IP": "203.0.113.1"}, json=init)).status_code == 200
                assert (await client.post("/mcp", headers={**auth, "X-Real-IP": "203.0.113.2", "X-Forwarded-For": "203.0.113.1"}, json=init)).status_code == 403
                with access_db() as db:
                    MCPAccessService(db).save_config([], 1)
                assert (await client.post("/mcp", headers=auth, json=init)).status_code == 200
                with access_db() as db:
                    db.query(SystemConfig).filter_by(config_key=CONFIG_KEY).one().config_value = "corrupted"
                    db.commit()
                assert (await client.post("/mcp", headers=auth, json=init)).status_code == 503
                assert (await client.post("/mcp", json=init)).status_code == 401
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("198.51.100.2", 1)),
                    base_url="http://localhost:8001") as direct:
                with access_db() as db:
                    MCPAccessService(db).save_config(["203.0.113.1"], 1)
                assert (await direct.post("/mcp", headers={**auth, "X-Real-IP": "203.0.113.1"}, json=init)).status_code == 403
    asyncio.run(check())
