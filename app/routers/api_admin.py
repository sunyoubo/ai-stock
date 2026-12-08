from fastapi import APIRouter, Depends, Body, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.user_service import UserService
from app.services.system_config_service import SystemConfigService
from app.services.ai_knowledge_service import AIKnowledgeService
from app.services.mcp_access_service import MCPAccessService
from pydantic import BaseModel, Field, StrictStr

router = APIRouter(tags=["admin"])


class MCPAccessUpdate(BaseModel):
    allowed_ips: list[StrictStr] = Field(max_length=100)


@router.get("/admin/system/mcp-access")
def get_mcp_access(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    return MCPAccessService(db).get_config()


@router.put("/admin/system/mcp-access")
def update_mcp_access(data: MCPAccessUpdate, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return MCPAccessService(db).save_config(data.allowed_ips, user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _require_admin(user):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="权限不足")


@router.get("/admin/users")
def get_users(
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    _require_admin(user)
    service = UserService(db)
    return service.get_all_users()


@router.put("/admin/users/{user_id}/role")
def update_user_role(
    user_id: int,
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    _require_admin(user)
    service = UserService(db)
    return service.update_role(user_id, data.get("role_code"))


@router.put("/admin/users/{user_id}/status")
def update_user_status(
    user_id: int,
    data: dict = Body(...),
    user: dict = Depends(require_auth),
    db: Session = Depends(get_db),
):
    _require_admin(user)
    service = UserService(db)
    return service.update_status(user_id, data.get("status"))


@router.put("/users/me/password")
def change_my_password(data: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    new_password = data.get("new_password") or ""
    if new_password != (data.get("confirm_password") or ""):
        raise HTTPException(status_code=400, detail="两次输入的新密码不一致")
    try:
        return UserService(db).change_password(user["id"], data.get("current_password"), new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/admin/users/{user_id}/reset-password")
def reset_user_password(user_id: int, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return UserService(db).reset_password(user_id, user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/admin/users/{user_id}/note")
def update_user_note(user_id: int, data: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    return UserService(db).update_admin_note(user_id, data.get("note"))


@router.get("/admin/system-config/ai")
@router.get("/admin/ai/config")
def get_ai_config(user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    return SystemConfigService(db).get_ai_config()


@router.put("/admin/system-config/ai")
@router.put("/admin/ai/config")
def update_ai_config(data: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return SystemConfigService(db).save_ai_config(data, user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/admin/ai/knowledge")
def get_ai_knowledge(source_type: str = None, scope: str = None, page: int = 1, page_size: int = 20,
                     user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    return AIKnowledgeService(db).get_list(source_type, scope, page, min(max(page_size, 1), 100))


@router.post("/admin/ai/knowledge")
def create_ai_knowledge(data: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return AIKnowledgeService(db).create_manual(data, user["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/admin/ai/knowledge/{knowledge_id}")
def update_ai_knowledge(knowledge_id: int, data: dict = Body(...), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return AIKnowledgeService(db).update(knowledge_id, data)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/admin/ai/knowledge/{knowledge_id}")
def delete_ai_knowledge(knowledge_id: int, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    _require_admin(user)
    try:
        return AIKnowledgeService(db).remove(knowledge_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
