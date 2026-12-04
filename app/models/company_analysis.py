from sqlalchemy import (
    BigInteger, Column, Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.models.base import Base, TimestampMixin

SQLITE_AUTOINCREMENT_ID = BigInteger().with_variant(Integer, "sqlite")


class AnalyzedCompany(Base, TimestampMixin):
    """全局共享的公司研究主数据，一个公司聚合多个上市地点。"""
    __tablename__ = "analyzed_companies"
    __table_args__ = (Index("ix_ac_name", "company_name"),)

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    company_name = Column(String(200), nullable=False, unique=True)
    core_business = Column(Text, nullable=True)
    industry_position = Column(Text, nullable=True)
    risk_level = Column(String(20), nullable=True)
    risk_info = Column(Text, nullable=True)
    ai_estimated_valuation = Column(Numeric(18, 2), nullable=True)  # 亿元人民币
    recent_positive = Column(Text, nullable=True)
    recent_negative = Column(Text, nullable=True)
    latest_info = Column(Text, nullable=True)
    latest_info_updated_at = Column(DateTime, nullable=True)
    expected_listing_date = Column(Date, nullable=True)
    latest_progress = Column(String(40), nullable=True)
    latest_progress_reason = Column(Text, nullable=True)
    ipo_stage = Column(String(100), nullable=True)
    beneficiary_companies = Column(Text, nullable=True)  # JSON 数组：公司名称、股票代码、受益原因
    ai_model = Column(String(100), nullable=True)
    ai_updated_at = Column(DateTime, nullable=True)

    listings = relationship("CompanyListing", back_populates="company", cascade="all, delete-orphan")


class CompanyListing(Base, TimestampMixin):
    """公司在单个交易所的上市或拟上市记录。"""
    __tablename__ = "company_listings"
    __table_args__ = (
        UniqueConstraint("exchange", "stock_code", name="uq_company_listing_exchange_code"),
        Index("ix_cl_company", "company_id"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    company_id = Column(BigInteger, ForeignKey("analyzed_companies.id", ondelete="CASCADE"), nullable=False)
    stock_code = Column(String(20), nullable=True)
    stock_name = Column(String(100), nullable=True)
    exchange = Column(String(50), nullable=False, default="未上市")
    listing_status = Column(String(20), nullable=False, default="unlisted")
    dynamic_pe = Column(Numeric(12, 4), nullable=True)
    dynamic_pb = Column(Numeric(12, 4), nullable=True)
    current_market_cap = Column(Numeric(18, 2), nullable=True)  # 亿元人民币
    circulating_market_cap = Column(Numeric(18, 2), nullable=True)  # 流通市值，亿元人民币
    current_price = Column(Numeric(18, 4), nullable=True)
    ai_estimated_price = Column(Numeric(18, 4), nullable=True)
    ai_target_reason = Column(Text, nullable=True)

    company = relationship("AnalyzedCompany", back_populates="listings")


class CompanyWatch(Base, TimestampMixin):
    """用户关注关系；共享公司信息，备注严格按用户隔离。"""
    __tablename__ = "company_watches"
    __table_args__ = (UniqueConstraint("user_id", "company_id", name="uq_company_watch_user_company"),)

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    company_id = Column(BigInteger, ForeignKey("analyzed_companies.id", ondelete="CASCADE"), nullable=False)
    personal_note = Column(Text, nullable=True)

    company = relationship("AnalyzedCompany")


class SystemConfig(Base, TimestampMixin):
    """管理员维护的系统配置；敏感值仅存加密文本。"""
    __tablename__ = "system_configs"

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    config_key = Column(String(100), nullable=False, unique=True)
    config_value = Column(Text, nullable=True)
    encrypted = Column(String(10), nullable=False, default="false")
    updated_by = Column(BigInteger, ForeignKey("users.id"), nullable=True)
