"""Sync daily quotes from AKShare."""
import logging
from datetime import date, timedelta

from app.core.database import SessionLocal
from app.data_sources.stock_data import fetch_daily_quotes
from app.models.stock import Stock
from app.models.daily_quote import DailyQuote
from app.tasks.trading_calendar import is_trading_day

logger = logging.getLogger(__name__)


def sync_daily_quotes(stock_codes: list = None, days: int = 5):
    """
    Sync recent daily quotes for stocks.
    By default syncs last 5 days for top stocks by market cap.
    """
    if not is_trading_day():
        logger.info("Not a trading day, skipping quote sync.")
        return

    logger.info("Starting daily quotes sync...")
    db = SessionLocal()
    try:
        if stock_codes is None:
            # Sync top 500 stocks (by stock_code for now; in production, by market cap)
            stocks = db.query(Stock).filter(Stock.status == "normal").limit(500).all()
            stock_codes = [s.stock_code for s in stocks]

        start = (date.today() - timedelta(days=days)).strftime("%Y%m%d")
        end = date.today().strftime("%Y%m%d")
        synced = 0

        for code in stock_codes:
            try:
                df = fetch_daily_quotes(code, start_date=start, end_date=end)
                if df is None or df.empty:
                    continue

                for _, row in df.iterrows():
                    trade_date = row['trade_date']
                    if isinstance(trade_date, str):
                        trade_date = date.fromisoformat(trade_date)

                    existing = db.query(DailyQuote).filter(
                        DailyQuote.stock_code == code,
                        DailyQuote.trade_date == trade_date,
                    ).first()

                    if not existing:
                        quote = DailyQuote(
                            stock_code=code,
                            trade_date=trade_date,
                            open=row['open'],
                            high=row['high'],
                            low=row['low'],
                            close=row['close'],
                            volume=int(row['volume']),
                            amount=float(row['amount']),
                            turnover_rate=float(row.get('turnover_rate', 0) or 0),
                            change_pct=float(row.get('change_pct', 0) or 0),
                        )
                        db.add(quote)
                        synced += 1

                if synced % 100 == 0:
                    db.commit()

            except Exception as e:
                logger.warning(f"Failed to sync quotes for {code}: {e}")
                continue

        db.commit()
        logger.info(f"Daily quotes sync completed. {synced} records added.")
    except Exception as e:
        db.rollback()
        logger.exception(f"Daily quotes sync failed: {e}")
    finally:
        db.close()


def backfill_quotes(stock_codes: list = None, days: int = 120):
    """Backfill historical quotes for analysis."""
    logger.info(f"Starting backfill for {days} days...")
    db = SessionLocal()
    try:
        if stock_codes is None:
            stocks = db.query(Stock).filter(Stock.status == "normal").limit(200).all()
            stock_codes = [s.stock_code for s in stocks]

        start = (date.today() - timedelta(days=days * 2)).strftime("%Y%m%d")
        end = date.today().strftime("%Y%m%d")
        total_synced = 0

        for i, code in enumerate(stock_codes):
            try:
                df = fetch_daily_quotes(code, start_date=start, end_date=end)
                if df is None or df.empty:
                    continue

                for _, row in df.iterrows():
                    trade_date = row['trade_date']
                    if isinstance(trade_date, str):
                        trade_date = date.fromisoformat(trade_date)

                    existing = db.query(DailyQuote).filter(
                        DailyQuote.stock_code == code,
                        DailyQuote.trade_date == trade_date,
                    ).first()
                    if not existing:
                        db.add(DailyQuote(
                            stock_code=code,
                            trade_date=trade_date,
                            open=row['open'],
                            high=row['high'],
                            low=row['low'],
                            close=row['close'],
                            volume=int(row['volume']),
                            amount=float(row['amount']),
                            turnover_rate=float(row.get('turnover_rate', 0) or 0),
                            change_pct=float(row.get('change_pct', 0) or 0),
                        ))
                        total_synced += 1

                db.commit()
                if (i + 1) % 50 == 0:
                    logger.info(f"Backfill progress: {i+1}/{len(stock_codes)} stocks, {total_synced} records")

            except Exception as e:
                db.rollback()
                logger.warning(f"Backfill failed for {code}: {e}")
                continue

        logger.info(f"Backfill completed. {total_synced} total records added.")
    except Exception as e:
        logger.exception(f"Backfill error: {e}")
    finally:
        db.close()
