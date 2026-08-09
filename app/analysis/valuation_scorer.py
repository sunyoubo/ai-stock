"""Industry valuation scoring algorithm."""
import logging
from typing import Dict, List, Optional

import numpy as np

logger = logging.getLogger(__name__)

# Scoring weights
WEIGHTS = {
    "pe": 0.25,
    "pb": 0.15,
    "roe": 0.25,
    "growth": 0.20,
    "financial_health": 0.15,
}


def score_stock_in_industry(stock_financials: dict, industry_stats: dict) -> Dict:
    """
    Score a stock within its industry context.

    Args:
        stock_financials: dict with pe_ttm, pb, roe, revenue_yoy, profit_yoy, debt_ratio
        industry_stats: dict with industry-level statistics for comparison

    Returns:
        dict with total_score and component scores (0-100 scale)
    """
    pe_score = _calc_pe_score(stock_financials.get("pe_ttm"), industry_stats)
    pb_score = _calc_pb_score(stock_financials.get("pb"), industry_stats)
    roe_score = _calc_roe_score(stock_financials.get("roe"))
    growth_score = _calc_growth_score(
        stock_financials.get("revenue_yoy"),
        stock_financials.get("profit_yoy"),
    )
    health_score = _calc_financial_health_score(
        stock_financials.get("debt_ratio"),
        stock_financials.get("cash_flow"),
    )

    total_score = (
        pe_score * WEIGHTS["pe"]
        + pb_score * WEIGHTS["pb"]
        + roe_score * WEIGHTS["roe"]
        + growth_score * WEIGHTS["growth"]
        + health_score * WEIGHTS["financial_health"]
    )

    return {
        "total_score": round(total_score, 2),
        "pe_score": round(pe_score, 2),
        "pb_score": round(pb_score, 2),
        "roe_score": round(roe_score, 2),
        "growth_score": round(growth_score, 2),
        "financial_health_score": round(health_score, 2),
    }


def _calc_pe_score(pe: Optional[float], industry_stats: dict) -> float:
    """Lower PE (relative to industry) = higher score. Negative PE = 0 score."""
    if pe is None or pe <= 0:
        return 30.0  # No data or negative PE

    industry_median_pe = industry_stats.get("median_pe", 30)
    if industry_median_pe <= 0:
        industry_median_pe = 30

    # Score based on ratio to industry median
    ratio = pe / industry_median_pe
    if ratio < 0.5:
        return 95
    elif ratio < 0.8:
        return 80
    elif ratio < 1.0:
        return 65
    elif ratio < 1.3:
        return 50
    elif ratio < 2.0:
        return 30
    else:
        return 15


def _calc_pb_score(pb: Optional[float], industry_stats: dict) -> float:
    """Lower PB = higher score."""
    if pb is None or pb <= 0:
        return 30.0

    industry_median_pb = industry_stats.get("median_pb", 3)
    if industry_median_pb <= 0:
        industry_median_pb = 3

    ratio = pb / industry_median_pb
    if ratio < 0.5:
        return 90
    elif ratio < 0.8:
        return 75
    elif ratio < 1.2:
        return 55
    elif ratio < 2.0:
        return 35
    else:
        return 15


def _calc_roe_score(roe: Optional[float]) -> float:
    """Higher ROE = higher score."""
    if roe is None:
        return 30.0
    if roe > 25:
        return 95
    elif roe > 20:
        return 85
    elif roe > 15:
        return 75
    elif roe > 10:
        return 60
    elif roe > 5:
        return 40
    elif roe > 0:
        return 25
    else:
        return 10


def _calc_growth_score(revenue_yoy: Optional[float], profit_yoy: Optional[float]) -> float:
    """Higher growth = higher score."""
    scores = []

    if revenue_yoy is not None:
        if revenue_yoy > 50:
            scores.append(95)
        elif revenue_yoy > 30:
            scores.append(85)
        elif revenue_yoy > 15:
            scores.append(70)
        elif revenue_yoy > 0:
            scores.append(50)
        elif revenue_yoy > -10:
            scores.append(30)
        else:
            scores.append(15)

    if profit_yoy is not None:
        if profit_yoy > 50:
            scores.append(95)
        elif profit_yoy > 30:
            scores.append(85)
        elif profit_yoy > 15:
            scores.append(70)
        elif profit_yoy > 0:
            scores.append(50)
        elif profit_yoy > -10:
            scores.append(30)
        else:
            scores.append(15)

    return np.mean(scores) if scores else 40.0


def _calc_financial_health_score(debt_ratio: Optional[float], cash_flow: Optional[float]) -> float:
    """Lower debt ratio and positive cash flow = higher score."""
    score = 50.0

    if debt_ratio is not None:
        if debt_ratio < 30:
            score += 25
        elif debt_ratio < 50:
            score += 15
        elif debt_ratio < 70:
            score += 0
        else:
            score -= 20

    if cash_flow is not None:
        if cash_flow > 0:
            score += 15
        else:
            score -= 15

    return max(0, min(100, score))
