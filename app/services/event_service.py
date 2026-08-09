from typing import Optional
from datetime import date

from sqlalchemy.orm import Session

from app.models.event import HistoricalEvent, EventMarketImpact
from app.analysis.event_matcher import EventMatcher


class EventService:
    def __init__(self, db: Session):
        self.db = db

    def get_list(self, category: Optional[str] = None, keyword: Optional[str] = None,
                 page: int = 1, page_size: int = 20) -> dict:
        query = self.db.query(HistoricalEvent)
        if category:
            query = query.filter(HistoricalEvent.category == category)
        if keyword:
            query = query.filter(
                (HistoricalEvent.title.contains(keyword)) |
                (HistoricalEvent.keywords.contains(keyword))
            )

        total = query.count()
        events = (
            query.order_by(HistoricalEvent.event_date.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "items": [self._format(e) for e in events],
        }

    def get_detail(self, event_id: int) -> dict:
        event = self.db.query(HistoricalEvent).filter(HistoricalEvent.id == event_id).first()
        if not event:
            return {"detail": "事件不存在"}

        impacts = (
            self.db.query(EventMarketImpact)
            .filter(EventMarketImpact.event_id == event_id)
            .all()
        )

        return {
            "event": self._format(event),
            "impacts": [
                {
                    "market": i.market,
                    "period": i.period,
                    "index_change_pct": float(i.index_change_pct) if i.index_change_pct else None,
                    "volume_change_pct": float(i.volume_change_pct) if i.volume_change_pct else None,
                    "northbound_flow": float(i.northbound_flow) if i.northbound_flow else None,
                }
                for i in impacts
            ],
        }

    def get_similar_events(self, event_id: int) -> dict:
        event = self.db.query(HistoricalEvent).filter(HistoricalEvent.id == event_id).first()
        if not event:
            return {"detail": "事件不存在"}

        all_events = self.db.query(HistoricalEvent).filter(HistoricalEvent.id != event_id).all()
        matcher = EventMatcher()
        similar = matcher.find_similar(event, all_events, top_n=3)
        return {"similar_events": [self._format(e) for e, score in similar]}

    def create(self, data: dict, user_id: int = None) -> dict:
        event = HistoricalEvent(
            title=data["title"],
            event_date=data["event_date"],
            category=data["category"],
            sub_category=data.get("sub_category"),
            description=data["description"],
            keywords=data.get("keywords"),
            affected_markets=data.get("affected_markets"),
            affected_industries=data.get("affected_industries"),
            impact_duration_days=data.get("impact_duration_days"),
            response_strategy=data.get("response_strategy"),
            lessons_learned=data.get("lessons_learned"),
            created_by=user_id,
        )
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)

        # Add market impacts
        for impact in data.get("impacts", []):
            self.db.add(EventMarketImpact(
                event_id=event.id,
                market=impact["market"],
                period=impact["period"],
                index_change_pct=impact.get("index_change_pct"),
                volume_change_pct=impact.get("volume_change_pct"),
                northbound_flow=impact.get("northbound_flow"),
            ))
        self.db.commit()

        return self._format(event)

    def _format(self, e: HistoricalEvent) -> dict:
        category_labels = {
            "macro_economy": "宏观经济",
            "international": "国际事件",
            "domestic_policy": "国内政策",
            "market": "市场事件",
        }
        return {
            "id": e.id,
            "title": e.title,
            "event_date": str(e.event_date),
            "category": e.category,
            "category_label": category_labels.get(e.category, e.category),
            "sub_category": e.sub_category,
            "description": e.description,
            "keywords": e.keywords,
            "affected_markets": e.affected_markets,
            "affected_industries": e.affected_industries,
            "impact_duration_days": e.impact_duration_days,
            "response_strategy": e.response_strategy,
            "lessons_learned": e.lessons_learned,
        }
