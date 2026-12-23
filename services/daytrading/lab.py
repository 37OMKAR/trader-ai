"""
Trader Pro — strategy lab for the day desk.

Replays every setup in setups.py on the last ~60 sessions of 5-minute bars for the most liquid stocks of a
market, with the desk's own rules: entry at the signal bar's close, the setup's stop and target, square-off
15 minutes before the close, first signal per setup per stock per day, and the desk's costs on both sides.

A setup is switched ON for live trading only if, across the whole universe, it fired at least 30 times and made
money after costs (expectancy > +0.05R and profit factor > 1.1). The per-stock results are kept too, so the desk
can skip a stock where an otherwise good setup has lost money.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from services.daytrading import setups as S

logger = logging.getLogger("market_ai.daytrading.lab")
LAB_PATH = Path("artifacts/daytrading/lab_{m}.json")
MIN_SIGNALS, MIN_EXP, MIN_PF = 30, 0.05, 1.1
SQUARE_OFF_BARS = 3  # 15 minutes before the close


def _rolling_mean(x: np.ndarray, n: int) -> np.ndarray:
    """out[k] = mean(x[k-n:k]) (the n values before k); nan where not enough history."""
    out = np.full(len(x) + 1, np.nan)
    cs = np.concatenate([[0.0], np.cumsum(x)])
    for k in range(n, len(x) + 1):
        out[k] = (cs[k] - cs[k - n]) / n
    return out


def _day_contexts(T: Dict[str, np.ndarray], W: Optional[Dict[str, np.ndarray]], prev_close: float) -> List[Optional[Dict[str, Any]]]:
    """Context (VWAP, ATR, EMAs, volume ratio, RSI...) at each bar of the day, computed once."""
    n = len(T["c"])
    w = len(W["c"]) if W is not None else 0
    full = {k: (np.concatenate([W[k], T[k]]) if W is not None else T[k]) for k in ("c", "h", "l", "v")}
    e9, e21 = S._ema(full["c"], 9), S._ema(full["c"], 21)
    tr = np.maximum(full["h"][1:] - full["l"][1:], np.maximum(abs(full["h"][1:] - full["c"][:-1]), abs(full["l"][1:] - full["c"][:-1])))
    atr_at = _rolling_mean(tr, 14)          # atr_at[j] = mean of tr[j-14:j] -> bar j's ATR uses tr up to bar j
    vol_base = _rolling_mean(full["v"], 20)  # vol_base[k] = mean of the 20 bars before bar k
    tp = (T["h"] + T["l"] + T["c"]) / 3
    cum = np.cumsum(tp * T["v"]) / np.maximum(np.cumsum(T["v"]), 1.0)
    out: List[Optional[Dict[str, Any]]] = []
    for i in range(n):
        k = w + i
        if k < 21 or np.isnan(atr_at[k]) or np.isnan(vol_base[k]):
            out.append(None)
            continue
        out.append({"vwap": float(cum[i]), "atr": float(atr_at[k]), "e9": float(e9[k]), "e21": float(e21[k]),
                    "vol_ratio": float(full["v"][k] / max(vol_base[k], 1.0)), "day": float(T["c"][i] / prev_close - 1),
                    "rsi": S._rsi(full["c"][: k + 1]), "gap": float(T["o"][0] / prev_close - 1), "n": i + 1})
    return out


def replay_stock(df, cost: float) -> Dict[str, Dict[str, Any]]:
    """Per-setup results for one stock's 5-minute history (a pandas frame with Open/High/Low/Close/Volume)."""
    df = df.dropna(subset=["Close"])
    days = sorted(set(df.index.date))
    res = {s: [] for s in S.SETUPS}
    W, prev_close = None, None
    for day in days:
        g = df[df.index.date == day]
        T = {k: g[col].to_numpy(float) for k, col in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"), ("v", "Volume"))}
        T["v"] = np.nan_to_num(T["v"])
        n = len(T["c"])
        if prev_close and n > 30:
            ctxs = _day_contexts(T, W, prev_close)
            done = set()
            last = n - SQUARE_OFF_BARS
            for i in range(1, last - 1):
                x = ctxs[i]
                if x is None or x["atr"] <= 0:
                    continue
                for name in S.SETUPS:
                    if name in done:
                        continue
                    sig = S.evaluate(name, T["o"][: i + 1], T["h"][: i + 1], T["l"][: i + 1], T["c"][: i + 1], T["v"][: i + 1],
                                     prev_close, None, x)
                    if not sig:
                        continue
                    done.add(name)
                    entry, stop_d = T["c"][i], float(sig["stop"])
                    tgt_d = float(sig.get("target") or 2 * stop_d)
                    sign = 1 if sig["side"] == "LONG" else -1
                    stop, target = entry - sign * stop_d, entry + sign * tgt_d
                    exit_px, why = T["c"][last], "SQUARE_OFF"
                    for j in range(i + 1, last + 1):
                        if (T["l"][j] <= stop) if sign > 0 else (T["h"][j] >= stop):
                            exit_px, why = stop, "STOP"
                            break
                        if (T["h"][j] >= target) if sign > 0 else (T["l"][j] <= target):
                            exit_px, why = target, "TARGET"
                            break
                    r = (sign * (exit_px - entry) - cost * (entry + exit_px)) / stop_d
                    res[name].append((float(r), why))
        if n:
            prev_close = float(T["c"][-1])
            W = {k: T[k] for k in ("c", "h", "l", "v")}
    return {name: _stats(rows) for name, rows in res.items()}


def _stats(rows) -> Dict[str, Any]:
    if not rows:
        return {"signals": 0}
    r = np.array([x[0] for x in rows])
    gains, losses = r[r > 0].sum(), -r[r < 0].sum()
    return {"signals": int(len(r)), "win_rate_pct": round(float((r > 0).mean() * 100), 1),
            "expectancy_R": round(float(r.mean()), 3), "total_R": round(float(r.sum()), 2),
            "profit_factor": round(float(gains / losses), 2) if losses > 0 else None,
            "targets": sum(1 for x in rows if x[1] == "TARGET"), "stops": sum(1 for x in rows if x[1] == "STOP")}


_FRAMES: Dict[str, Any] = {}
UPSTOX_DAYS = 180  # with an Upstox token the lab tests ~6 months of 5-minute bars instead of Yahoo's 60 days


def fetch_5m(market: str, symbols: List[str]) -> Dict[str, Any]:
    """{symbol: 5-minute frame}: Upstox history (official, ~6 months) when a token is set, else yfinance (60 days)."""
    from packages.market_data import upstox
    out: Dict[str, Any] = {}
    if market in ("IN", "MCX") and upstox.configured():
        today = datetime.now().date().isoformat()
        for sym in symbols:
            try:
                ck = f"{today}|{sym}"
                if ck not in _FRAMES:  # shared by the lab, the walk-forward search and the commodities test
                    _FRAMES[ck] = upstox.frame(sym, 5, UPSTOX_DAYS)
                df = _FRAMES[ck]
                if len(df) >= 300:
                    out[sym] = df
            except Exception as exc:  # noqa: BLE001
                logger.info("Upstox history %s: %s", sym, str(exc)[:120])
        symbols = [s for s in symbols if s not in out]
    if not symbols:
        return out
    import yfinance as yf
    from packages.market_data.universe import to_yahoo
    for i in range(0, len(symbols), 20):
        batch = symbols[i:i + 20]
        tick = {(s if s.startswith("^") else to_yahoo(s)): s for s in batch}
        try:
            df = yf.download(list(tick), period="60d", interval="5m", group_by="ticker", auto_adjust=False,
                             threads=True, progress=False, prepost=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("lab download failed: %s", str(exc)[:160])
            continue
        for t, sym in tick.items():
            try:
                sub = (df[t] if len(tick) > 1 else df).dropna(subset=["Close"])
                if sub.shape[0] >= 500:
                    out[sym] = sub
            except Exception:  # noqa: BLE001
                continue
    return out


def run(market: str, symbols: List[str], cost_of) -> Dict[str, Any]:
    """Blocking: fetch 5-minute history and replay every setup."""
    t0 = time.time()
    stocks: Dict[str, Dict[str, Any]] = {}
    for sym, sub in fetch_5m(market, symbols).items():
        try:
            stocks[sym] = replay_stock(sub, cost_of(sym))
        except Exception as exc:  # noqa: BLE001
            logger.info("lab skipped %s: %s", sym, str(exc)[:120])
    summary: Dict[str, Any] = {}
    for name in S.SETUPS:
        rows = [st[name] for st in stocks.values() if st[name].get("signals")]
        n = sum(r["signals"] for r in rows)
        tot = sum(r["total_R"] for r in rows)
        wins = sum(r["signals"] * r["win_rate_pct"] / 100 for r in rows)
        gains = sum(max(r["total_R"], 0) for r in rows)
        exp = tot / n if n else None
        pos = [r for r in rows if r["total_R"] > 0]
        pf_num = sum(r["total_R"] for r in pos)
        pf_den = -sum(r["total_R"] for r in rows if r["total_R"] < 0)
        pf = round(pf_num / pf_den, 2) if pf_den > 0 else None
        on = bool(n >= MIN_SIGNALS and exp is not None and exp > MIN_EXP and (pf is None or pf > MIN_PF))
        summary[name] = {"label": S.LABEL[name], "signals": n, "stocks": len(rows),
                         "win_rate_pct": round(wins / n * 100, 1) if n else None,
                         "expectancy_R": round(exp, 3) if exp is not None else None, "total_R": round(tot, 1),
                         "profit_factor_by_stock": pf, "enabled": on,
                         "why": ("ON: made money after costs across the market" if on else
                                 f"OFF: {'too few signals' if n < MIN_SIGNALS else 'lost money or too thin an edge after costs'}")}
    return {"market": market, "run_at": datetime.now().isoformat(), "seconds": round(time.time() - t0, 1),
            "sessions": "last ~6 months (Upstox)" if __import__("packages.market_data.upstox", fromlist=["configured"]).configured() and market == "IN" else "last ~60", "stocks_tested": len(stocks), "rules": {"min_signals": MIN_SIGNALS, "min_expectancy_R": MIN_EXP,
                                                                           "min_profit_factor": MIN_PF},
            "setups": summary, "stocks": stocks}


def save(rep: Dict[str, Any]) -> None:
    p = Path(str(LAB_PATH).format(m=rep["market"]))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, default=str), encoding="utf-8")


