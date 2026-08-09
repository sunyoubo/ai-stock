from datetime import date, timedelta

from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.prediction import IndexPrediction, Prediction
from app.models.industry import IndustryValuation
from app.models.ipo import IPOCompany
from app.models.high_risk import HighRiskCompany
from app.models.daily_quote import DailyQuote


class DashboardService:
    def __init__(self, db: Session):
        self.db = db

    def get_summary(self) -> dict:
        return {
            "market_overview": self._get_market_overview(),
            "prediction_summary": self._get_prediction_summary(),
            "industry_highlights": self._get_industry_highlights(),
            "ipo_updates": self._get_ipo_updates(),
            "risk_alerts": self._get_risk_alerts(),
            "stats": self._get_stats(),
        }

    def _get_market_overview(self) -> dict:
        latest_date = self.db.query(func.max(DailyQuote.trade_date)).scalar()
        if not latest_date:
            return {"date": None, "up_count": 0, "down_count": 0, "flat_count": 0}

        up = self.db.query(func.count()).filter(
            DailyQuote.trade_date == latest_date, DailyQuote.change_pct > 0
        ).scalar()
        down = self.db.query(func.count()).filter(
            DailyQuote.trade_date == latest_date, DailyQuote.change_pct < 0
        ).scalar()
        flat = self.db.query(func.count()).filter(
            DailyQuote.trade_date == latest_date, DailyQuote.change_pct == 0
        ).scalar()

        return {
            "date": str(latest_date),
            "up_count": up or 0,
            "down_count": down or 0,
            "flat_count": flat or 0,
        }

    def _get_prediction_summary(self) -> dict:
        latest = self.db.query(func.max(Prediction.prediction_date)).scalar()
        if not latest:
            return {"date": None, "up_count": 0, "down_count": 0, "top_up": [], "top_down": []}

        up_count = self.db.query(func.count()).filter(
            Prediction.prediction_date == latest, Prediction.direction == "up"
        ).scalar()
        down_count = self.db.query(func.count()).filter(
            Prediction.prediction_date == latest, Prediction.direction == "down"
        ).scalar()

        top_up = (
            self.db.query(Prediction)
            .filter(Prediction.prediction_date == latest, Prediction.direction == "up")
            .order_by(Prediction.confidence_score.desc())
            .limit(5)
            .all()
        )
        top_down = (
            self.db.query(Prediction)
            .filter(Prediction.prediction_date == latest, Prediction.direction == "down")
            .order_by(Prediction.confidence_score.desc())
            .limit(5)
            .all()
        )

        def fmt(p):
            return {
                "stock_code": p.stock_code,
                "stock_name": p.stock_name,
                "direction": p.direction,
                "confidence": p.confidence,
                "predicted_change_min": float(p.predicted_change_min) if p.predicted_change_min else None,
                "predicted_change_max": float(p.predicted_change_max) if p.predicted_change_max else None,
            }

        return {
            "date": str(latest),
            "up_count": up_count or 0,
            "down_count": down_count or 0,
            "top_up": [fmt(p) for p in top_up],
            "top_down": [fmt(p) for p in top_down],
        }

    def _get_industry_highlights(self) -> list:
        latest = self.db.query(func.max(IndustryValuation.analysis_date)).scalar()
        if not latest:
            return []
        top_industries = (
            self.db.query(IndustryValuation)
            .filter(IndustryValuation.analysis_date == latest, IndustryValuation.rank_in_industry == 1)
            .order_by(IndustryValuation.total_score.desc())
            .limit(5)
            .all()
        )
        return [
            {
                "industry_code": v.industry_code,
                "industry_name": v.industry_name,
                "top1_stock": v.stock_name,
                "score": float(v.total_score),
            }
            for v in top_industries
        ]

    def _get_ipo_updates(self) -> list:
        ipos = (
            self.db.query(IPOCompany)
            .filter(IPOCompany.status == "active")
            .order_by(IPOCompany.latest_update_date.desc())
            .limit(5)
            .all()
        )
        stage_labels = {
            "pre_disclosure": "预披露", "accepted": "已受理", "inquiry": "问询中",
            "committee": "上会审核", "registered": "已注册", "issued": "已发行",
        }
        return [
            {
                "id": ipo.id,
                "company_name": ipo.company_name,
                "stage": ipo.stage,
                "stage_label": stage_labels.get(ipo.stage, ipo.stage),
                "latest_update_date": str(ipo.latest_update_date) if ipo.latest_update_date else None,
            }
            for ipo in ipos
        ]

    def _get_risk_alerts(self) -> list:
        week_ago = date.today() - timedelta(days=7)
        risks = (
            self.db.query(HighRiskCompany)
            .filter(HighRiskCompany.discovered_at >= week_ago, HighRiskCompany.status == "active")
            .order_by(HighRiskCompany.discovered_at.desc())
            .limit(5)
            .all()
        )
        return [
            {
                "id": r.id,
                "stock_code": r.stock_code,
                "company_name": r.company_name,
                "risk_level": r.risk_level,
                "risk_type": r.risk_type,
                "discovered_at": str(r.discovered_at),
            }
            for r in risks
        ]

    def _get_stats(self) -> dict:
        today = date.today()
        stock_today = self.db.query(func.count(Prediction.id)).filter(Prediction.prediction_date == today).scalar() or 0
        index_today = self.db.query(func.count(IndexPrediction.id)).filter(IndexPrediction.prediction_date == today).scalar() or 0
        stock_verified = self.db.query(func.count(Prediction.id)).filter(Prediction.is_correct.isnot(None)).scalar() or 0
        index_verified = self.db.query(func.count(IndexPrediction.id)).filter(IndexPrediction.is_correct.isnot(None)).scalar() or 0
        stock_correct = self.db.query(func.count(Prediction.id)).filter(Prediction.is_correct == 1).scalar() or 0
        index_correct = self.db.query(func.count(IndexPrediction.id)).filter(IndexPrediction.is_correct == 1).scalar() or 0
        verified = stock_verified + index_verified
        return {
            "today_predictions": stock_today + index_today,
            "prediction_accuracy": round((stock_correct + index_correct) / verified * 100, 2) if verified else None,
            "verified_predictions": verified,
            "total_ipo": self.db.query(func.count(IPOCompany.id)).filter(IPOCompany.status == "active").scalar() or 0,
            "total_risk": self.db.query(func.count(HighRiskCompany.id)).filter(HighRiskCompany.status == "active").scalar() or 0,
        }
