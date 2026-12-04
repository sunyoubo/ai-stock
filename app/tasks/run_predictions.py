"""每日调用 AI 助手预测公司分析中的上市公司和页面已配置指数。"""
import logging
from datetime import date
from decimal import Decimal, InvalidOperation

from app.core.database import SessionLocal
from app.models.company_analysis import AnalyzedCompany, CompanyListing
from app.models.daily_quote import DailyQuote
from app.models.prediction import IndexPrediction, Prediction, PredictionIndex
from app.services.prediction_ai_service import PredictionAIService
from app.tasks.trading_calendar import get_trading_day_status

logger = logging.getLogger(__name__)


def _decimal(value):
    if value in (None, "", "-"):
        return None
    try:
        return Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _is_direction_correct(direction, opening, close):
    if opening is None or close is None or opening == 0:
        return None
    actual = "up" if close > opening else "down" if close < opening else "neutral"
    return 1 if direction == actual else 0


def _norm_security_code(code):
    """归一化证券代码用于去重：同一只港股的 02050/2050、02228/02228.HK 视为同一证券。

    A股代码为 6 位（0/3/6 开头），保持不变；港股代码 4-5 位（可能带前导 0 或 .HK 后缀）。
    """
    c = str(code or "").strip()
    if not c:
        return c
    uc = c.upper()
    for suffix in (".HK", ".HKEX", ".SEHK"):
        if uc.endswith(suffix):
            c = c[: -len(suffix)]
            break
    if c.isdigit():
        if len(c) <= 4 or (len(c) == 5 and c.startswith("0")):
            c = c.lstrip("0")
    return c


def run_daily_predictions():
    """交易日07:50生成当日预测；已有当日快照时只跳过，绝不覆盖。"""
    trading_status = get_trading_day_status()
    if trading_status == "closed":
        return {"success": True, "reason": "non_trading_day", "stock_updated": 0, "index_updated": 0}
    if trading_status != "open":
        return {"success": False, "reason": "交易日历不可用，为避免非交易日误预测已停止", "stock_updated": 0, "index_updated": 0}
    db = SessionLocal()
    stats = {"success": True, "stock_updated": 0, "stock_skipped": 0,
             "index_updated": 0, "index_skipped": 0, "failed": 0}
    try:
        today = date.today()
        target_date = today
        ai = PredictionAIService(db)

        listings = (
            db.query(CompanyListing, AnalyzedCompany)
            .join(AnalyzedCompany, AnalyzedCompany.id == CompanyListing.company_id)
            .filter(CompanyListing.listing_status == "listed", CompanyListing.exchange != "未上市")
            .order_by(CompanyListing.id.asc())
            .all()
        )
        seen_norm = set()
        for listing, company in listings:
            code = str(listing.stock_code or "").strip()
            if not code:
                continue
            # 同一证券的别名（02050/2050、02228/02228.HK）归一化后只预测一次，
            # 避免因代码写法差异制造重复预测；A股+港股多地上市（代码不同）仍各自保留。
            norm = _norm_security_code(code)
            if norm in seen_norm:
                continue
            seen_norm.add(norm)
            try:
                if db.query(Prediction.id).filter_by(stock_code=code, prediction_date=today).first():
                    stats["stock_skipped"] += 1
                    continue
                quote = db.query(DailyQuote).filter_by(stock_code=code).order_by(
                    DailyQuote.trade_date.desc()
                ).first()
                market_data = None if not quote else {
                    "trade_date": str(quote.trade_date), "open": float(quote.open),
                    "close": float(quote.close), "high": float(quote.high), "low": float(quote.low),
                }
                result = ai.predict(
                    "stock", company.company_name, code, today, target_date, market_data=market_data
                )
                row = Prediction(stock_code=code, prediction_date=today, target_date=target_date)
                db.add(row)
                row.stock_name = company.company_name
                row.target_date = target_date
                row.direction = result["direction"]
                row.opening_price = _decimal(result.get("opening_value")) or (quote.open if quote else None)
                row.predicted_change_min = _decimal(result.get("predicted_change_min"))
                row.predicted_change_max = _decimal(result.get("predicted_change_max"))
                row.predicted_price_min = _decimal(result.get("predicted_value_min"))
                row.predicted_price_max = _decimal(result.get("predicted_value_max"))
                row.one_month_change_min = _decimal(result.get("one_month_change_min"))
                row.one_month_change_max = _decimal(result.get("one_month_change_max"))
                row.one_month_value_min = _decimal(result.get("one_month_value_min"))
                row.one_month_value_max = _decimal(result.get("one_month_value_max"))
                row.confidence = result.get("confidence", "low")
                row.confidence_score = _decimal(result.get("confidence_score"))
                row.reasons = result.get("reasons") or []
                row.technical_signals = {"source": "deepseek_web_search"}
                row.risk_level = "medium" if result.get("risk_note") else "low"
                row.risk_note = str(result.get("risk_note") or "")[:500] or None
                row.ai_model = result.get("ai_model")
                db.commit()
                stats["stock_updated"] += 1
            except Exception as exc:
                db.rollback()
                stats["failed"] += 1
                logger.warning("AI stock prediction failed for %s: %s", code, exc)

        for index in db.query(PredictionIndex).filter(PredictionIndex.enabled.is_(True)).all():
            try:
                if db.query(IndexPrediction.id).filter_by(index_id=index.id, prediction_date=today).first():
                    stats["index_skipped"] += 1
                    continue
                result = ai.predict("index", index.index_name, index.index_code, today, target_date)
                row = IndexPrediction(index_id=index.id, index_name=index.index_name,
                                      prediction_date=today, target_date=target_date)
                db.add(row)
                row.index_name = index.index_name
                row.target_date = target_date
                row.opening_value = _decimal(result.get("opening_value"))
                row.direction = result["direction"]
                row.predicted_change_min = _decimal(result.get("predicted_change_min"))
                row.predicted_change_max = _decimal(result.get("predicted_change_max"))
                row.predicted_value_min = _decimal(result.get("predicted_value_min"))
                row.predicted_value_max = _decimal(result.get("predicted_value_max"))
                row.one_month_change_min = _decimal(result.get("one_month_change_min"))
                row.one_month_change_max = _decimal(result.get("one_month_change_max"))
                row.one_month_value_min = _decimal(result.get("one_month_value_min"))
                row.one_month_value_max = _decimal(result.get("one_month_value_max"))
                row.confidence = result.get("confidence", "low")
                row.confidence_score = _decimal(result.get("confidence_score"))
                row.reasons = result.get("reasons") or []
                row.risk_note = str(result.get("risk_note") or "")[:500] or None
                row.ai_model = result.get("ai_model")
                db.commit()
                stats["index_updated"] += 1
            except Exception as exc:
                db.rollback()
                stats["failed"] += 1
                logger.warning("AI index prediction failed for %s: %s", index.index_code, exc)
        stats["success"] = stats["failed"] == 0
        return stats
    except Exception as exc:
        db.rollback()
        logger.exception("Daily AI prediction task failed: %s", exc)
        return {**stats, "success": False, "reason": str(exc)}
    finally:
        db.close()
