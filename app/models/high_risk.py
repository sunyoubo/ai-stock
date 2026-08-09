from sqlalchemy import Column, Integer, BigInteger, String, Date, Enum, Text, Index

from app.models.base import Base, TimestampMixin


SQLITE_AUTOINCREMENT_ID = BigInteger().with_variant(Integer, "sqlite")


class HighRiskCompany(Base, TimestampMixin):
    __tablename__ = "high_risk_companies"
    __table_args__ = (
        Index("ix_hrc_stock", "stock_code"),
        Index("ix_hrc_risk_level", "risk_level"),
        Index("ix_hrc_discovered", "discovered_at"),
        Index("ux_hrc_source_key", "source_key", unique=True),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    stock_code = Column(String(10), nullable=False)
    company_name = Column(String(200), nullable=False)
    stock_name = Column(String(50), nullable=True)
    risk_level = Column(Enum("high", "medium", "low", name="risk_level"), nullable=False)
    risk_type = Column(String(50), nullable=False)
    risk_reason = Column(Text, nullable=False)
    source = Column(String(200), nullable=True)
    source_url = Column(String(1000), nullable=True)
    source_key = Column(String(64), nullable=True)
    discovered_at = Column(Date, nullable=False)
    status = Column(
        Enum("active", "resolved", "monitoring", name="risk_status"),
        default="active",
        nullable=False,
    )
