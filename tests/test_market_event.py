"""市场事件（事件分析 · 市场事件）测试。

- get_list 按 type（cycle/market）过滤；
- create_market_event 创建市场事件并让 AI 补全影响；AI 失败时仍保留标题记录（抛错）；
- _format 输出 market_direction。
"""
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.event import HistoricalEvent
from app.services.event_service import EventService
from app.services.event_ai_service import EventAIService


def _sync_threads(monkeypatch):
    """把 create_market_event 后台 AI 线程替换为同步执行，保证测试确定性。"""
    class _SyncThread:
        def __init__(self, target=None, args=(), kwargs=None, **kw):
            self._target, self._args, self._kwargs = target, args, kwargs or {}
        def start(self):
            self._target(*self._args, **self._kwargs)
    monkeypatch.setattr("app.services.event_service.threading.Thread", _SyncThread)


def _make_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'me.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), engine


def _seed(db):
    db.add(HistoricalEvent(title="周期甲", event_date=date(2026, 1, 5), category="macro_economy",
                           description="d1"))
    db.add(HistoricalEvent(title="周期乙", event_date=date(2026, 2, 5), category="market",
                           description="d2"))
    db.add(HistoricalEvent(title="市场乙", event_date=date(2026, 3, 5), category="market_event",
                           description="d3", market_direction="正向"))
    db.commit()


