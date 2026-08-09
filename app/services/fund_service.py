from datetime import datetime
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.fund import EquityFund, FundAdjustment, FundHolding
from app.models.stock import Stock
from app.models.user import UserPin
from app.core.timezone import format_shanghai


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

    def get_stock_analysis(self, company=None, fund=None, latest_action=None, page=1, page_size=20, user_id=None):
        if latest_action and latest_action not in {"increase", "decrease", "exit", "new"}:
            raise ValueError("最新变动筛选值无效")
        latest_holding = self.db.query(
            FundHolding.fund_id.label("fund_id"), func.max(FundHolding.report_period).label("period")
        ).group_by(FundHolding.fund_id).subquery()
        query = self.db.query(FundHolding, EquityFund).join(
            latest_holding,
            (FundHolding.fund_id == latest_holding.c.fund_id) & (FundHolding.report_period == latest_holding.c.period),
        ).join(EquityFund, EquityFund.id == FundHolding.fund_id)
        company_text = str(company or "").strip()
        if company_text:
            query = query.filter(or_(FundHolding.stock_name.contains(company_text, autoescape=True),
                                     FundHolding.stock_code == company_text))
        fund_text = str(fund or "").strip()
        if fund_text:
            query = query.filter(or_(EquityFund.fund_name.contains(fund_text, autoescape=True),
                                     EquityFund.fund_code == fund_text))
        groups = {}
        for holding, fund_row in query.all():
            group = groups.setdefault(holding.stock_code, {
                "stock_code": holding.stock_code, "company_name": holding.stock_name,
                "fund_holding_market_value": 0.0,
                "fund_ids": set(), "updated_at": None, "holding_funds": [], "changes": [],
            })
            group["company_name"] = holding.stock_name or group["company_name"]
            group["fund_holding_market_value"] += float(holding.market_value_10k or 0) / 10000
            group["fund_ids"].add(fund_row.id)
            group["holding_funds"].append({
                "fund_code": fund_row.fund_code, "fund_name": fund_row.fund_name,
                "fund_type": fund_row.fund_type, "report_period": holding.report_period,
                "holding_ratio": self._num(holding.holding_ratio),
                "shares_10k": self._num(holding.shares_10k),
                "market_value_yi": round(float(holding.market_value_10k or 0) / 10000, 4),
            })
            timestamp = holding.updated_at or holding.created_at
            if timestamp and (not group["updated_at"] or timestamp > group["updated_at"]): group["updated_at"] = timestamp

        if groups:
            latest_change = self.db.query(
                FundAdjustment.fund_id.label("fund_id"), FundAdjustment.stock_code.label("stock_code"),
                func.max(FundAdjustment.report_period).label("period"),
            ).filter(FundAdjustment.stock_code.in_(groups)).group_by(
                FundAdjustment.fund_id, FundAdjustment.stock_code
            ).subquery()
            change_query = self.db.query(FundAdjustment, EquityFund).join(
                latest_change,
                (FundAdjustment.fund_id == latest_change.c.fund_id)
                & (FundAdjustment.stock_code == latest_change.c.stock_code)
                & (FundAdjustment.report_period == latest_change.c.period),
            ).join(EquityFund, EquityFund.id == FundAdjustment.fund_id).filter(
                FundAdjustment.action != "unchanged"
            )
            if fund_text:
                change_query = change_query.filter(or_(
                    EquityFund.fund_name.contains(fund_text, autoescape=True), EquityFund.fund_code == fund_text
                ))
            change_rows = change_query.all()
            seen_changes = set()
            for change, fund_row in sorted(change_rows, key=lambda pair: pair[0].updated_at or pair[0].created_at, reverse=True):
                if change.stock_code not in groups: continue
                key = (change.fund_id, change.stock_code)
                if key in seen_changes: continue
                seen_changes.add(key)
                groups[change.stock_code]["changes"].append({
                    "fund_code": fund_row.fund_code, "fund_name": fund_row.fund_name,
                    "fund_type": fund_row.fund_type,
                    "action": change.action, "ratio_change": self._num(change.ratio_change),
                    "current_ratio": self._num(change.current_ratio), "report_period": change.report_period,
                })

        market_caps = {}
        if groups:
            for code, cap, circulating_cap, updated in self.db.query(
                CompanyListing.stock_code, CompanyListing.current_market_cap,
                CompanyListing.circulating_market_cap, CompanyListing.updated_at
            ).filter(CompanyListing.stock_code.in_(groups)).all():
                if code not in market_caps or (cap is not None and market_caps[code][0] is None):
                    market_caps[code] = (cap, circulating_cap, updated)
            for stock in self.db.query(Stock).filter(Stock.stock_code.in_(groups)).all():
                existing = market_caps.get(stock.stock_code, (None, None, None))
                market_caps[stock.stock_code] = (
                    existing[0] if existing[0] is not None else stock.total_market_cap,
                    existing[1] if existing[1] is not None else stock.circulating_market_cap,
                    max([value for value in (existing[2], stock.updated_at) if value], default=None),
                )
        items = []
        for code, group in groups.items():
            if latest_action and not any(change["action"] == latest_action for change in group["changes"]): continue
            actions = []
            for action in ("new", "increase", "decrease", "exit"):
                if any(change["action"] == action for change in group["changes"]): actions.append(action)
            cap, circulating_cap, listing_updated = market_caps.get(code, (None, None, None))
            updated = max([value for value in (group["updated_at"], listing_updated) if value], default=None)
            items.append({
                "stock_code": code, "company_name": group["company_name"],
                "company_market_cap": self._num(cap),
                "updated_at": format_shanghai(updated),
                "fund_holding_market_value": round(group["fund_holding_market_value"], 4),
                "circulating_market_cap": self._num(circulating_cap),
                "holding_to_circulating_pct": round(group["fund_holding_market_value"] / float(circulating_cap) * 100, 4) if circulating_cap else None,
                "holding_to_total_pct": round(group["fund_holding_market_value"] / float(cap) * 100, 4) if cap else None,
                "fund_count": len(group["fund_ids"]), "latest_actions": actions,
                "holding_funds": sorted(group["holding_funds"], key=lambda x: (-x["market_value_yi"], x["fund_code"])),
                "change_summary": {action: sum(1 for change in group["changes"] if change["action"] == action)
                                   for action in ("new", "increase", "decrease", "exit")},
                "changes": sorted(group["changes"], key=lambda x: (x["report_period"], x["fund_code"]), reverse=True),
            })
        pinned_codes = set()
        if user_id is not None:
            pinned_codes = {key for key, in self.db.query(UserPin.item_key).filter_by(
                user_id=user_id, item_type="fund_stock"
            ).all()}
        for item in items:
            item["is_pinned"] = item["stock_code"] in pinned_codes
        items.sort(key=lambda x: (not x["is_pinned"], -x["fund_holding_market_value"], x["stock_code"]))
        total = len(items); start = (page - 1) * page_size
        return {"total": total, "page": page, "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size, "items": items[start:start + page_size]}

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
