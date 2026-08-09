"""Technical indicators calculation for stock analysis."""
import numpy as np
import pandas as pd
from typing import Dict, List


def calc_ma(df: pd.DataFrame, periods: List[int] = None) -> Dict:
    """Calculate Moving Averages and generate signals."""
    if periods is None:
        periods = [5, 10, 20, 60]
    signals = {}
    for p in periods:
        df[f'ma{p}'] = df['close'].rolling(window=p).mean()

    if len(df) < 20:
        return {"signal": "neutral", "strength": 0.0, "detail": "数据不足"}

    latest = df.iloc[-1]
    prev = df.iloc[-2]

    # MA5 cross MA20
    score = 0.0
    detail_parts = []

    if latest['close'] > latest.get('ma5', 0) > latest.get('ma20', 0):
        score += 0.5
        detail_parts.append("股价站上MA5和MA20")
    elif latest['close'] < latest.get('ma5', 0) < latest.get('ma20', 0):
        score -= 0.5
        detail_parts.append("股价跌破MA5和MA20")

    # Golden cross / Death cross
    if (prev.get('ma5', 0) <= prev.get('ma20', 0) and
            latest.get('ma5', 0) > latest.get('ma20', 0)):
        score += 0.5
        detail_parts.append("MA5金叉MA20")
    elif (prev.get('ma5', 0) >= prev.get('ma20', 0) and
          latest.get('ma5', 0) < latest.get('ma20', 0)):
        score -= 0.5
        detail_parts.append("MA5死叉MA20")

    # Multi-head alignment
    if all(latest.get(f'ma{p}', 0) > 0 for p in periods[:3]):
        if latest.get('ma5', 0) > latest.get('ma10', 0) > latest.get('ma20', 0):
            score += 0.3
            detail_parts.append("均线多头排列")
        elif latest.get('ma5', 0) < latest.get('ma10', 0) < latest.get('ma20', 0):
            score -= 0.3
            detail_parts.append("均线空头排列")

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts) or "均线无明显信号"}


def calc_macd(df: pd.DataFrame, fast=12, slow=26, signal_period=9) -> Dict:
    """Calculate MACD and generate signals."""
    if len(df) < slow + signal_period:
        return {"signal": "neutral", "strength": 0.0, "detail": "数据不足"}

    ema_fast = df['close'].ewm(span=fast).mean()
    ema_slow = df['close'].ewm(span=slow).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=signal_period).mean()
    macd_hist = 2 * (dif - dea)

    df['dif'] = dif
    df['dea'] = dea
    df['macd'] = macd_hist

    latest_dif = dif.iloc[-1]
    latest_dea = dea.iloc[-1]
    prev_dif = dif.iloc[-2]
    prev_dea = dea.iloc[-2]
    latest_macd = macd_hist.iloc[-1]

    score = 0.0
    detail_parts = []

    # Golden cross / Death cross
    if prev_dif <= prev_dea and latest_dif > latest_dea:
        score += 0.7
        detail_parts.append("MACD金叉")
    elif prev_dif >= prev_dea and latest_dif < latest_dea:
        score -= 0.7
        detail_parts.append("MACD死叉")

    # Above/below zero line
    if latest_dif > 0 and latest_dea > 0:
        score += 0.2
        detail_parts.append("DIF和DEA在零轴上方")
    elif latest_dif < 0 and latest_dea < 0:
        score -= 0.2
        detail_parts.append("DIF和DEA在零轴下方")

    # Histogram trend
    if len(macd_hist) >= 3:
        if macd_hist.iloc[-1] > macd_hist.iloc[-2] > macd_hist.iloc[-3]:
            score += 0.1
            detail_parts.append("MACD柱持续放大")
        elif macd_hist.iloc[-1] < macd_hist.iloc[-2] < macd_hist.iloc[-3]:
            score -= 0.1
            detail_parts.append("MACD柱持续缩小")

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts) or "MACD无明显信号"}


def calc_kdj(df: pd.DataFrame, n=9, m1=3, m2=3) -> Dict:
    """Calculate KDJ and generate signals."""
    if len(df) < n:
        return {"signal": "neutral", "strength": 0.0, "detail": "数据不足"}

    low_n = df['low'].rolling(window=n).min()
    high_n = df['high'].rolling(window=n).max()
    rsv = (df['close'] - low_n) / (high_n - low_n) * 100

    k = rsv.ewm(com=m1 - 1, adjust=False).mean()
    d = k.ewm(com=m2 - 1, adjust=False).mean()
    j = 3 * k - 2 * d

    latest_k, latest_d, latest_j = k.iloc[-1], d.iloc[-1], j.iloc[-1]
    prev_k, prev_d = k.iloc[-2], d.iloc[-2]

    score = 0.0
    detail_parts = []

    # Overbought/oversold
    if latest_k > 80 and latest_d > 80:
        score -= 0.4
        detail_parts.append(f"KDJ超买区域(K={latest_k:.0f},D={latest_d:.0f})")
    elif latest_k < 20 and latest_d < 20:
        score += 0.4
        detail_parts.append(f"KDJ超卖区域(K={latest_k:.0f},D={latest_d:.0f})")

    # Golden cross / Death cross
    if prev_k <= prev_d and latest_k > latest_d:
        score += 0.5
        detail_parts.append("KDJ金叉")
    elif prev_k >= prev_d and latest_k < latest_d:
        score -= 0.5
        detail_parts.append("KDJ死叉")

    # J value extreme
    if latest_j > 100:
        score -= 0.2
        detail_parts.append(f"J值过高({latest_j:.0f})")
    elif latest_j < 0:
        score += 0.2
        detail_parts.append(f"J值过低({latest_j:.0f})")

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts) or "KDJ无明显信号"}


