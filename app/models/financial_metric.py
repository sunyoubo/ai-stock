from sqlalchemy import Column, Integer, BigInteger, String, Date, Numeric, UniqueConstraint

from app.models.base import Base


class FinancialMetric(Base):
    __tablename__ = "financial_metrics"
    __table_args__ = (
        UniqueConstraint("stock_code", "report_date", name="uq_stock_report"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stock_code = Column(String(10), nullable=False)
    report_date = Column(Date, nullable=False)
    pe_ttm = Column(Numeric(10, 2), nullable=True)
    pb = Column(Numeric(10, 2), nullable=True)
    roe = Column(Numeric(8, 4), nullable=True)
    revenue = Column(Numeric(18, 2), nullable=True)
    net_profit = Column(Numeric(18, 2), nullable=True)
    revenue_yoy = Column(Numeric(8, 4), nullable=True)
    profit_yoy = Column(Numeric(8, 4), nullable=True)
    debt_ratio = Column(Numeric(8, 4), nullable=True)
    cash_flow = Column(Numeric(18, 2), nullable=True)
    total_market_cap = Column(Numeric(18, 2), nullable=True)