def load(market: str) -> Optional[Dict[str, Any]]:
    p = Path(str(LAB_PATH).format(m=market))
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ── walk-forward search ──────────────────────────────────────────────────────────────────────────
WF_PATH = Path("artifacts/daytrading/wf_{m}.json")
WF_TEST_SESSIONS = 20          # the most recent sessions are held back: variants never see them while being chosen
WF_MIN_TRAIN, WF_MIN_TEST = 40, 15


def variants() -> List[Dict[str, Any]]:
    out = []
    for rb in (3, 6):
        for last in (15, 27):
            for vol in (1.0, 1.5):
                for mf in (False, True):
                    for tgt in (1.5, 2.0, 3.0):
                        out.append({"family": "orb", "params": {"rb": rb, "last": last, "vol": vol, "mf": mf, "tgt": tgt}})
    for gap in (0.01, 0.015, 0.025):
        for maxbar in (4, 7):
            for mf in (False, True):
                for tgt in (1.5, 2.0, 3.0):
                    out.append({"family": "gap_go", "params": {"gap": gap, "maxbar": maxbar, "mf": mf, "tgt": tgt}})
    for i, v in enumerate(out):
        v["id"] = f"{v['family']}-{i}"
    return out


def _nifty_moves(ndf) -> Dict[Any, Dict[Any, float]]:
    """date -> {bar timestamp -> Nifty change on the day at that bar}."""
    out: Dict[Any, Dict[Any, float]] = {}
    if ndf is None:
        return out
    ndf = ndf.dropna(subset=["Close"])
    prev = None
    for d in sorted(set(ndf.index.date)):
        g = ndf[ndf.index.date == d]
        if prev:
            out[d] = {t: float(c / prev - 1) for t, c in zip(g.index, g["Close"].to_numpy(float))}
        prev = float(g["Close"].iloc[-1])
    return out


