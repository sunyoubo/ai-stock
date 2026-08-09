from datetime import datetime

from sqlalchemy import Boolean, Column, Integer, BigInteger, String, Date, DateTime, Numeric, Enum, Index, UniqueConstraint, Text, JSON, ForeignKey
from sqlalchemy.orm import relationship

from app.models.base import Base

SQLITE_AUTOINCREMENT_ID = BigInteger().with_variant(Integer, "sqlite")


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("stock_code", "prediction_date", name="uq_stock_pred_date"),
        Index("ix_pred_date", "prediction_date"),
        Index("ix_pred_target", "target_date"),
        Index("ix_pred_direction", "direction", "confidence"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    stock_code = Column(String(10), nullable=False)
    stock_name = Column(String(50), nullable=True)
    prediction_date = Column(Date, nullable=False)
    target_date = Column(Date, nullable=False)
    direction = Column(Enum("up", "down", "neutral", name="pred_direction"), nullable=False)
    predicted_change_min = Column(Numeric(6, 2), nullable=True)
    predicted_change_max = Column(Numeric(6, 2), nullable=True)
    confidence = Column(Enum("high", "medium", "low", name="pred_confidence"), nullable=False)
    confidence_score = Column(Numeric(5, 4), nullable=True)
    reasons = Column(JSON, nullable=True)
    technical_signals = Column(JSON, nullable=True)
    risk_level = Column(Enum("high", "medium", "low", name="pred_risk"), default="low")
    risk_note = Column(String(500), nullable=True)
    actual_change = Column(Numeric(6, 2), nullable=True)
    is_correct = Column(Integer, nullable=True)  # 0/1
    opening_price = Column(Numeric(18, 4), nullable=True)
    predicted_price_min = Column(Numeric(18, 4), nullable=True)
    predicted_price_max = Column(Numeric(18, 4), nullable=True)
    one_month_change_min = Column(Numeric(8, 2), nullable=True)
    one_month_change_max = Column(Numeric(8, 2), nullable=True)
    one_month_value_min = Column(Numeric(18, 4), nullable=True)
    one_month_value_max = Column(Numeric(18, 4), nullable=True)
    ai_model = Column(String(100), nullable=True)
    prediction_error_reason = Column(Text, nullable=True)
    prediction_result_analysis = Column(Text, nullable=True)
    created_at = Column(Date, default=datetime.utcnow)


class PredictionIndex(Base):
    """页面配置的指数；只有启用的指数才进入每日 AI 预测。"""
    __tablename__ = "prediction_indices"

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    index_code = Column(String(30), nullable=False, unique=True)
    index_name = Column(String(100), nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class IndexPrediction(Base):
    """指数次日走势 AI 预测记录。"""
    __tablename__ = "index_predictions"
    __table_args__ = (
        UniqueConstraint("index_id", "prediction_date", name="uq_index_pred_date"),
        Index("ix_index_pred_target", "target_date"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    index_id = Column(BigInteger, ForeignKey("prediction_indices.id", ondelete="CASCADE"), nullable=False)
    index_name = Column(String(100), nullable=False)
    prediction_date = Column(Date, nullable=False)
    target_date = Column(Date, nullable=False)
    opening_value = Column(Numeric(18, 4), nullable=True)
    direction = Column(String(20), nullable=False)
    predicted_change_min = Column(Numeric(8, 2), nullable=True)
    predicted_change_max = Column(Numeric(8, 2), nullable=True)
    predicted_value_min = Column(Numeric(18, 4), nullable=True)
    predicted_value_max = Column(Numeric(18, 4), nullable=True)
    one_month_change_min = Column(Numeric(8, 2), nullable=True)
    one_month_change_max = Column(Numeric(8, 2), nullable=True)
    one_month_value_min = Column(Numeric(18, 4), nullable=True)
    one_month_value_max = Column(Numeric(18, 4), nullable=True)
    confidence = Column(String(20), nullable=False, default="low")
    confidence_score = Column(Numeric(5, 4), nullable=True)
    reasons = Column(JSON, nullable=True)
    risk_note = Column(String(500), nullable=True)
    actual_change = Column(Numeric(8, 2), nullable=True)
    is_correct = Column(Integer, nullable=True)
    ai_model = Column(String(100), nullable=True)
    prediction_error_reason = Column(Text, nullable=True)
    prediction_result_analysis = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    index = relationship("PredictionIndex")
