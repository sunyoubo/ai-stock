from typing import Optional
from datetime import date
import logging
import threading

from sqlalchemy.orm import Session

from app.models.event import HistoricalEvent, EventMarketImpact
from app.analysis.event_matcher import EventMatcher
from app.services.event_ai_service import EventAIService


logger = logging.getLogger(__name__)


class EventService:
    def __init__(self, db: Session):
        self.db = db

    def get_list(self, category: Optional[str] = None, keyword: Optional[str] = None,
                 type: Optional[str] = None, page: int = 1, page_size: int = 20) -> dict:
        """事件列表。type=cycle 只返回周期事件（category 非 market_event）；
        type=market 只返回市场事件（category=market_event）；None 返回全部。"""
        query = self.db.query(HistoricalEvent)
        if type == "market":
            query = query.filter(HistoricalEvent.category == "market_event")
        elif type == "cycle":
            query = query.filter(HistoricalEvent.category != "market_event")
        elif category:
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
            "total_pages": (total + page_size - 1) // page_size if page_size else 1,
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

    def ai_analyze(self, event_id: int, instruction: str = None) -> dict:
        """用 AI 联网补全/分析事件的影响字段，后台异步执行，前端不阻塞。

        校验通过后立即返回 pending；AI 联网分析在后台线程执行并落库。
        """
        event = self.db.query(HistoricalEvent).filter(HistoricalEvent.id == event_id).first()
        if not event:
            raise ValueError("事件不存在")
        title = event.title
        event_date = str(event.event_date) if event.event_date else None
        description = event.description or ""
        category = event.category
        has_ai_note = "[AI影响分析]" in description

        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())
        threading.Thread(
            target=self._run_ai_analyze,
            args=(event_id, title, event_date, description, category),
            kwargs={"session_factory": bg_factory, "instruction": instruction},
            daemon=True,
        ).start()
        return {"id": event_id, "status": "pending", "ai_pending": True}

    def _run_ai_analyze(self, event_id, title, event_date, description, category,
                        session_factory, instruction=None):
        """后台线程：用独立数据库会话为事件运行 AI 联网分析并落库。"""
        db = session_factory()
        try:
            event = db.query(HistoricalEvent).filter(HistoricalEvent.id == event_id).first()
            if event is None:
                return
            try:
                data = EventAIService(db).analyze(
                    title=event.title or title,
                    event_date=str(event.event_date) if event.event_date else event_date,
                    description=event.description or description,
                    category=event.category or category,
                    instruction=instruction,
                )
            except Exception:
                db.rollback()
                logger.exception("Background event AI analyze failed: event_id=%s", event_id)
                return
            EventService(db)._apply_ai(event, data)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Background event AI analyze completion failed: event_id=%s", event_id)
        finally:
            db.close()

    def _apply_ai(self, event, data):
        """仅覆盖 AI 返回且非空的字段，避免部分分析清空用户已有输入。"""
        def pick(src, dst, transform=lambda v: v):
            if isinstance(src, dict) and src.get(dst) not in (None, ""):
                setattr(event, dst, transform(src.get(dst)))

        pick(data, "keywords")
        impact_days = data.get("impact_duration_days")
        if impact_days not in (None, ""):
            try:
                event.impact_duration_days = int(impact_days)
            except (TypeError, ValueError):
                pass  # 无法解析的天数忽略，不覆盖已有值
        pick(data, "response_strategy")
        pick(data, "lessons_learned")
        # 市场事件：市场影响方向（正向/负向）
        direction = (data.get("market_direction") or "").strip()
        if direction in {"正向", "负向", "中性", "不确定"}:
            event.market_direction = direction
        if data.get("affected_industries"):
            event.affected_industries = data["affected_industries"]
        if data.get("affected_companies"):
            event.affected_companies = self._normalize_companies(data["affected_companies"])
        # impact_note 追加到描述末尾作为影响结果概述（不覆盖手写描述）
        note = (data.get("impact_note") or "").strip()
        if note:
            event.description = f"{event.description}\n\n【AI影响分析】{note}".strip()

    def create(self, data: dict, user_id: int = None) -> dict:
        event_date = self._parse_date(data.get("event_date"))
        event = HistoricalEvent(
            title=data["title"],
            event_date=event_date,
            category=data["category"],
            sub_category=data.get("sub_category"),
            description=data["description"],
            keywords=data.get("keywords"),
            affected_markets=data.get("affected_markets"),
            affected_industries=data.get("affected_industries"),
            affected_companies=self._normalize_companies(data.get("affected_companies")),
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

    def create_market_event(self, title: str, description: str = None, user_id: int = None) -> dict:
        """创建一条市场事件，AI 联网补全在后台异步执行，前端不阻塞。

        用户通常只给一个标题/一句话消息，AI 在后台补充：事件详情、发生时间、
        影响的行业/公司、对股票市场的影响方向（正向/负向）。
        """
        title = str(title or "").strip()
        if not title:
            raise ValueError("市场事件标题不能为空")
        now = date.today()
        event = HistoricalEvent(
            title=title[:200],
            event_date=now,
            category="market_event",
            description=(description or "").strip() or title,
            created_by=user_id,
        )
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)
        event_id = event.id
        event_title = event.title
        event_desc = event.description or ""
        event_date = str(event.event_date)

        from sqlalchemy.orm import sessionmaker
        bg_factory = sessionmaker(bind=self.db.get_bind())
        threading.Thread(
            target=self._run_market_event_ai,
            args=(event_id, event_title, event_date, event_desc),
            kwargs={"session_factory": bg_factory},
            daemon=True,
        ).start()
        result = self._format(event)
        result["ai_pending"] = True
        result["status"] = "pending"
        return result

    def _run_market_event_ai(self, event_id, title, event_date, description, session_factory):
        """后台线程：为市场事件运行 AI 联网补全并落库。AI 失败不影响事件记录本身。"""
        db = session_factory()
        try:
            event = db.query(HistoricalEvent).filter(HistoricalEvent.id == event_id).first()
            if event is None:
                return
            try:
                data = EventAIService(db).analyze(
                    title=event.title or title,
                    event_date=str(event.event_date) if event.event_date else event_date,
                    description=event.description or description,
                    category="market_event",
                    instruction="这是一条实时市场事件，请联网核实其发生时间、对股票市场及各行业/公司的影响方向（利好/利空）。",
                )
                EventService(db)._apply_ai(event, data)
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Background market event AI failed: event_id=%s", event_id)
        except Exception:
            db.rollback()
            logger.exception("Background market event AI completion failed: event_id=%s", event_id)
        finally:
            db.close()

    def create_market_event_from_analysis(self, data: dict, user_id: int = None) -> dict:
        """直接按已分析的结构化结果写入一条市场事件（不重复调用 AI）。

        供每日定时任务使用：data 来自 EventAIService.analyze_market_top3() 的单个
        事件条目（含 title/event_date/description/affected_industries/
        affected_companies/market_direction/impact_note 等）。
        """
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValueError("市场事件标题不能为空")
        description = str(data.get("description") or "").strip() or title
        note = (data.get("impact_note") or "").strip()
        if note and note not in description:
            description = f"{description}\n\n【AI影响分析】{note}".strip()
        event_date = None
        raw_date = data.get("event_date")
        if raw_date:
            try:
                event_date = date.fromisoformat(str(raw_date)[:10])
            except ValueError:
                event_date = None
        event = HistoricalEvent(
            title=title[:200],
            event_date=event_date or date.today(),
            category="market_event",
            description=description,
            keywords=str(data.get("keywords") or "").strip() or None,
            affected_industries=data.get("affected_industries") or None,
            affected_companies=self._normalize_companies(data.get("affected_companies")),
            market_direction=(data.get("market_direction") or "").strip() or None,
            created_by=user_id,
        )
        self.db.add(event)
        self.db.commit()
        self.db.refresh(event)
        return self._format(event)

    def _format(self, e: HistoricalEvent) -> dict:
        category_labels = {
            "macro_economy": "宏观经济",
            "international": "国际事件",
            "domestic_policy": "国内政策",
            "market": "市场事件",
            "index_adjustment": "指数调整",
            "market_event": "市场事件",
        }
        companies = e.affected_companies or []
        # 利好侧：利好/调入/关注（关注=受关注核心标的，归入利好展示侧）
        good_dirs = {"利好", "调入", "关注"}
        bad_dirs = {"利空", "调出"}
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
            "affected_companies": companies,
            "good_companies": [c for c in companies if c.get("direction") in good_dirs],
            "bad_companies": [c for c in companies if c.get("direction") in bad_dirs],
            "good_industries": e.affected_industries or [],
            "bad_industries": [],
            "specific_impact": self._extract_impact(e.description),
            "impact_duration_days": e.impact_duration_days,
            "response_strategy": e.response_strategy,
            "lessons_learned": e.lessons_learned,
            "market_direction": e.market_direction,
        }

    @staticmethod
    def _extract_impact(description: str) -> str:
        """从描述中提取【对市场影响】段落作为'具体影响'展示；无则返回空。"""
        if not description:
            return ""
        # 提取【对市场影响】... 到下一个 【 标题或末尾
        marker = "【对市场影响】"
        idx = description.find(marker)
        if idx == -1:
            return ""
        seg = description[idx + len(marker):]
        nxt = seg.find("【")
        if nxt != -1:
            seg = seg[:nxt]
        return seg.strip()

    @staticmethod
    def _parse_date(value):
        """将 YYYY-MM-DD 字符串或 date 对象解析为 date；缺失/非法抛出 ValueError。"""
        if value is None or value == "":
            raise ValueError("事件日期不能为空")
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            raise ValueError("无效的日期格式，应为 YYYY-MM-DD")

    @staticmethod
    def _normalize_companies(items):
        """清洗受影响公司列表，剔除缺关键字段的脏数据；Stock 层面关系不落库。"""
        if not items:
            return None
        cleaned = []
        allowed_directions = {"调入", "调出", "关注", "利好", "利空"}
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            direction = str(item.get("direction") or "").strip()
            if direction and direction not in allowed_directions:
                direction = "关注"
            try:
                change_pct = float(item["change_pct"]) if item.get("change_pct") not in (None, "") else None
            except (TypeError, ValueError):
                change_pct = None
            cleaned.append({
                "symbol": str(item.get("symbol") or "").strip() or None,
                "name": name[:100],
                "direction": direction or "关注",
                "change_pct": change_pct,
                "period": str(item.get("period") or "").strip()[:50] or None,
                "note": str(item.get("note") or "").strip()[:1000] or None,
            })
        return cleaned or None
