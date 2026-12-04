from typing import Optional, List

from sqlalchemy.orm import Session

from app.models.user import User, Role, UserRole
from app.core.security import hash_password, verify_password
from app.core.timezone import format_shanghai


class UserService:
    def __init__(self, db: Session):
        self.db = db

    def get_all_users(self) -> dict:
        users = self.db.query(User).order_by(User.created_at.desc()).all()
        return {
            "users": [
                {
                    "id": u.id,
                    "name": u.name,
                    "email": u.email,
                    "username": u.username,
                    "mobile": u.mobile,
                    "department": u.department,
                    "status": u.status,
                    "roles": [ur.role.code for ur in u.roles],
                    "last_login_at": format_shanghai(u.last_login_at),
                    "created_at": format_shanghai(u.created_at),
                    "admin_note": u.admin_note,
                }
                for u in users
            ]
        }

    def update_role(self, user_id: int, role_code: str) -> dict:
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            return {"detail": "用户不存在"}
        role = self.db.query(Role).filter(Role.code == role_code).first()
        if not role:
            return {"detail": "角色不存在"}

        # Remove existing roles and set new one
        self.db.query(UserRole).filter(UserRole.user_id == user_id).delete()
        self.db.add(UserRole(user_id=user_id, role_id=role.id))
        self.db.commit()
        return {"detail": "角色更新成功"}

    def update_status(self, user_id: int, status: str) -> dict:
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            return {"detail": "用户不存在"}
        if status not in ("active", "disabled"):
            return {"detail": "无效的状态"}
        user.status = status
        self.db.commit()
        return {"detail": "状态更新成功"}

    def change_password(self, user_id, current_password, new_password):
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user or user.status != "active":
            raise ValueError("用户不存在或已停用")
        if user.password_hash and not verify_password(current_password or "", user.password_hash):
            raise ValueError("当前密码错误")
        self._validate_password(new_password)
        user.password_hash = hash_password(new_password)
        self.db.commit()
        return {"detail": "密码修改成功，请妥善保管新密码"}

    def reset_password(self, user_id, operator_id):
        if user_id == operator_id:
            raise ValueError("请通过修改密码功能修改自己的密码")
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            raise ValueError("用户不存在")
        user.password_hash = hash_password("123456")
        self.db.commit()
        return {"detail": "密码已重置为 123456"}

    def update_admin_note(self, user_id: int, note: Optional[str] = None) -> dict:
        user = self.db.query(User).filter(User.id == user_id).first()
        if not user:
            return {"detail": "用户不存在"}
        user.admin_note = (note or "").strip() or None
        self.db.commit()
        return {"detail": "备注已更新"}

    @staticmethod
    def _validate_password(password):
        value = str(password or "")
        if len(value) < 6 or len(value) > 128:
            raise ValueError("新密码长度必须为 6–128 位")
