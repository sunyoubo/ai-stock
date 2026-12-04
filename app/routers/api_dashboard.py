from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.dashboard_service import DashboardService

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def get_dashboard_summary(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    service = DashboardService(db)
    return service.get_summary(user_id=user.get("id"))
