from fastapi import APIRouter, Request, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import get_current_user

router = APIRouter(tags=["pages"])


def _render(request: Request, template: str, context: dict = None):
    """Helper to render template with common context."""
    user = getattr(request.state, "user", None)
    ctx = {"user": user}
    if context:
        ctx.update(context)
    return request.app.state.templates.TemplateResponse(request, template, ctx)


def _require_login(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    return None


@router.get("/")
async def index(request: Request):
    return RedirectResponse(url="/dashboard", status_code=302)


@router.get("/dashboard")
async def dashboard(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "dashboard/index.html")


@router.get("/prediction")
async def prediction_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return RedirectResponse(url="/prediction/stocks", status_code=302)


@router.get("/prediction/stocks")
async def stock_prediction_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "prediction/list.html")


@router.get("/prediction/indices")
async def index_prediction_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "prediction/index_list.html")


@router.get("/prediction/{stock_code}")
async def prediction_detail(request: Request, stock_code: str, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "prediction/detail.html", {"stock_code": stock_code})


@router.get("/industry")
async def industry_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "industry/list.html")


@router.get("/industry/{code}")
async def industry_detail(request: Request, code: str, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "industry/detail.html", {"industry_code": code})


@router.get("/ipo")
async def ipo_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "ipo/list.html")


@router.get("/companies")
async def company_analysis(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return RedirectResponse(url="/companies/listed", status_code=302)


@router.get("/funds")
async def fund_analysis(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "fund/list.html")


@router.get("/funds/stocks")
async def fund_stock_analysis(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "fund/stock_list.html")


@router.get("/companies/listed")
async def listed_company_analysis(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "company_analysis/list.html", {
        "company_mode": "listed", "company_page_title": "上市公司",
    })


@router.get("/companies/unlisted")
async def unlisted_company_analysis(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "company_analysis/list.html", {
        "company_mode": "unlisted", "company_page_title": "未上市公司",
    })


@router.get("/ipo/{ipo_id}")
async def ipo_detail(request: Request, ipo_id: int, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "ipo/detail.html", {"ipo_id": ipo_id})


@router.get("/high-risk")
async def high_risk_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "high_risk/list.html")


@router.get("/high-risk/{risk_id}")
async def high_risk_detail(request: Request, risk_id: int, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "high_risk/detail.html", {"risk_id": risk_id})


@router.get("/event")
async def event_list(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "event/list.html")


@router.get("/event/create")
async def event_create(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "event/create.html")


@router.get("/event/{event_id}")
async def event_detail(request: Request, event_id: int, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return _render(request, "event/detail.html", {"event_id": event_id})


@router.get("/tasks")
async def scheduled_tasks(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    return RedirectResponse(url="/admin/system/tasks", status_code=302)


@router.get("/admin/system/tasks")
async def admin_scheduled_tasks(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    user = request.state.user
    if not user or "admin" not in user.get("roles", []):
        return RedirectResponse(url="/dashboard", status_code=302)
    return _render(request, "tasks/list.html")


@router.get("/admin/users")
async def admin_users(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    user = request.state.user
    if not user or "admin" not in user.get("roles", []):
        return RedirectResponse(url="/dashboard", status_code=302)
    return _render(request, "admin/users.html")


@router.get("/admin/system-config")
async def admin_system_config(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect:
        return redirect
    user = request.state.user
    if not user or "admin" not in user.get("roles", []):
        return RedirectResponse(url="/dashboard", status_code=302)
    return RedirectResponse(url="/admin/ai/config", status_code=302)


@router.get("/admin/ai")
async def admin_ai(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect: return redirect
    if "admin" not in request.state.user.get("roles", []):
        return RedirectResponse(url="/dashboard", status_code=302)
    return RedirectResponse(url="/admin/ai/config", status_code=302)


@router.get("/admin/ai/config")
async def admin_ai_config(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect: return redirect
    if "admin" not in request.state.user.get("roles", []):
        return RedirectResponse(url="/dashboard", status_code=302)
    return _render(request, "admin/system_config.html")


@router.get("/admin/ai/knowledge")
async def admin_ai_knowledge(request: Request, db: Session = Depends(get_db)):
    redirect = _require_login(request)
    if redirect: return redirect
    if "admin" not in request.state.user.get("roles", []):
        return RedirectResponse(url="/dashboard", status_code=302)
    return _render(request, "admin/ai_knowledge.html")
