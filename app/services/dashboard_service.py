from datetime import date

from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, and_, BigInteger

from app.models.prediction import IndexPrediction, Prediction
from app.models.ipo import IPOCompany
from app.models.daily_quote import DailyQuote
from app.models.event import HistoricalEvent
from app.models.company_analysis import AnalyzedCompany, CompanyListing, CompanyWatch
from app.models.user import UserPin
from app.analysis.fund_flow import build_fund_flow


# 指数上市阶段中文标签
_IPO_STAGE_LABELS = {
    "pre_disclosure": "预披露", "accepted": "已受理", "inquiry": "问询中",
    "committee": "上会审核", "registered": "已注册", "issued": "已发行",
}

def _strip_non_ipo_note(text):
    """去掉风险文本中“已上市公司作为非IPO主体，无IPO失败/中止/审核风险”的冗余说明。"""
    if not text:
        return text
    import re
    # 1) 删除中文括号内包含“非IPO”的括注：如（非IPO主体，无IPO失败/中止/审核风险，...）
    text = re.sub(r"〔[^〕]*非IPO[^〕]*〕", "", text)
    text = re.sub(r"（[^（）]*非IPO[^（）]*）", "", text)
    # 2) 删除英文括号内包含“非IPO”的括注
    text = re.sub(r"\([^()]*非IPO[^()]*\)", "", text)
    # 3) 删除游离的“无IPO失败/中止/审核风险”“无IPO失败、中止或审核风险”等表述
    text = re.sub(r"[，,。；;]?\s*无IPO(失败|风险|阶段|主体)?[^0-9a-zA-Z。；;]{0,12}风险", "", text)
    # 清理残留的标点重复（如“，主要风险如下”前的多余分隔）与多余空白
    text = re.sub(r"[，,]\s*[，,]", "，", text)
    text = re.sub(r"\s{2,}", " ", text)
    text = text.strip()
    return text


