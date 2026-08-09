import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from app.core.database import SessionLocal
from app.data_sources.akshare_client import _get_ak, safe_call
from app.models.fund import EquityFund, FundAdjustment, FundHolding

logger = logging.getLogger(__name__)


def _value(value):
    if value is None or str(value).strip() in {"", "-", "nan", "None"}: return None
    try: return Decimal(str(value).replace(",", "").replace("%", ""))
    except (InvalidOperation, ValueError): return None


def _date(value):
    if value is None: return None
    try: return value if isinstance(value, date) else datetime.fromisoformat(str(value)[:10]).date()
    except ValueError: return None


def _scale_yi(value):
    text = str(value or "").replace(",", "").strip()
    unit = Decimal("1")
    if "万亿" in text: unit = Decimal("10000")
    elif "亿" in text: unit = Decimal("1")
    elif "万" in text: unit = Decimal("0.0001")
    for suffix in ("人民币", "万亿元", "亿元", "万亿", "亿", "万元", "万"):
        text = text.replace(suffix, "")
    value = _value(text)
    return value * unit if value is not None else None


def _type_priority(fund_type):
    """重复榜单中保留更能体现产品属性的分类。"""
    text = str(fund_type or "").strip()
    if "指数" in text or text in {"ETF", "ETF联接"}: return 30
    if text and text != "场内基金": return 20
    return 10


def _collect_fund_rows(sources):
    """按市场和代码合并榜单，防止同一基金的持仓被重复统计。"""
    rows = {}
    for market, default_type, frame in sources:
        if frame is None: continue
        for _, item in frame.iterrows():
            code = str(item.get("基金代码") or "").strip()
            name = str(item.get("基金简称") or "").strip()
            if not code or not name: continue
            fund_type = str(item.get("类型") or default_type).strip() or default_type
            key = (market, code)
            existing = rows.get(key)
            if existing is None or _type_priority(fund_type) > _type_priority(existing[2]):
                rows[key] = (name, item, fund_type)
    return [(market, code, name, item, fund_type) for (market, code), (name, item, fund_type) in rows.items()]


def sync_equity_funds():
    """同步股票型、指数型、场内及港股基金，并维护最新公开持仓差异。"""
    ak = _get_ak()
    if not ak: return {"success": False, "reason": "AkShare 不可用"}
    db = SessionLocal(); stats = {"funds": 0, "holdings": 0, "adjustments": 0, "failed": 0}
    try:
        sources = [
            ("A股基金", "股票型", safe_call(ak.fund_open_fund_rank_em, symbol="股票型")),
            ("A股基金", "指数型", safe_call(ak.fund_open_fund_rank_em, symbol="指数型")),
            ("A股基金", "场内基金", safe_call(ak.fund_exchange_rank_em)),
            ("港股基金", "港股基金", safe_call(ak.fund_hk_rank_em)),
        ]
        fund_rows = _collect_fund_rows(sources)
        for market, code, name, item, fund_type in fund_rows:
            try:
                fund = db.query(EquityFund).filter_by(market=market, fund_code=code).first() or EquityFund(market=market, fund_code=code)
                if fund.id is None: db.add(fund)
                fund.fund_name, fund.fund_type = name, fund_type
                fund.currency = str(item.get("币种") or "").strip() or None
                fund.latest_nav_date, fund.return_6m = _date(item.get("日期")), _value(item.get("近6月"))
                fund.return_since_inception, fund.source_updated_at = _value(item.get("成立来")), datetime.utcnow()
                try:
                    basic = safe_call(ak.fund_individual_basic_info_xq, symbol=code, timeout=15)
                    if basic is not None and not basic.empty:
                        values = dict(zip(basic["item"], basic["value"]))
                        fund.established_at = _date(values.get("成立时间")) or fund.established_at
                        scale = _scale_yi(values.get("最新规模"))
                        if scale is not None: fund.fund_scale = scale
                except Exception: pass
                db.flush(); stats["funds"] += 1
                holds = safe_call(ak.fund_portfolio_hold_em, symbol=code, date="")
                if holds is None or holds.empty: db.commit(); continue
                periods = sorted({str(x) for x in holds["季度"].dropna()}, reverse=True)
                if not periods: db.commit(); continue
                latest, previous = periods[0], periods[1] if len(periods) > 1 else None
                current = {}
                for _, h in holds[holds["季度"].astype(str) == latest].iterrows():
                    stock_code = str(h.get("股票代码") or "").strip()
                    if not stock_code: continue
                    current[stock_code] = _value(h.get("占净值比例"))
                    row = db.query(FundHolding).filter_by(fund_id=fund.id, report_period=latest, stock_code=stock_code).first() or FundHolding(fund_id=fund.id, report_period=latest, stock_code=stock_code)
                    if row.id is None: db.add(row)
                    row.stock_name, row.holding_ratio = str(h.get("股票名称") or "").strip() or None, current[stock_code]
                    row.shares_10k, row.market_value_10k = _value(h.get("持股数")), _value(h.get("持仓市值")); stats["holdings"] += 1
                if previous:
                    old = {str(h.get("股票代码") or "").strip(): _value(h.get("占净值比例")) for _, h in holds[holds["季度"].astype(str) == previous].iterrows()}
                    names = {str(h.get("股票代码") or "").strip(): str(h.get("股票名称") or "").strip() for _, h in holds[holds["季度"].astype(str) == latest].iterrows()}
                    for stock_code in set(current) | set(old):
                        change = (current.get(stock_code) or Decimal(0)) - (old.get(stock_code) or Decimal(0))
                        action = "new" if stock_code not in old else "exit" if stock_code not in current else "increase" if change > 0 else "decrease" if change < 0 else "unchanged"
                        db.query(FundAdjustment).filter_by(
                            fund_id=fund.id, report_period=latest, stock_code=stock_code
                        ).filter(FundAdjustment.action != action).delete(synchronize_session=False)
                        row = db.query(FundAdjustment).filter_by(fund_id=fund.id, report_period=latest, stock_code=stock_code, action=action).first() or FundAdjustment(fund_id=fund.id, report_period=latest, stock_code=stock_code, action=action)
                        if row.id is None: db.add(row)
                        row.stock_name, row.ratio_change, row.current_ratio = names.get(stock_code), change, current.get(stock_code); stats["adjustments"] += 1
                    fund.latest_rebalance_at, fund.rebalance_rhythm = fund.latest_nav_date, "按基金定期报告季度披露"
                db.commit()
            except Exception as exc:
                db.rollback(); stats["failed"] += 1; logger.warning("Fund %s sync failed: %s", code, exc)
        stats["success"] = stats["funds"] > 0
        if not stats["success"]: stats["reason"] = "未同步到基金数据"
        return stats
    finally: db.close()
