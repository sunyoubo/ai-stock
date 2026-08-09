import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Request, Depends, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.services.auth_service import FeishuAuthService, authenticate_local_user, register_mobile_user

router = APIRouter(tags=["auth"])
settings = get_settings()


def _set_login_cookie(response, token):
    response.set_cookie(
        key="access_token", value=token, httponly=True,
        secure=settings.APP_ENV == "production", max_age=settings.JWT_EXPIRE_HOURS * 3600,
        samesite="lax",
    )


@router.get("/login")
async def login_page(request: Request):
    user = getattr(request.state, "user", None)
    if user:
        return RedirectResponse(url="/dashboard", status_code=302)
    templates = request.app.state.templates
    feishu_auth_url = FeishuAuthService.get_authorize_url()
    return templates.TemplateResponse(request, "auth/login.html", {
        "feishu_auth_url": feishu_auth_url,
    })


@router.get("/auth/feishu/callback")
async def feishu_callback(request: Request, code: str = "", state: str = "", db: Session = Depends(get_db)):
    if not code:
        return RedirectResponse(url="/login?error=no_code", status_code=302)

    service = FeishuAuthService(db)
    result = service.login_with_code(code)
    if not result:
        return RedirectResponse(url="/login?error=auth_failed", status_code=302)

    response = RedirectResponse(url="/dashboard", status_code=302)
    _set_login_cookie(response, result["token"])
    return response


@router.post("/auth/login")
async def local_login(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    username = form.get("username", "")
    password = form.get("password", "")

    result = authenticate_local_user(db, username, password)
    if not result:
        templates = request.app.state.templates
        return templates.TemplateResponse(request, "auth/login.html", {
            "error": "用户名或密码错误",
            "feishu_auth_url": FeishuAuthService.get_authorize_url(),
        })

    response = RedirectResponse(url="/dashboard", status_code=302)
    _set_login_cookie(response, result["token"])
    return response


@router.get("/register")
async def register_page(request: Request):
    if getattr(request.state, "user", None):
        return RedirectResponse(url="/dashboard", status_code=302)
    return request.app.state.templates.TemplateResponse(request, "auth/register.html", {})


@router.post("/auth/register")
async def register(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    mobile = str(form.get("mobile", "")).strip()
    try:
        result = register_mobile_user(db, mobile, str(form.get("password", "")))
    except ValueError as exc:
        return request.app.state.templates.TemplateResponse(
            request, "auth/register.html", {"error": str(exc), "mobile": mobile}, status_code=400,
        )
    response = RedirectResponse(url="/dashboard", status_code=303)
    _set_login_cookie(response, result["token"])
    return response


@router.get("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("access_token")
    return response
