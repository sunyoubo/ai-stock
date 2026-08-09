from typing import Optional
from datetime import date

from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.prediction import IndexPrediction, Prediction, PredictionIndex
from app.models.daily_quote import DailyQuote


class PredictionService:
    def __init__(self, db: Session):
        self.db = db

    def get_predictions(self, direction: Optional[str] = None, confidence: Optional[str] = None,
                        date: Optional[str] = None, company_name: Optional[str] = None,
                        correctness: Optional[str] = None, page: int = 1, page_size: int = 20) -> dict:
        query = self.db.query(Prediction)

        if not date:
            latest = self.db.query(func.max(Prediction.prediction_date)).scalar()
            if latest:
                query = query.filter(Prediction.prediction_date == latest)
        else:
            query = query.filter(Prediction.prediction_date == date)

        if direction:
            query = query.filter(Prediction.direction == direction)
        if confidence:
            query = query.filter(Prediction.confidence == confidence)
        company_name = (company_name or "").strip()
        if company_name:
            query = query.filter(Prediction.stock_name.contains(company_name, autoescape=True))
        if correctness == "correct":
            query = query.filter(Prediction.is_correct == 1)
        elif correctness == "wrong":
            query = query.filter(Prediction.is_correct == 0)
        elif correctness == "pending":
            query = query.filter(Prediction.is_correct.is_(None))
        elif correctness:
            raise ValueError("预测正确性筛选无效")

        total = query.count()
        predictions = (
            query.order_by(Prediction.confidence_score.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "predictions": [self._format_prediction(p) for p in predictions],
        }

    def get_index_predictions(self, date=None, index_id=None, correctness=None, page=1, page_size=20):
        query = self.db.query(IndexPrediction)
        if date:
            query = query.filter(IndexPrediction.prediction_date == date)
        else:
            latest = self.db.query(func.max(IndexPrediction.prediction_date)).scalar()
            if latest:
                query = query.filter(IndexPrediction.prediction_date == latest)
        if index_id:
            query = query.filter(IndexPrediction.index_id == index_id)
        if correctness == "correct":
            query = query.filter(IndexPrediction.is_correct == 1)
        elif correctness == "wrong":
            query = query.filter(IndexPrediction.is_correct == 0)
        elif correctness == "pending":
            query = query.filter(IndexPrediction.is_correct.is_(None))
        elif correctness:
            raise ValueError("预测正确性筛选无效")
        total = query.count()
        rows = query.order_by(IndexPrediction.index_name.asc()).offset((page - 1) * page_size).limit(page_size).all()
        return {
            "total": total, "page": page, "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
            "predictions": [self._format_index_prediction(row) for row in rows],
        }

    def get_indices(self):
        return [{
            "id": row.id, "index_code": row.index_code, "index_name": row.index_name,
            "enabled": bool(row.enabled),
        } for row in self.db.query(PredictionIndex).order_by(PredictionIndex.index_name.asc()).all()]

    def add_index(self, index_code, index_name):
        code, name = (index_code or "").strip(), (index_name or "").strip()
        if not code or not name:
            raise ValueError("指数代码和指数名称不能为空")
        row = self.db.query(PredictionIndex).filter_by(index_code=code).first()
        if row:
            row.index_name, row.enabled = name, True
        else:
            row = PredictionIndex(index_code=code, index_name=name, enabled=True)
            self.db.add(row)
        self.db.commit()
        self.db.refresh(row)
        return {"id": row.id, "index_code": row.index_code, "index_name": row.index_name, "enabled": True}

    def remove_index(self, index_id):
        row = self.db.query(PredictionIndex).filter_by(id=index_id).first()
        if not row:
            raise ValueError("指数配置不存在")
        row.enabled = False
        self.db.commit()
        return {"detail": "指数已停用，历史预测记录已保留"}

    def get_prediction_detail(self, stock_code: str) -> dict:
        prediction = (
            self.db.query(Prediction)
            .filter(Prediction.stock_code == stock_code)
            .order_by(Prediction.prediction_date.desc())
            .first()
        )
        if not prediction:
            return {"detail": "未找到预测数据"}

        # Get recent quotes for chart
        quotes = (
            self.db.query(DailyQuote)
            .filter(DailyQuote.stock_code == stock_code)
            .order_by(DailyQuote.trade_date.desc())
            .limit(60)
            .all()
        )
        quotes.reverse()

        return {
            "prediction": self._format_prediction(prediction),
            "quotes": [
                {
                    "date": str(q.trade_date),
                    "open": float(q.open),
                    "high": float(q.high),
                    "low": float(q.low),
                    "close": float(q.close),
                    "volume": int(q.volume),
                }
                for q in quotes
            ],
        }

    def get_accuracy_stats(self) -> dict:
        total = self.db.query(Prediction).filter(Prediction.is_correct.isnot(None)).count()
        correct = self.db.query(Prediction).filter(Prediction.is_correct == 1).count()
        accuracy = correct / total if total > 0 else 0

        # By confidence level
        stats_by_confidence = {}
        for conf in ["high", "medium", "low"]:
            t = self.db.query(Prediction).filter(
                Prediction.is_correct.isnot(None), Prediction.confidence == conf
            ).count()
            c = self.db.query(Prediction).filter(
                Prediction.is_correct == 1, Prediction.confidence == conf
            ).count()
            stats_by_confidence[conf] = {"total": t, "correct": c, "accuracy": c / t if t > 0 else 0}

        return {
            "overall": {"total": total, "correct": correct, "accuracy": round(accuracy, 4)},
            "by_confidence": stats_by_confidence,
        }

    def _format_prediction(self, p: Prediction) -> dict:
        return {
            "id": p.id,
            "stock_code": p.stock_code,
            "stock_name": p.stock_name,
            "prediction_date": str(p.prediction_date),
            "target_date": str(p.target_date),
            "direction": p.direction,
            "predicted_change_min": float(p.predicted_change_min) if p.predicted_change_min else None,
            "predicted_change_max": float(p.predicted_change_max) if p.predicted_change_max else None,
            "confidence": p.confidence,
            "confidence_score": float(p.confidence_score) if p.confidence_score else None,
            "reasons": p.reasons or [],
            "technical_signals": p.technical_signals or {},
            "risk_level": p.risk_level,
            "risk_note": p.risk_note,
            "actual_change": float(p.actual_change) if p.actual_change is not None else None,
            "is_correct": p.is_correct,
            "opening_price": float(p.opening_price) if p.opening_price is not None else None,
            "predicted_price_min": float(p.predicted_price_min) if p.predicted_price_min is not None else None,
            "predicted_price_max": float(p.predicted_price_max) if p.predicted_price_max is not None else None,
            "one_month_change_min": float(p.one_month_change_min) if p.one_month_change_min is not None else None,
            "one_month_change_max": float(p.one_month_change_max) if p.one_month_change_max is not None else None,
            "one_month_value_min": float(p.one_month_value_min) if p.one_month_value_min is not None else None,
            "one_month_value_max": float(p.one_month_value_max) if p.one_month_value_max is not None else None,
            "ai_model": p.ai_model,
            "prediction_error_reason": p.prediction_error_reason,
            "prediction_result_analysis": p.prediction_result_analysis,
        }

    def _format_index_prediction(self, row):
        return {
            "id": row.id, "index_id": row.index_id, "index_name": row.index_name,
            "prediction_date": str(row.prediction_date), "target_date": str(row.target_date),
            "opening_value": float(row.opening_value) if row.opening_value is not None else None,
            "direction": row.direction,
            "predicted_change_min": float(row.predicted_change_min) if row.predicted_change_min is not None else None,
            "predicted_change_max": float(row.predicted_change_max) if row.predicted_change_max is not None else None,
            "predicted_value_min": float(row.predicted_value_min) if row.predicted_value_min is not None else None,
            "predicted_value_max": float(row.predicted_value_max) if row.predicted_value_max is not None else None,
            "one_month_change_min": float(row.one_month_change_min) if row.one_month_change_min is not None else None,
            "one_month_change_max": float(row.one_month_change_max) if row.one_month_change_max is not None else None,
            "one_month_value_min": float(row.one_month_value_min) if row.one_month_value_min is not None else None,
            "one_month_value_max": float(row.one_month_value_max) if row.one_month_value_max is not None else None,
            "confidence": row.confidence, "reasons": row.reasons or [],
            "risk_note": row.risk_note,
            "actual_change": float(row.actual_change) if row.actual_change is not None else None,
            "is_correct": row.is_correct, "ai_model": row.ai_model,
            "prediction_error_reason": row.prediction_error_reason,
            "prediction_result_analysis": row.prediction_result_analysis,
        }
