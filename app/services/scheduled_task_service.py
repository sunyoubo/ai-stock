from sqlalchemy.orm import Session

from app.models.scheduled_task import ScheduledTask
from app.core.timezone import format_shanghai


class ScheduledTaskService:
    def __init__(self, db: Session):
        self.db = db

    def get_tasks(self):
        tasks = self.db.query(ScheduledTask).order_by(ScheduledTask.next_run_time, ScheduledTask.job_id).all()
        return {"tasks": [self._format(task) for task in tasks]}

    def set_enabled(self, job_id, enabled):
        task = self.db.query(ScheduledTask).filter_by(job_id=job_id).first()
        if not task:
            raise LookupError("定时任务不存在")
        task.enabled = enabled
        task.next_run_time = None
        # Persist first: an already queued invocation must see the disabled flag.
        self.db.commit()
        from app.tasks.scheduler import sync_task_enabled
        task.next_run_time = sync_task_enabled(job_id, enabled)
        self.db.commit()
        self.db.refresh(task)
        return self._format(task)

    @staticmethod
    def _format(task):
        status_labels = {"running": "执行中", "success": "成功", "failed": "失败"}
        return {
            "job_id": task.job_id,
            "task_name": task.task_name,
            "task_content": task.task_content,
            "schedule_text": task.schedule_text,
            "enabled": task.enabled,
            "uses_ai": task.uses_ai,
            # Scheduler fields are intentionally persisted as Shanghai-local naive values.
            "last_started_at": format_shanghai(task.last_started_at, naive_is_utc=False),
            "last_finished_at": format_shanghai(task.last_finished_at, naive_is_utc=False),
            "last_status": task.last_status,
            "last_status_label": status_labels.get(task.last_status, "尚未执行"),
            "last_result": task.last_result,
            "last_error": task.last_error,
            "next_run_time": format_shanghai(task.next_run_time, naive_is_utc=False) if task.enabled else None,
        }
