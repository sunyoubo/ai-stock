from sqlalchemy import BigInteger, Column, Date, DateTime, Integer, String, Text

from app.models.base import Base, TimestampMixin


class TaskPlan(Base, TimestampMixin):
    """系统任务计划 / 待办事项，由管理员维护，系统共享（不按用户隔离）。

    记录任务标题、详情、状态、优先级、计划完成时间及完成情况。
    """
    __tablename__ = "task_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="todo")  # todo / doing / completed
    priority = Column(String(20), nullable=False, default="medium")  # low / medium / high
    due_date = Column(Date, nullable=True)  # 计划完成日期
    completed_at = Column(DateTime, nullable=True)  # 实际完成时间
    created_by = Column(BigInteger, nullable=True)  # 创建人 user_id（审计，不用于隔离）
