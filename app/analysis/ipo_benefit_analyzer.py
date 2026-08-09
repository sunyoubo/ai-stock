"""IPO benefit analyzer."""
import logging
from typing import List, Dict

from sqlalchemy.orm import Session

from app.models.stock import Stock

logger = logging.getLogger(__name__)


class IPOBenefitAnalyzer:
    def __init__(self, db: Session):
        self.db = db

    def analyze(self, ipo_company_name: str, ipo_industry: str,
                ipo_sponsor: str = None) -> List[Dict]:
        """
        Analyze potential beneficiary companies for an IPO.
        Returns sorted list of beneficiaries.
        """
        candidates = []

        # 1. Same industry peers (weight 40%)
        if ipo_industry:
            peers = (
                self.db.query(Stock)
                .filter(Stock.industry_code.isnot(None))
                .filter(Stock.status == "normal")
                .all()
            )
            for stock in peers:
                # Simple keyword matching on industry
                if stock.industry_code and ipo_industry in (stock.industry_code or ""):
                    candidates.append({
                        "stock_code": stock.stock_code,
                        "stock_name": stock.stock_name,
                        "benefit_type": "peer",
                        "score": 40,
                        "reason": f"同属{ipo_industry}行业，IPO上市可能带动行业估值提升",
                    })

        # 2. Sponsor broker (weight 20%)
        if ipo_sponsor:
            sponsor_stocks = (
                self.db.query(Stock)
                .filter(Stock.stock_name.contains(ipo_sponsor.replace("证券", "")))
                .filter(Stock.status == "normal")
                .all()
            )
            for stock in sponsor_stocks:
                candidates.append({
                    "stock_code": stock.stock_code,
                    "stock_name": stock.stock_name,
                    "benefit_type": "sponsor",
                    "score": 60,
                    "reason": f"作为{ipo_company_name}的保荐机构，可获得承销保荐收入",
                })

        # Sort by score and return top 3
        candidates.sort(key=lambda x: x["score"], reverse=True)
        result = []
        for i, c in enumerate(candidates[:3]):
            result.append({
                **c,
                "benefit_rank": i + 1,
                "benefit_score": c["score"],
            })
        return result
