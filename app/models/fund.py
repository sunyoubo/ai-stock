from sqlalchemy import BigInteger, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import relationship

from app.models.base import Base, TimestampMixin

ID = BigInteger().with_variant(Integer, "sqlite")


class EquityFund(Base, TimestampMixin):
    __tablename__ = "equity_funds"
    __table_args__ = (UniqueConstraint("market", "fund_code", name="uq_equity_fund_market_code"),)
    id = Column(ID, primary_key=True, autoincrement=True)
    fund_code = Column(String(40), nullable=False)
    fund_name = Column(String(200), nullable=False)
    market = Column(String(20), nullable=False)  # A股基金/H股基金
    fund_type = Column(String(50), nullable=True)  # 股票型/指数型/ETF/LOF等来源分类
    currency = Column(String(20), nullable=True)
    latest_nav_date = Column(Date, nullable=True)
    return_6m = Column(Numeric(12, 4), nullable=True)
    return_since_inception = Column(Numeric(12, 4), nullable=True)
    fund_scale = Column(Numeric(18, 4), nullable=True)  # 亿元，数据源无法确认时为空
    established_at = Column(Date, nullable=True)
    latest_rebalance_at = Column(Date, nullable=True)
    rebalance_rhythm = Column(String(100), nullable=True)
    source = Column(String(100), nullable=False, default="东方财富/天天基金")
    source_updated_at = Column(DateTime, nullable=True)
    holdings = relationship("FundHolding", back_populates="fund", cascade="all, delete-orphan")
    adjustments = relationship("FundAdjustment", back_populates="fund", cascade="all, delete-orphan")


class FundHolding(Base, TimestampMixin):
    __tablename__ = "fund_holdings"
    __table_args__ = (
        UniqueConstraint("fund_id", "report_period", "stock_code", name="uq_fund_holding_period_stock"),
        Index("ix_fund_holding_stock", "stock_code"),
        Index("ix_fund_holding_fund_period", "fund_id", "report_period"),
    )
    id = Column(ID, primary_key=True, autoincrement=True)
    fund_id = Column(BigInteger, ForeignKey("equity_funds.id", ondelete="CASCADE"), nullable=False)
    report_period = Column(String(50), nullable=False)
    stock_code = Column(String(30), nullable=False)
    stock_name = Column(String(200), nullable=True)
    holding_ratio = Column(Numeric(10, 4), nullable=True)
    shares_10k = Column(Numeric(18, 4), nullable=True)
    market_value_10k = Column(Numeric(18, 4), nullable=True)
    fund = relationship("EquityFund", back_populates="holdings")


class FundAdjustment(Base, TimestampMixin):
    __tablename__ = "fund_adjustments"
    __table_args__ = (
        UniqueConstraint("fund_id", "report_period", "stock_code", "action", name="uq_fund_adjust_period_stock_action"),
        Index("ix_fund_adjust_stock", "stock_code"),
        Index("ix_fund_adjust_fund_stock_period", "fund_id", "stock_code", "report_period"),
    )
    id = Column(ID, primary_key=True, autoincrement=True)
    fund_id = Column(BigInteger, ForeignKey("equity_funds.id", ondelete="CASCADE"), nullable=False)
    report_period = Column(String(50), nullable=False)
    stock_code = Column(String(30), nullable=False)
    stock_name = Column(String(200), nullable=True)
    action = Column(String(20), nullable=False)  # buy/sell/increase/decrease/new/exit
    ratio_change = Column(Numeric(10, 4), nullable=True)
    current_ratio = Column(Numeric(10, 4), nullable=True)
    fund = relationship("EquityFund", back_populates="adjustments")
