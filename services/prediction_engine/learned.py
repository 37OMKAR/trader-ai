"""
Market AI — a real, trained and honestly-tested short-term signal model.

What it predicts: whether a stock will BEAT its market benchmark (NIFTY 50 / S&P 500) over the next
1, 5 or 20 trading days. Predicting excess return removes the market's own drift, which otherwise makes any
"up" model look skilled in a rising market.

How:
  * Data: ~2 years of daily prices for every tracked stock of the market + its benchmark (Yahoo, live).
  * Features per stock-day (all computable at the close, no look-ahead):
      1/5/20/60-day returns, distance from 20/50-day averages, RSI(14), 20-day volatility,
      20-day relative return vs the benchmark, volume vs its 20-day average.
  * Model: L2-regularised logistic regression (numpy, Newton steps), features z-scored on training data only.
  * Test: walk-forward. Train on the first 70% of dates, test on the last 30%, with a gap equal to the
    horizon so no training label overlaps a test day. Reports accuracy, AUC, the base rate and log-loss.
  * Then refit on all data and score the latest day.
Short-horizon stock direction is close to a coin flip in the research literature; the model card says how
close this one is, so nobody reads 52% as a crystal ball.
"""

from __future__ import annotations

import asyncio
import math
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.universe import INDIAN_EQUITY_UNIVERSE, MARKETS, US_EQUITY_UNIVERSE

HORIZONS = {"1D": 1, "5D": 5, "20D": 20}
FEATURES = ["ret_1d", "ret_5d", "ret_20d", "ret_60d", "dist_sma20", "dist_sma50", "rsi14", "vol_20d",
            "rel_20d", "volume_ratio"]
_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}
CACHE_SECONDS = 6 * 3600


def _rsi(c: np.ndarray, n: int = 14) -> np.ndarray:
    d = np.diff(c, prepend=c[0])
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    out = np.full(len(c), np.nan)
    if len(c) <= n:
        return out
    au, ad = up[1:n + 1].mean(), dn[1:n + 1].mean()
    for i in range(n + 1, len(c)):
        au = (au * (n - 1) + up[i]) / n
        ad = (ad * (n - 1) + dn[i]) / n
        out[i] = 100 - 100 / (1 + au / ad) if ad > 0 else 100.0
    return out


def _roll_mean(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.insert(x, 0, 0.0))
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def _roll_std(x: np.ndarray, n: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    for i in range(n - 1, len(x)):
        out[i] = np.std(x[i - n + 1:i + 1])
    return out


def build_features(close: np.ndarray, volume: np.ndarray, bench: np.ndarray) -> np.ndarray:
    """Rows aligned with close; NaN where a feature isn't computable yet."""
    def ret(k):
        r = np.full(len(close), np.nan)
        r[k:] = close[k:] / close[:-k] - 1
        return r
    br20 = np.full(len(bench), np.nan)
    br20[20:] = bench[20:] / bench[:-20] - 1
    daily = np.diff(close, prepend=close[0]) / np.where(close == 0, 1, close)
    vma = _roll_mean(volume.astype(float), 20)
    cols = [ret(1), ret(5), ret(20), ret(60),
            close / _roll_mean(close, 20) - 1, close / _roll_mean(close, 50) - 1,
            _rsi(close) / 100.0, _roll_std(daily, 20), ret(20) - br20,
            np.where(vma > 0, volume / np.where(vma > 0, vma, 1) - 1, np.nan)]
    return np.column_stack(cols)


def _fit_logistic(X: np.ndarray, y: np.ndarray, l2: float = 1.0, iters: int = 25) -> np.ndarray:
    Xb = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(Xb.shape[1])
    reg = l2 * np.eye(Xb.shape[1])
    reg[0, 0] = 0.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(Xb @ w, -30, 30)))
        g = Xb.T @ (p - y) + reg @ w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + reg
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < 1e-7:
            break
    return w


def _predict(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(np.column_stack([np.ones(len(X)), X]) @ w, -30, 30)))


def _auc(y: np.ndarray, p: np.ndarray) -> Optional[float]:
    pos, neg = p[y == 1], p[y == 0]
    if not len(pos) or not len(neg):
        return None
    order = np.argsort(np.concatenate([pos, neg]))
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def dataset(series: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]], bench: np.ndarray,
            bench_dates: np.ndarray, h: int):
    """Stack all stocks: features, label = beat benchmark over next h days, date index, latest rows."""
    Xs, ys, ds, latest = [], [], [], {}
    for sym, (dates, close, vol) in series.items():
        # align benchmark to the stock's dates
        bmap = dict(zip(bench_dates.tolist(), bench.tolist()))
        b = np.array([bmap.get(d, np.nan) for d in dates.tolist()])
        ok = ~np.isnan(b)
        dates, close, vol, b = dates[ok], close[ok], vol[ok], b[ok]
        if len(close) < 120:
            continue
        F = build_features(close, vol, b)
        fwd = np.full(len(close), np.nan)
        fwd[:-h] = (close[h:] / close[:-h]) - (b[h:] / b[:-h])
        good = ~np.isnan(F).any(axis=1)
        lab = good & ~np.isnan(fwd)
        Xs.append(F[lab])
        ys.append((fwd[lab] > 0).astype(float))
        ds.append(dates[lab])
        last = np.where(good)[0]
        if len(last):
            latest[sym] = (F[last[-1]], dates[last[-1]], float(close[last[-1]]))
    if not Xs:
        raise MarketDataUnavailable("no stock had enough history to train the model")
    return np.vstack(Xs), np.concatenate(ys), np.concatenate(ds), latest


