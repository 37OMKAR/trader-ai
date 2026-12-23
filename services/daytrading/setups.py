"""
Trader Pro — day-desk setups. Each setup is a pure function of the bars seen so far, so the same code is used
live and in the 60-session replay (no look-ahead).

Inputs: today's 5-minute arrays up to and including the current bar (o, h, l, c, v), yesterday's close and
yesterday's bars (`warm`) for the moving averages, ATR and volume baseline.
Output: None, or {"side": LONG|SHORT, "stop": distance, "target": distance, "why": text}.

  breakout        5-rule momentum break of the 30-minute high/low (the original rule)
  orb             opening-range breakout: first break of the first 15 minutes' range, before 11:30
  vwap_pullback   in an intraday trend, the dip back to VWAP that holds (buy the pullback, not the breakout)
  vwap_reversion  midday fade of a move stretched 2.5+ ATR from VWAP with RSI at an extreme, target VWAP
  gap_go          a 1.5%+ opening gap that holds and breaks the first bar in the gap's direction
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import numpy as np

SETUPS = ["orb", "vwap_pullback", "vwap_reversion", "gap_go", "breakout"]
LABEL = {"breakout": "30-min momentum breakout", "orb": "Opening-range breakout", "vwap_pullback": "VWAP pullback in trend",
         "vwap_reversion": "VWAP mean reversion", "gap_go": "Gap and go"}
# setups that buy strength are kept away from stretched/chased moves; the fade and the gap play are not
TREND_SETUPS = {"breakout", "orb", "vwap_pullback"}


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def _rsi(c: np.ndarray, n: int = 14) -> float:
    if len(c) < n + 1:
        return 50.0
    d = np.diff(c[-(n + 1):])
    up, dn = np.sum(np.clip(d, 0, None)), np.sum(np.clip(-d, 0, None))
    return 100.0 if dn == 0 else float(100 - 100 / (1 + up / dn))


def context(o, h, l, c, v, prev_close: float, warm: Optional[Dict[str, np.ndarray]]) -> Optional[Dict[str, Any]]:
    if prev_close <= 0 or len(c) < 2:
        return None
    if warm is not None and len(warm.get("c", [])) >= 15:
        ch, hh, lh, vh = (np.concatenate([warm[k], x]) for k, x in (("c", c), ("h", h), ("l", l), ("v", v)))
    else:
        ch, hh, lh, vh = c, h, l, v
    if len(ch) < 22:
        return None
    tp = (h + l + c) / 3
    vwap = float(np.sum(tp * v) / max(np.sum(v), 1.0))
    tr = np.maximum(hh[1:] - lh[1:], np.maximum(abs(hh[1:] - ch[:-1]), abs(lh[1:] - ch[:-1])))
    atr = float(np.mean(tr[-14:]))
    base = max(float(np.mean(vh[-21:-1])), 1.0)
    return {"vwap": vwap, "atr": atr, "e9": float(_ema(ch, 9)[-1]), "e21": float(_ema(ch, 21)[-1]),
            "vol_ratio": float(v[-1] / base), "day": float(c[-1] / prev_close - 1), "rsi": _rsi(ch),
            "gap": float(o[0] / prev_close - 1), "n": len(c)}


def evaluate(name: str, o, h, l, c, v, prev_close: float, warm=None, ctx: Optional[Dict[str, Any]] = None,
             params: Optional[Dict[str, Any]] = None, mkt: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """`params` tune a setup (used by the walk-forward search); `mkt` = the Nifty's change on the day at this bar,
    for variants that only trade in the market's direction."""
    x = ctx or context(o, h, l, c, v, prev_close, warm)
    P = params or {}
    if P.get("mf") and mkt is None:
        return None
    if not x or x["atr"] <= 0:
        return None
    n, px, atr, vwap = x["n"], float(c[-1]), x["atr"], x["vwap"]

    if name == "breakout":
        if n < 7:
            return None
        if px > vwap and x["e9"] > x["e21"] and px >= np.max(h[-7:-1]) and x["vol_ratio"] >= 1.3 and x["day"] > 0:
            return {"side": "LONG", "stop": 1.5 * atr, "target": 3.0 * atr, "why": "30-min high above VWAP on volume, trend up"}
        if px < vwap and x["e9"] < x["e21"] and px <= np.min(l[-7:-1]) and x["vol_ratio"] >= 1.3 and x["day"] < 0:
            return {"side": "SHORT", "stop": 1.5 * atr, "target": 3.0 * atr, "why": "30-min low below VWAP on volume, trend down"}
        return None

    if name == "orb":
        # opening range = first `rb` bars (3 = 15 min); trade only the FIRST close outside it, up to bar `last`
        rb, last, vmin, tgt = int(P.get("rb", 3)), int(P.get("last", 27)), float(P.get("vol", 1.2)), float(P.get("tgt", 2.0))
        if n < rb + 1 or n > last:
            return None
        hi, lo = float(np.max(h[:rb])), float(np.min(l[:rb]))
        rng = hi - lo
        if rng <= 0:
            return None
        prior = c[rb:-1]
        up_ok = not P.get("mf") or mkt > 0
        dn_ok = not P.get("mf") or mkt < 0
        if up_ok and px > hi and not np.any(prior > hi) and px > vwap and x["vol_ratio"] >= vmin:
            stop = max(min(px - lo, 2.5 * atr), atr)
            return {"side": "LONG", "stop": stop, "target": tgt * stop, "why": f"first break above the {rb * 5}-min opening range {lo:.2f}-{hi:.2f}"}
        if dn_ok and px < lo and not np.any(prior < lo) and px < vwap and x["vol_ratio"] >= vmin:
            stop = max(min(hi - px, 2.5 * atr), atr)
            return {"side": "SHORT", "stop": stop, "target": tgt * stop, "why": f"first break below the {rb * 5}-min opening range {lo:.2f}-{hi:.2f}"}
        return None

    if name == "vwap_pullback":
        if n < 9:
            return None
        tp = (h + l + c) / 3
        cum = np.cumsum(tp * v) / np.maximum(np.cumsum(v), 1.0)  # VWAP at each bar
        above = np.mean(c[-7:-1] > cum[-7:-1])
        near = 0.25 * atr
        if x["e9"] > x["e21"] and x["day"] > 0.003 and above >= 0.8 and l[-1] <= vwap + near and px > vwap and px > o[-1]:
            return {"side": "LONG", "stop": max(px - min(l[-1], vwap) + 0.3 * atr, atr), "target": None,
                    "why": "uptrend dipped to VWAP and bounced"}
        if x["e9"] < x["e21"] and x["day"] < -0.003 and above <= 0.2 and h[-1] >= vwap - near and px < vwap and px < o[-1]:
            return {"side": "SHORT", "stop": max(max(h[-1], vwap) - px + 0.3 * atr, atr), "target": None,
                    "why": "downtrend rallied to VWAP and failed"}
        return None

    if name == "vwap_reversion":
        if n < 18 or n > 60:  # ~10:45 to ~14:15 IST
            return None
        dist = px - vwap
        if dist < -2.5 * atr and x["rsi"] < 25 and px > o[-1]:
            return {"side": "LONG", "stop": 1.2 * atr, "target": abs(dist) * 0.8, "why": f"stretched {abs(dist) / atr:.1f} ATR below VWAP, RSI {x['rsi']:.0f}, turning up"}
        if dist > 2.5 * atr and x["rsi"] > 75 and px < o[-1]:
            return {"side": "SHORT", "stop": 1.2 * atr, "target": dist * 0.8, "why": f"stretched {dist / atr:.1f} ATR above VWAP, RSI {x['rsi']:.0f}, turning down"}
        return None

    if name == "gap_go":
        gmin, maxbar, tgt = float(P.get("gap", 0.015)), int(P.get("maxbar", 7)), float(P.get("tgt", 2.0))
        if n < 2 or n > maxbar:
            return None
        g = x["gap"]
        up_ok = not P.get("mf") or mkt > 0
        dn_ok = not P.get("mf") or mkt < 0
        if up_ok and g >= gmin and px > h[0] and px > vwap and l[-1] > o[0] * (1 - 0.004):
            stop = min(max(px - min(l[: n]), atr), 3 * atr)
            return {"side": "LONG", "stop": stop, "target": tgt * stop, "why": f"gap up {g * 100:.1f}% holding, broke the first bar"}
        if dn_ok and g <= -gmin and px < l[0] and px < vwap and h[-1] < o[0] * (1 + 0.004):
            stop = min(max(max(h[: n]) - px, atr), 3 * atr)
            return {"side": "SHORT", "stop": stop, "target": tgt * stop, "why": f"gap down {abs(g) * 100:.1f}% holding, broke the first bar"}
        return None
    return None


def first_signal(o, h, l, c, v, prev_close, warm, enabled) -> Optional[Dict[str, Any]]:
    """The first enabled setup that fires on the current bar."""
    x = context(o, h, l, c, v, prev_close, warm)
    if not x:
        return None
    for name in SETUPS:
        if name in enabled:
            s = evaluate(name, o, h, l, c, v, prev_close, warm, x)
            if s:
                if not s.get("target"):
                    s["target"] = 2 * s["stop"]
                return {**s, "setup": name, "ctx": x}
    return None
