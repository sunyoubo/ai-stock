from typing import Optional

from fastapi import APIRouter, Depends, Query, Body, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.event_service import EventService

router = APIRouter(tags=["events"])


@router.get("/events")
def get_event_list(
    category: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    type: Optional[str] = Query(None, description="cycle=周期事件 / market=市场事件"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    return service.get_list(category=category, keyword=keyword, type=type, page=page, page_size=page_size)


@router.post("/events/market")
def create_market_event(
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    """创建一条市场事件并让 AI 联网补全影响分析（标题/详情 → 影响行业/公司 + 市场方向）。"""
    service = EventService(db)
    try:
        return service.create_market_event(
            title=data.get("title"),
            description=data.get("description"),
            user_id=user["id"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/events/{event_id}")
def get_event_detail(
    event_id: int,
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    return service.get_detail(event_id)


@router.get("/events/{event_id}/similar")
def get_similar_events(
    event_id: int,
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    return service.get_similar_events(event_id)


@router.post("/events/{event_id}/ai-analyze")
def analyze_event(
    event_id: int,
    data: dict = Body(default={}),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    try:
        return service.ai_analyze(event_id, instruction=data.get("instruction"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/events")
def create_event(
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    return service.create(data, user_id=user["id"])
