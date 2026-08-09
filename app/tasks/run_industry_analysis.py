"""Run industry valuation analysis task."""
import logging
from datetime import date

from sqlalchemy import func

from app.core.database import SessionLocal
from app.models.stock import Stock
from app.models.financial_metric import FinancialMetric
from app.models.industry import Industry, IndustryValuation
from app.analysis.valuation_scorer import score_stock_in_industry
from app.tasks.trading_calendar import is_trading_day
from app.data_sources.industry_data import TECH_THEME_BY_CODE, fetch_theme_stock_codes

logger = logging.getLogger(__name__)


def run_industry_analysis():
    """Run industry TOP3 analysis for all Level-1 industries."""
    if not is_trading_day():
        logger.info("Not a trading day, skipping industry analysis.")
        return

    logger.info("Starting industry analysis task...")
    db = SessionLocal()
    try:
        today = date.today()

        industries = db.query(Industry).all()
        total_valuations = 0

        for industry in industries:
            try:
                already_analyzed = db.query(IndustryValuation).filter(
                    IndustryValuation.analysis_date == today,
                    IndustryValuation.industry_code == industry.code,
                ).count()
                if already_analyzed:
                    continue

                # Get stocks in this industry
                if industry.code in TECH_THEME_BY_CODE:
                    theme_codes = fetch_theme_stock_codes(industry.code)
                    stocks = (
                        db.query(Stock)
                        .filter(Stock.stock_code.in_(theme_codes), Stock.status == "normal")
                        .all()
                    ) if theme_codes else []
                else:
                    stocks = (
                        db.query(Stock)
                        .filter(Stock.industry_code == industry.code, Stock.status == "normal")
                        .all()
                    )
                if not stocks:
                    continue

                # Calculate industry-level stats for comparison
                stock_codes = [s.stock_code for s in stocks]
                fin_records = (
                    db.query(FinancialMetric)
                    .filter(FinancialMetric.stock_code.in_(stock_codes))
                    .order_by(FinancialMetric.report_date.desc())
                    .all()
                )

                # Get latest financial data per stock
                latest_fin = {}
                for fin in fin_records:
                    if fin.stock_code not in latest_fin:
                        latest_fin[fin.stock_code] = fin

                if not latest_fin:
                    continue

                # Compute industry medians
                pe_values = [float(f.pe_ttm) for f in latest_fin.values() if f.pe_ttm and float(f.pe_ttm) > 0]
                pb_values = [float(f.pb) for f in latest_fin.values() if f.pb and float(f.pb) > 0]
                industry_stats = {
                    "median_pe": sorted(pe_values)[len(pe_values) // 2] if pe_values else 30,
                    "median_pb": sorted(pb_values)[len(pb_values) // 2] if pb_values else 3,
                }

                # Score each stock
                scored_stocks = []
                for stock in stocks:
                    fin = latest_fin.get(stock.stock_code)
                    if not fin:
                        continue
                    stock_data = {
                        "pe_ttm": float(fin.pe_ttm) if fin.pe_ttm else None,
                        "pb": float(fin.pb) if fin.pb else None,
                        "roe": float(fin.roe) if fin.roe else None,
                        "revenue_yoy": float(fin.revenue_yoy) if fin.revenue_yoy else None,
                        "profit_yoy": float(fin.profit_yoy) if fin.profit_yoy else None,
                        "debt_ratio": float(fin.debt_ratio) if fin.debt_ratio else None,
                        "cash_flow": float(fin.cash_flow) if fin.cash_flow else None,
                    }
                    scores = score_stock_in_industry(stock_data, industry_stats)
                    scored_stocks.append((stock, scores))

                # Sort and take TOP3
                scored_stocks.sort(key=lambda x: x[1]["total_score"], reverse=True)
                for rank, (stock, scores) in enumerate(scored_stocks[:3], start=1):
                    summary = f"{stock.stock_name}综合评分{scores['total_score']:.1f}分"
                    valuation = IndustryValuation(
                        industry_code=industry.code,
                        industry_name=industry.name,
                        analysis_date=today,
                        stock_code=stock.stock_code,
                        stock_name=stock.stock_name,
                        rank_in_industry=rank,
                        total_score=scores["total_score"],
                        pe_score=scores["pe_score"],
                        pb_score=scores["pb_score"],
                        roe_score=scores["roe_score"],
                        growth_score=scores["growth_score"],
                        financial_health_score=scores["financial_health_score"],
                        analysis_summary=summary,
                    )
                    db.add(valuation)
                    total_valuations += 1

            except Exception as e:
                logger.warning(f"Industry analysis failed for {industry.name}: {e}")
                continue

        db.commit()
        logger.info(f"Industry analysis completed. {total_valuations} valuations generated.")

    except Exception as e:
        db.rollback()
        logger.exception(f"Industry analysis task failed: {e}")
    finally:
        db.close()
