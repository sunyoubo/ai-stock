from typing import Optional

from fastapi import APIRouter, Depends, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.core.permissions import require_roles
from app.services.high_risk_service import HighRiskService

router = APIRouter(tags=["high_risk"])


@router.get("/high-risk")
def get_high_risk_list(
    risk_level: Optional[str] = Query(None),
    risk_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    company_name: Optional[str] = Query(None, max_length=200),
    stock_code: Optional[str] = Query(None, max_length=20),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = HighRiskService(db)
    return service.get_list(
        risk_level=risk_level, risk_type=risk_type, status=status,
        company_name=company_name, stock_code=stock_code, page=page, page_size=page_size,
    )


@router.get("/high-risk/risk-types")
def get_high_risk_types(
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    return {"items": HighRiskService(db).get_risk_types()}


@router.get("/high-risk/{risk_id}")
def get_high_risk_detail(
    risk_id: int,
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = HighRiskService(db)
    return service.get_detail(risk_id)


@router.post("/high-risk")
def create_high_risk(
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = HighRiskService(db)
    return service.create(data)


@router.put("/high-risk/{risk_id}")
def update_high_risk(
    risk_id: int,
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = HighRiskService(db)
    return service.update(risk_id, data)
