from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, StrictBool

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.scheduled_task_service import ScheduledTaskService

router = APIRouter(tags=["scheduled_tasks"])


class TaskEnabledUpdate(BaseModel):
    enabled: StrictBool


@router.get("/scheduled-tasks")
def get_scheduled_tasks(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="权限不足")
    return ScheduledTaskService(db).get_tasks()


@router.put("/scheduled-tasks/{job_id}/enabled")
def set_task_enabled(job_id: str, data: TaskEnabledUpdate,
                     user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="权限不足")
    try:
        return ScheduledTaskService(db).set_enabled(job_id, data.enabled)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="定时任务不存在") from exc
