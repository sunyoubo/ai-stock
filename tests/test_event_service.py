from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.event import HistoricalEvent
from app.services.event_service import EventService


def _sync_threads(monkeypatch):
    """把 ai_analyze 后台 AI 线程替换为同步执行，保证测试确定性。"""
    class _SyncThread:
        def __init__(self, target=None, args=(), kwargs=None, **kw):
            self._target, self._args, self._kwargs = target, args, kwargs or {}
        def start(self):
            self._target(*self._args, **self._kwargs)
    monkeypatch.setattr("app.services.event_service.threading.Thread", _SyncThread)


def _make_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'event.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), engine


def test_create_event_with_index_adjustment_and_affected_companies(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = EventService(db)
        created = svc.create({
            "title": "沪深300指数6月底调仓",
            "event_date": "2026-06-26",
            "category": "index_adjustment",
            "sub_category": "指数调仓",
            "description": "调出部分成分股，调入新能源公司",
            "keywords": "指数调仓,沪深300,成分股",
            "affected_industries": ["光伏", "新能源"],
            "impact_duration_days": 30,
            "affected_companies": [
                {"name": "调出股份", "symbol": "600001", "direction": "调出", "change_pct": -8.5, "period": "1周", "note": "调出后股价下跌"},
                {"name": "调入科技", "symbol": "300001", "direction": "调入", "change_pct": 12.3, "period": "1月", "note": "调入后资金流入"},
                {"name": "", "symbol": "xxx", "direction": "调入"},  # 缺 name，应被清洗剔除
            ],
        })
        assert created["category_label"] == "指数调整"
        assert len(created["affected_companies"]) == 2
        comps = created["affected_companies"]
        assert comps[0]["name"] == "调出股份" and comps[0]["direction"] == "调出" and comps[0]["change_pct"] == -8.5
        assert comps[1]["direction"] == "调入"
    finally:
        db.close(); engine.dispose()


def test_affected_companies_dirty_data_normalized(tmp_path):
    """脏数据：非法 direction 回落'关注'，非法 change_pct 置 None，缺 name 剔除。"""
    from app.services.event_service import EventService as S
    cleaned = S._normalize_companies([
        {"name": "  甲公司  ", "symbol": "", "direction": "诡异方向", "change_pct": "abc", "period": "", "note": None},
        {"name": "乙公司", "direction": "调出", "change_pct": "-3.2"},
        {},  # 非 dict 或空
        None,
    ])
    assert [c["name"] for c in cleaned] == ["甲公司", "乙公司"]
    assert cleaned[0]["direction"] == "关注"
    assert cleaned[0]["change_pct"] is None
    assert cleaned[1]["change_pct"] == -3.2


def test_list_filters_by_index_adjustment_category(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = EventService(db)
        svc.create({"title": "指数调仓A", "event_date": "2026-06-26", "category": "index_adjustment", "description": "x"})
        svc.create({"title": "加息事件", "event_date": "2026-06-26", "category": "macro_economy", "description": "y"})
        assert svc.get_list(category="index_adjustment")["total"] == 1
        assert svc.get_list()["total"] == 2
        # 关键词搜索
        assert svc.get_list(keyword="指数")["total"] == 1
    finally:
        db.close(); engine.dispose()


def test_ai_analyze_applies_only_returned_fields(tmp_path, monkeypatch):
    """AI 返回的字段被应用，缺失字段不被覆盖。"""
    db, engine = _make_db(tmp_path)
    try:
        svc = EventService(db)
        ev = svc.create({"title": "事件X", "event_date": "2026-01-01", "category": "index_adjustment",
                         "description": "原描述", "response_strategy": "原有策略"})
        fake_data = {
            "affected_industries": ["行业1", "行业2"],
            "affected_companies": [{"name": "公司A", "symbol": "000001", "direction": "利好", "change_pct": 5}],
            "impact_duration_days": 15,
            "response_strategy": None,  # 已有值不应被 None 覆盖
            "lessons_learned": "经验总结",
            "impact_note": "整体上涨",
            "keywords": "k1,k2",
        }
        # 注入假数据
        def fake_analyze(*a, **kw):
            return fake_data
        monkeypatch.setattr("app.services.event_service.EventAIService.analyze", fake_analyze)
        _sync_threads(monkeypatch)
        pending = svc.ai_analyze(ev["id"])
        assert pending.get("ai_pending") is True
        db.expire_all()
        updated = svc._format(db.query(HistoricalEvent).filter_by(id=ev["id"]).one())
        assert updated["affected_industries"] == ["行业1", "行业2"]
        assert updated["affected_companies"][0]["name"] == "公司A"
        assert updated["impact_duration_days"] == 15
        assert updated["response_strategy"] == "原有策略"  # 未被覆盖
        assert updated["lessons_learned"] == "经验总结"
        assert "【AI影响分析】整体上涨" in updated["description"]
    finally:
        db.close(); engine.dispose()


def test_event_knowledge_seed_data_valid(tmp_path):
    """行业经验知识库种子数据：title 唯一、category 合法、可全部插入。"""
    from datetime import date
    from sqlalchemy import func
    from app.services.event_knowledge_seed import KNOWLEDGE
    db, engine = _make_db(tmp_path)
    valid_cats = {"macro_economy", "international", "domestic_policy", "market", "index_adjustment"}
    try:
        titles = [k["title"] for k in KNOWLEDGE]
        assert len(titles) == len(set(titles)), "种子数据 title 不允许重复"
        assert len(KNOWLEDGE) >= 20, "行业经验知识库应包含足够的事件条目"
        for k in KNOWLEDGE:
            assert k["category"] in valid_cats, f"非法 category: {k['title']}"
            assert k["event_date"] and len(k["event_date"]) == 10
            assert len(k["description"]) > 50, f"描述过短: {k['title']}"
        # 全部插入
        for k in KNOWLEDGE:
            db.add(HistoricalEvent(
                title=k["title"],
                event_date=date.fromisoformat(k["event_date"]),
                category=k["category"],
                sub_category=k.get("sub_category"),
                description=k["description"],
                keywords=k.get("keywords"),
                affected_industries=k.get("affected_industries"),
                affected_companies=k.get("affected_companies"),
                response_strategy=k.get("response_strategy"),
                lessons_learned=k.get("lessons_learned"),
            ))
        db.commit()
        total = db.query(HistoricalEvent).count()
        assert total == len(KNOWLEDGE)
    finally:
        db.close(); engine.dispose()