def test_get_list_type_filter(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        _seed(db)
        svc = EventService(db)
        cycle = svc.get_list(type="cycle")["items"]
        market = svc.get_list(type="market")["items"]
        all_items = svc.get_list()["items"]
        assert len(cycle) == 2  # 周期甲乙（不含 market_event）
        assert all(e["category"] != "market_event" for e in cycle)
        assert len(market) == 1 and market[0]["title"] == "市场乙"
        assert len(all_items) == 3
    finally:
        db.close(); engine.dispose()


def test_market_event_format_outputs_direction(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        _seed(db)
        svc = EventService(db)
        row = db.query(HistoricalEvent).filter_by(category="market_event").first()
        fmt = svc._format(row)
        assert fmt["market_direction"] == "正向"
        assert fmt["category_label"] == "市场事件"
    finally:
        db.close(); engine.dispose()


def test_create_market_event_fills_ai(tmp_path, monkeypatch):
    db, engine = _make_db(tmp_path)
    try:
        def fake_analyze(self, title, event_date=None, description="", category=None, instruction=None):
            return {
                "affected_industries": ["AI算力", "光模块"],
                "affected_companies": [
                    {"symbol": "300308", "name": "中际旭创", "direction": "利好", "note": "受益"},
                ],
                "market_direction": "正向",
                "impact_duration_days": 7,
            }
        monkeypatch.setattr(EventAIService, "analyze", fake_analyze)
        _sync_threads(monkeypatch)
        svc = EventService(db)
        out = svc.create_market_event("英伟达宣布建设AI基站")
        assert out["category"] == "market_event"
        assert out["category_label"] == "市场事件"
        assert out.get("ai_pending") is True
        db.expire_all()
        # 后台同步已完成补全，重新读取事件验证
        row = db.query(HistoricalEvent).filter_by(title="英伟达宣布建设AI基站").one()
        fmt = svc._format(row)
        assert fmt["market_direction"] == "正向"
        assert "AI算力" in (fmt.get("affected_industries") or [])
        assert any(c["name"] == "中际旭创" for c in fmt.get("affected_companies") or [])
        assert fmt["event_date"] == str(date.today())
    finally:
        db.close(); engine.dispose()


def test_create_market_event_blank_title_rejected(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = EventService(db)
        with pytest.raises(ValueError):
            svc.create_market_event("   ")
    finally:
        db.close(); engine.dispose()


def test_create_market_event_ai_failure_keeps_record(tmp_path, monkeypatch):
    db, engine = _make_db(tmp_path)
    try:
        def boom(self, **kwargs):
            raise ValueError("连接失败")
        monkeypatch.setattr(EventAIService, "analyze", boom)
        _sync_threads(monkeypatch)
        svc = EventService(db)
        # 前端不阻塞：即使 AI 失败，事件也立即创建成功并返回，不抛错。
        out = svc.create_market_event("市场消息标题")
        assert out["category"] == "market_event"
        assert out.get("ai_pending") is True
        # 标题记录仍在库中，便于用户后续重试
        row = db.query(HistoricalEvent).filter_by(title="市场消息标题").first()
        assert row is not None and row.category == "market_event"
    finally:
        db.close(); engine.dispose()


# ---- 每日 Top3 定时任务：create_market_event_from_analysis / 去重 / 卡片数据源 ----

def test_create_market_event_from_analysis_no_ai_call(tmp_path, monkeypatch):
    """直接按结构化结果写入市场事件，不触发 AI 分析调用。"""
    db, engine = _make_db(tmp_path)
    try:
        calls = []
        def boom(self, **kwargs):
            calls.append(1)
            raise AssertionError("不应重新调用 AI")
        monkeypatch.setattr(EventAIService, "analyze", boom)
        svc = EventService(db)
        out = svc.create_market_event_from_analysis({
            "title": "央行宣布降准",
            "event_date": "2026-09-01",
            "description": "央行宣布降准0.5个百分点",
            "impact_note": "对金融地产板块利好，市场整体偏暖",
            "affected_industries": ["银行", "房地产"],
            "affected_companies": [
                {"symbol": "600036", "name": "招商银行", "direction": "利好", "note": "受益"},
                {"symbol": "000002", "name": "万科A", "direction": "利好", "note": "受益"},
            ],
            "market_direction": "正向",
        })
        assert calls == []
        assert out["category"] == "market_event"
        assert out["event_date"] == "2026-09-01"
        assert out["market_direction"] == "正向"
        assert "银行" in (out.get("affected_industries") or [])
        assert "【AI影响分析】" in out["description"]
        assert len(out.get("affected_companies") or []) == 2
    finally:
        db.close(); engine.dispose()


def test_market_top3_dedup_functions():
    """标题归一化与去重判定：完全相等 / 包含关系判重。"""
    from app.tasks.market_events import _norm_event_title, _is_duplicate
    assert _norm_event_title("英伟达打造CPO一体交换机") == _norm_event_title(" 英伟达，打造CPO一体交换机！")
    # 正常化后相同 → 判重
    assert _is_duplicate("英伟达打造CPO一体交换机", [_norm_event_title("英伟达打造CPO一体交换机")])
    # 包含关系（措辞换序/加字）→ 判重
    assert _is_duplicate("央行宣布降准0.5个百分点", [_norm_event_title("央行宣布降准")])
    # 完全无关事件 → 不判重
    assert not _is_duplicate("新能源车补贴新政出台", [_norm_event_title("央行宣布降准")])


def test_latest_market_events_returns_top3_by_date(tmp_path):
    """今日一览卡片数据源：市场事件按日期倒序取最新 3 条。"""
    db, engine = _make_db(tmp_path)
    try:
        from app.services.dashboard_service import DashboardService
        db.add_all([
            HistoricalEvent(title="旧事件", event_date=date(2026, 1, 1), category="market_event",
                            description="a", market_direction="正向"),
            HistoricalEvent(title="中事件", event_date=date(2026, 2, 1), category="market_event",
                            description="b", market_direction="负向"),
            HistoricalEvent(title="新事件A", event_date=date(2026, 3, 1), category="market_event",
                            description="c", market_direction="正向"),
            HistoricalEvent(title="新事件B", event_date=date(2026, 3, 2), category="market_event",
                            description="d", market_direction="中性"),
            # 周期事件不应出现在最新事件里
            HistoricalEvent(title="周期事件", event_date=date(2026, 3, 3), category="macro_economy",
                            description="e"),
        ])
        db.commit()
        svc = DashboardService(db)
        latest = svc._get_latest_market_events()
        assert len(latest) == 3
        titles = [e["title"] for e in latest]
        assert titles == ["新事件B", "新事件A", "中事件"]  # 倒序含market_event，排除周期事件
        assert latest[0]["market_direction"] == "中性"
    finally:
        db.close(); engine.dispose()
