from sqlalchemy import Column, Integer, BigInteger, String, Date, Enum, Index, Numeric

from app.models.base import Base, TimestampMixin


class Stock(Base, TimestampMixin):
    __tablename__ = "stocks"
    __table_args__ = (
        Index("ix_stocks_industry", "industry_code"),
        Index("ix_stocks_market", "market"),
    )

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    stock_code = Column(String(10), unique=True, nullable=False)
    stock_name = Column(String(50), nullable=False)
    market = Column(String(10), nullable=False)  # sh/sz/bj
    industry_code = Column(String(20), nullable=True)
    list_date = Column(Date, nullable=True)
    total_market_cap = Column(Numeric(18, 2), nullable=True)  # 亿元人民币
    circulating_market_cap = Column(Numeric(18, 2), nullable=True)  # 流通市值，亿元人民币
    status = Column(
        Enum("normal", "suspended", "delisted", name="stock_status"),
        default="normal",
        nullable=False,
    )
