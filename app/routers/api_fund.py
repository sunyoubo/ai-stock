from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.dependencies import require_auth
from app.services.fund_service import FundService

router = APIRouter(tags=["funds"])

@router.get("/funds")
def get_funds(keyword: str = Query(None, max_length=200), market: str = Query(None),
              fund_type: str = Query(None, max_length=50),
              holdings_status: str = Query(None, pattern="^(public|none)$"),
              company: str = Query(None, max_length=200), page: int = Query(1, ge=1),
              page_size: int = Query(20, ge=1, le=100), user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    try:
        return FundService(db).get_list(user["id"], keyword, market, fund_type, holdings_status, company, page, page_size)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/fund-holdings/stocks")
def get_fund_holding_stocks(company: str = Query(None, max_length=200), fund: str = Query(None, max_length=200),
                            latest_action: str = Query(None, pattern="^(increase|decrease|exit|new)$"),
                            sort_by: str = Query("market_value", pattern="^(market_value|fund_count|latest)$"),
                            page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                            user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    try:
        return FundService(db).get_stock_analysis(company, fund, latest_action, page, page_size, user["id"], sort_by)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/fund-holdings/stocks/{stock_code}/refresh-market-cap")
def refresh_fund_stock_market_cap(stock_code: str, user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    try:
        return FundService(db).refresh_stock_market_cap(stock_code)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/fund-holdings/stocks/{stock_code}/pin")
def set_fund_stock_pin(stock_code: str, payload: dict = Body(...), user: dict = Depends(require_auth),
                       db: Session = Depends(get_db)):
    try:
        return FundService(db).set_stock_pin(user["id"], stock_code, bool(payload.get("pinned")))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
