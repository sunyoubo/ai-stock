from sqlalchemy import Column, Integer, String, Text, BigInteger

from app.models.base import Base, TimestampMixin


class TradingRule(Base, TimestampMixin):
    """历史经验：股票操作行为准则与原因，由管理员维护，普通用户只读。

    记录一条投资/交易的行为准则（rule）及其理由（reason），用于沉淀个人交易经验，
    供决策参考。系统共享（不按用户隔离）。
    """
    __tablename__ = "trading_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule = Column(String(500), nullable=False)   # 操作准则/规则
    reason = Column(Text, nullable=True)         # 理由/原因
    sort_order = Column(Integer, nullable=False, default=0)  # 展示排序，小在前
    created_by = Column(BigInteger, nullable=True)  # 创建人 user_id（审计）
