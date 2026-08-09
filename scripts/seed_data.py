"""Seed initial data: roles and admin user."""
import logging

from sqlalchemy.orm import Session

from app.models.user import User, Role, UserRole
from app.models.industry import Industry
from app.core.security import hash_password
from app.data_sources.industry_data import get_all_industries

logger = logging.getLogger(__name__)


def seed_roles_and_admin(db: Session):
    """Create default roles and admin user if not exist."""
    # Seed roles
    roles_data = [
        ("admin", "系统管理员", "全部权限"),
        ("vip", "VIP用户", "高级分析功能"),
        ("user", "普通用户", "基础查看权限"),
        ("guest", "访客", "仅查看公开内容"),
    ]
    for code, name, desc in roles_data:
        existing = db.query(Role).filter(Role.code == code).first()
        if not existing:
            db.add(Role(code=code, name=name, description=desc))
            logger.info(f"Created role: {code}")

    db.commit()

    # Seed admin user
    admin = db.query(User).filter(User.username == "admin").first()
    if not admin:
        admin = User(
            username="admin",
            password_hash=hash_password("admin123"),
            name="系统管理员",
            email="admin@stock.ai",
            status="active",
        )
        db.add(admin)
        db.flush()

        admin_role = db.query(Role).filter(Role.code == "admin").first()
        if admin_role:
            db.add(UserRole(user_id=admin.id, role_id=admin_role.id))
        db.commit()
        logger.info("Created admin user (admin/admin123)")

    # Seed demo user
    demo = db.query(User).filter(User.username == "demo").first()
    if not demo:
        demo = User(
            username="demo",
            password_hash=hash_password("demo123"),
            name="演示用户",
            email="demo@stock.ai",
            status="active",
        )
        db.add(demo)
        db.flush()
        user_role = db.query(Role).filter(Role.code == "user").first()
        if user_role:
            db.add(UserRole(user_id=demo.id, role_id=user_role.id))
        db.commit()
        logger.info("Created demo user (demo/demo123)")

    # Seed industries idempotently so newly introduced themes reach old databases.
    created = 0
    for item in get_all_industries():
        industry = db.query(Industry).filter(Industry.code == item["code"]).first()
        if not industry:
            db.add(Industry(**item))
            created += 1
    if created:
        db.commit()
        logger.info("Seeded %s new industries and themes.", created)
