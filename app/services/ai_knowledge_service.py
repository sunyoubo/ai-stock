import json

from app.models.ai_knowledge import AIKnowledge
from app.core.timezone import format_shanghai


class AIKnowledgeService:
    SCOPES = {"general", "company", "industry", "stock_prediction", "index_prediction"}

    def __init__(self, db):
        self.db = db

    def get_list(self, source_type=None, scope=None, page=1, page_size=20):
        query = self.db.query(AIKnowledge).filter(AIKnowledge.status == "active")
        if source_type:
            query = query.filter(AIKnowledge.source_type == source_type)
        if scope:
            query = query.filter(AIKnowledge.applicable_scope == scope)
        total = query.count()
        rows = query.order_by(AIKnowledge.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
        return {"total": total, "page": page, "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size,
                "items": [self._format(row) for row in rows]}

    def create_manual(self, data, user_id):
        title, content = (data.get("title") or "").strip(), (data.get("content") or "").strip()
        scope = (data.get("applicable_scope") or "general").strip()
        if not title or not content:
            raise ValueError("标题和经验内容不能为空")
        if scope not in self.SCOPES:
            raise ValueError("适用范围无效")
        row = AIKnowledge(
            title=title[:200], category=(data.get("category") or "通用经验").strip()[:50],
            applicable_scope=scope, content=content, optimization=(data.get("optimization") or "").strip() or None,
            source_type="manual", created_by=user_id,
        )
        self.db.add(row); self.db.commit(); self.db.refresh(row)
        return self._format(row)

    def update(self, knowledge_id, data):
        row = self.db.query(AIKnowledge).filter_by(id=knowledge_id, status="active").first()
        if not row:
            raise ValueError("知识记录不存在")
        for field in ("title", "category", "content", "optimization", "applicable_scope"):
            if field in data:
                value = (data.get(field) or "").strip()
                if field in {"title", "content"} and not value:
                    raise ValueError("标题和经验内容不能为空")
                if field == "applicable_scope" and value not in self.SCOPES:
                    raise ValueError("适用范围无效")
                setattr(row, field, value or None)
        self.db.commit(); return self._format(row)

    def remove(self, knowledge_id):
        row = self.db.query(AIKnowledge).filter_by(id=knowledge_id, status="active").first()
        if not row:
            raise ValueError("知识记录不存在")
        row.status = "disabled"; self.db.commit()
        return {"detail": "知识记录已停用"}

    def record_iteration(self, scope, related_type, related_id, title, failure_reason, optimization, content):
        existing = self.db.query(AIKnowledge).filter_by(
            source_type="ai_iteration", related_type=related_type, related_id=related_id,
        ).first()
        row = existing or AIKnowledge(source_type="ai_iteration", related_type=related_type, related_id=related_id)
        if not existing:
            self.db.add(row)
        row.title, row.category, row.applicable_scope = title[:200], "预测失败复盘", scope
        row.failure_reason, row.optimization, row.content, row.status = failure_reason, optimization, content, "active"
        self.db.commit()
        return row

    def context_for(self, scope, limit=20):
        if self.db is None:
            return "[]"
        rows = self.db.query(AIKnowledge).filter(
            AIKnowledge.status == "active", AIKnowledge.applicable_scope.in_(["general", scope])
        ).order_by(AIKnowledge.updated_at.desc()).limit(limit).all()
        payload = [{"title": r.title, "category": r.category, "experience": r.content,
                    "failure_reason": r.failure_reason, "next_optimization": r.optimization} for r in rows]
        return json.dumps(payload, ensure_ascii=False)[:12000]

    @staticmethod
    def _format(row):
        return {"id": row.id, "title": row.title, "category": row.category,
                "applicable_scope": row.applicable_scope, "content": row.content,
                "failure_reason": row.failure_reason, "optimization": row.optimization,
                "source_type": row.source_type, "related_type": row.related_type,
                "related_id": row.related_id, "created_at": format_shanghai(row.created_at),
                "updated_at": format_shanghai(row.updated_at)}