class DashboardService:
    def __init__(self, db: Session):
        self.db = db

    def get_summary(self, user_id=None) -> dict:
        return {
            "as_of": str(date.today()),
            "index_overview": self._get_index_overview(),
            "watched_companies": self._get_watched_companies(user_id),
            "pinned_ipos": self._get_pinned_ipos(user_id),
            "unlisted_companies": self._get_unlisted_companies(user_id),
            "today_events": self._get_today_events(),
            "fund_flow": self._get_fund_flow(user_id),
            "latest_events": self._get_latest_market_events(),
        }

    def _get_latest_market_events(self) -> list:
        """今日一览顶部"最新事件"卡片数据：最近 3 条市场事件（AI 分析 Top3 的来源）。

        数据由每日 08:00 定时任务写入 historical_events(category=market_event)；
        按事件日期倒序取最新 3 条，供"标题/发生时间/影响正负向"简要展示。
        """
        rows = (
            self.db.query(HistoricalEvent)
            .filter(HistoricalEvent.category == "market_event")
            .order_by(HistoricalEvent.event_date.desc(), HistoricalEvent.id.desc())
            .limit(3)
            .all()
        )
        return [
            {
                "id": ev.id,
                "title": ev.title,
                "event_date": str(ev.event_date),
                "market_direction": ev.market_direction,
                "description": ev.description,
                "affected_industries": ev.affected_industries or [],
                "affected_companies": ev.affected_companies or [],
            }
            for ev in rows
        ]

    def _get_index_overview(self) -> dict:
        """当前短期预测指数概览：昨日指数/涨跌 + 今日预估 + 未来一月波动范围。"""
        latest_row = (
            self.db.query(IndexPrediction)
            .order_by(IndexPrediction.prediction_date.desc(), IndexPrediction.id.desc())
            .first()
        )
        if not latest_row:
            return {"has_data": False}
        # 昨日（同指数上一交易日）预测记录，用于展示“昨日指数、昨日涨跌”
        yesterday_row = (
            self.db.query(IndexPrediction)
            .filter(
                IndexPrediction.index_id == latest_row.index_id,
                IndexPrediction.prediction_date < latest_row.prediction_date,
            )
            .order_by(IndexPrediction.prediction_date.desc())
            .first()
        )
        def _num(v):
            return float(v) if v is not None else None
        def _fmt_date(d):
            return str(d) if d else None
        return {
            "has_data": True,
            "index_name": latest_row.index_name,
            "direction": latest_row.direction,
            "today": {
                "prediction_date": _fmt_date(latest_row.prediction_date),
                "target_date": _fmt_date(latest_row.target_date),
                "opening_value": _num(latest_row.opening_value),
                "direction": latest_row.direction,
                "predicted_change_min": _num(latest_row.predicted_change_min),
                "predicted_change_max": _num(latest_row.predicted_change_max),
                "predicted_value_min": _num(latest_row.predicted_value_min),
                "predicted_value_max": _num(latest_row.predicted_value_max),
                "one_month_change_min": _num(latest_row.one_month_change_min),
                "one_month_change_max": _num(latest_row.one_month_change_max),
                "one_month_value_min": _num(latest_row.one_month_value_min),
                "one_month_value_max": _num(latest_row.one_month_value_max),
                "confidence": latest_row.confidence,
                "risk_note": latest_row.risk_note,
            },
            "yesterday": None if yesterday_row is None else {
                "prediction_date": _fmt_date(yesterday_row.prediction_date),
                "opening_value": _num(yesterday_row.opening_value),
                "actual_change": _num(yesterday_row.actual_change),
                "direction": yesterday_row.direction,
            },
        }

    def _get_watched_companies(self, user_id) -> list:
        """当前账户关注的上司公司：公司简称、昨日股价/涨跌、最新信息、今日预估、波动、风险。"""
        if not user_id:
            return []
        watches = (
            self.db.query(CompanyWatch)
            .options(joinedload(CompanyWatch.company).joinedload(AnalyzedCompany.listings))
            .filter(CompanyWatch.user_id == user_id)
            .all()
        )
        if not watches:
            return []
        # 收集所有股票的 code，用于批量取行情与今日预测
        code_map = {}  # stock_code -> watch index
        item_by_code = {}
        for w in watches:
            company = w.company
            primary = self._primary_listing(company)
            if not primary or not primary.get("stock_code"):
                continue
            sc = str(primary["stock_code"])
            if sc in item_by_code:
                continue
            item_by_code[sc] = {
                "watch": w, "company": company, "listing": primary,
                "stock_code": sc,
            }
        codes = list(item_by_code.keys())
        result = []
        if not codes:
            return []
        # 批量：每个股票最近一交易日行情
        quotes = self._latest_quotes(codes)
        # 批量：今天（最新预测日）各股票预测
        predictions = self._predictions_by_code(codes)
        for sc, item in item_by_code.items():
            listing = item["listing"]
            quote = quotes.get(sc)
            pred = predictions.get(sc)
            result.append({
                "company_name": item["company"].company_name,
                "short_name": listing.get("stock_name") or item["company"].company_name,
                "stock_code": sc,
                "exchange": listing.get("exchange"),
                "yesterday": {
                    "price": quote["close"] if quote else None,
                    "change_pct": quote["change_pct"] if quote else None,
                    "trade_date": quote["trade_date"] if quote else None,
                },
                "latest_info": item["company"].latest_info,
                "today_prediction": None if pred is None else {
                    "direction": pred.get("direction"),
                    "predicted_change_min": pred.get("predicted_change_min"),
                    "predicted_change_max": pred.get("predicted_change_max"),
                    "predicted_price_min": pred.get("predicted_price_min"),
                    "predicted_price_max": pred.get("predicted_price_max"),
                    "one_month_change_min": pred.get("one_month_change_min"),
                    "one_month_change_max": pred.get("one_month_change_max"),
                    "confidence": pred.get("confidence"),
                },
                "risk_level": item["company"].risk_level,
                "risk_info": _strip_non_ipo_note(item["company"].risk_info),
            })
        return result

    def _get_watched_codes(self, user_id) -> set:
        """当前账户关注的上市公司的股票代码集合（用于基金持仓异动的★你关注标记）。"""
        if not user_id:
            return set()
        rows = (
            self.db.query(CompanyListing.stock_code)
            .join(CompanyWatch, CompanyWatch.company_id == CompanyListing.company_id)
            .filter(CompanyWatch.user_id == user_id, CompanyListing.stock_code.isnot(None))
            .all()
        )
        return {str(code) for (code,) in rows}

    def _get_fund_flow(self, user_id=None) -> dict:
        """基金持仓异动：最新完整报期内被基金大量买入/大量卖出的公司（各 Top3）。"""
        return build_fund_flow(self.db, watched_codes=self._get_watched_codes(user_id))

    def _primary_listing(self, company):
        """取公司的优先交所上市（非“未上市”）的一条行情记录。"""
        for row in sorted(company.listings, key=lambda r: bool(r.stock_code), reverse=True):
            exchange = (row.exchange or "").strip()
            if row.stock_code and exchange != "未上市":
                return {"stock_code": str(row.stock_code), "exchange": exchange,
                        "stock_name": row.stock_name}
        # 全未上市：取第一条有代码的
        for row in company.listings:
            if row.stock_code:
                return {"stock_code": str(row.stock_code), "exchange": row.exchange,
                        "stock_name": row.stock_name}
        return None

    def _latest_quotes(self, codes):
        """批量取每个股票最近一个交易日的行情（close/change_pct）。"""
        if not codes:
            return {}
        out = {}
        # 每个 code 最近 trade_date
        rows = (
            self.db.query(
                DailyQuote.stock_code,
                func.max(DailyQuote.trade_date),
            )
            .filter(DailyQuote.stock_code.in_(codes))
            .group_by(DailyQuote.stock_code)
            .all()
        )
        for sc, d in rows:
            q = (
                self.db.query(DailyQuote)
                .filter(DailyQuote.stock_code == sc, DailyQuote.trade_date == d)
                .first()
            )
            if q:
                out[sc] = {
                    "close": float(q.close),
                    "change_pct": float(q.change_pct) if q.change_pct is not None else None,
                    "trade_date": str(q.trade_date),
                }
        return out

    def _predictions_by_code(self, codes):
        """取最新预测日各股票的预测（今日预估）。"""
        if not codes:
            return {}
        latest = self.db.query(func.max(Prediction.prediction_date)).scalar()
        if not latest:
            return {}
        rows = (
            self.db.query(Prediction)
            .filter(Prediction.stock_code.in_(codes), Prediction.prediction_date == latest)
            .all()
        )
        out = {}
        for p in rows:
            out[str(p.stock_code)] = {
                "direction": p.direction,
                "predicted_change_min": float(p.predicted_change_min) if p.predicted_change_min is not None else None,
                "predicted_change_max": float(p.predicted_change_max) if p.predicted_change_max is not None else None,
                "predicted_price_min": float(p.predicted_price_min) if p.predicted_price_min is not None else None,
                "predicted_price_max": float(p.predicted_price_max) if p.predicted_price_max is not None else None,
                "one_month_change_min": float(p.one_month_change_min) if p.one_month_change_min is not None else None,
                "one_month_change_max": float(p.one_month_change_max) if p.one_month_change_max is not None else None,
                "confidence": p.confidence,
            }
        return out

    def _get_pinned_ipos(self, user_id) -> list:
        """当前账户置顶的 IPO 监测公司。"""
        if not user_id:
            return []
        rows = (
            self.db.query(IPOCompany)
            .join(UserPin, and_(
                UserPin.user_id == user_id,
                UserPin.item_type == "ipo",
                func.cast(UserPin.item_key, BigInteger) == IPOCompany.id,
            ))
            .filter(IPOCompany.status == "active")
            .order_by(IPOCompany.latest_update_date.desc())
            .all()
        )
        return [
            {
                "id": ipo.id,
                "company_name": ipo.company_name,
                "short_name": ipo.stock_name or ipo.company_name,
                "stock_code": ipo.stock_code,
                "stage": ipo.stage,
                "stage_label": _IPO_STAGE_LABELS.get(ipo.stage, ipo.stage),
                "latest_news": ipo.latest_news,
                "latest_update_date": str(ipo.latest_update_date) if ipo.latest_update_date else None,
                "expected_listing_date": str(ipo.expected_listing_date) if ipo.expected_listing_date else None,
                "latest_progress": ipo.latest_progress,
                "latest_progress_reason": ipo.latest_progress_reason,
            }
            for ipo in rows
        ]

    @staticmethod
    def _short_name(name):
        """从公司全称提取简称：去掉股份有限公司/有限公司/集团等后缀与括号括注。"""
        if not name:
            return name or ""
        import re as _re
        s = _re.sub(r"[（(].*?[)）]", "", name)
        s = _re.sub(r"(股份有限公司|有限责任公司|有限公司|集团)", "", s)
        s = s.strip()
        return s or name.strip()

    @staticmethod
    def _norm_name(name):
        """归一化公司名称，便于跨表去重：去掉公司后缀/括号/空白/集团等。"""
        if not name:
            return ""
        import re as _re
        s = _re.sub(r"[（(].*?[)）]", "", name)      # 去掉括号括注
        s = _re.sub(r"(股份有限公司|有限责任公司|有限公司|股份公司|集团公司|集团)", "", s)
        s = _re.sub(r"\s+", "", s)
        return s

    def _get_unlisted_companies(self, user_id=None) -> list:
        """公司分析中的未上市公司，合并到 IPO 监测视角展示。

        若某家未上市公司同时出现在当前账户的“置顶 IPO 监测”中，则只展示一次，
        避免同一主体以简称/全称在 IPO 监测区域内重复出现。
        """
        # 当前账户置顶的 IPO 公司归一化名称集合，用于跨表去重
        pinned_names = set()
        if user_id:
            pinned_rows = (
                self.db.query(IPOCompany)
                .join(UserPin, and_(
                    UserPin.user_id == user_id,
                    UserPin.item_type == "ipo",
                    func.cast(UserPin.item_key, BigInteger) == IPOCompany.id,
                ))
                .filter(IPOCompany.status == "active")
                .all()
            )
            for p in pinned_rows:
                nm = self._norm_name(p.company_name)
                if len(nm) >= 2:
                    pinned_names.add(nm)

        companies = (
            self.db.query(AnalyzedCompany)
            .join(CompanyListing, CompanyListing.company_id == AnalyzedCompany.id)
            .filter(CompanyListing.listing_status == "unlisted")
            .distinct()
            .all()
        )
        result = []
        for c in companies:
            nm = self._norm_name(c.company_name)
            # 与置顶 IPO 同名/包含关系则跳过，避免重复展示
            if nm:
                dup = False
                for pn in pinned_names:
                    if nm == pn or (len(nm) >= 2 and len(pn) >= 2 and (nm in pn or pn in nm)):
                        dup = True
                        break
                if dup:
                    continue
            result.append({
                "id": c.id,
                "company_name": c.company_name,
                "short_name": self._short_name(c.company_name),
                "ipo_stage": c.ipo_stage,
                "latest_info": c.latest_info,
                "latest_info_updated_at": str(c.latest_info_updated_at) if c.latest_info_updated_at else None,
                "expected_listing_date": str(c.expected_listing_date) if c.expected_listing_date else None,
                "latest_progress": c.latest_progress,
                "latest_progress_reason": c.latest_progress_reason,
                "risk_level": c.risk_level,
                "risk_info": _strip_non_ipo_note(c.risk_info),
            })
        return result

    def _get_today_events(self) -> list:
        """今日历史事件影响。"""
        today = date.today()
        rows = (
            self.db.query(HistoricalEvent)
            .filter(HistoricalEvent.event_date == today)
            .order_by(HistoricalEvent.id.desc())
            .all()
        )
        result = []
        for ev in rows:
            result.append({
                "id": ev.id,
                "title": ev.title,
                "category": ev.category,
                "description": ev.description,
                "affected_markets": ev.affected_markets or [],
                "affected_industries": ev.affected_industries or [],
                "affected_companies": ev.affected_companies or [],
            })
        return result
