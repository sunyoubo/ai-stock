from sqlalchemy.orm import Session

from app.models.trading_rule import TradingRule
from app.core.timezone import format_shanghai


class TradingRuleService:
    """历史经验（股票操作准则）管理。系统共享，不按用户隔离；仅 admin 可读写，普通用户只读。"""

    def __init__(self, db: Session):
        self.db = db

    def get_list(self, page=1, page_size=100):
        query = self.db.query(TradingRule)
        total = query.count()
        items = (
            query.order_by(
                TradingRule.sort_order.asc(),
                TradingRule.id.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "total": total, "page": page, "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size if page_size else 1,
            "items": [self._format(r) for r in items],
        }

    def create(self, rule, reason=None, sort_order=0, created_by=None):
        rule = (rule or "").strip()
        if not rule:
            raise ValueError("操作准则不能为空")
        item = TradingRule(
            rule=rule[:500],
            reason=(reason or "").strip() or None,
            sort_order=int(sort_order or 0),
            created_by=created_by,
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return self._format(item)

    def update(self, rule_id, data, updated_by=None):
        item = self._get_or_404(rule_id)
        if "rule" in data and data.get("rule") is not None:
            rule = str(data.get("rule")).strip()
            if not rule:
                raise ValueError("操作准则不能为空")
            item.rule = rule[:500]
        if "reason" in data:
            item.reason = (str(data.get("reason") or "")).strip() or None
        if "sort_order" in data and data.get("sort_order") is not None:
            try:
                item.sort_order = int(data["sort_order"])
            except (TypeError, ValueError):
                raise ValueError("无效的排序值")
        self.db.commit()
        self.db.refresh(item)
        return self._format(item)

    def delete(self, rule_id):
        item = self._get_or_404(rule_id)
        self.db.delete(item)
        self.db.commit()
        return {"detail": "准则已删除"}

    def _get_or_404(self, rule_id):
        item = self.db.query(TradingRule).filter(TradingRule.id == rule_id).first()
        if not item:
            raise ValueError("准则不存在")
        return item

    @staticmethod
    def _format(r):
        return {
            "id": r.id,
            "rule": r.rule,
            "reason": r.reason,
            "sort_order": r.sort_order,
            "created_by": r.created_by,
            "created_at": format_shanghai(r.created_at),
            "updated_at": format_shanghai(r.updated_at),
        }
