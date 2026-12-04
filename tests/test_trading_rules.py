"""历史经验（股票操作行为准则 trading_rules）测试。

- CRUD：create/update/delete/get_list；
- 校验：准则必填、空值拒绝；
- 排序：按 sort_order 升序展示。
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.trading_rule import TradingRule
from app.services.trading_rule_service import TradingRuleService


def _make_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'rules.db'}")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), engine


def test_create_and_list_ordering(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = TradingRuleService(db)
        svc.create("第二条准则", reason="原因B", sort_order=1)
        svc.create("第一条准则", reason="原因A", sort_order=0)
        out = svc.get_list()
        assert out["total"] == 2
        titles = [i["rule"] for i in out["items"]]
        assert titles == ["第一条准则", "第二条准则"]  # 按 sort_order 升序
        assert out["items"][0]["reason"] == "原因A"
    finally:
        db.close(); engine.dispose()


def test_create_blank_rule_rejected(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = TradingRuleService(db)
        import pytest
        with pytest.raises(ValueError):
            svc.create("   ")
    finally:
        db.close(); engine.dispose()


def test_update_and_delete(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        svc = TradingRuleService(db)
        created = svc.create("旧准则", reason="旧原因", sort_order=0)
        rid = created["id"]

        updated = svc.update(rid, {"rule": "新准则", "reason": "新原因"})
        assert updated["rule"] == "新准则"
        assert updated["reason"] == "新原因"

        svc.delete(rid)
        out = svc.get_list()
        assert out["total"] == 0
    finally:
        db.close(); engine.dispose()


def test_update_nonexistent(tmp_path):
    db, engine = _make_db(tmp_path)
    try:
        import pytest
        with pytest.raises(ValueError):
            TradingRuleService(db).update(999, {"rule": "x"})
    finally:
        db.close(); engine.dispose()
