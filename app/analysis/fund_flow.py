"""基金持仓异动分析：识别被基金“持续大量买入/大量卖出”的公司。

规则（基于调仓动作，兼顾“大量”的当期强度与“持续”的跨期方向一致）：

- “买入基金会” = 某报告期内对某股票做 `increase`/`new` 动作的不同基金数；
- “卖出基金会” = 某报告期内对某股票做 `decrease`/`exit` 动作的不同基金数；
- 判定“大量买入（持续）”需同时满足：
    * 当期（最新完整报告期）：买入基金会 ≥ MIN_FUNDS，且 ≥ 卖出基金会 × NET_MARGIN
      —— 当期确实是被基金净大量买入；
    * 前几期方向一致（持续）：在最近 PRIOR_PERIODS 个先前报告期的累计数据中，
      该股也呈净买入方向（累计买入 > 累计卖出），且累计买入 ≥ PRIOR_MIN_ACTION
      —— 说明它不是当期才转买，而是持续被买入。
  大量卖出（持续）对称。
- 按当期基金会数降序取前 TOP_N，并从外部传入的用户关注股票代码集合做命中标记。

数据说明：早期报告期（2025 及各季度）基金收录覆盖极稀疏（每期仅几十家基金，
而最新完整期 2026Q2 达数千家）。因此本模块不做“跨期基金数变化率”比较（基线趋近
零、会失真），而是用前几期的**净方向一致性**来刻画“持续”，只用当期强度刻画“大量”。
"""

from sqlalchemy import func

from app.models.fund import FundAdjustment

# 调仓动作分组
_BUY_ACTIONS = ("increase", "new")
_SELL_ACTIONS = ("decrease", "exit")

# 参数常量（集中以便测试）
MIN_FUNDS = 5            # 判定“大量”所需的最少基金数（基数下限）
NET_MARGIN = 1.5         # 当期净方向倍数：买入需至少为卖出的该倍数，反之亦然
PRIOR_PERIODS = 3        # “持续”参考的先前报告期个数
PRIOR_MIN_ACTION = 2     # 前几期累计同向动作的最少基金数（排除极稀疏偶然）
TOP_N = 3                # 买入/卖出各展示条数
COVERAGE_THRESHOLD = 5000  # 该报告期调仓记录数 ≥ 该值才视为“完整报期”（避免稀疏季假信号）


def _report_periods(db):
    """返回按时间倒序排列的所有报告期。报告期以年份开头（如 “2026年2季度…”），
    字符串倒序即为时间倒序。"""
    rows = db.query(FundAdjustment.report_period).distinct().all()
    return sorted((r[0] for r in rows), reverse=True)


def _latest_full_period(db, all_periods=None):
    """返回覆盖量 ≥ COVERAGE_THRESHOLD 的最近报告期；没有则返回 None。"""
    all_periods = all_periods if all_periods is not None else _report_periods(db)
    for period in all_periods:
        cnt = db.query(func.count(FundAdjustment.id)).filter(
            FundAdjustment.report_period == period
        ).scalar()
        if (cnt or 0) >= COVERAGE_THRESHOLD:
            return period
    return None


