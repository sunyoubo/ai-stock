from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import hash_password, verify_password
from app.models.base import Base
from app.models.user import Role, User, UserRole
from app.services.auth_service import authenticate_local_user, register_mobile_user
from app.services.auth_service import FeishuAuthService
from app.services import auth_service
from app.services.role_quota_service import company_watch_limit, is_admin
from app.services.user_service import UserService


def test_feishu_authorize_url_encodes_exact_redirect_uri(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    monkeypatch.setattr(auth_service.settings, "FEISHU_APP_ID", "cli_test")
    monkeypatch.setattr(auth_service.settings, "FEISHU_APP_SECRET", "secret")
    monkeypatch.setattr(
        auth_service.settings,
        "FEISHU_REDIRECT_URI",
        "https://stock.example.com/auth/feishu/callback?source=web",
    )

    query = parse_qs(urlsplit(FeishuAuthService.get_authorize_url()).query)

    assert query["redirect_uri"] == ["https://stock.example.com/auth/feishu/callback?source=web"]
    assert query["app_id"] == ["cli_test"]


def test_feishu_login_is_hidden_when_configuration_is_incomplete(monkeypatch):
    monkeypatch.setattr(auth_service.settings, "FEISHU_APP_ID", "cli_test")
    monkeypatch.setattr(auth_service.settings, "FEISHU_APP_SECRET", "")
    monkeypatch.setattr(auth_service.settings, "FEISHU_REDIRECT_URI", "https://stock.example.com/auth/feishu/callback")

    assert FeishuAuthService.get_authorize_url() == ""


def test_x_cloak_is_defined_before_alpine_initializes():
    from pathlib import Path

    base = Path("app/templates/base.html").read_text(encoding="utf-8")
    navbar = Path("app/templates/components/navbar.html").read_text(encoding="utf-8")

    assert "[x-cloak] { display: none !important; }" in base
    assert 'x-show="passwordOpen" x-cloak' in navbar
    assert 'x-show="open" x-cloak' in navbar


def test_role_quotas_and_index_management():
    assert company_watch_limit(["user"]) == 1
    assert company_watch_limit(["vip"]) == 5
    assert company_watch_limit(["admin"]) is None
    assert company_watch_limit(["guest"]) == 0
    assert is_admin(["admin"])
    assert not is_admin(["vip"])


def test_change_and_admin_reset_password(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'password.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add_all([
        User(id=1, username="admin-test", name="管理员", status="active", password_hash=hash_password("old-pass")),
        User(id=2, username="user-test", name="普通用户", status="active", password_hash=hash_password("user-pass")),
    ])
    db.commit()
    try:
        service = UserService(db)
        service.change_password(1, "old-pass", "new-pass")
        assert verify_password("new-pass", db.get(User, 1).password_hash)
        service.reset_password(2, operator_id=1)
        assert verify_password("123456", db.get(User, 2).password_hash)
    finally:
        db.close()
        engine.dispose()


def test_mobile_registration_assigns_only_normal_user_role(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'registration.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add_all([Role(code="user", name="普通用户"), Role(code="admin", name="管理员")])
    db.commit()
    try:
        result = register_mobile_user(db, "13800138000", "secure-pass")
        user = db.query(User).filter_by(mobile="13800138000").one()
        assert result["user"]["roles"] == ["user"]
        assert user.username == "13800138000"
        assert [item.role.code for item in db.query(UserRole).filter_by(user_id=user.id).all()] == ["user"]
        assert authenticate_local_user(db, "13800138000", "secure-pass") is not None
        try:
            register_mobile_user(db, "13800138000", "another-pass")
            assert False, "重复手机号应被拒绝"
        except ValueError as exc:
            assert "已注册" in str(exc)
    finally:
        db.close(); engine.dispose()
