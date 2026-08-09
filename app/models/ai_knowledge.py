from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from datetime import datetime

from app.models.base import Base

SQLITE_ID = BigInteger().with_variant(Integer, "sqlite")


class AIKnowledge(Base):
    """供 AI 分析和预测复用的人工经验及自动复盘经验。"""
    __tablename__ = "ai_knowledge"
    __table_args__ = (
        Index("ix_ai_knowledge_scope_status", "applicable_scope", "status"),
        Index("ix_ai_knowledge_source", "source_type"),
        UniqueConstraint("source_type", "related_type", "related_id", name="uq_ai_knowledge_iteration"),
    )

    id = Column(SQLITE_ID, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    category = Column(String(50), nullable=False, default="通用经验")
    applicable_scope = Column(String(30), nullable=False, default="general")
    content = Column(Text, nullable=False)
    failure_reason = Column(Text, nullable=True)
    optimization = Column(Text, nullable=True)
    source_type = Column(String(30), nullable=False, default="manual")
    related_type = Column(String(30), nullable=True)
    related_id = Column(BigInteger, nullable=True)
    status = Column(String(20), nullable=False, default="active")
    created_by = Column(BigInteger, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
