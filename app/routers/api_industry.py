from typing import Optional

from fastapi import APIRouter, Body, Depends, Query, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.industry_service import IndustryService
from app.services.industry_ai_service import IndustryAIService

router = APIRouter(tags=["industries"])


def _require_admin(user):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="只有管理员可以调整或重新分析行业 TOP5")


@router.get("/industries")
def get_industries(
    date: Optional[str] = Query(None),
    category: Optional[str] = Query(None, pattern="^(theme|shenwan)$"),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = IndustryService(db)
    return service.get_industries(date=date, category=category)


@router.get("/industries/{code}/top3")
def get_industry_top3(
    code: str,
    date: Optional[str] = Query(None),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = IndustryService(db)
    return service.get_top3(code, date=date)


@router.get("/industries/{code}/ai-analysis")
def get_industry_ai_analysis(code: str, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    try:
        return IndustryAIService(db).get_latest(code)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/industries/{code}/ai-analysis")
def run_industry_ai_analysis(code: str, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return IndustryAIService(db).analyze(code)
    except ValueError as exc:
        message = str(exc)
        status = 404 if message == "行业不存在" else 422
        raise HTTPException(status_code=status, detail=message) from exc


@router.put("/industries/{code}/ai-analysis")
def update_industry_ai_analysis(code: str, data: dict = Body(...), user: dict = Depends(require_auth),
                                db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return IndustryAIService(db).update_latest(code, data.get("items"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/industries/{code}/ai-analysis/{analysis_id}/reanalyze")
def reanalyze_industry_company(code: str, analysis_id: int, user: dict = Depends(require_auth),
                               db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return IndustryAIService(db).analyze_company(code, analysis_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