def train_and_test(X: np.ndarray, y: np.ndarray, d: np.ndarray, h: int) -> Dict[str, Any]:
    dates = np.unique(d)
    cut = dates[int(len(dates) * 0.7)]
    gap_end = dates[min(len(dates) - 1, int(len(dates) * 0.7) + h)]
    tr, te = d < cut, d > gap_end  # purge h days between train and test
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
    w = _fit_logistic((X[tr] - mu) / sd, y[tr])
    p = _predict(w, (X[te] - mu) / sd)
    yt = y[te]
    acc = float(((p > 0.5) == (yt == 1)).mean()) if len(yt) else None
    base = float(max(yt.mean(), 1 - yt.mean())) if len(yt) else None
    ll = float(-np.mean(yt * np.log(np.clip(p, 1e-9, 1)) + (1 - yt) * np.log(np.clip(1 - p, 1e-9, 1)))) if len(yt) else None
    auc = _auc(yt, p)
    # refit on everything for live scoring
    mu_all, sd_all = X.mean(0), X.std(0) + 1e-9
    w_all = _fit_logistic((X - mu_all) / sd_all, y)
    skill = "none (coin flip)" if auc is None or auc < 0.52 else "weak" if auc < 0.55 else "modest" if auc < 0.60 else "notable"
    return {"w": w_all, "mu": mu_all, "sd": sd_all,
            "card": {"train_samples": int(tr.sum()), "test_samples": int(te.sum()),
                     "test_period": f"{str(dates[dates > gap_end][0])[:10] if (dates > gap_end).any() else '—'} to {str(dates[-1])[:10]}",
                     "test_accuracy": round(acc, 3) if acc is not None else None,
                     "test_base_rate": round(base, 3) if base is not None else None,
                     "test_auc": round(auc, 3) if auc is not None else None,
                     "test_log_loss": round(ll, 4) if ll is not None else None,
                     "skill": skill,
                     "coefficients": {f: round(float(c), 3) for f, c in zip(FEATURES, w_all[1:])}}}


async def _load_series(provider, market: str):
    m = MARKETS[market]
    uni = US_EQUITY_UNIVERSE if market == "US" else INDIAN_EQUITY_UNIVERSE

    async def hist(sym):
        bars = await provider.get_history(sym, "1D", limit=520)
        dates = np.array([b.timestamp.date() for b in bars])
        return dates, np.array([b.close for b in bars], float), np.array([b.volume or 0 for b in bars], float)
    bench_d, bench_c, _ = await hist(m["benchmark"])
    sem = asyncio.Semaphore(6)
    series, failed = {}, {}

    async def one(s):
        async with sem:
            try:
                series[s["symbol"]] = await hist(s["symbol"])
            except Exception as exc:  # noqa: BLE001
                failed[s["symbol"]] = str(exc)[:120]
    await asyncio.gather(*(one(s) for s in uni))
    return series, bench_c, bench_d, failed


async def get_model(provider, market: str, horizon: str) -> Dict[str, Any]:
    key = (market, horizon)
    hit = _CACHE.get(key)
    if hit and time.time() - hit["at"] < CACHE_SECONDS:
        return hit
    h = HORIZONS[horizon]
    series, bench, bench_d, failed = await _load_series(provider, market)
    X, y, d, latest = dataset(series, bench, bench_d, h)
    model = train_and_test(X, y, d, h)
    model.update({"at": time.time(), "latest": latest, "failed": failed, "market": market, "horizon": horizon,
                  "trained_at": datetime.now(IST_TIMEZONE).isoformat()})
    model["card"].update({"market": market, "horizon": horizon, "target": f"beat {MARKETS[market]['benchmark']} over the next {h} trading day(s)",
                          "model": "L2 logistic regression, walk-forward tested", "features": FEATURES,
                          "stocks": len(series), "stocks_failed": len(failed), "trained_at": model["trained_at"]})
    _CACHE[key] = model
    return model


def score(model: Dict[str, Any], symbol: str) -> Dict[str, Any]:
    if symbol not in model["latest"]:
        raise MarketDataUnavailable(f"{symbol} is not in the model's universe or lacks history")
    f, d, px = model["latest"][symbol]
    p = float(_predict(model["w"], ((f - model["mu"]) / model["sd"])[None, :])[0])
    card = model["card"]
    edge = card.get("test_auc") is not None and card["test_auc"] >= 0.52
    direction = ("OUTPERFORM" if p >= 0.55 else "UNDERPERFORM" if p <= 0.45 else "NEUTRAL") if edge else "NO_EDGE"
    contrib = {k: round(float(c * v), 3) for k, c, v in zip(FEATURES, model["w"][1:], (f - model["mu"]) / model["sd"])}
    top = sorted(contrib.items(), key=lambda kv: -abs(kv[1]))[:3]
    return {"symbol": symbol, "as_of": str(d), "price": round(px, 2), "horizon": model["horizon"],
            "probability_outperform": round(p, 3), "direction": direction,
            "top_drivers": [f"{k} {'+' if v >= 0 else ''}{v}" for k, v in top],
            "features": {k: (None if math.isnan(v) else round(float(v), 4)) for k, v in zip(FEATURES, f)},
            "model_card": card}
