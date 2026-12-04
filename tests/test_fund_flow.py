"""基金持仓异动分析模块测试（方案B：大量 + 持续）。

规则要点：
- 当期（最新完整报告期）判定“大量”：买入基金会 ≥ MIN_FUNDS 且 ≥ 卖出基金会 × NET_MARGIN；
- 前几期判定“持续”：前 PRIOR_PERIODS 期累计净方向一致，且累计同向基金会 ≥ PRIOR_MIN_ACTION；
- 各取前 TOP_N，命中关注公司的股票代码标记 is_watched。
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.base import Base
from app.models.fund import EquityFund, FundAdjustment
from app.analysis.fund_flow import (
    build_fund_flow,
    _latest_full_period,
    _report_periods,
    MIN_FUNDS,
    NET_MARGIN,
    PRIOR_MIN_ACTION,
    TOP_N,
    COVERAGE_THRESHOLD,
)

LATEST = "2026年2季度股票投资明细"      # 完整报期（覆盖 ≥ COVERAGE_THRESHOLD）
P1 = "2025年4季度股票投资明细"
P2 = "2025年3季度股票投资明细"
P3 = "2025年2季度股票投资明细"
PRIORS = [P1, P2, P3]


def _db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'ff.db'}")
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def _fund(db, code):
    f = EquityFund(fund_code=code, fund_name=f"基金{code}", market="A股基金")
    db.add(f)
    db.flush()
    return f.id


def _adj(db, fund_id, stock_code, stock_name, action, period):
    db.add(FundAdjustment(
        fund_id=fund_id, stock_code=stock_code, stock_name=stock_name,
        action=action, report_period=period,
    ))


def _fill_coverage(db, funds, base=10000):
    """用海量“填充股”把当期(LATEST)覆盖量顶到 COVERAGE_THRESHOLD 以上，保证完整报期判定成立。"""
    k = db.query(FundAdjustment.id).filter(FundAdjustment.report_period == LATEST).count()
    cnt = 0
    while k + cnt < COVERAGE_THRESHOLD:
        _adj(db, funds[cnt % len(funds)], f"F%06d" % (base + cnt), "填充股", "increase", LATEST)
        cnt += 1


def test_report_periods_sorted_desc(tmp_path):
    """报告期按时间倒序返回。"""
    _, db = _db(tmp_path)
    _adj(db, 1, "A", "甲公司", "new", P3)   # 2025年2季度
    _adj(db, 1, "A", "甲公司", "new", P1)   # 2025年4季度
    db.commit()
    assert _report_periods(db) == [P1, P3]


def test_latest_full_period_picks_large_period(tmp_path):
    """只有覆盖量达标的最近报告期才会被选为“最新完整期”。"""
    _, db = _db(tmp_path)
    # 淹没：当期覆盖不足 + 前几期少量
    for i in range(COVERAGE_THRESHOLD):
        _adj(db, 1, f"X{i:06d}", "S", "increase", LATEST)
    _adj(db, 1, "Y00001", "S", "increase", P1)
    db.commit()
    assert _latest_full_period(db, _report_periods(db)) == LATEST


def test_latest_full_period_none_when_sparse(tmp_path):
    """覆盖不足时返回 None，build_fund_flow 的 has_data=False。"""
    _, db = _db(tmp_path)
    for i in range(10):
        _adj(db, 1, f"X{i}", "S", "increase", LATEST)
    db.commit()
    flow = build_fund_flow(db)
    assert flow["has_data"] is False
    assert flow["buy"] == [] and flow["sell"] == []


def _seed_consistent(db):
    """造覆盖足够的最近期 + 前几期方向一致的股票 A(持续买入)/B(持续卖出)。
    C：当期/前几期都太弱 → 不入榜；D：当期大量买入但前几期是净卖出 → 反转不入榜。"""
    funds = [_fund(db, f"G{i:02d}") for i in range(60)]
    # A：当期 12 家买入 + 前几期累计 5 买 0 卖 → 大量买入(持续)
    for i in range(12):
        _adj(db, funds[i], "A", "甲公司", "new", LATEST)
    for i in range(5):
        _adj(db, funds[30 + i], "A", "甲公司", "increase", P1)
    # B：当期 12 家卖出 + 前几期累计 5 卖 0 买 → 大量卖出(持续)
    for i in range(12):
        _adj(db, funds[i], "B", "乙公司", "exit", LATEST)
    for i in range(5):
        _adj(db, funds[30 + i], "B", "乙公司", "decrease", P1)
    # C：当期仅 4 家买入（不达 MIN_FUNDS）→ 不入榜
    for i in range(4):
        _adj(db, funds[40 + i], "C", "丙公司", "new", LATEST)
    # D：当期 12 家买入（大量），但前几期是净卖出（3卖0买）→ 反转，不满足“持续”
    for i in range(12):
        _adj(db, funds[i], "D", "丁公司", "new", LATEST)
    for i in range(3):
        _adj(db, funds[50 + i], "D", "丁公司", "exit", P2)
    _fill_coverage(db, funds)
    db.commit()


def test_build_fund_flow_detects_consistent_buy_and_sell(tmp_path):
    """持续大量买入/卖出识别：A、B 入选，C 太弱、D 为反转均不入榜。"""
    _, db = _db(tmp_path)
    _seed_consistent(db)
    flow = build_fund_flow(db)
    assert flow["has_data"] is True
    assert flow["report_period_short"] == "2026年2季度"
    buy_codes = [b["stock_code"] for b in flow["buy"]]
    sell_codes = [s["stock_code"] for s in flow["sell"]]
    assert "A" in buy_codes
    assert "B" in sell_codes
    assert "C" not in buy_codes and "C" not in sell_codes
    # D 当期大量买入但前几期为净卖出（非持续），不应进入买入榜
    assert "D" not in buy_codes
    assert "A" not in sell_codes and "B" not in buy_codes


def test_top_n_limit(tmp_path):
    """每个榜单最多 TOP_N 条。"""
    _, db = _db(tmp_path)
    n = TOP_N + 5
    funds = [_fund(db, f"H{i:03d}") for i in range(20)]
    # n 只股票，当期各 12 家买入，且前几期各 5 买 0 卖 → 全部满足“持续大量买入”
    for s in range(n):
        for i in range(12):
            _adj(db, funds[i], f"B{s:03d}", f"买入股{s}", "new", LATEST)
        for i in range(5):
            _adj(db, funds[i], f"B{s:03d}", f"买入股{s}", "increase", P1)
    _fill_coverage(db, funds, base=20000)
    db.commit()
    flow = build_fund_flow(db)
    assert len(flow["buy"]) == TOP_N


def test_is_watched_marking(tmp_path):
    """命中关注股票代码时标记 is_watched=True。"""
    _, db = _db(tmp_path)
    _seed_consistent(db)
    flow = build_fund_flow(db, watched_codes=["A", "XYZ"])
    buy_map = {b["stock_code"]: b for b in flow["buy"]}
    assert buy_map["A"]["is_watched"] is True
    # 未关注股票 is_watched=False（若 A 在买入榜）其余均为 False
    for b in flow["buy"]:
        if b["stock_code"] != "A":
            assert b["is_watched"] is False


def test_net_margin_requires_clear_direction(tmp_path):
    """当期净方向倍数不足（买/卖接近）不入榜。"""
    _, db = _db(tmp_path)
    funds = [_fund(db, f"E{i:03d}") for i in range(20)]
    # E：当期 12 家买、10 家卖 → 12 < 10*1.5，净买方向不足；前几期也偏买
    for i in range(12):
        _adj(db, funds[i], "E", "戊公司", "new", LATEST)
    for i in range(10):
        _adj(db, funds[i], "E", "戊公司", "exit", LATEST)
    for i in range(5):
        _adj(db, funds[i], "E", "戊公司", "increase", P1)
    _fill_coverage(db, funds, base=30000)
    db.commit()
    flow = build_fund_flow(db)
    assert "E" not in [b["stock_code"] for b in flow["buy"]]
    assert "E" not in [s["stock_code"] for s in flow["sell"]]


def test_prior_direction_required_for_continuity(tmp_path):
    """“持续”依赖前几期方向：当期大量买入但前几期无/反向净买入则不入买入榜。"""
    _, db = _db(tmp_path)
    funds = [_fund(db, f"K{i:03d}") for i in range(20)]
    # F：当期 12 家买入（大），但前几期累计 0 买 0 卖（无历史）→ 不满足“持续”
    for i in range(12):
        _adj(db, funds[i], "F", "己公司", "new", LATEST)
    _fill_coverage(db, funds, base=40000)
    db.commit()
    flow = build_fund_flow(db)
    assert "F" not in [b["stock_code"] for b in flow["buy"]]
