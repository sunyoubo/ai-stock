from fastapi import APIRouter, Body, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies import require_auth
from app.services.trading_rule_service import TradingRuleService

router = APIRouter(tags=["trading_rules"])


def _require_admin(user):
    if "admin" not in user.get("roles", []):
        raise HTTPException(status_code=403, detail="权限不足")


def _execute(action):
    try:
        return action()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/trading-rules")
def get_trading_rules(page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=200),
                      user: dict = Depends(require_auth), db: Session = Depends(get_db)):
    """历史经验列表：任意登录用户可读（普通用户只读）。"""
    return _execute(lambda: TradingRuleService(db).get_list(page=page, page_size=page_size))


@router.post("/trading-rules")
def create_trading_rule(data: dict = Body(...), user: dict = Depends(require_auth),
                        db: Session = Depends(get_db)):
    """新增历史经验（仅 admin）。"""
    _require_admin(user)
    return _execute(lambda: TradingRuleService(db).create(
        rule=data.get("rule"),
        reason=data.get("reason"),
        sort_order=data.get("sort_order", 0),
        created_by=user["id"],
    ))


@router.put("/trading-rules/{rule_id}")
def update_trading_rule(rule_id: int, data: dict = Body(...), user: dict = Depends(require_auth),
                        db: Session = Depends(get_db)):
    """编辑历史经验（仅 admin）。"""
    _require_admin(user)
    return _execute(lambda: TradingRuleService(db).update(rule_id, data))


@router.delete("/trading-rules/{rule_id}")
def delete_trading_rule(rule_id: int, user: dict = Depends(require_auth),
                        db: Session = Depends(get_db)):
    """删除历史经验（仅 admin）。"""
    _require_admin(user)
    return _execute(lambda: TradingRuleService(db).delete(rule_id))
