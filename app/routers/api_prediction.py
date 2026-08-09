from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.prediction_service import PredictionService
from app.services.role_quota_service import is_admin

router = APIRouter(tags=["predictions"])


@router.get("/predictions")
def get_predictions(
    direction: Optional[str] = Query(None), confidence: Optional[str] = Query(None),
    date: Optional[str] = Query(None), company_name: Optional[str] = Query(None, max_length=200),
    correctness: Optional[str] = Query(None), page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100), user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    try:
        return PredictionService(db).get_predictions(
            direction=direction, confidence=confidence, date=date, company_name=company_name,
            correctness=correctness, page=page, page_size=page_size
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/index-predictions")
def get_index_predictions(
    date: Optional[str] = Query(None), index_id: Optional[int] = Query(None, ge=1),
    correctness: Optional[str] = Query(None), page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100), user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    try:
        return PredictionService(db).get_index_predictions(
            date=date, index_id=index_id, correctness=correctness, page=page, page_size=page_size
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/prediction-indices")
def get_prediction_indices(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    return {"items": PredictionService(db).get_indices()}


@router.post("/prediction-indices")
def add_prediction_index(
    data: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db),
):
    if not is_admin(user.get("roles")):
        raise HTTPException(status_code=403, detail="普通用户和 VIP 用户仅可查看指数预测")
    try:
        return PredictionService(db).add_index(data.get("index_code"), data.get("index_name"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/prediction-indices/{index_id}")
def remove_prediction_index(
    index_id: int, user: dict = Depends(require_auth), db: Session = Depends(get_db),
):
    if not is_admin(user.get("roles")):
        raise HTTPException(status_code=403, detail="普通用户和 VIP 用户仅可查看指数预测")
    try:
        return PredictionService(db).remove_index(index_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/predictions/accuracy/stats")
def get_accuracy_stats(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    return PredictionService(db).get_accuracy_stats()


@router.get("/predictions/{stock_code}")
def get_prediction_detail(
    stock_code: str, user: dict = Depends(require_auth), db: Session = Depends(get_db),
):
    return PredictionService(db).get_prediction_detail(stock_code)
