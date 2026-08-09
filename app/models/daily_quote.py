from sqlalchemy import Column, Integer, BigInteger, String, Date, Numeric, Index, UniqueConstraint

from app.models.base import Base, TimestampMixin


class DailyQuote(Base):
    __tablename__ = "daily_quotes"
    __table_args__ = (
        UniqueConstraint("stock_code", "trade_date", name="uq_stock_date"),
        Index("ix_dq_trade_date", "trade_date"),
        Index("ix_dq_stock_date_desc", "stock_code", "trade_date"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stock_code = Column(String(10), nullable=False)
    trade_date = Column(Date, nullable=False)
    open = Column(Numeric(10, 3), nullable=False)
    high = Column(Numeric(10, 3), nullable=False)
    low = Column(Numeric(10, 3), nullable=False)
    close = Column(Numeric(10, 3), nullable=False)
    volume = Column(BigInteger, nullable=False)
    amount = Column(Numeric(18, 2), nullable=False)
    turnover_rate = Column(Numeric(8, 4), nullable=True)
    change_pct = Column(Numeric(8, 4), nullable=True)
