from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.ipo_service import IPOService

router = APIRouter(tags=["ipo"])


@router.post("/ipo/manual")
def add_manual_ipo(payload: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    from app.services.ipo_tracking_ai_service import IPOTrackingAIService
    try:
        row = IPOTrackingAIService(db).add_manual(payload.get("company_name"))
        return IPOService(db).get_ipo_detail(row.id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/ipo")
def get_ipo_list(
    stage: Optional[str] = Query(None),
    exchange: Optional[str] = Query(None),
    listing_board: Optional[str] = Query(None),
    company_name: Optional[str] = Query(None, max_length=200),
    sort_by: Optional[str] = Query(None, pattern="^(planned_raise)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = IPOService(db)
    return service.get_ipo_list(
        stage=stage,
        exchange=exchange,
        listing_board=listing_board,
        company_name=company_name,
        page=page,
        page_size=page_size,
        user_id=user["id"],
        sort_by=sort_by,
    )


@router.get("/ipo/{ipo_id}")
def get_ipo_detail(
    ipo_id: int,
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = IPOService(db)
    return service.get_ipo_detail(ipo_id)


@router.get("/ipo/{ipo_id}/beneficiaries")
def get_ipo_beneficiaries(
    ipo_id: int,
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = IPOService(db)
    return service.get_beneficiaries(ipo_id)


@router.put("/ipo/{ipo_id}/pin")
def set_ipo_pin(ipo_id: int, payload: dict = Body(...), user: dict = Depends(require_auth),
                db: Session = Depends(get_db)):
    try:
        return IPOService(db).set_pin(user["id"], ipo_id, bool(payload.get("pinned")))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/ipo/{ipo_id}/beneficiaries/ai-analyze")
def analyze_ipo_beneficiaries(ipo_id: int, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    from app.services.ipo_beneficiary_ai_service import IPOBeneficiaryAIService
    try:
        # 异步：立即返回 pending，联网分析在后台线程执行，前端不阻塞。
        return IPOBeneficiaryAIService(db).analyze_async(ipo_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
