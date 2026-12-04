from typing import Optional
from datetime import date

from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_

from app.models.industry import Industry, IndustryValuation, IndustryAIAnalysis
from app.data_sources.industry_data import TECH_THEME_BY_CODE


class IndustryService:
    def __init__(self, db: Session):
        self.db = db

    def get_industries(self, date: Optional[str] = None, category: Optional[str] = None) -> dict:
        query = self.db.query(Industry)
        if category == "theme":
            query = query.filter(Industry.code.in_(TECH_THEME_BY_CODE.keys()))
        elif category == "shenwan":
            query = query.filter(Industry.level == 1)
        industries = query.order_by(Industry.level.desc(), Industry.code).all()

        # Get latest analysis date
        if not date:
            latest = self.db.query(func.max(IndustryValuation.analysis_date)).scalar()
        else:
            latest = date

        # 批量查询各行业最新一次 AI TOP5 的公司名（已分析的行业才有）
        ai_date_map = dict(
            self.db.query(
                IndustryAIAnalysis.industry_code,
                func.max(IndustryAIAnalysis.analysis_date),
            ).group_by(IndustryAIAnalysis.industry_code).all()
        )
        top5_names_map = {}
        if ai_date_map:
            conds = [
                and_(
                    IndustryAIAnalysis.industry_code == code,
                    IndustryAIAnalysis.analysis_date == d,
                )
                for code, d in ai_date_map.items()
            ]
            if conds:
                ai_rows = (
                    self.db.query(IndustryAIAnalysis)
                    .filter(or_(*conds))
                    .order_by(IndustryAIAnalysis.rank_in_industry)
                    .all()
                )
                for r in ai_rows:
                    top5_names_map.setdefault(r.industry_code, []).append(r.company_name)

        result = []
        for ind in industries:
            top1 = None
            if latest:
                top1_record = (
                    self.db.query(IndustryValuation)
                    .filter(IndustryValuation.industry_code == ind.code,
                            IndustryValuation.analysis_date == latest,
                            IndustryValuation.rank_in_industry == 1)
                    .first()
                )
                if top1_record:
                    top1 = {
                        "stock_code": top1_record.stock_code,
                        "stock_name": top1_record.stock_name,
                        "total_score": float(top1_record.total_score),
                    }
            theme = TECH_THEME_BY_CODE.get(ind.code)
            result.append({
                "code": ind.code,
                "name": ind.name,
                "category": "theme" if theme else "shenwan",
                "potential_score": theme["potential_score"] if theme else None,
                "potential_summary": theme["potential_summary"] if theme else None,
                "top1": top1,
                "top5_names": top5_names_map.get(ind.code, []),
            })

        result.sort(key=lambda item: (
            item["category"] != "theme",
            -(item["potential_score"] or 0),
            item["code"],
        ))

        return {"industries": result, "analysis_date": str(latest) if latest else None}

    def get_top3(self, industry_code: str, date: Optional[str] = None) -> dict:
        industry = self.db.query(Industry).filter(Industry.code == industry_code).first()
        if not industry:
            return {"detail": "行业不存在"}

        if not date:
            latest = (
                self.db.query(func.max(IndustryValuation.analysis_date))
                .filter(IndustryValuation.industry_code == industry_code)
                .scalar()
            )
        else:
            latest = date

        if not latest:
            theme = TECH_THEME_BY_CODE.get(industry.code)
            return {"industry": self._format_industry(industry, theme), "top3": [], "analysis_date": None}

        valuations = (
            self.db.query(IndustryValuation)
            .filter(IndustryValuation.industry_code == industry_code,
                    IndustryValuation.analysis_date == latest)
            .order_by(IndustryValuation.rank_in_industry)
            .limit(3)
            .all()
        )

        return {
            "industry": self._format_industry(industry, TECH_THEME_BY_CODE.get(industry.code)),
            "analysis_date": str(latest),
            "top3": [
                {
                    "rank": v.rank_in_industry,
                    "stock_code": v.stock_code,
                    "stock_name": v.stock_name,
                    "total_score": float(v.total_score),
                    "pe_score": float(v.pe_score) if v.pe_score else 0,
                    "pb_score": float(v.pb_score) if v.pb_score else 0,
                    "roe_score": float(v.roe_score) if v.roe_score else 0,
                    "growth_score": float(v.growth_score) if v.growth_score else 0,
                    "financial_health_score": float(v.financial_health_score) if v.financial_health_score else 0,
                    "analysis_summary": v.analysis_summary,
                }
                for v in valuations
            ],
        }

    @staticmethod
    def _format_industry(industry, theme=None):
        return {
            "code": industry.code,
            "name": industry.name,
            "category": "theme" if theme else "shenwan",
            "potential_score": theme["potential_score"] if theme else None,
            "potential_summary": theme["potential_summary"] if theme else None,
        }