def build_fund_flow(db, watched_codes=()):
    """构建“基金持仓异动”板块数据。

    :param db: SQLAlchemy Session
    :param watched_codes: 用户关注的上市公司股票代码可迭代集合，命中时置 is_watched
    :return: {
        "has_data": bool,
        "report_period": str|None,
        "report_period_short": str|None,   # 去掉“股票投资明细”后缀的展示用
        "buy":  [ {stock_code, stock_name, fund_count, opponent_count, is_watched}, ... ],
        "sell": [ {stock_code, stock_name, fund_count, opponent_count, is_watched}, ... ],
    }
    """
    all_periods = _report_periods(db)
    period = _latest_full_period(db, all_periods)
    if not period:
        return {
            "has_data": False, "report_period": None, "report_period_short": None,
            "buy": [], "sell": [],
        }

    # 最近 PRIOR_PERIODS 个先于当期的报告期（用于“持续”判定的净方向）
    prior_periods = [p for p in all_periods if p < period][:PRIOR_PERIODS]

    watched = {str(c) for c in (watched_codes or ())}

    # —— 当期：每股票买入/卖出基金会数（去重基金）——
    # 用两个独立查询避免 count(distinct(case(...))) 方言差异。
    current = _per_stock_direction_sums(db, [period])
    # —— 前几期：每股票累计买入/卖出基金会数 ——
    prior = _per_stock_direction_sums(db, prior_periods) if prior_periods else {}

    # 股票名称映射（任一报告期取最新）
    names = {
        str(code): (name or code)
        for code, name in db.query(
            FundAdjustment.stock_code, func.max(FundAdjustment.stock_name)
        )
        .filter(FundAdjustment.stock_code.in_(list(current.keys())))
        .group_by(FundAdjustment.stock_code)
        .all()
    }

    buylist, selllist = [], []
    for sc, (buy, sell) in current.items():
        pb, ps = prior.get(sc, (0, 0))
        if buy >= MIN_FUNDS and buy >= sell * NET_MARGIN and pb > ps and pb >= PRIOR_MIN_ACTION:
            buylist.append(_item(sc, names.get(sc, sc), buy, sell, sc in watched))
        if sell >= MIN_FUNDS and sell >= buy * NET_MARGIN and ps > pb and ps >= PRIOR_MIN_ACTION:
            selllist.append(_item(sc, names.get(sc, sc), sell, buy, sc in watched))

    buylist.sort(key=lambda x: (x["fund_count"], x["stock_code"]), reverse=True)
    selllist.sort(key=lambda x: (x["fund_count"], x["stock_code"]), reverse=True)

    short = period.replace("股票投资明细", "").strip() if period else None
    return {
        "has_data": True,
        "report_period": period,
        "report_period_short": short,
        "buy": buylist[:TOP_N],
        "sell": selllist[:TOP_N],
    }


def _per_stock_direction_sums(db, periods):
    """对给定报告期集合，按股票聚合累计买入/卖出基金会数。

    :return: {stock_code: (buy_funds, sell_funds)}
    """
    if not periods:
        return {}
    buy_sub = (
        db.query(
            FundAdjustment.stock_code.label("stock_code"),
            func.count(func.distinct(FundAdjustment.fund_id)).label("buy_funds"),
        )
        .filter(FundAdjustment.report_period.in_(periods), FundAdjustment.action.in_(_BUY_ACTIONS))
        .group_by(FundAdjustment.stock_code)
    )
    sell_sub = (
        db.query(
            FundAdjustment.stock_code.label("stock_code"),
            func.count(func.distinct(FundAdjustment.fund_id)).label("sell_funds"),
        )
        .filter(FundAdjustment.report_period.in_(periods), FundAdjustment.action.in_(_SELL_ACTIONS))
        .group_by(FundAdjustment.stock_code)
    )
    buy_map = {str(code): int(cnt or 0) for code, cnt in buy_sub.all()}
    sell_map = {str(code): int(cnt or 0) for code, cnt in sell_sub.all()}
    codes = set(buy_map) | set(sell_map)
    return {code: (buy_map.get(code, 0), sell_map.get(code, 0)) for code in codes}


def _item(stock_code, stock_name, fund_count, opponent_count, is_watched):
    return {
        "stock_code": str(stock_code),
        "stock_name": (stock_name or str(stock_code)),
        # fund_count 表示该方向（买入侧为买入基金会数，卖出侧为卖出基金会数）
        "fund_count": int(fund_count),
        # opponent_count 表示反向基金会数（买入侧为卖出，卖出侧为买入）
        "opponent_count": int(opponent_count),
        "is_watched": bool(is_watched),
    }
