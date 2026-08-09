from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.scheduled_task_service import ScheduledTaskService

router = APIRouter(tags=["scheduled_tasks"])


@router.get("/scheduled-tasks")
def get_scheduled_tasks(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="权限不足")
    return ScheduledTaskService(db).get_tasks()
