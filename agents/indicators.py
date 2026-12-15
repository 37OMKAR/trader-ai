"""Market AI — technical indicators computed from real candles (pure Python)."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional


def _get(c: Any, k: str) -> float:
    return float(c.get(k, 0.0)) if isinstance(c, dict) else float(getattr(c, k, 0.0))


def sma(xs: List[float], n: int) -> Optional[float]:
    if len(xs) < n:
        return None
    return round(sum(xs[-n:]) / n, 2)


def ema_series(xs: List[float], n: int) -> List[float]:
    if not xs:
        return []
    k = 2 / (n + 1)
    out = [xs[0]]
    for x in xs[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def rsi_wilder(xs: List[float], n: int = 14) -> Optional[float]:
    if len(xs) < n + 1:
        return None
    gains = [max(0.0, xs[i] - xs[i - 1]) for i in range(1, len(xs))]
    losses = [max(0.0, xs[i - 1] - xs[i]) for i in range(1, len(xs))]
    ag = sum(gains[:n]) / n
    al = sum(losses[:n]) / n
    for g, l in zip(gains[n:], losses[n:]):
        ag = (ag * (n - 1) + g) / n
        al = (al * (n - 1) + l) / n
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    return round(100 - 100 / (1 + ag / al), 2)


def atr(candles: List[Any], n: int = 14) -> Optional[float]:
    if len(candles) < n + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        h, l, pc = _get(candles[i], "high"), _get(candles[i], "low"), _get(candles[i - 1], "close")
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / n
    for tr in trs[n:]:
        a = (a * (n - 1) + tr) / n
    return round(a, 2)


def pct_change(xs: List[float], lookback: int) -> Optional[float]:
    if len(xs) <= lookback or xs[-lookback - 1] == 0:
        return None
    return round((xs[-1] / xs[-lookback - 1] - 1) * 100, 2)


def compute(candles: List[Any], benchmark: Optional[List[Any]] = None) -> Dict[str, Any]:
    closes = [_get(c, "close") for c in candles]
    vols = [_get(c, "volume") for c in candles]
    if not closes:
        return {"available": False}
    last = closes[-1]
    ema12, ema26 = ema_series(closes, 12), ema_series(closes, 26)
    macd_line = [a - b for a, b in zip(ema12, ema26)]
    signal = ema_series(macd_line, 9)
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
    vol20 = None
    if len(rets) >= 20:
        r = rets[-20:]
        m = sum(r) / 20
        vol20 = round(math.sqrt(sum((x - m) ** 2 for x in r) / 19) * math.sqrt(252) * 100, 2)
    window = closes[-252:]
    hi, lo = max(window), min(window)
    recent = candles[-20:]
    out: Dict[str, Any] = {
        "available": True,
        "bars": len(closes),
        "last_close": round(last, 2),
        "sma_20": sma(closes, 20),
        "sma_50": sma(closes, 50),
        "sma_200": sma(closes, 200),
        "ema_20": round(ema_series(closes, 20)[-1], 2),
        "rsi_14": rsi_wilder(closes, 14),
        "macd": round(macd_line[-1], 2) if len(closes) >= 35 else None,
        "macd_signal": round(signal[-1], 2) if len(closes) >= 35 else None,
        "macd_histogram": round(macd_line[-1] - signal[-1], 2) if len(closes) >= 35 else None,
        "atr_14": atr(candles, 14),
        "volatility_20d_annualized_pct": vol20,
        "return_1w_pct": pct_change(closes, 5),
        "return_1m_pct": pct_change(closes, 21),
        "return_3m_pct": pct_change(closes, 63),
        "return_6m_pct": pct_change(closes, 126),
        "high_lookback": round(hi, 2),
        "low_lookback": round(lo, 2),
        "pct_from_high": round((last / hi - 1) * 100, 2) if hi else None,
        "pct_from_low": round((last / lo - 1) * 100, 2) if lo else None,
        "swing_high_20d": round(max(_get(c, "high") for c in recent), 2),
        "swing_low_20d": round(min(_get(c, "low") for c in recent), 2),
        "volume_vs_20d_avg": round(vols[-1] / (sum(vols[-21:-1]) / 20), 2) if len(vols) > 21 and sum(vols[-21:-1]) > 0 else None,
    }
    s20, s50, s200 = out["sma_20"], out["sma_50"], out["sma_200"]
    if s20 and s50 and s200:
        if last > s20 > s50 > s200:
            out["ma_alignment"] = "BULLISH_STACK"
        elif last < s20 < s50 < s200:
            out["ma_alignment"] = "BEARISH_STACK"
        else:
            out["ma_alignment"] = "MIXED"
    elif s20 and s50:
        out["ma_alignment"] = "BULLISH" if last > s20 > s50 else ("BEARISH" if last < s20 < s50 else "MIXED")
    else:
        out["ma_alignment"] = "INSUFFICIENT_HISTORY"
    if benchmark:
        b = [_get(c, "close") for c in benchmark]
        sr, br = pct_change(closes, 63), pct_change(b, 63)
        if sr is not None and br is not None:
            out["relative_strength_3m_vs_nifty_pct"] = round(sr - br, 2)
    return out
