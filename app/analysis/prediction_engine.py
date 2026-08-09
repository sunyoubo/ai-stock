"""Prediction engine: combines technical indicators and fundamentals."""
import logging
from typing import Dict, List, Optional
from datetime import date, timedelta

import pandas as pd
import numpy as np

from app.analysis.technical_indicators import (
    calc_ma, calc_macd, calc_kdj, calc_rsi, calc_bollinger, calc_volume_price, calc_atr,
)

logger = logging.getLogger(__name__)

SIGNAL_WEIGHTS = {
    "ma": 0.15,
    "macd": 0.20,
    "kdj": 0.15,
    "rsi": 0.15,
    "bollinger": 0.10,
    "volume_price": 0.10,
    "fundamental": 0.15,
}


def predict_stock(quotes_df: pd.DataFrame, financial_data: Optional[dict] = None) -> Dict:
    """
    Predict next-day direction for a single stock.

    Args:
        quotes_df: DataFrame with columns [date, open, high, low, close, volume, amount]
        financial_data: dict with keys pe_ttm, pb, roe, etc.

    Returns:
        dict with direction, confidence, reasons, etc.
    """
    if len(quotes_df) < 30:
        return None

    df = quotes_df.copy()
    df = df.sort_values('date').reset_index(drop=True)

    # Calculate all technical indicators
    signals = {}
    signals["ma"] = calc_ma(df)
    signals["macd"] = calc_macd(df)
    signals["kdj"] = calc_kdj(df)
    signals["rsi"] = calc_rsi(df)
    signals["bollinger"] = calc_bollinger(df)
    signals["volume_price"] = calc_volume_price(df)

    # Fundamental signal
    signals["fundamental"] = _calc_fundamental_signal(financial_data)

    # Calculate weighted score (-1 to +1)
    weighted_score = 0.0
    signal_details = {}

    for name, sig in signals.items():
        weight = SIGNAL_WEIGHTS.get(name, 0)
        # Convert signal to numeric
        sig_value = sig["strength"]
        if sig["signal"] == "sell":
            sig_value = -sig_value
        elif sig["signal"] == "neutral":
            sig_value = 0

        weighted_score += sig_value * weight
        signal_details[name] = {
            "signal": sig["signal"],
            "strength": round(sig["strength"], 4),
            "value": round(sig_value, 4),
            "detail": sig["detail"],
        }

    # Determine direction
    if weighted_score > 0.1:
        direction = "up"
    elif weighted_score < -0.1:
        direction = "down"
    else:
        direction = "neutral"

    # Calculate confidence
    signal_directions = [1 if s["signal"] == "buy" else (-1 if s["signal"] == "sell" else 0) for s in signals.values()]
    non_neutral = [d for d in signal_directions if d != 0]
    if non_neutral:
        consistency = abs(sum(non_neutral)) / len(non_neutral)
    else:
        consistency = 0

    avg_strength = np.mean([s["strength"] for s in signals.values()])
    confidence_score = 0.6 * consistency + 0.4 * avg_strength
    confidence_score = max(0, min(1, confidence_score))

    if confidence_score > 0.65:
        confidence = "high"
    elif confidence_score > 0.4:
        confidence = "medium"
    else:
        confidence = "low"

    # Estimate change range using ATR
    atr = calc_atr(df)
    last_close = df['close'].iloc[-1]
    if last_close > 0 and atr > 0:
        atr_pct = (atr / last_close) * 100
        direction_sign = 1 if direction == "up" else (-1 if direction == "down" else 0)
        change_min = round(direction_sign * atr_pct * confidence_score * 0.5, 2)
        change_max = round(direction_sign * atr_pct * confidence_score * 1.5, 2)
        # Cap at ±10%
        change_min = max(-10, min(10, change_min))
        change_max = max(-10, min(10, change_max))
        if direction == "down":
            change_min, change_max = change_max, change_min
    else:
        change_min, change_max = 0, 0

    # Generate top reasons
    reasons = _generate_reasons(signals, weighted_score)

    # Risk assessment
    risk_level, risk_note = _assess_risk(df, financial_data)

    return {
        "direction": direction,
        "predicted_change_min": change_min,
        "predicted_change_max": change_max,
        "confidence": confidence,
        "confidence_score": round(confidence_score, 4),
        "reasons": reasons,
        "technical_signals": signal_details,
        "risk_level": risk_level,
        "risk_note": risk_note,
    }


def _calc_fundamental_signal(financial_data: Optional[dict]) -> Dict:
    """Calculate fundamental analysis signal."""
    if not financial_data:
        return {"signal": "neutral", "strength": 0.0, "detail": "无基本面数据"}

    score = 0.0
    detail_parts = []

    pe = financial_data.get("pe_ttm")
    if pe is not None and pe > 0:
        if pe < 15:
            score += 0.3
            detail_parts.append(f"PE较低({pe:.1f})")
        elif pe > 60:
            score -= 0.3
            detail_parts.append(f"PE较高({pe:.1f})")

    roe = financial_data.get("roe")
    if roe is not None:
        if roe > 15:
            score += 0.3
            detail_parts.append(f"ROE优秀({roe:.1f}%)")
        elif roe < 5:
            score -= 0.2
            detail_parts.append(f"ROE偏低({roe:.1f}%)")

    revenue_yoy = financial_data.get("revenue_yoy")
    if revenue_yoy is not None:
        if revenue_yoy > 20:
            score += 0.2
            detail_parts.append(f"营收高增长({revenue_yoy:.1f}%)")
        elif revenue_yoy < -10:
            score -= 0.2
            detail_parts.append(f"营收下滑({revenue_yoy:.1f}%)")

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts) or "基本面中性"}


def _generate_reasons(signals: Dict, weighted_score: float) -> List[str]:
    """Generate top 3 reasons for the prediction."""
    # Sort signals by their contribution (strength * weight)
    contributions = []
    for name, sig in signals.items():
        weight = SIGNAL_WEIGHTS.get(name, 0)
        contributions.append((name, sig["detail"], sig["strength"] * weight))

    contributions.sort(key=lambda x: x[2], reverse=True)
    reasons = [c[1] for c in contributions[:3] if c[1] and c[1] != "数据不足"]
    return reasons or ["综合技术指标分析"]


def _assess_risk(df: pd.DataFrame, financial_data: Optional[dict]) -> tuple:
    """Assess risk level based on stock characteristics."""
    risk_factors = []

    # High turnover rate
    if len(df) >= 5:
        recent_avg_vol = df['volume'].iloc[-5:].mean()
        overall_avg_vol = df['volume'].mean()
        if overall_avg_vol > 0 and recent_avg_vol / overall_avg_vol > 3:
            risk_factors.append("近期成交量异常放大")

    # Large recent volatility
    if len(df) >= 5:
        recent_changes = df['close'].pct_change().iloc[-5:]
        if recent_changes.abs().max() > 0.08:
            risk_factors.append("近期波动剧烈")

    # Continuous up/down
    if len(df) >= 5:
        changes = df['close'].diff().iloc[-5:]
        if all(changes > 0):
            risk_factors.append("连续上涨，注意回调风险")
        elif all(changes < 0):
            risk_factors.append("连续下跌，注意抄底风险")

    if len(risk_factors) >= 2:
        return "high", "；".join(risk_factors)
    elif len(risk_factors) == 1:
        return "medium", risk_factors[0]
    return "low", None
