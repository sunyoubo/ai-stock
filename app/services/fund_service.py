from datetime import datetime
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.fund import EquityFund, FundAdjustment, FundHolding
from app.models.stock import Stock
from app.models.user import UserPin
from app.core.timezone import format_shanghai

# 持仓股分析页面明细展示条数上限：单股可能被上千只基金持有，
# 全量返回会导致 JSON 体积爆炸（曾达 5.2MB）并拖垮前端渲染。
# 此处仅限制“明细列表返回条数”，不影响 fund_count / 汇总市值 / change_summary 统计。
HOLDING_FUNDS_DETAIL_LIMIT = 15   # 持仓基金明细（按持仓市值降序取前 N）
CHANGES_DETAIL_LIMIT = 15         # 调仓变动明细（按报告期/基金代码倒序取前 N）


class FundService:
    def __init__(self, db): self.db = db

    def get_list(self, user_id, keyword=None, market=None, fund_type=None, holdings_status=None, company=None, page=1, page_size=20):
        query = self.db.query(EquityFund)
        if keyword:
            text = str(keyword).strip()
            query = query.filter(or_(EquityFund.fund_name.contains(text, autoescape=True), EquityFund.fund_code == text))
        if market:
            query = query.filter(EquityFund.market == market)
        if fund_type:
            query = query.filter(EquityFund.fund_type == fund_type)
        if holdings_status == "public":
            query = query.filter(EquityFund.holdings.any())
        elif holdings_status == "none":
            query = query.filter(~EquityFund.holdings.any())
        elif holdings_status:
            raise ValueError("是否公开持仓筛选值无效")
        company_text = str(company or "").strip()
        if company_text:
            query = query.filter(EquityFund.holdings.any(or_(
                FundHolding.stock_name.contains(company_text, autoescape=True),
                FundHolding.stock_code == company_text,
            )))
        total = query.count()
        rows = query.order_by(EquityFund.source_updated_at.desc(), EquityFund.fund_code).offset((page-1)*page_size).limit(page_size).all()
        watched = {code: company_id for code, company_id in self.db.query(CompanyListing.stock_code, CompanyListing.company_id).join(
            CompanyWatch, CompanyWatch.company_id == CompanyListing.company_id
        ).filter(CompanyWatch.user_id == user_id, CompanyListing.stock_code.isnot(None)).all()}
        fund_types = [value for value, in self.db.query(EquityFund.fund_type).filter(
            EquityFund.fund_type.isnot(None), EquityFund.fund_type != ""
        ).distinct().order_by(EquityFund.fund_type).all()]
        return {"total": total, "page": page, "page_size": page_size, "total_pages": (total+page_size-1)//page_size,
                "fund_types": fund_types,
                "items": [self._format(row, watched) for row in rows]}

    def _format(self, row, watched):
        latest_period = max((x.report_period for x in row.holdings), default=None)
        holdings = sorted((x for x in row.holdings if x.report_period == latest_period), key=lambda x: x.holding_ratio or 0, reverse=True)
        latest_adjust = max((x.report_period for x in row.adjustments), default=None)
        adjustments = [x for x in row.adjustments if x.report_period == latest_adjust]
        return {"id": row.id, "fund_code": row.fund_code, "fund_name": row.fund_name, "market": row.market,
                "fund_type": row.fund_type,
                "updated_at": format_shanghai(row.source_updated_at or row.updated_at), "return_6m": self._num(row.return_6m),
                "return_since_inception": self._num(row.return_since_inception), "fund_scale": self._num(row.fund_scale),
                "established_at": str(row.established_at) if row.established_at else None,
                "latest_rebalance_at": str(row.latest_rebalance_at) if row.latest_rebalance_at else None,
                "rebalance_rhythm": row.rebalance_rhythm, "report_period": latest_period,
                "has_public_holdings": bool(holdings), "holding_count": len(holdings),
                "holdings": [{"stock_code": x.stock_code, "stock_name": x.stock_name, "holding_ratio": self._num(x.holding_ratio),
                              "company_id": watched.get(x.stock_code), "is_watched": x.stock_code in watched} for x in holdings],
                "adjustments": [{"stock_code": x.stock_code, "stock_name": x.stock_name, "action": x.action,
                                  "ratio_change": self._num(x.ratio_change), "current_ratio": self._num(x.current_ratio)} for x in adjustments]}

    def get_stock_analysis(self, company=None, fund=None, latest_action=None, page=1, page_size=20, user_id=None, sort_by="market_value"):
        """持仓股分析：先在数据库按 stock_code 聚合最新持仓，再对聚合结果排序分页，
        仅对当前页股票加载明细，避免把全部最新持仓记录读进内存。
        sort_by: market_value（基金持仓总市值倒序，默认）/ fund_count（持仓基金数量倒序）。
        """
        if latest_action and latest_action not in {"increase", "decrease", "exit", "new"}:
            raise ValueError("最新变动筛选值无效")
        company_text = str(company or "").strip()
        fund_text = str(fund or "").strip()

        # 每只基金的最新报告期（提升关联后只取最新持仓）
        latest_holding = self.db.query(
            FundHolding.fund_id.label("fund_id"), func.max(FundHolding.report_period).label("period")
        ).group_by(FundHolding.fund_id).subquery()

        # ---- 第一步：数据库聚合——按股票汇总最新持仓市值、基金数、最新时间 ----
        agg_query = self.db.query(
            FundHolding.stock_code.label("stock_code"),
            func.MAX(FundHolding.stock_name).label("stock_name"),
            func.COALESCE(func.SUM(FundHolding.market_value_10k), 0).label("mv10k"),
            func.COUNT(func.DISTINCT(FundHolding.fund_id)).label("fund_count"),
            func.MAX(FundHolding.updated_at).label("updated_at"),
        ).join(
            latest_holding,
            (FundHolding.fund_id == latest_holding.c.fund_id)
            & (FundHolding.report_period == latest_holding.c.period),
        ).join(EquityFund, EquityFund.id == FundHolding.fund_id)
        if company_text:
            agg_query = agg_query.filter(or_(
                FundHolding.stock_name.contains(company_text, autoescape=True),
                FundHolding.stock_code == company_text,
            ))
        if fund_text:
            agg_query = agg_query.filter(or_(
                EquityFund.fund_name.contains(fund_text, autoescape=True),
                EquityFund.fund_code == fund_text,
            ))
        agg_rows = agg_query.group_by(FundHolding.stock_code).all()
        codes = [row.stock_code for row in agg_rows]
        code_to_agg = {
            row.stock_code: {
                "company_name": (row.stock_name or row.stock_code),
                "fund_holding_market_value": float(row.mv10k or 0) / 10000,
                "fund_count": int(row.fund_count or 0),
                "updated_at": row.updated_at,
            }
            for row in agg_rows
        }

        # ---- 第二步：对聚合出的股票批量查最新调仓概况（用于 latest_action 过滤 + change_summary） ----
        changes_by_code = {}
        if codes:
            # 聚合层仅需每个股票的最新变动“动作集合”（用于 latest_action 过滤、
            # latest_actions、change_summary 统计）；完整变动明细在第四步只对当前页加载。
            latest_change = self.db.query(
                FundAdjustment.fund_id.label("fund_id"), FundAdjustment.stock_code.label("stock_code"),
                func.max(FundAdjustment.report_period).label("period"),
            ).filter(FundAdjustment.stock_code.in_(codes)).group_by(
                FundAdjustment.fund_id, FundAdjustment.stock_code
            ).subquery()
            action_query = self.db.query(
                FundAdjustment.stock_code.label("stock_code"),
                FundAdjustment.action.label("action"),
            ).join(
                latest_change,
                (FundAdjustment.fund_id == latest_change.c.fund_id)
                & (FundAdjustment.stock_code == latest_change.c.stock_code)
                & (FundAdjustment.report_period == latest_change.c.period),
            ).join(EquityFund, EquityFund.id == FundAdjustment.fund_id).filter(
                FundAdjustment.action.in_(["new", "increase", "decrease", "exit"])
            )
            if fund_text:
                action_query = action_query.filter(or_(
                    EquityFund.fund_name.contains(fund_text, autoescape=True),
                    EquityFund.fund_code == fund_text,
                ))
            for stock_code, action in action_query.distinct().all():
                changes_by_code.setdefault(stock_code, set()).add(action)

        # ---- 第三步：组装股票维度记录，应用 latest_action 过滤 + 排序 + 分页 ----
        items = []
        for code in codes:
            agg = code_to_agg[code]
            actions = sorted(
                (changes_by_code.get(code) or set()) & {"new", "increase", "decrease", "exit"},
                key=("new", "increase", "decrease", "exit").index,
            )
            if latest_action and latest_action not in actions:
                continue
            items.append({
                "stock_code": code,
                "company_name": agg["company_name"],
                "fund_holding_market_value": round(agg["fund_holding_market_value"], 4),
                "fund_count": agg["fund_count"],
                "_updated_at": agg["updated_at"],
                "latest_actions": actions,
            })

        if items:
            codes_page_all = [it["stock_code"] for it in items]
            market_caps = {}
            for code, cap, circulating_cap, updated in self.db.query(
                CompanyListing.stock_code, CompanyListing.current_market_cap,
                CompanyListing.circulating_market_cap, CompanyListing.updated_at
            ).filter(CompanyListing.stock_code.in_(codes_page_all)).all():
                if code not in market_caps or (cap is not None and market_caps[code][0] is None):
                    market_caps[code] = (cap, circulating_cap, updated)
            for stock in self.db.query(Stock).filter(Stock.stock_code.in_(codes_page_all)).all():
                existing = market_caps.get(stock.stock_code, (None, None, None))
                market_caps[stock.stock_code] = (
                    existing[0] if existing[0] is not None else stock.total_market_cap,
                    existing[1] if existing[1] is not None else stock.circulating_market_cap,
                    max([value for value in (existing[2], stock.updated_at) if value], default=None),
                )

            # 平均持仓市值/基金数已知，但 holding_funds 明细只对当前页股票加载
            page_items = items
            for it in page_items:
                code = it["stock_code"]
                cap, circulating_cap, listing_updated = market_caps.get(code, (None, None, None))
                updated = max([value for value in (it["_updated_at"], listing_updated) if value], default=None)
                it["company_market_cap"] = self._num(cap)
                it["circulating_market_cap"] = self._num(circulating_cap)
                it["updated_at"] = format_shanghai(updated)
                it["holding_to_circulating_pct"] = (
                    round(it["fund_holding_market_value"] / float(circulating_cap) * 100, 4)
                    if circulating_cap else None
                )
                it["holding_to_total_pct"] = (
                    round(it["fund_holding_market_value"] / float(cap) * 100, 4) if cap else None
                )
                del it["_updated_at"]

        pinned_codes = set()
        if user_id is not None:
            pinned_codes = {key for key, in self.db.query(UserPin.item_key).filter_by(
                user_id=user_id, item_type="fund_stock"
            ).all()}
        for item in items:
            item["is_pinned"] = item["stock_code"] in pinned_codes

        # 置顶始终最前；其余按所选字段倒序排序（默认基金持仓总市值），代码升序兜底
        if sort_by == "fund_count":
            items.sort(key=lambda x: (not x["is_pinned"], -(x["fund_count"] or 0), x["stock_code"]))
        else:
            items.sort(key=lambda x: (not x["is_pinned"], -(x["fund_holding_market_value"] or 0), x["stock_code"]))

        # ---- 第四步：仅为当前页股票加载 holding_funds 明细 ----
        page_codes = [it["stock_code"] for it in items[(page - 1) * page_size: page * page_size]]
        holding_funds_by_code = {code: [] for code in page_codes}
        if page_codes:
            latest_holding_p = latest_holding
            holding_query = self.db.query(
                FundHolding.stock_code.label("stock_code"),
                FundHolding.holding_ratio.label("holding_ratio"),
                FundHolding.shares_10k.label("shares_10k"),
                FundHolding.market_value_10k.label("market_value_10k"),
                FundHolding.report_period.label("report_period"),
                EquityFund.fund_code, EquityFund.fund_name, EquityFund.fund_type,
            ).join(
                latest_holding_p,
                (FundHolding.fund_id == latest_holding_p.c.fund_id)
                & (FundHolding.report_period == latest_holding_p.c.period),
            ).join(EquityFund, EquityFund.id == FundHolding.fund_id).filter(
                FundHolding.stock_code.in_(page_codes)
            )
            if fund_text:
                holding_query = holding_query.filter(or_(
                    EquityFund.fund_name.contains(fund_text, autoescape=True),
                    EquityFund.fund_code == fund_text,
                ))
            for row in holding_query.all():
                holding_funds_by_code[row.stock_code].append({
                    "fund_code": row.fund_code, "fund_name": row.fund_name,
                    "fund_type": row.fund_type, "report_period": row.report_period,
                    "holding_ratio": self._num(row.holding_ratio),
                    "shares_10k": self._num(row.shares_10k),
                    "market_value_yi": round(float(row.market_value_10k or 0) / 10000, 4),
                })

        total = len(items)
        start = (page - 1) * page_size
        page_items = items[start:start + page_size]
        page_codes = [it["stock_code"] for it in page_items]

        # ---- 第四步：仅为当前页股票加载 holding_funds 与 changes 明细 ----
        holding_funds_by_code = {code: [] for code in page_codes}
        changes_by_code_detail = {code: [] for code in page_codes}
        if page_codes:
            latest_holding_p = latest_holding
            holding_query = self.db.query(
                FundHolding.stock_code.label("stock_code"),
                FundHolding.holding_ratio.label("holding_ratio"),
                FundHolding.shares_10k.label("shares_10k"),
                FundHolding.market_value_10k.label("market_value_10k"),
                FundHolding.report_period.label("report_period"),
                EquityFund.fund_code, EquityFund.fund_name, EquityFund.fund_type,
            ).join(
                latest_holding_p,
                (FundHolding.fund_id == latest_holding_p.c.fund_id)
                & (FundHolding.report_period == latest_holding_p.c.period),
            ).join(EquityFund, EquityFund.id == FundHolding.fund_id).filter(
                FundHolding.stock_code.in_(page_codes)
            )
            if fund_text:
                holding_query = holding_query.filter(or_(
                    EquityFund.fund_name.contains(fund_text, autoescape=True),
                    EquityFund.fund_code == fund_text,
                ))
            for row in holding_query.all():
                holding_funds_by_code[row.stock_code].append({
                    "fund_code": row.fund_code, "fund_name": row.fund_name,
                    "fund_type": row.fund_type, "report_period": row.report_period,
                    "holding_ratio": self._num(row.holding_ratio),
                    "shares_10k": self._num(row.shares_10k),
                    "market_value_yi": round(float(row.market_value_10k or 0) / 10000, 4),
                })

            latest_change_detail = self.db.query(
                FundAdjustment.fund_id.label("fund_id"), FundAdjustment.stock_code.label("stock_code"),
                func.max(FundAdjustment.report_period).label("period"),
            ).filter(FundAdjustment.stock_code.in_(page_codes)).group_by(
                FundAdjustment.fund_id, FundAdjustment.stock_code
            ).subquery()
            change_query = self.db.query(
                FundAdjustment.fund_id.label("fund_id"),
                FundAdjustment.action.label("action"),
                FundAdjustment.ratio_change.label("ratio_change"),
                FundAdjustment.current_ratio.label("current_ratio"),
                FundAdjustment.report_period.label("report_period"),
                FundAdjustment.updated_at.label("updated_at"),
                FundAdjustment.created_at.label("created_at"),
                FundAdjustment.stock_code.label("stock_code"),
                EquityFund.fund_code, EquityFund.fund_name, EquityFund.fund_type,
            ).join(
                latest_change_detail,
                (FundAdjustment.fund_id == latest_change_detail.c.fund_id)
                & (FundAdjustment.stock_code == latest_change_detail.c.stock_code)
                & (FundAdjustment.report_period == latest_change_detail.c.period),
            ).join(EquityFund, EquityFund.id == FundAdjustment.fund_id).filter(
                FundAdjustment.action != "unchanged"
            )
            if fund_text:
                change_query = change_query.filter(or_(
                    EquityFund.fund_name.contains(fund_text, autoescape=True),
                    EquityFund.fund_code == fund_text,
                ))
            seen_changes = set()
            change_rows = sorted(
                change_query.all(),
                key=lambda r: (r.updated_at or r.created_at) is None,
            )
            change_rows.sort(key=lambda r: r.updated_at or r.created_at, reverse=True)
            for row in change_rows:
                key = (row.fund_id, row.stock_code)
                if key in seen_changes:
                    continue
                seen_changes.add(key)
                changes_by_code_detail.setdefault(row.stock_code, []).append({
                    "fund_code": row.fund_code, "fund_name": row.fund_name,
                    "fund_type": row.fund_type,
                    "action": row.action, "ratio_change": self._num(row.ratio_change),
                    "current_ratio": self._num(row.current_ratio), "report_period": row.report_period,
                })

        out_items = []
        for it in page_items:
            code = it["stock_code"]
            # 汇总统计必须基于截断前的完整明细（保证 fund_count/市值/change_summary 精确）
            holding_funds_all = sorted(
                holding_funds_by_code.get(code, []),
                key=lambda x: (-x["market_value_yi"], x["fund_code"]),
            )
            detail_changes_all = sorted(
                changes_by_code_detail.get(code, []),
                key=lambda x: (x["report_period"], x["fund_code"]), reverse=True,
            )
            out_items.append({
                **it,
                "holding_funds": holding_funds_all[:HOLDING_FUNDS_DETAIL_LIMIT],
                "holding_funds_total": len(holding_funds_all),
                "changes": detail_changes_all[:CHANGES_DETAIL_LIMIT],
                "changes_total": len(detail_changes_all),
                "change_summary": {action: sum(1 for c in detail_changes_all if c["action"] == action)
                                   for action in ("new", "increase", "decrease", "exit")},
            })
        return {"total": total, "page": page, "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size, "items": out_items}

    def set_stock_pin(self, user_id, stock_code, pinned):
        code = str(stock_code or "").strip()
        if not code or not self.db.query(FundHolding.id).filter(FundHolding.stock_code == code).first():
            raise ValueError("持仓股不存在")
        row = self.db.query(UserPin).filter_by(
            user_id=user_id, item_type="fund_stock", item_key=code
        ).first()
        if pinned and not row:
            self.db.add(UserPin(user_id=user_id, item_type="fund_stock", item_key=code))
        elif not pinned and row:
            self.db.delete(row)
        self.db.commit()
        return {"stock_code": code, "is_pinned": bool(pinned)}

    def refresh_stock_market_cap(self, stock_code):
        """按股票代码查询最新总市值/流通市值并持久化；失败时不覆盖历史值。"""
        from app.data_sources.akshare_client import _get_ak, safe_call
        code = str(stock_code or "").strip()
        if not code:
            raise ValueError("股票代码不能为空")
        ak = _get_ak()
        if not ak:
            raise ValueError("AkShare 数据源不可用")
        total_yuan = circulating_yuan = None
        stock_name = None
        try:
            if len(code) == 6:
                frame = safe_call(ak.stock_individual_info_em, symbol=code)
                if frame is not None and not frame.empty:
                    values = dict(zip(frame["item"], frame["value"]))
                    total_yuan = self._market_value(values.get("总市值"))
                    circulating_yuan = self._market_value(values.get("流通市值"))
                    stock_name = str(values.get("股票简称") or "").strip() or None
            else:
                frame = safe_call(ak.stock_hk_spot_em)
                if frame is not None and not frame.empty:
                    code_column = next((name for name in ("代码", "股票代码", "symbol") if name in frame.columns), None)
                    if code_column:
                        matched = frame[frame[code_column].astype(str).str.zfill(5) == code.zfill(5)]
                        if not matched.empty:
                            item = matched.iloc[0]
                            total_yuan = self._market_value(item.get("总市值"))
                            circulating_yuan = self._market_value(item.get("流通市值"))
                            stock_name = str(item.get("名称") or item.get("股票名称") or "").strip() or None
        except Exception as exc:
            raise ValueError(f"最新市值查询失败：{exc}") from exc
        if total_yuan is None and circulating_yuan is None:
            raise ValueError("行情数据源未返回该股票的总市值或流通市值")
        total_yi = total_yuan / 100000000 if total_yuan is not None else None
        circulating_yi = circulating_yuan / 100000000 if circulating_yuan is not None else None
        stock = self.db.query(Stock).filter(Stock.stock_code == code).first()
        if not stock:
            holding = self.db.query(FundHolding).filter(FundHolding.stock_code == code).order_by(FundHolding.updated_at.desc()).first()
            stock = Stock(stock_code=code, stock_name=stock_name or (holding.stock_name if holding else code),
                          market="hk" if len(code) != 6 else ("sh" if code.startswith("6") else "sz"), status="normal")
            self.db.add(stock)
        if stock_name: stock.stock_name = stock_name
        if total_yi is not None: stock.total_market_cap = total_yi
        if circulating_yi is not None: stock.circulating_market_cap = circulating_yi
        listings = self.db.query(CompanyListing).filter(CompanyListing.stock_code == code).all()
        for listing in listings:
            if total_yi is not None: listing.current_market_cap = total_yi
            if circulating_yi is not None: listing.circulating_market_cap = circulating_yi
        self.db.commit()
        return {"stock_code": code, "company_market_cap": self._num(stock.total_market_cap),
                "circulating_market_cap": self._num(stock.circulating_market_cap),
                "updated_at": format_shanghai(stock.updated_at or datetime.utcnow())}

    @staticmethod
    def _market_value(value):
        if value is None or str(value).strip() in {"", "-", "--", "nan"}: return None
        try: return float(str(value).replace(",", ""))
        except (TypeError, ValueError): return None

    @staticmethod
    def _num(value): return float(value) if value is not None else None
