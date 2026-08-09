from datetime import datetime

from sqlalchemy import Column, Integer, BigInteger, String, Date, DateTime, Numeric, Text, Index, UniqueConstraint, SmallInteger

from app.models.base import Base, TimestampMixin


class Industry(Base):
    __tablename__ = "industries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(20), unique=True, nullable=False)
    name = Column(String(50), nullable=False)
    level = Column(SmallInteger, nullable=False)  # 1=一级, 2=二级, 3=三级
    parent_code = Column(String(20), nullable=True)
    created_at = Column(Date, default=datetime.utcnow)


class IndustryValuation(Base):
    __tablename__ = "industry_valuations"
    __table_args__ = (
        UniqueConstraint("industry_code", "analysis_date", "stock_code", name="uq_ind_date_stock"),
        Index("ix_iv_analysis_date", "analysis_date"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    industry_code = Column(String(20), nullable=False)
    industry_name = Column(String(50), nullable=True)
    analysis_date = Column(Date, nullable=False)
    stock_code = Column(String(10), nullable=False)
    stock_name = Column(String(50), nullable=True)
    rank_in_industry = Column(SmallInteger, nullable=False)
    total_score = Column(Numeric(5, 2), nullable=False)
    pe_score = Column(Numeric(5, 2), nullable=True)
    pb_score = Column(Numeric(5, 2), nullable=True)
    roe_score = Column(Numeric(5, 2), nullable=True)
    growth_score = Column(Numeric(5, 2), nullable=True)
    financial_health_score = Column(Numeric(5, 2), nullable=True)
    analysis_summary = Column(Text, nullable=True)
    created_at = Column(Date, default=datetime.utcnow)


class IndustryAIAnalysis(Base):
    """联网 AI 生成的行业潜力公司榜单明细。"""
    __tablename__ = "industry_ai_analyses"
    __table_args__ = (
        UniqueConstraint("industry_code", "analysis_date", "stock_code", name="uq_industry_ai_date_stock"),
        UniqueConstraint("industry_code", "analysis_date", "company_identity", name="uq_industry_ai_date_identity"),
        Index("ix_industry_ai_code_date_rank", "industry_code", "analysis_date", "rank_in_industry"),
    )

    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    industry_code = Column(String(20), nullable=False)
    industry_name = Column(String(50), nullable=False)
    analysis_date = Column(Date, nullable=False)
    rank_in_industry = Column(SmallInteger, nullable=False)
    company_name = Column(String(200), nullable=False)
    company_identity = Column(String(255), nullable=False)
    stock_code = Column(String(20), nullable=True)
    exchange = Column(String(50), nullable=True)
    selection_reason = Column(Text, nullable=False)
    profit_model = Column(Text, nullable=True)
    industry_position = Column(Text, nullable=True)
    core_moat = Column(Text, nullable=True)
    current_price = Column(Numeric(18, 4), nullable=True)
    current_market_cap = Column(Numeric(18, 2), nullable=True)
    estimated_price_min_1y = Column(Numeric(18, 4), nullable=True)
    estimated_price_max_1y = Column(Numeric(18, 4), nullable=True)
    price_date = Column(Date, nullable=True)
    risk_note = Column(Text, nullable=True)
    beneficiary_top3_json = Column(Text, nullable=True)
    sources_json = Column(Text, nullable=True)
    ai_model = Column(String(100), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
