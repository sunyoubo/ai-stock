from typing import Optional

from fastapi import APIRouter, Depends, Query, Body
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.event_service import EventService

router = APIRouter(tags=["events"])


@router.get("/events")
def get_event_list(
    category: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    return service.get_list(category=category, keyword=keyword, page=page, page_size=page_size)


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


@router.post("/events")
def create_event(
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    service = EventService(db)
    return service.create(data, user_id=user["id"])
