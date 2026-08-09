"""Sync stock list from AKShare to database."""
import logging

from app.core.database import SessionLocal
from app.data_sources.stock_data import fetch_all_stocks
from app.models.stock import Stock
from app.models.company_analysis import CompanyListing

logger = logging.getLogger(__name__)


def sync_stock_list():
    """Sync all A-share stocks to database."""
    logger.info("Starting stock list sync...")
    db = SessionLocal()
    try:
        df = fetch_all_stocks()
        if df is None or df.empty:
            logger.warning("No stock data fetched.")
            return

        count = 0
        for _, row in df.iterrows():
            code = str(row['stock_code']).zfill(6)
            existing = db.query(Stock).filter(Stock.stock_code == code).first()
            if not existing:
                market = "sh" if code.startswith(("6", "9")) else ("bj" if code.startswith(("4", "8")) else "sz")
                stock = Stock(
                    stock_code=code,
                    stock_name=row['stock_name'],
                    market=market,
                    status="normal",
                )
                db.add(stock)
                count += 1
                existing = stock
            total_cap = row.get('total_market_cap_yuan')
            circulating_cap = row.get('circulating_market_cap_yuan')
            if total_cap is not None and str(total_cap) != 'nan':
                existing.total_market_cap = float(total_cap) / 100000000
            if circulating_cap is not None and str(circulating_cap) != 'nan':
                existing.circulating_market_cap = float(circulating_cap) / 100000000
            listing = db.query(CompanyListing).filter(CompanyListing.stock_code == code).first()
            if listing:
                if total_cap is not None and str(total_cap) != 'nan':
                    listing.current_market_cap = float(total_cap) / 100000000
                if circulating_cap is not None and str(circulating_cap) != 'nan':
                    listing.circulating_market_cap = float(circulating_cap) / 100000000

        db.commit()
        logger.info(f"Stock list sync completed. {count} new stocks added.")
    except Exception as e:
        db.rollback()
        logger.exception(f"Stock list sync failed: {e}")
    finally:
        db.close()
