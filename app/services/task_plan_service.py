from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.task_plan import TaskPlan
from app.core.timezone import format_shanghai


VALID_STATUSES = {"todo", "doing", "completed"}
VALID_PRIORITIES = {"low", "medium", "high"}
STATUS_LABELS = {"todo": "待办", "doing": "进行中", "completed": "已完成"}
PRIORITY_LABELS = {"low": "低", "medium": "中", "high": "高"}


class TaskPlanService:
    """系统任务计划（待办）管理。任务系统共享，不按用户隔离；仅 admin 可读写。"""

    def __init__(self, db: Session):
        self.db = db

    def get_list(self, status=None, priority=None, page=1, page_size=50):
        query = self.db.query(TaskPlan)
        if status:
            if status not in VALID_STATUSES:
                raise ValueError("无效的任务状态")
            query = query.filter(TaskPlan.status == status)
        if priority:
            if priority not in VALID_PRIORITIES:
                raise ValueError("无效的优先级")
            query = query.filter(TaskPlan.priority == priority)
        total = query.count()
        # 未完成任务优先，其次按优先级、计划完成时间升序；跨库兼容的简单排序
        tasks = query.order_by(
            TaskPlan.status.asc(),
            TaskPlan.priority.asc(),
            TaskPlan.due_date.asc(),
            TaskPlan.created_at.desc(),
        ).offset((page - 1) * page_size).limit(page_size).all()
        return {
            "total": total, "page": page, "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "items": [self._format(task) for task in tasks],
        }

    def create(self, title, description=None, status="todo", priority="medium", due_date=None, created_by=None):
        title = (title or "").strip()
        if not title:
            raise ValueError("请输入任务标题")
        if status not in VALID_STATUSES:
            raise ValueError("无效的任务状态")
        if priority not in VALID_PRIORITIES:
            raise ValueError("无效的优先级")
        due = self._parse_date(due_date)
        task = TaskPlan(
            title=title,
            description=(description or "").strip() or None,
            status=status,
            priority=priority,
            due_date=due,
            created_by=created_by,
            completed_at=datetime.utcnow() if status == "completed" else None,
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return self._format(task)

    def update(self, task_id, data, updated_by=None):
        task = self._get_or_404(task_id)
        title = data.get("title")
        if title is not None:
            title = str(title).strip()
            if not title:
                raise ValueError("任务标题不能为空")
            task.title = title
        if "description" in data:
            task.description = (str(data.get("description") or "")).strip() or None
        if "priority" in data and data.get("priority") is not None:
            priority = str(data.get("priority"))
            if priority not in VALID_PRIORITIES:
                raise ValueError("无效的优先级")
            task.priority = priority
        if "due_date" in data:
            task.due_date = self._parse_date(data.get("due_date"))
        old_status = task.status
        if "status" in data and data.get("status") is not None:
            new_status = str(data.get("status"))
            if new_status not in VALID_STATUSES:
                raise ValueError("无效的任务状态")
            task.status = new_status
            # 切换到未完成状态时清除完成时间；标记完成时记录完成时间
            if new_status == "completed" and not task.completed_at:
                task.completed_at = datetime.utcnow()
            elif new_status != "completed":
                task.completed_at = None
        elif old_status == "completed" and task.status != "completed":
            task.completed_at = None
        self.db.commit()
        self.db.refresh(task)
        return self._format(task)

    def delete(self, task_id):
        task = self._get_or_404(task_id)
        self.db.delete(task)
        self.db.commit()
        return {"detail": "任务已删除"}

    def _get_or_404(self, task_id):
        task = self.db.query(TaskPlan).filter(TaskPlan.id == task_id).first()
        if not task:
            raise ValueError("任务不存在")
        return task

    @staticmethod
    def _parse_date(value):
        if value in (None, ""):
            return None
        if isinstance(value, date):
            return value
        try:
            return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("无效的日期格式，应为 YYYY-MM-DD")

    @staticmethod
    def _format(task):
        return {
            "id": task.id,
            "title": task.title,
            "description": task.description,
            "status": task.status,
            "status_label": STATUS_LABELS.get(task.status, task.status),
            "priority": task.priority,
            "priority_label": PRIORITY_LABELS.get(task.priority, task.priority),
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "completed_at": format_shanghai(task.completed_at),
            "created_by": task.created_by,
            "created_at": format_shanghai(task.created_at),
            "updated_at": format_shanghai(task.updated_at),
        }