def calc_rsi(df: pd.DataFrame, periods: List[int] = None) -> Dict:
    """Calculate RSI and generate signals."""
    if periods is None:
        periods = [6, 12, 24]

    if len(df) < max(periods):
        return {"signal": "neutral", "strength": 0.0, "detail": "数据不足"}

    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)

    rsi_values = {}
    for p in periods:
        avg_gain = gain.rolling(window=p).mean()
        avg_loss = loss.rolling(window=p).mean()
        rs = avg_gain / avg_loss.replace(0, np.inf)
        rsi = 100 - (100 / (1 + rs))
        rsi_values[p] = rsi.iloc[-1]

    rsi6 = rsi_values.get(6, 50)
    rsi12 = rsi_values.get(12, 50)

    score = 0.0
    detail_parts = []

    if rsi6 > 80:
        score -= 0.5
        detail_parts.append(f"RSI6超买({rsi6:.0f})")
    elif rsi6 < 20:
        score += 0.5
        detail_parts.append(f"RSI6超卖({rsi6:.0f})")
    elif rsi6 > 70:
        score -= 0.2
        detail_parts.append(f"RSI6偏高({rsi6:.0f})")
    elif rsi6 < 30:
        score += 0.2
        detail_parts.append(f"RSI6偏低({rsi6:.0f})")

    # RSI divergence check (simplified)
    if rsi12 > 50:
        score += 0.1
    elif rsi12 < 50:
        score -= 0.1

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts) or f"RSI中性({rsi6:.0f})"}


def calc_bollinger(df: pd.DataFrame, period=20, std_dev=2) -> Dict:
    """Calculate Bollinger Bands and generate signals."""
    if len(df) < period:
        return {"signal": "neutral", "strength": 0.0, "detail": "数据不足"}

    middle = df['close'].rolling(window=period).mean()
    std = df['close'].rolling(window=period).std()
    upper = middle + std_dev * std
    lower = middle - std_dev * std

    latest_close = df['close'].iloc[-1]
    latest_upper = upper.iloc[-1]
    latest_lower = lower.iloc[-1]
    latest_middle = middle.iloc[-1]
    bandwidth = (latest_upper - latest_lower) / latest_middle if latest_middle else 0

    score = 0.0
    detail_parts = []

    if latest_close > latest_upper:
        score -= 0.4
        detail_parts.append("股价突破布林上轨，可能超买")
    elif latest_close < latest_lower:
        score += 0.4
        detail_parts.append("股价跌破布林下轨，可能超卖")
    elif latest_close > latest_middle:
        score += 0.1
        detail_parts.append("股价在布林中轨上方")
    else:
        score -= 0.1
        detail_parts.append("股价在布林中轨下方")

    if bandwidth < 0.1:
        detail_parts.append("布林带收窄，可能即将变盘")

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts)}


def calc_volume_price(df: pd.DataFrame) -> Dict:
    """Analyze volume-price relationship."""
    if len(df) < 10:
        return {"signal": "neutral", "strength": 0.0, "detail": "数据不足"}

    avg_vol_5 = df['volume'].iloc[-5:].mean()
    avg_vol_20 = df['volume'].iloc[-20:].mean() if len(df) >= 20 else df['volume'].mean()
    vol_ratio = avg_vol_5 / avg_vol_20 if avg_vol_20 > 0 else 1

    latest_change = df['close'].iloc[-1] / df['close'].iloc[-2] - 1 if df['close'].iloc[-2] > 0 else 0

    score = 0.0
    detail_parts = []

    if latest_change > 0 and vol_ratio > 1.5:
        score += 0.5
        detail_parts.append(f"放量上涨(量比{vol_ratio:.1f})")
    elif latest_change > 0 and vol_ratio < 0.7:
        score -= 0.1
        detail_parts.append("缩量上涨，上涨动力不足")
    elif latest_change < 0 and vol_ratio > 1.5:
        score -= 0.5
        detail_parts.append(f"放量下跌(量比{vol_ratio:.1f})")
    elif latest_change < 0 and vol_ratio < 0.7:
        score += 0.2
        detail_parts.append("缩量下跌，抛压减弱")

    score = max(-1, min(1, score))
    signal = "buy" if score > 0.2 else ("sell" if score < -0.2 else "neutral")
    return {"signal": signal, "strength": abs(score), "detail": "；".join(detail_parts) or "量价关系正常"}


def calc_atr(df: pd.DataFrame, period: int = 14) -> float:
    """Calculate Average True Range."""
    if len(df) < period + 1:
        return 0.0
    high = df['high']
    low = df['low']
    close = df['close'].shift(1)
    tr = pd.concat([
        high - low,
        (high - close).abs(),
        (low - close).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(window=period).mean().iloc[-1]
