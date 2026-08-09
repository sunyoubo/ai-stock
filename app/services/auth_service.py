import logging
import re
from typing import Optional, Dict
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User, Role, UserRole

logger = logging.getLogger(__name__)
settings = get_settings()

FEISHU_AUTH_URL = "https://open.feishu.cn/open-apis/authen/v1/authorize"
FEISHU_TOKEN_URL = "https://open.feishu.cn/open-apis/authen/v1/oidc/access_token"
FEISHU_USER_INFO_URL = "https://open.feishu.cn/open-apis/authen/v1/user_info"
FEISHU_APP_TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/app_access_token/internal"


class FeishuAuthService:
    def __init__(self, db: Session):
        self.db = db
        self._app_access_token: Optional[str] = None

    @staticmethod
    def get_authorize_url() -> str:
        if not settings.FEISHU_APP_ID or not settings.FEISHU_APP_SECRET or not settings.FEISHU_REDIRECT_URI:
            return ""
        params = urlencode({
            "app_id": settings.FEISHU_APP_ID,
            "redirect_uri": settings.FEISHU_REDIRECT_URI.strip(),
            "response_type": "code",
            "state": "stock_analysis",
        })
        return f"{FEISHU_AUTH_URL}?{params}"

    def _get_app_access_token(self) -> Optional[str]:
        try:
            resp = httpx.post(FEISHU_APP_TOKEN_URL, json={
                "app_id": settings.FEISHU_APP_ID,
                "app_secret": settings.FEISHU_APP_SECRET,
            }, timeout=10)
            data = resp.json()
            if data.get("code") == 0:
                return data.get("app_access_token")
            logger.error(f"Failed to get app_access_token: {data}")
        except Exception as e:
            logger.exception(f"Feishu app token error: {e}")
        return None

    def _exchange_code(self, code: str) -> Optional[str]:
        app_token = self._get_app_access_token()
        if not app_token:
            return None
        try:
            resp = httpx.post(
                FEISHU_TOKEN_URL,
                json={"grant_type": "authorization_code", "code": code},
                headers={"Authorization": f"Bearer {app_token}"},
                timeout=10,
            )
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data", {}).get("access_token")
            logger.error(f"Code exchange failed: {data}")
        except Exception as e:
            logger.exception(f"Feishu code exchange error: {e}")
        return None

    def _get_user_info(self, user_access_token: str) -> Optional[dict]:
        try:
            resp = httpx.get(
                FEISHU_USER_INFO_URL,
                headers={"Authorization": f"Bearer {user_access_token}"},
                timeout=10,
            )
            data = resp.json()
            if data.get("code") == 0:
                return data.get("data")
            logger.error(f"Get user info failed: {data}")
        except Exception as e:
            logger.exception(f"Feishu user info error: {e}")
        return None

    def _upsert_user(self, info: dict) -> User:
        open_id = info.get("open_id")
        user = self.db.query(User).filter(User.feishu_user_id == open_id).first()
        if not user:
            user = User(
                feishu_user_id=open_id,
                feishu_union_id=info.get("union_id"),
                name=info.get("name", "未知用户"),
                email=info.get("email"),
                avatar_url=info.get("avatar_url"),
                status="active",
            )
            self.db.add(user)
            self.db.flush()
            # Assign default role
            default_role = self.db.query(Role).filter(Role.code == "user").first()
            if default_role:
                self.db.add(UserRole(user_id=user.id, role_id=default_role.id))
            self.db.commit()
            self.db.refresh(user)
        else:
            user.name = info.get("name", user.name)
            user.email = info.get("email", user.email)
            user.avatar_url = info.get("avatar_url", user.avatar_url)
            user.last_login_at = datetime.now(timezone.utc)
            self.db.commit()
        return user

    def login_with_code(self, code: str) -> Optional[Dict]:
        user_access_token = self._exchange_code(code)
        if not user_access_token:
            return None
        info = self._get_user_info(user_access_token)
        if not info:
            return None
        user = self._upsert_user(info)
        roles = [ur.role.code for ur in user.roles]
        token = create_access_token({
            "user_id": user.id,
            "name": user.name,
            "roles": roles,
        })
        return {"token": token, "user": {"id": user.id, "name": user.name, "roles": roles}}


def authenticate_local_user(db: Session, username: str, password: str) -> Optional[Dict]:
    """Authenticate with local username/password (for development/admin)."""
    account = str(username or "").strip()
    user = db.query(User).filter(or_(User.username == account, User.mobile == account)).first()
    if not user or not user.password_hash:
        return None
    if not verify_password(password, user.password_hash):
        return None
    if user.status != "active":
        return None

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    roles = [ur.role.code for ur in user.roles]
    token = create_access_token({
        "user_id": user.id,
        "name": user.name,
        "roles": roles,
    })
    return {"token": token, "user": {"id": user.id, "name": user.name, "roles": roles}}


def register_mobile_user(db: Session, mobile: str, password: str) -> Dict:
    """手机号注册；当前不校验短信，角色只能由服务端固定为普通用户。"""
    normalized_mobile = str(mobile or "").strip()
    if not re.fullmatch(r"1[3-9]\d{9}", normalized_mobile):
        raise ValueError("请输入有效的11位中国大陆手机号")
    password_value = str(password or "")
    if len(password_value) < 6 or len(password_value) > 128:
        raise ValueError("密码长度必须为6–128位")
    if db.query(User.id).filter(or_(User.mobile == normalized_mobile, User.username == normalized_mobile)).first():
        raise ValueError("该手机号已注册，请直接登录")
    role = db.query(Role).filter(Role.code == "user").first()
    if not role:
        raise ValueError("普通用户角色尚未初始化，请联系管理员")
    user = User(
        mobile=normalized_mobile, username=normalized_mobile,
        password_hash=hash_password(password_value), name=normalized_mobile,
        status="active",
    )
    try:
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=role.id))
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("该手机号已注册，请直接登录") from exc
    token = create_access_token({"user_id": user.id, "name": user.name, "roles": ["user"]})
    return {"token": token, "user": {"id": user.id, "name": user.name, "roles": ["user"]}}
