from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import BigInteger, and_, case, func, or_

from app.models.ipo import IPOCompany, IPOBeneficiary
from app.models.user import UserPin
from app.core.timezone import format_shanghai

STANDARD_EXCHANGES = ["上海证券交易所", "深圳证券交易所", "北京证券交易所", "香港交易所"]


class IPOService:
    def __init__(self, db: Session):
        self.db = db

    def get_ipo_list(
        self,
        stage: Optional[str] = None,
        exchange: Optional[str] = None,
        listing_board: Optional[str] = None,
        company_name: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
        user_id: int = None,
        sort_by: Optional[str] = None,
    ) -> dict:
        query = self.db.query(IPOCompany).filter(or_(
            IPOCompany.status == "active", IPOCompany.manually_tracked.is_(True)
        ))
        if stage:
            query = query.filter(IPOCompany.stage == stage)
        if exchange:
            query = query.filter(IPOCompany.exchange == exchange)
        if listing_board:
            query = query.filter(IPOCompany.listing_board == listing_board)
        company_text = str(company_name or "").strip()
        if company_text:
            query = query.filter(IPOCompany.company_name.contains(company_text, autoescape=True))

        total = query.count()
        if user_id is not None:
            query = query.outerjoin(UserPin, and_(
                UserPin.user_id == user_id, UserPin.item_type == "ipo",
                func.cast(UserPin.item_key, BigInteger) == IPOCompany.id,
            ))
        if sort_by == "planned_raise":
            # 拟融资金额倒序：置顶优先 + 金额倒序（无金额排在最后）+ 更新时间/ID 兜底
            order_columns = [IPOCompany.planned_raise.desc(), IPOCompany.latest_update_date.desc(), IPOCompany.id.desc()]
        else:
            order_columns = [IPOCompany.latest_update_date.desc(), IPOCompany.id.desc()]
        if user_id is not None:
            order_columns.insert(0, case((UserPin.id.isnot(None), 0), else_=1))
        ipos = (
            query.order_by(*order_columns)
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "has_previous": page > 1,
            "has_next": page * page_size < total,
            "items": [self._format_ipo(ipo, user_id) for ipo in ipos],
            "filter_options": self._get_filter_options(),
        }

    def _get_filter_options(self) -> dict:
        exchanges = (
            self.db.query(IPOCompany.exchange)
            .filter(or_(IPOCompany.status == "active", IPOCompany.manually_tracked.is_(True)), IPOCompany.exchange.isnot(None))
            .distinct().order_by(IPOCompany.exchange).all()
        )
        boards = (
            self.db.query(IPOCompany.listing_board)
            .filter(or_(IPOCompany.status == "active", IPOCompany.manually_tracked.is_(True)), IPOCompany.listing_board.isnot(None))
            .distinct().order_by(IPOCompany.listing_board).all()
        )
        available_exchanges = {value for (value,) in exchanges if value}
        return {
            "exchanges": STANDARD_EXCHANGES + sorted(available_exchanges - set(STANDARD_EXCHANGES)),
            "listing_boards": [value for (value,) in boards if value],
        }

    def get_ipo_detail(self, ipo_id: int) -> dict:
        ipo = self.db.query(IPOCompany).filter(IPOCompany.id == ipo_id).first()
        if not ipo:
            return {"detail": "IPO记录不存在"}

        beneficiaries = (
            self.db.query(IPOBeneficiary)
            .filter(IPOBeneficiary.ipo_id == ipo_id)
            .order_by(IPOBeneficiary.benefit_rank)
            .all()
        )

        return {
            "ipo": self._format_ipo(ipo),
            "beneficiaries": [self._format_beneficiary(b) for b in beneficiaries],
        }

    def get_beneficiaries(self, ipo_id: int) -> dict:
        beneficiaries = (
            self.db.query(IPOBeneficiary)
            .filter(IPOBeneficiary.ipo_id == ipo_id)
            .order_by(IPOBeneficiary.benefit_rank)
            .all()
        )
        return {
            "beneficiaries": [self._format_beneficiary(b) for b in beneficiaries]
        }

    def set_pin(self, user_id, ipo_id, pinned):
        if not self.db.query(IPOCompany.id).filter(IPOCompany.id == ipo_id).first():
            raise ValueError("IPO记录不存在")
        row = self.db.query(UserPin).filter_by(user_id=user_id, item_type="ipo", item_key=str(ipo_id)).first()
        if pinned and not row:
            self.db.add(UserPin(user_id=user_id, item_type="ipo", item_key=str(ipo_id)))
        elif not pinned and row:
            self.db.delete(row)
        self.db.commit()
        return {"id": ipo_id, "is_pinned": bool(pinned)}

    def _format_ipo(self, ipo: IPOCompany, user_id=None) -> dict:
        stage_labels = {
            "pre_disclosure": "预披露",
            "accepted": "已受理",
            "inquiry": "问询中",
            "committee": "上会审核",
            "registered": "已注册",
            "issued": "已发行",
        }
        is_pinned = False if user_id is None else self.db.query(UserPin.id).filter_by(
            user_id=user_id, item_type="ipo", item_key=str(ipo.id)
        ).first() is not None
        return {
            "id": ipo.id,
            "company_name": ipo.company_name,
            "stock_name": ipo.stock_name,
            "stock_code": ipo.stock_code,
            "industry": ipo.industry,
            "exchange": ipo.exchange,
            "listing_board": ipo.listing_board,
            "expected_listing_date": str(ipo.expected_listing_date) if ipo.expected_listing_date else None,
            "stage": ipo.stage,
            "stage_label": stage_labels.get(ipo.stage, ipo.stage),
            "sponsor": ipo.sponsor,
            "accepted_date": str(ipo.accepted_date) if ipo.accepted_date else None,
            "meeting_date": str(ipo.meeting_date) if ipo.meeting_date else None,
            "prospectus_url": ipo.prospectus_url,
            "planned_raise": float(ipo.planned_raise) if ipo.planned_raise else None,
            "disclosure_date": str(ipo.disclosure_date) if ipo.disclosure_date else None,
            "latest_update_date": str(ipo.latest_update_date) if ipo.latest_update_date else None,
            "latest_news": ipo.latest_news,
            "latest_news_source_url": ipo.latest_news_source_url,
            "latest_news_updated_at": format_shanghai(ipo.latest_news_updated_at),
            "manually_tracked": bool(ipo.manually_tracked),
            "is_pinned": is_pinned,
        }

    @staticmethod
    def _format_beneficiary(b):
        return {
            "stock_code": b.stock_code, "stock_name": b.stock_name,
            "benefit_type": b.benefit_type, "benefit_score": float(b.benefit_score),
            "benefit_rank": b.benefit_rank, "benefit_reason": b.benefit_reason,
            "holding_ratio": float(b.holding_ratio) if b.holding_ratio is not None else None,
            "source_url": b.source_url, "ai_model": b.ai_model,
            "analyzed_at": str(b.analyzed_at) if b.analyzed_at else None,
        }
