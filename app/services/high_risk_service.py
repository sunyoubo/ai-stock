from typing import Optional
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.high_risk import HighRiskCompany


class HighRiskService:
    def __init__(self, db: Session):
        self.db = db

    def get_list(self, risk_level: Optional[str] = None, risk_type: Optional[str] = None,
                 status: Optional[str] = None, company_name: Optional[str] = None,
                 stock_code: Optional[str] = None, page: int = 1, page_size: int = 20) -> dict:
        query = self.db.query(HighRiskCompany)
        if risk_level:
            query = query.filter(HighRiskCompany.risk_level == risk_level)
        risk_type = (risk_type or "").strip()
        if risk_type:
            query = query.filter(HighRiskCompany.risk_type == risk_type)
        if status:
            query = query.filter(HighRiskCompany.status == status)
        company_name = (company_name or "").strip()
        if company_name:
            query = query.filter(HighRiskCompany.company_name.contains(company_name, autoescape=True))
        stock_code = (stock_code or "").strip()
        if stock_code:
            query = query.filter(HighRiskCompany.stock_code == stock_code)

        total = query.count()
        items = (
            query.order_by(HighRiskCompany.discovered_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "items": [self._format(r) for r in items],
        }

    def get_detail(self, risk_id: int) -> dict:
        r = self.db.query(HighRiskCompany).filter(HighRiskCompany.id == risk_id).first()
        if not r:
            return {"detail": "记录不存在"}
        return self._format(r)

    def get_risk_types(self) -> list[str]:
        """返回数据库中已有的风险类型，供列表筛选下拉框使用。"""
        rows = (
            self.db.query(HighRiskCompany.risk_type)
            .filter(HighRiskCompany.risk_type.isnot(None), HighRiskCompany.risk_type != "")
            .distinct()
            .order_by(HighRiskCompany.risk_type.asc())
            .all()
        )
        return [row[0] for row in rows]

    def create(self, data: dict) -> dict:
        record = HighRiskCompany(
            stock_code=data["stock_code"],
            company_name=data["company_name"],
            stock_name=data.get("stock_name"),
            risk_level=data["risk_level"],
            risk_type=data["risk_type"],
            risk_reason=data["risk_reason"],
            source=data.get("source"),
            discovered_at=data.get("discovered_at", date.today()),
            status="active",
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return self._format(record)

    def update(self, risk_id: int, data: dict) -> dict:
        record = self.db.query(HighRiskCompany).filter(HighRiskCompany.id == risk_id).first()
        if not record:
            return {"detail": "记录不存在"}
        for key in ("risk_level", "risk_type", "risk_reason", "source", "status"):
            if key in data:
                setattr(record, key, data[key])
        self.db.commit()
        return self._format(record)

    def _format(self, r: HighRiskCompany) -> dict:
        risk_level_labels = {"high": "高风险", "medium": "中风险", "low": "低风险"}
        return {
            "id": r.id,
            "stock_code": r.stock_code,
            "company_name": r.company_name,
            "stock_name": r.stock_name,
            "risk_level": r.risk_level,
            "risk_level_label": risk_level_labels.get(r.risk_level, r.risk_level),
            "risk_type": r.risk_type,
            "risk_reason": r.risk_reason,
            "source": r.source,
            "source_url": r.source_url,
            "discovered_at": str(r.discovered_at),
            "disclosure_date": str(r.discovered_at),
            "status": r.status,
        }
