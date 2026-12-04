"""Whether a scheduled task can invoke a token-consuming language model."""

TASK_AI_USAGE = {
    "sync_ipo": True,
    "sync_high_risk": False,
    "update_unlisted_companies": True,
    "update_listed_companies": True,
    "sync_stock_list": False,
    "sync_daily_quotes": False,
    "run_predictions": True,
    "evaluate_predictions": True,
    "run_industry_analysis": False,
    "sync_equity_funds": False,
    "sync_market_top3": True,
}
