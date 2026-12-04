from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from app.models.base import Base


class ScheduledTask(Base):
    __tablename__ = "scheduled_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(String(64), unique=True, nullable=False)
    task_name = Column(String(100), nullable=False)
    task_content = Column(String(500), nullable=False)
    schedule_text = Column(String(100), nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    uses_ai = Column(Boolean, default=False, server_default="0", nullable=False)
    last_started_at = Column(DateTime, nullable=True)
    last_finished_at = Column(DateTime, nullable=True)
    last_status = Column(String(20), nullable=True)
    last_result = Column(Text, nullable=True)
    last_error = Column(Text, nullable=True)
    next_run_time = Column(DateTime, nullable=True)
