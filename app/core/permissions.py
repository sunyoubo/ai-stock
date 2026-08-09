from functools import wraps
from typing import List

from fastapi import HTTPException, Request, status


def get_current_user_from_request(request: Request) -> dict:
    user = getattr(request.state, "user", None)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    return user


def require_roles(*allowed_roles: str):
    """Dependency factory for role-based access control."""
    def dependency(request: Request):
        user = get_current_user_from_request(request)
        user_roles = user.get("roles", [])
        if "admin" in user_roles:
            return user
        if not any(role in user_roles for role in allowed_roles):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="权限不足")
        return user
    return dependency


def require_login(request: Request):
    return get_current_user_from_request(request)
