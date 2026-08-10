from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.company_analysis_service import CompanyAnalysisService
from app.services.role_quota_service import company_watch_limit

router = APIRouter(tags=["company_analysis"])


def _execute(action):
    """将业务校验失败转换为明确的 400 响应，避免暴露内部异常。"""
    try:
        return action()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/companies")
def get_companies(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                  market_type: str = Query(None),
                  user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    return _execute(lambda: CompanyAnalysisService(db).get_list(
        user["id"], page, page_size, market_type=market_type
    ))


@router.post("/companies/ai-upsert")
def ai_upsert_company(data: dict = Body(...), user: dict = Depends(require_auth),
                      db: Session = Depends(get_db)):
    service = CompanyAnalysisService(db)
    return _execute(lambda: service.ai_upsert(
        user["id"], data.get("company_name"), data.get("personal_note"),
        watch_limit=company_watch_limit(user.get("roles")),
        requested_market_type=data.get("market_type"),
    ))


@router.post("/companies/{company_id}/ai-refresh")
def ai_refresh_company(company_id: int, data: dict = Body(default={}),
                       user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    return _execute(lambda: CompanyAnalysisService(db).refresh(
        user["id"], company_id, mode=data.get("mode", "all"), fields=data.get("fields"),
        instruction=data.get("instruction"),
    ))


@router.put("/companies/{company_id}/note")
def update_company_note(company_id: int, data: dict = Body(...), user: dict = Depends(require_auth),
                        db: Session = Depends(get_db)):
    return _execute(lambda: CompanyAnalysisService(db).update_note(user["id"], company_id, data.get("personal_note")))


@router.delete("/companies/{company_id}/watch")
def remove_company_watch(company_id: int, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    return _execute(lambda: CompanyAnalysisService(db).remove_watch(user["id"], company_id))
