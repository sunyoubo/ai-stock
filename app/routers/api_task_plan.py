from datetime import date

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.task_plan_service import TaskPlanService

router = APIRouter(tags=["task_plans"])


def _require_admin(user):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="权限不足")


def _execute(action):
    try:
        return action()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/task-plans")
def get_task_plans(status: str = Query(None), priority: str = Query(None),
                   page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                   user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    return _execute(lambda: TaskPlanService(db).get_list(
        status=status, priority=priority, page=page, page_size=page_size
    ))


@router.post("/task-plans")
def create_task_plan(data: dict = Body(...), user: dict = Depends(require_auth),
                     db: Session = Depends(get_db)):
    _require_admin(user)
    return _execute(lambda: TaskPlanService(db).create(
        title=data.get("title"),
        description=data.get("description"),
        status=data.get("status", "todo"),
        priority=data.get("priority", "medium"),
        due_date=data.get("due_date"),
        created_by=user["id"],
    ))


@router.put("/task-plans/{task_id}")
def update_task_plan(task_id: int, data: dict = Body(...), user: dict = Depends(require_auth),
                     db: Session = Depends(get_db)):
    _require_admin(user)
    return _execute(lambda: TaskPlanService(db).update(
        task_id, data, updated_by=user["id"]
    ))


@router.delete("/task-plans/{task_id}")
def delete_task_plan(task_id: int, user: dict = Depends(require_auth),
                     db: Session = Depends(get_db)):
    _require_admin(user)
    return _execute(lambda: TaskPlanService(db).delete(task_id))
