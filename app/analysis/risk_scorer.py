"""Risk scoring based on financial metrics."""
from typing import Dict, Optional


def calc_risk_indicators(financial_data: dict) -> Dict:
    """
    Calculate risk indicators from financial data.
    Returns risk flags for reference.
    """
    warnings = []

    debt_ratio = financial_data.get("debt_ratio")
    if debt_ratio is not None and debt_ratio > 80:
        warnings.append({"type": "资不抵债风险", "detail": f"资产负债率{debt_ratio:.1f}%，超过80%警戒线", "level": "high"})
    elif debt_ratio is not None and debt_ratio > 70:
        warnings.append({"type": "负债偏高", "detail": f"资产负债率{debt_ratio:.1f}%", "level": "medium"})

    cash_flow = financial_data.get("cash_flow")
    if cash_flow is not None and cash_flow < 0:
        warnings.append({"type": "现金流为负", "detail": "经营性现金流为负", "level": "medium"})

    profit_yoy = financial_data.get("profit_yoy")
    if profit_yoy is not None and profit_yoy < -50:
        warnings.append({"type": "利润大幅下滑", "detail": f"净利润同比下降{abs(profit_yoy):.1f}%", "level": "medium"})

    net_profit = financial_data.get("net_profit")
    if net_profit is not None and net_profit < 0:
        warnings.append({"type": "亏损", "detail": "公司处于亏损状态", "level": "medium"})

    roe = financial_data.get("roe")
    if roe is not None and roe < 0:
        warnings.append({"type": "ROE为负", "detail": f"净资产收益率{roe:.1f}%", "level": "low"})

    overall_level = "low"
    if any(w["level"] == "high" for w in warnings):
        overall_level = "high"
    elif any(w["level"] == "medium" for w in warnings):
        overall_level = "medium"

    return {
        "overall_level": overall_level,
        "warnings": warnings,
    }
