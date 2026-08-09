from sqlalchemy.orm import Session

from app.models.scheduled_task import ScheduledTask


class ScheduledTaskService:
    def __init__(self, db: Session):
        self.db = db

    def get_tasks(self):
        tasks = self.db.query(ScheduledTask).order_by(ScheduledTask.next_run_time, ScheduledTask.job_id).all()
        return {"tasks": [self._format(task) for task in tasks]}

    @staticmethod
    def _format(task):
        status_labels = {"running": "执行中", "success": "成功", "failed": "失败"}
        return {
            "job_id": task.job_id,
            "task_name": task.task_name,
            "task_content": task.task_content,
            "schedule_text": task.schedule_text,
            "enabled": task.enabled,
            "last_started_at": str(task.last_started_at) if task.last_started_at else None,
            "last_finished_at": str(task.last_finished_at) if task.last_finished_at else None,
            "last_status": task.last_status,
            "last_status_label": status_labels.get(task.last_status, "尚未执行"),
            "last_result": task.last_result,
            "last_error": task.last_error,
            "next_run_time": str(task.next_run_time) if task.next_run_time else None,
        }
