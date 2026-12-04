from datetime import datetime

from sqlalchemy import Column, Integer, BigInteger, String, Text, DateTime, Enum, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import relationship

from app.models.base import Base, TimestampMixin

ID = BigInteger().with_variant(Integer, "sqlite")


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id = Column(ID, primary_key=True, autoincrement=True)
    feishu_user_id = Column(String(64), unique=True, nullable=True)
    feishu_union_id = Column(String(64), unique=True, nullable=True)
    username = Column(String(50), unique=True, nullable=True)
    mobile = Column(String(20), unique=True, nullable=True)
    password_hash = Column(String(200), nullable=True)
    name = Column(String(100), nullable=False)
    email = Column(String(200), nullable=True)
    avatar_url = Column(String(500), nullable=True)
    department = Column(String(200), nullable=True)
    status = Column(Enum("active", "disabled", name="user_status"), default="active", nullable=False)
    last_login_at = Column(DateTime, nullable=True)
    admin_note = Column(Text, nullable=True)  # 管理员备注

    roles = relationship("UserRole", back_populates="user", lazy="joined", foreign_keys="[UserRole.user_id]")


class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(30), unique=True, nullable=False)
    name = Column(String(50), nullable=False)
    description = Column(String(200), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role_id", name="uq_user_role"),)

    id = Column(ID, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    granted_by = Column(BigInteger, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    user = relationship("User", back_populates="roles", foreign_keys=[user_id])
    role = relationship("Role", lazy="joined")


class UserPin(Base):
    """用户私有列表置顶配置。"""
    __tablename__ = "user_pins"
    __table_args__ = (
        UniqueConstraint("user_id", "item_type", "item_key", name="uq_user_pin_item"),
        Index("ix_user_pin_lookup", "user_id", "item_type"),
    )
    id = Column(ID, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    item_type = Column(String(30), nullable=False)  # ipo/fund_stock
    item_key = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
