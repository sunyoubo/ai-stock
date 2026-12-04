from datetime import datetime

from sqlalchemy import Boolean, Column, Integer, BigInteger, String, Date, DateTime, Numeric, Enum, Text, Index, SmallInteger

from app.models.base import Base, TimestampMixin


SQLITE_AUTOINCREMENT_ID = BigInteger().with_variant(Integer, "sqlite")


class IPOCompany(Base, TimestampMixin):
    __tablename__ = "ipo_companies"
    __table_args__ = (
        Index("ix_ipo_stage", "stage"),
        Index("ix_ipo_disclosure", "disclosure_date"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    company_name = Column(String(200), nullable=False)
    stock_name = Column(String(50), nullable=True)
    stock_code = Column(String(10), nullable=True)
    industry = Column(String(50), nullable=True)
    exchange = Column(String(20), nullable=True)
    listing_board = Column(String(30), nullable=True)
    expected_listing_date = Column(Date, nullable=True)
    stage = Column(
        Enum("pre_disclosure", "accepted", "inquiry", "committee", "registered", "issued", name="ipo_stage"),
        nullable=False,
    )
    sponsor = Column(String(100), nullable=True)
    accepted_date = Column(Date, nullable=True)
    meeting_date = Column(Date, nullable=True)
    prospectus_url = Column(String(1000), nullable=True)
    planned_raise = Column(Numeric(18, 2), nullable=True)
    disclosure_date = Column(Date, nullable=True)
    latest_update_date = Column(Date, nullable=True)
    latest_news = Column(Text, nullable=True)
    latest_news_source_url = Column(String(1000), nullable=True)
    latest_news_updated_at = Column(DateTime, nullable=True)
    latest_news_ai_model = Column(String(100), nullable=True)
    latest_progress = Column(String(40), nullable=True)
    latest_progress_reason = Column(Text, nullable=True)
    manually_tracked = Column(Boolean, nullable=False, default=False)
    status = Column(
        Enum("active", "withdrawn", "completed", name="ipo_status"),
        default="active",
        nullable=False,
    )


class IPOBeneficiary(Base):
    __tablename__ = "ipo_beneficiaries"
    __table_args__ = (
        Index("ix_ipob_ipo_rank", "ipo_id", "benefit_rank"),
    )

    id = Column(SQLITE_AUTOINCREMENT_ID, primary_key=True, autoincrement=True)
    ipo_id = Column(BigInteger, nullable=False)
    stock_code = Column(String(10), nullable=False)
    stock_name = Column(String(50), nullable=True)
    benefit_type = Column(
        Enum("direct_holding", "upstream", "downstream", "peer", "sponsor", name="benefit_type"),
        nullable=False,
    )
    benefit_score = Column(Numeric(5, 2), nullable=False)
    benefit_rank = Column(SmallInteger, nullable=False)
    benefit_reason = Column(Text, nullable=True)
    holding_ratio = Column(Numeric(8, 4), nullable=True)
    source_url = Column(String(1000), nullable=True)
    ai_model = Column(String(100), nullable=True)
    analyzed_at = Column(Date, nullable=True)
    created_at = Column(Date, default=datetime.utcnow)
