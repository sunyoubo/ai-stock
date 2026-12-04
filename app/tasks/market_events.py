"""每日市场事件 Top3 同步任务。

每天早上 08:00 由 APScheduler 触发：用 AI 联网分析最近对 A 股/港股股市有较大影响、
比较确定能影响对应上市公司股价的最新重要事件，选出 Top3 写入"市场事件"
（historical_events.category=market_event），供"今日一览 → 最新事件"卡片展示。

去重：按事件标题归一化判定，已存在（含近似标题）的事件不重复写入。
"""
import logging
import re

from app.core.database import SessionLocal
from app.models.event import HistoricalEvent
from app.services.event_service import EventService
from app.services.event_ai_service import EventAIService

logger = logging.getLogger(__name__)


def _norm_event_title(title):
    """归一化事件标题用于去重：去空白/标点/常见修饰词，统一英文小写。"""
    if not title:
        return ""
    s = str(title).lower()
    s = re.sub(r"[^\w\u4e00-\u9fff]+", "", s)      # 去所有空白、标点
    s = re.sub(r"(重大|最新|市场|突发|刚发生|重磅)", "", s)  # 去常见前导修饰
    return s


def _is_duplicate(title, existing_norms):
    """标题去重：归一化完全相等，或较长一方包含另一方（避免同一事件换措辞）。"""
    norm = _norm_event_title(title)
    if not norm:
        return False
    for pre in existing_norms:
        if not pre:
            continue
        if norm == pre or (len(norm) >= 4 and len(pre) >= 4 and (norm in pre or pre in norm)):
            return True
    return False


def sync_market_top3():
    """AI 联网分析当日对股市影响最大的 Top3 事件并写入市场事件（去重）。"""
    db = SessionLocal()
    stats = {"success": False, "new": 0, "skipped": 0, "failed": 0, "total": 0}
    try:
        # 已有市场事件的归一化标题集合，用于去重
        existing_norms = [
            _norm_event_title(ev.title)
            for ev in db.query(HistoricalEvent.title)
            .filter(HistoricalEvent.category == "market_event")
            .all()
        ]
        existing_norms = [n for n in existing_norms if n]

        try:
            events = EventAIService(db).analyze_market_top3()
        except Exception as exc:
            stats["reason"] = f"AI 联网分析失败：{exc}"
            logger.warning("sync_market_top3 AI analyze failed: %s", exc)
            return stats

        stats["total"] = len(events)
        service = EventService(db)
        for ev in events:
            title = str(ev.get("title") or "").strip()
            if not title:
                stats["failed"] += 1
                continue
            if _is_duplicate(title, existing_norms):
                stats["skipped"] += 1
                continue
            try:
                service.create_market_event_from_analysis(ev)
                existing_norms.append(_norm_event_title(title))
                stats["new"] += 1
            except Exception as exc:
                db.rollback()
                stats["failed"] += 1
                logger.warning("sync_market_top3 insert failed for '%s': %s", title, exc)
        stats["success"] = True
        return stats
    finally:
        db.close()
