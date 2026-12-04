from datetime import datetime

from sqlalchemy import Column, Integer, BigInteger, String, Date, Numeric, Enum, Text, Index, UniqueConstraint, JSON

from app.models.base import Base, TimestampMixin

SQLITE_AUTOINCREMENT_ID = BigInteger().with_variant(Integer, "sqlite")


class HistoricalEvent(Base, TimestampMixin):
    __tablename__ = "historical_events"
    __table_args__ = (
        Index("ix_he_event_date", "event_date"),
        Index("ix_he_category", "category"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    event_date = Column(Date, nullable=False)
    category = Column(
        Enum("macro_economy", "international", "domestic_policy", "market", "index_adjustment", "market_event", name="event_category"),
        nullable=False,
    )
    sub_category = Column(String(50), nullable=True)
    description = Column(Text, nullable=False)
    keywords = Column(String(500), nullable=True)
    affected_markets = Column(JSON, nullable=True)
    affected_industries = Column(JSON, nullable=True)
    affected_companies = Column(JSON, nullable=True)  # [{symbol,name,direction,change_pct,period,note}]
    # 市场事件：对整个股票市场的影响方向（正向/负向）；仅 category='market_event' 使用
    market_direction = Column(String(20), nullable=True)
    impact_duration_days = Column(Integer, nullable=True)
    response_strategy = Column(Text, nullable=True)
    lessons_learned = Column(Text, nullable=True)
    created_by = Column(BigInteger, nullable=True)


class EventMarketImpact(Base):
    __tablename__ = "event_market_impacts"
    __table_args__ = (
        UniqueConstraint("event_id", "market", "period", name="uq_event_market_period"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    event_id = Column(BigInteger, nullable=False)
    market = Column(String(20), nullable=False)
    impact_date = Column(Date, nullable=True)
    index_change_pct = Column(Numeric(6, 2), nullable=True)
    volume_change_pct = Column(Numeric(8, 2), nullable=True)
    northbound_flow = Column(Numeric(12, 2), nullable=True)
    period = Column(
        Enum("same_day", "1_week", "1_month", "3_month", name="impact_period"),
        nullable=False,
    )
    created_at = Column(Date, default=datetime.utcnow)
