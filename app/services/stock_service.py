from typing import Optional

from sqlalchemy.orm import Session
from sqlalchemy import func

from app.models.stock import Stock
from app.models.daily_quote import DailyQuote


class StockService:
    def __init__(self, db: Session):
        self.db = db

    def search_stocks(self, keyword: str, limit: int = 20) -> list:
        query = self.db.query(Stock).filter(
            (Stock.stock_code.contains(keyword)) | (Stock.stock_name.contains(keyword))
        ).limit(limit)
        return [
            {"stock_code": s.stock_code, "stock_name": s.stock_name, "market": s.market}
            for s in query.all()
        ]

    def get_stock_info(self, stock_code: str) -> Optional[dict]:
        stock = self.db.query(Stock).filter(Stock.stock_code == stock_code).first()
        if not stock:
            return None
        return {
            "stock_code": stock.stock_code,
            "stock_name": stock.stock_name,
            "market": stock.market,
            "industry_code": stock.industry_code,
        }

    def get_daily_quotes(self, stock_code: str, limit: int = 120) -> list:
        quotes = (
            self.db.query(DailyQuote)
            .filter(DailyQuote.stock_code == stock_code)
            .order_by(DailyQuote.trade_date.desc())
            .limit(limit)
            .all()
        )
        quotes.reverse()
        return [
            {
                "date": str(q.trade_date),
                "open": float(q.open),
                "high": float(q.high),
                "low": float(q.low),
                "close": float(q.close),
                "volume": int(q.volume),
                "amount": float(q.amount),
                "change_pct": float(q.change_pct) if q.change_pct else 0,
            }
            for q in quotes
        ]

    def get_market_overview(self) -> dict:
        """Get latest market statistics."""
        latest_date = self.db.query(func.max(DailyQuote.trade_date)).scalar()
        if not latest_date:
            return {"total_stocks": 0, "up_count": 0, "down_count": 0, "flat_count": 0, "date": None}

        stats = self.db.query(
            func.count().label("total"),
            func.sum(func.IF(DailyQuote.change_pct > 0, 1, 0)).label("up"),
            func.sum(func.IF(DailyQuote.change_pct < 0, 1, 0)).label("down"),
            func.sum(func.IF(DailyQuote.change_pct == 0, 1, 0)).label("flat"),
        ).filter(DailyQuote.trade_date == latest_date).first()

        return {
            "date": str(latest_date),
            "total_stocks": stats.total or 0,
            "up_count": int(stats.up or 0),
            "down_count": int(stats.down or 0),
            "flat_count": int(stats.flat or 0),
        }
