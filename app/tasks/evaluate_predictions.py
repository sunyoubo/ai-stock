"""每天晚间联网核验预测结果，并分析错误原因。"""
import logging
from datetime import date

from sqlalchemy import or_

from app.core.database import SessionLocal
from app.models.prediction import IndexPrediction, Prediction, PredictionIndex
from app.models.daily_quote import DailyQuote
from app.services.prediction_ai_service import PredictionAIService
from app.services.ai_knowledge_service import AIKnowledgeService
from app.tasks.run_predictions import _decimal, _is_direction_correct

logger = logging.getLogger(__name__)


def evaluate_prediction_results():
    """复盘到期的待验证记录；数据未就绪时保留，后续每日重试。"""
    db = SessionLocal()
    stats = {"success": True, "verified": 0, "wrong_analyzed": 0, "pending": 0, "failed": 0}
    try:
        today = date.today()
        ai = PredictionAIService(db)
        stocks = db.query(Prediction).filter(
            Prediction.target_date <= today,
            or_(Prediction.actual_change.is_(None),
                Prediction.prediction_result_analysis.is_(None),
                Prediction.is_correct.is_(None),
                (Prediction.is_correct == 0) & Prediction.prediction_error_reason.is_(None)),
        ).all()
        for row in stocks:
            try:
                result = ai.evaluate(
                    "stock", row.stock_name or row.stock_code, row.stock_code, row.target_date,
                    row.direction, row.reasons or [],
                )
                opening, close = _decimal(result.get("actual_open")), _decimal(result.get("actual_close"))
                actual_change = _decimal(result.get("actual_change_pct"))
                quote = db.query(DailyQuote).filter_by(
                    stock_code=row.stock_code, trade_date=row.target_date
                ).first()
                if quote:
                    opening, close = quote.open, quote.close
                    if quote.change_pct is not None:
                        actual_change = quote.change_pct
                if not result.get("market_closed") or opening is None or close is None:
                    stats["pending"] += 1
                    continue
                row.opening_price = opening
                row.actual_change = actual_change
                if row.actual_change is None:
                    row.actual_change = ((close - opening) / opening * 100) if opening else None
                row.is_correct = _is_direction_correct(row.direction, opening, close)
                row.prediction_result_analysis = str(result.get("result_analysis") or "AI 未返回具体结果分析")
                if row.is_correct == 0:
                    row.prediction_error_reason = str(result.get("error_reason") or "AI 未返回具体错误原因")
                    optimization = str(result.get("next_optimization") or "后续应降低同类信号权重并增加反向风险校验")
                    AIKnowledgeService(db).record_iteration(
                        "stock_prediction", "stock_prediction", row.id,
                        f"{row.stock_name or row.stock_code} {row.target_date} 预测失败复盘",
                        row.prediction_error_reason, optimization,
                        f"原预测方向：{row.direction}；原AI理由：{'；'.join(row.reasons or [])}；实际走势与预测不一致。",
                    )
                    stats["wrong_analyzed"] += 1
                else:
                    row.prediction_error_reason = None
                db.commit()
                stats["verified"] += 1
            except Exception as exc:
                db.rollback(); stats["failed"] += 1
                logger.warning("Stock prediction review failed for %s: %s", row.stock_code, exc)

        indices = db.query(IndexPrediction, PredictionIndex).join(
            PredictionIndex, PredictionIndex.id == IndexPrediction.index_id
        ).filter(
            IndexPrediction.target_date <= today,
            or_(IndexPrediction.actual_change.is_(None),
                IndexPrediction.prediction_result_analysis.is_(None),
                IndexPrediction.is_correct.is_(None),
                (IndexPrediction.is_correct == 0) & IndexPrediction.prediction_error_reason.is_(None)),
        ).all()
        for row, index in indices:
            try:
                result = ai.evaluate(
                    "index", row.index_name, index.index_code, row.target_date,
                    row.direction, row.reasons or [],
                )
                opening, close = _decimal(result.get("actual_open")), _decimal(result.get("actual_close"))
                if not result.get("market_closed") or opening is None or close is None:
                    stats["pending"] += 1
                    continue
                row.opening_value = opening
                row.actual_change = _decimal(result.get("actual_change_pct"))
                if row.actual_change is None:
                    row.actual_change = ((close - opening) / opening * 100) if opening else None
                row.is_correct = _is_direction_correct(row.direction, opening, close)
                row.prediction_result_analysis = str(result.get("result_analysis") or "AI 未返回具体结果分析")
                if row.is_correct == 0:
                    row.prediction_error_reason = str(result.get("error_reason") or "AI 未返回具体错误原因")
                    optimization = str(result.get("next_optimization") or "后续应降低同类信号权重并增加反向风险校验")
                    AIKnowledgeService(db).record_iteration(
                        "index_prediction", "index_prediction", row.id,
                        f"{row.index_name} {row.target_date} 预测失败复盘",
                        row.prediction_error_reason, optimization,
                        f"原预测方向：{row.direction}；原AI理由：{'；'.join(row.reasons or [])}；实际走势与预测不一致。",
                    )
                    stats["wrong_analyzed"] += 1
                else:
                    row.prediction_error_reason = None
                db.commit()
                stats["verified"] += 1
            except Exception as exc:
                db.rollback(); stats["failed"] += 1
                logger.warning("Index prediction review failed for %s: %s", index.index_code, exc)
        stats["success"] = stats["failed"] == 0
        return stats
    except Exception as exc:
        db.rollback(); logger.exception("Prediction result review failed: %s", exc)
        return {**stats, "success": False, "reason": str(exc)}
    finally:
        db.close()
