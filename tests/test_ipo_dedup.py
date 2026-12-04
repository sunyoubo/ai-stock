"""IPO 去重工具与防重入逻辑测试。"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.ipo import IPOCompany
from app.analysis.ipo_dedup import normalize_ipo_name, find_existing_ipo


def _db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'ipo_dup.db'}")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def _ipo(db, name, code=None, tracked=False, **kw):
    r = IPOCompany(company_name=name, stock_code=code, stage="inquiry",
                   status="active", manually_tracked=tracked)
    for k, v in kw.items():
        setattr(r, k, v)
    db.add(r)
    db.flush()
    return r


@pytest.mark.parametrize("raw,expected", [
    ("江苏冠联新材料科技股份有限公司", "江苏冠联新材料科技"),
    ("江苏冠联新材料科技", "江苏冠联新材料科技"),
    ("蜜雪冰城股份有限公司", "蜜雪冰城"),
    ("正和汽车科技(十堰)股份有限公司", "正和汽车科技"),
    ("赫基(中国)集团股份有限公司", "赫基"),
    ("哈尔滨银行", "哈尔滨银行"),
    ("大通(福建)新材料股份有限公司", "大通新材料"),
    ("  XX有限公司 ", "XX"),  # 前后空白剥离
])
def test_normalize_ipo_name(raw, expected):
    assert normalize_ipo_name(raw) == expected


def test_find_existing_by_normalized_name(tmp_path):
    """归一化名称命中即视为已存在（同名不同后缀）。"""
    _, db = _db(tmp_path)
    _ipo(db, "蜜雪冰城股份有限公司", code="A001")
    db.commit()
    found = find_existing_ipo(db, company_name="蜜雪冰城")
    assert found is not None
    assert found.company_name == "蜜雪冰城股份有限公司"


def test_find_existing_by_stock_code(tmp_path):
    """非空股票代码相同即视为已存在。"""
    _, db = _db(tmp_path)
    keeper = _ipo(db, "甲公司", code="600001")
    db.commit()
    found = find_existing_ipo(db, company_name="乙公司", stock_code="600001")
    assert found is not None
    assert found.id == keeper.id


def test_find_existing_none_for_distinct(tmp_path):
    """不同归一化名称且不同代码时不误判。"""
    _, db = _db(tmp_path)
    _ipo(db, "甲公司", code="600001")
    db.commit()
    assert find_existing_ipo(db, company_name="完全不同公司") is None
    assert find_existing_ipo(db, company_name="完全不同公司", stock_code="999999") is None


def test_find_existing_prefers_manually_tracked(tmp_path):
    """多候选时优先返回手动跟踪记录。"""
    _, db = _db(tmp_path)
    untracked = _ipo(db, "蜜雪冰城股份有限公司", code="A001", tracked=False)
    tracked = _ipo(db, "蜜雪冰城", code="A001", tracked=True)
    db.commit()
    found = find_existing_ipo(db, company_name="蜜雪冰城", stock_code="A001")
    assert found.id == tracked.id
    assert found.id != untracked.id


def test_find_existing_merges_by_name_not_false_positive(tmp_path):
    """归一化后名称相像但不同的公司不应误合并。"""
    _, db = _db(tmp_path)
    _ipo(db, "华海城股份", code="X1")  # 归一化为"华海城"
    db.commit()
    # "华海天城"归一化后仍是"华海天城"，与"华海城"不同 -> 不应命中
    assert find_existing_ipo(db, company_name="华海天城股份") is None