def replay_variants(df, cost: float, vs: List[Dict[str, Any]], nifty: Dict[Any, Dict[Any, float]]) -> Dict[str, List[tuple]]:
    df = df.dropna(subset=["Close"])
    days = sorted(set(df.index.date))
    res: Dict[str, List[tuple]] = {v["id"]: [] for v in vs}
    W, prev_close = None, None
    for day in days:
        g = df[df.index.date == day]
        T = {k: g[col].to_numpy(float) for k, col in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close"), ("v", "Volume"))}
        T["v"] = np.nan_to_num(T["v"])
        n = len(T["c"])
        if prev_close and n > 30:
            ctxs = _day_contexts(T, W, prev_close)
            nm = nifty.get(day, {})
            done = set()
            last = n - SQUARE_OFF_BARS
            for i in range(1, min(last - 1, 30)):  # both families only trade the first ~2.5 hours
                x = ctxs[i]
                if x is None or x["atr"] <= 0:
                    continue
                mkt = nm.get(g.index[i])
                for v in vs:
                    if v["id"] in done:
                        continue
                    sig = S.evaluate(v["family"], T["o"][: i + 1], T["h"][: i + 1], T["l"][: i + 1], T["c"][: i + 1],
                                     T["v"][: i + 1], prev_close, None, x, v["params"], mkt)
                    if not sig:
                        continue
                    done.add(v["id"])
                    entry, stop_d = T["c"][i], float(sig["stop"])
                    tgt_d = float(sig["target"])
                    sign = 1 if sig["side"] == "LONG" else -1
                    stop, target = entry - sign * stop_d, entry + sign * tgt_d
                    exit_px = T["c"][last]
                    for j in range(i + 1, last + 1):
                        if (T["l"][j] <= stop) if sign > 0 else (T["h"][j] >= stop):
                            exit_px = stop
                            break
                        if (T["h"][j] >= target) if sign > 0 else (T["l"][j] <= target):
                            exit_px = target
                            break
                    res[v["id"]].append((float((sign * (exit_px - entry) - cost * (entry + exit_px)) / stop_d), day))
        if n:
            prev_close = float(T["c"][-1])
            W = {k: T[k] for k in ("c", "h", "l", "v")}
    return res


def _agg(rows) -> Dict[str, Any]:
    if not rows:
        return {"trades": 0, "expectancy_R": None, "win_rate_pct": None, "profit_factor": None}
    r = np.array(rows)
    g, lo = r[r > 0].sum(), -r[r < 0].sum()
    return {"trades": int(len(r)), "expectancy_R": round(float(r.mean()), 3), "win_rate_pct": round(float((r > 0).mean() * 100), 1),
            "profit_factor": round(float(g / lo), 2) if lo > 0 else None}


def walk_forward(market: str, symbols: List[str], cost_of) -> Dict[str, Any]:
    """Tune ORB and Gap & Go variants on the older sessions, then check the chosen ones on the newest sessions."""
    t0 = time.time()
    vs = variants()
    idx = "^NSEI" if market == "IN" else "^GSPC"
    data = fetch_5m(market, symbols + [idx])
    nifty = _nifty_moves(data.pop(idx, None))
    all_rows: Dict[str, List[tuple]] = {v["id"]: [] for v in vs}
    tested = 0
    for sym, sub in data.items():
        try:
            for k, rows in replay_variants(sub, cost_of(sym), vs, nifty).items():
                all_rows[k] += rows
            tested += 1
        except Exception as exc:  # noqa: BLE001
            logger.info("walk-forward skipped %s: %s", sym, str(exc)[:120])
    days = sorted({d for rows in all_rows.values() for _, d in rows})
    hold = max(WF_TEST_SESSIONS, len(days) // 3)  # newest third (at least 20 sessions) is never seen while choosing
    split = days[-hold] if len(days) > hold else None
    table = []
    for v in vs:
        rows = all_rows[v["id"]]
        tr = [r for r, d in rows if split is None or d < split]
        te = [r for r, d in rows if split is not None and d >= split]
        table.append({**v, "train": _agg(tr), "test": _agg(te)})
    winners: Dict[str, Any] = {}
    for fam in ("orb", "gap_go"):
        cands = [x for x in table if x["family"] == fam and x["train"]["trades"] >= WF_MIN_TRAIN
                 and (x["train"]["expectancy_R"] or 0) > MIN_EXP]
        cands.sort(key=lambda x: -(x["train"]["expectancy_R"] or 0))
        best = cands[0] if cands else None
        passed = bool(best and best["test"]["trades"] >= WF_MIN_TEST and (best["test"]["expectancy_R"] or 0) > 0)
        winners[fam] = {"chosen": best, "passed": passed,
                        "why": ("PASSED: best on the older sessions and still made money on the newest unseen sessions" if passed else
                                "FAILED: no variant made money on the older sessions" if not best else
                                "FAILED: the best variant on the older sessions lost money (or traded too little) on the newest sessions")}
    return {"market": market, "run_at": datetime.now().isoformat(), "seconds": round(time.time() - t0, 1),
            "stocks_tested": tested, "sessions": len(days), "test_from": str(split) if split else None,
            "variants_tested": len(vs), "winners": winners,
            "top_by_train": sorted(table, key=lambda x: -(x["train"]["expectancy_R"] or -9))[:12]}


def save_wf(rep: Dict[str, Any]) -> None:
    p = Path(str(WF_PATH).format(m=rep["market"]))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rep, default=str), encoding="utf-8")


def load_wf(market: str) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(Path(str(WF_PATH).format(m=market)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ── commodities (MCX futures via Upstox) ──────────────────────────────────────────────────────────────
COMMODITY_SYMBOLS = ["MCX:CRUDEOIL", "MCX:NATURALGAS", "MCX:GOLDM", "MCX:SILVERM", "MCX:COPPER", "MCX:ZINC", "MCX:ALUMINIUM"]
COMMODITY_COST = 0.0003  # per side: brokerage, commodity transaction tax on the sell side, exchange fees, stamp duty, slippage


def run_commodities() -> Dict[str, Any]:
    rep = run("MCX", COMMODITY_SYMBOLS, lambda s: COMMODITY_COST)
    rep["note"] = ("MCX futures, nearest contract only (its own trading history), 5-minute bars, costs 0.03% a side. "
                   "Needs an Upstox token; without one there is no MCX data.")
    return rep
