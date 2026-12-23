"""
Trader Pro — the scalping desks: a separate unit with its own ₹10 lakh paper book, rules, test and P&L.

  Scalping Desk (shares)       the 30 most traded NSE stocks, 1-minute bars
  Nifty Futures Scalping Desk  Nifty 50 futures, priced from the live index (^NSEI), futures costs

Rule (1-minute bars, same code live and in the test): trade only with the intraday trend (price on the right
side of VWAP and EMA9 vs EMA21 agreeing), wait for a 1-bar pullback to the 9-EMA, and enter when the next bar
breaks the pullback bar's high (long) or low (short). Stop = max(1 ATR, 0.12%), target = 1.5x the stop,
time stop after 15 minutes, everything flat 15 minutes before the close. No AI check: scalps live for minutes.

A unit trades only if its 1-minute test (the last ~7 sessions, the most 1-minute history Yahoo serves) made money
after costs: at least 50 trades, expectancy > +0.05R, profit factor > 1.1.
Costs per side: shares = the day desk's (0.05% + slippage on small caps); futures = 0.025% (brokerage, STT on the
sell side, exchange fees, stamp duty and slippage, approximately).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from services.daytrading.setups import _ema

logger = logging.getLogger("market_ai.daytrading.scalp")

UNITS = {"shares": "Scalping Desk", "nifty": "Nifty Futures Scalping Desk"}
NIFTY = "NIFTY-FUT"
COST = {"shares": 0.0005, "nifty": 0.00025}
CAPITAL = 1_000_000.0
RISK = 0.0025            # 0.25% of capital per scalp, fees included
MAX_POS = {"shares": 0.20, "nifty": 1.0}   # share position <= 20% of capital; futures notional <= 1x capital
MAX_OPEN_PER_UNIT, MAX_TRADES_PER_DAY, DAILY_STOP = 2, 30, 0.01
TIME_STOP_BARS, SQUARE_OFF_MIN, NO_ENTRY_MIN = 15, 15, 30
MIN_SIGNALS, MIN_EXP, MIN_PF = 50, 0.05, 1.1
BOOK_PATH = Path("artifacts/daytrading/scalp_book.json")
LAB_PATH = Path("artifacts/daytrading/scalp_lab_IN.json")


def yahoo(sym: str) -> str:
    from packages.market_data.universe import to_yahoo
    return "^NSEI" if sym == NIFTY else to_yahoo(sym)


def signal(h, l, c, v, warm: Optional[Dict[str, np.ndarray]] = None) -> Optional[Dict[str, Any]]:
    """1-minute pullback-continuation scalp on the bars up to the last completed one."""
    if len(c) < 3:
        return None
    if warm is not None and len(warm.get("c", [])) >= 30:
        ch, hh, lh = (np.concatenate([warm[k], x]) for k, x in (("c", c), ("h", h), ("l", l)))
    else:
        ch, hh, lh = c, h, l
    if len(ch) < 30:
        return None
    e9, e21 = _ema(ch, 9), _ema(ch, 21)
    tr = np.maximum(hh[1:] - lh[1:], np.maximum(abs(hh[1:] - ch[:-1]), abs(lh[1:] - ch[:-1])))
    atr = float(np.mean(tr[-14:]))
    vv = v if np.sum(v) > 0 else np.ones_like(c)  # the index has no volume: plain average price
    tp = (h + l + c) / 3
    vwap = float(np.sum(tp * vv) / max(np.sum(vv), 1e-9))
    px = float(c[-1])
    if atr <= 0 or (h[-1] - l[-1]) > 2.5 * atr:  # skip spike bars
        return None
    stop = max(atr, 0.0012 * px)
    if px > vwap and e9[-1] > e21[-1] and l[-2] <= e9[-2] and px > h[-2]:
        return {"side": "LONG", "stop": stop, "target": 1.5 * stop, "atr": atr, "vwap": vwap}
    if px < vwap and e9[-1] < e21[-1] and h[-2] >= e9[-2] and px < l[-2]:
        return {"side": "SHORT", "stop": stop, "target": 1.5 * stop, "atr": atr, "vwap": vwap}
    return None


def _download(symbols: List[str], period: str) -> Dict[str, Any]:
    """1-minute bars: Upstox (official, up to the last minute) when a token is set, else yfinance."""
    from packages.market_data import upstox
    out_u: Dict[str, Any] = {}
    if upstox.configured():
        from concurrent.futures import ThreadPoolExecutor
        days = 4 if period == "2d" else 12

        def one(s_):
            try:
                df = upstox.frame(s_, 1, days)
                return df if not df.empty else None
            except Exception:  # noqa: BLE001
                return None
        with ThreadPoolExecutor(6) as ex:
            for s_, df in zip(symbols, ex.map(one, symbols)):
                if df is not None:
                    out_u[s_] = df
        symbols = [s_ for s_ in symbols if s_ not in out_u]
        if not symbols:
            return out_u
    import yfinance as yf
    tick = {yahoo(s): s for s in symbols}
    try:
        df = yf.download(list(tick), period=period, interval="1m", group_by="ticker", auto_adjust=False,
                         threads=True, progress=False, prepost=False)
    except Exception as exc:  # noqa: BLE001
        logger.warning("1-minute download failed: %s", str(exc)[:160])
        return {}
    out = dict(out_u)
    for t, s in tick.items():
        try:
            sub = (df[t] if len(tick) > 1 else df).dropna(subset=["Close"])
            if not sub.empty:
                out[s] = sub
        except Exception:  # noqa: BLE001
            continue
    return out


def _split_days(sub):
    days = sorted(set(sub.index.date))
    return [(d, sub[sub.index.date == d]) for d in days]


def _arr(g) -> Dict[str, np.ndarray]:
    return {"o": g["Open"].to_numpy(float), "h": g["High"].to_numpy(float), "l": g["Low"].to_numpy(float),
            "c": g["Close"].to_numpy(float), "v": np.nan_to_num(g["Volume"].to_numpy(float))}


# ── the test ─────────────────────────────────────────────────────────────────────────────────────
def replay(sub, cost: float) -> List[tuple]:
    rows = []
    warm = None
    for _, g in _split_days(sub):
        T = _arr(g)
        n = len(T["c"])
        if warm is not None and n > 60:
            last = n - SQUARE_OFF_MIN
            busy_until = -1
            for i in range(5, last - NO_ENTRY_MIN + SQUARE_OFF_MIN):
                if i <= busy_until:
                    continue
                s = signal(T["h"][: i + 1], T["l"][: i + 1], T["c"][: i + 1], T["v"][: i + 1], warm)
                if not s:
                    continue
                entry, sign = T["c"][i], (1 if s["side"] == "LONG" else -1)
                stop, target = entry - sign * s["stop"], entry + sign * s["target"]
                end = min(i + TIME_STOP_BARS, last)
                exit_px, why = T["c"][end], "TIME"
                for j in range(i + 1, end + 1):
                    if (T["l"][j] <= stop) if sign > 0 else (T["h"][j] >= stop):
                        exit_px, why, end = stop, "STOP", j
                        break
                    if (T["h"][j] >= target) if sign > 0 else (T["l"][j] <= target):
                        exit_px, why, end = target, "TARGET", j
                        break
                rows.append(((sign * (exit_px - entry) - cost * (entry + exit_px)) / s["stop"], why, str(g.index[i].date())))
                busy_until = end
        warm = {k: T[k][-120:] for k in ("c", "h", "l")}
    return rows


def run_lab(share_symbols: List[str], cost_of) -> Dict[str, Any]:
    t0 = time.time()
    data = _download(share_symbols + [NIFTY], "7d")
    units: Dict[str, Any] = {}
    per_symbol: Dict[str, Any] = {}
    for unit in UNITS:
        syms = [NIFTY] if unit == "nifty" else [s for s in share_symbols if s in data]
        rows = []
        for s in syms:
            if s not in data:
                continue
            r = replay(data[s], COST["nifty"] if unit == "nifty" else cost_of(s))
            rows += r
            if r:
                rr = np.array([x[0] for x in r])
                per_symbol[s] = {"trades": len(r), "expectancy_R": round(float(rr.mean()), 3)}
        r = np.array([x[0] for x in rows]) if rows else np.array([])
        days = sorted({x[2] for x in rows})
        n = len(r)
        exp = float(r.mean()) if n else None
        gains, losses = (r[r > 0].sum(), -r[r < 0].sum()) if n else (0, 0)
        pf = round(float(gains / losses), 2) if losses > 0 else None
        on = bool(n >= MIN_SIGNALS and exp is not None and exp > MIN_EXP and (pf is None or pf > MIN_PF))
        # what a day would have looked like at 0.25% risk per trade (₹2,500 on ₹10 lakh), net of costs
        by_day = {d: sum(x[0] for x in rows if x[2] == d) * RISK * CAPITAL for d in days}
        units[unit] = {"desk": UNITS[unit], "instruments": len(syms), "trades": n, "sessions": len(days),
                       "trades_per_day": round(n / len(days), 1) if days else 0,
                       "win_rate_pct": round(float((r > 0).mean() * 100), 1) if n else None,
                       "expectancy_R": round(exp, 3) if exp is not None else None, "profit_factor": pf,
                       "targets": sum(1 for x in rows if x[1] == "TARGET"), "stops": sum(1 for x in rows if x[1] == "STOP"),
                       "time_exits": sum(1 for x in rows if x[1] == "TIME"),
                       "rupees_per_day_avg": round(float(np.mean(list(by_day.values()))), 0) if by_day else None,
                       "rupees_worst_day": round(min(by_day.values()), 0) if by_day else None,
                       "rupees_best_day": round(max(by_day.values()), 0) if by_day else None,
                       "enabled": on,
                       "why": "ON: made money after costs in the 1-minute test" if on else
                              f"OFF: {'too few trades' if n < MIN_SIGNALS else 'lost money or too thin an edge after costs'}"}
    return {"market": "IN", "run_at": datetime.now().isoformat(), "seconds": round(time.time() - t0, 1),
            "rules": {"min_trades": MIN_SIGNALS, "min_expectancy_R": MIN_EXP, "min_profit_factor": MIN_PF,
                      "risk_per_trade_inr": RISK * CAPITAL, "history": "last ~7 sessions of 1-minute bars"},
            "units": units, "symbols": per_symbol}


def load_lab() -> Optional[Dict[str, Any]]:
    try:
        return json.loads(LAB_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_lab(rep: Dict[str, Any]) -> None:
    LAB_PATH.parent.mkdir(parents=True, exist_ok=True)
    LAB_PATH.write_text(json.dumps(rep, default=str), encoding="utf-8")


# ── the live desk ────────────────────────────────────────────────────────────────────────────────
class ScalpDesk:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or BOOK_PATH)
        self.book: Dict[str, Any] = {"capital": CAPITAL, "cash_pnl": 0.0, "open": {}, "trades": [], "days": {}}
        try:
            self.book.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self._lab: tuple = (0.0, None)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.book, default=str), encoding="utf-8")
        tmp.replace(self.path)

    def lab(self) -> Optional[Dict[str, Any]]:
        if time.time() - self._lab[0] > 60:
            self._lab = (time.time(), load_lab())
        return self._lab[1]

    def enabled(self) -> List[str]:
        from services.daytrading import desk as D
        if D.FORCE_ALL:
            return list(UNITS)
        return [u for u, v in ((self.lab() or {}).get("units") or {}).items() if v.get("enabled")]

    def forced(self, unit: str) -> bool:
        return not bool((((self.lab() or {}).get("units") or {}).get(unit) or {}).get("enabled"))

    def _day(self, d: str) -> Dict[str, Any]:
        return self.book["days"].setdefault(d, {"realized": 0.0, "trades": 0, "wins": 0, "fees": 0.0, "halted": False})

    def _close(self, sym: str, px: float, why: str, now: datetime) -> Dict[str, Any]:
        p = self.book["open"].pop(sym)
        sign = 1 if p["side"] == "LONG" else -1
        fee = p["cost_rate"] * px * p["quantity"]
        pnl = sign * (px - p["entry_price"]) * p["quantity"] - p["entry_fee"] - fee
        self.book["cash_pnl"] += pnl
        d = self._day(now.date().isoformat())
        d["realized"] += pnl
        d["trades"] += 1
        d["wins"] += int(pnl > 0)
        d["fees"] += p["entry_fee"] + fee
        if d["realized"] <= -DAILY_STOP * self.book["capital"]:
            d["halted"] = True
        for t in reversed(self.book["trades"]):
            if t["trade_id"] == p["trade_id"]:
                t.update(exit_price=round(px, 2), exit_time=now.isoformat(), exit_reason=why, pnl=round(pnl, 2),
                         fees=round(p["entry_fee"] + fee, 2))
                return t
        return {"pnl": pnl}

    async def tick(self, now: datetime, minutes_to_close: float, briefed: bool, share_universe: List[str], log) -> None:
        units = self.enabled()
        if not units and not self.book["open"]:
            return
        syms = list(self.book["open"])
        if "shares" in units:
            syms += share_universe
        if "nifty" in units:
            syms.append(NIFTY)
        syms = list(dict.fromkeys(syms))
        data = await asyncio.to_thread(_download, syms, "2d")
        today = now.date().isoformat()
        day = self._day(today)
        # exits on the latest completed 1-minute bar
        for sym in list(self.book["open"]):
            sub = data.get(sym)
            if sub is None:
                continue
            g = sub[sub.index.date == sub.index.date[-1]]
            if len(g) < 2:
                continue
            bar = g.iloc[-2]  # the last completed bar
            p = self.book["open"][sym]
            long = p["side"] == "LONG"
            age = (now - datetime.fromisoformat(p["entry_time"])).total_seconds() / 60
            why, px = None, float(bar["Close"])
            if minutes_to_close <= SQUARE_OFF_MIN or p["entry_time"][:10] != today:
                why = "SQUARE_OFF"
            elif (bar["Low"] <= p["stop"]) if long else (bar["High"] >= p["stop"]):
                why, px = "STOP", p["stop"]
            elif (bar["High"] >= p["target"]) if long else (bar["Low"] <= p["target"]):
                why, px = "TARGET", p["target"]
            elif age >= TIME_STOP_BARS:
                why = "TIME"
            if why:
                t = self._close(sym, px, why, now)
                await log({"agent": UNITS[p["unit"]], "stage": "scalp",
                           "message": f"Closed {p['side']} {sym} x{p['quantity']} at {px:,.2f} ({why}) after {age:.0f} min: "
                                      f"P&L {t.get('pnl', 0):+,.2f}."})
        if not briefed or day["halted"] or minutes_to_close <= NO_ENTRY_MIN or day["trades"] + len(self.book["open"]) >= MAX_TRADES_PER_DAY:
            self._save()
            return
        warm_cache: Dict[str, Any] = {}
        for sym in syms:
            unit = "nifty" if sym == NIFTY else "shares"
            if unit not in units or sym in self.book["open"]:
                continue
            if sum(1 for p in self.book["open"].values() if p["unit"] == unit) >= MAX_OPEN_PER_UNIT:
                continue
            sub = data.get(sym)
            if sub is None:
                continue
            days = _split_days(sub)
            if len(days) < 2:
                continue
            T = _arr(days[-1][1].iloc[:-1])  # completed bars only
            P = _arr(days[-2][1])
            warm_cache[sym] = {k: P[k][-120:] for k in ("c", "h", "l")}
            sig = signal(T["h"], T["l"], T["c"], T["v"], warm_cache[sym])
            if not sig:
                continue
            px = float(T["c"][-1])
            rate = COST[unit] if unit == "nifty" else self._share_cost(sym)
            cap = self.book["capital"] + self.book["cash_pnl"]
            loss_per_unit = sig["stop"] + 2 * rate * px
            rf = 0.5 if self.forced(unit) else 1.0  # forced on by the owner after failing its test: half risk
            qty = int(min(RISK * rf * cap / loss_per_unit, MAX_POS[unit] * cap / px))
            if qty < 1:
                continue
            sign = 1 if sig["side"] == "LONG" else -1
            tid = f"SC-{uuid.uuid4().hex[:8].upper()}"
            pos = {"trade_id": tid, "unit": unit, "symbol": sym, "side": sig["side"], "quantity": qty, "entry_price": round(px, 2),
                   "entry_time": now.isoformat(), "stop": round(px - sign * sig["stop"], 2), "target": round(px + sign * sig["target"], 2),
                   "cost_rate": rate, "entry_fee": round(rate * px * qty, 2),
                   "why": f"{'up' if sign > 0 else 'down'}trend on 1-min bars ({'above' if sign > 0 else 'below'} VWAP {sig['vwap']:,.2f}), "
                          f"pullback to the 9-EMA, broke the pullback bar"}
            self.book["open"][sym] = pos
            self.book["trades"].append({**pos, "exit_price": None})
            self.book["trades"] = self.book["trades"][-5000:]
            await log({"agent": UNITS[unit], "stage": "scalp",
                       "message": f"{'Bought' if sign > 0 else 'Shorted'} {sym} x{qty} at {px:,.2f}; stop {pos['stop']:,.2f}, "
                                  f"target {pos['target']:,.2f}, out within {TIME_STOP_BARS} min. Why: {pos['why']}."})
        self._save()

    @staticmethod
    def _share_cost(sym: str) -> float:
        try:
            from services.daytrading.desk import get_desk
            return get_desk()._cost("IN", sym)
        except Exception:  # noqa: BLE001
            return COST["shares"]

    def status(self) -> Dict[str, Any]:
        today = datetime.now().date().isoformat()
        closed = [t for t in self.book["trades"] if t.get("exit_price") is not None]
        units = {}
        lab = (self.lab() or {}).get("units") or {}
        for u, name in UNITS.items():
            c = [t for t in closed if t.get("unit") == u]
            td = [t for t in c if str(t.get("entry_time", ""))[:10] == today]
            from services.daytrading import desk as D
            units[u] = {"desk": name, "enabled": bool((lab.get(u) or {}).get("enabled")) or D.FORCE_ALL,
                        "forced": D.FORCE_ALL and self.forced(u), "lab": lab.get(u),
                        "open": [p for p in self.book["open"].values() if p["unit"] == u],
                        "trades": len(c), "wins": sum(1 for t in c if (t.get("pnl") or 0) > 0),
                        "pnl": round(sum(t.get("pnl") or 0 for t in c), 2),
                        "today_trades": len(td), "today_pnl": round(sum(t.get("pnl") or 0 for t in td), 2)}
        return {"capital": self.book["capital"], "equity": round(self.book["capital"] + self.book["cash_pnl"], 2),
                "total_realized": round(self.book["cash_pnl"], 2), "units": units,
                "today": self.book["days"].get(today), "recent_trades": self.book["trades"][-40:][::-1],
                "lab_run_at": (self.lab() or {}).get("run_at")}


_DESK: Optional[ScalpDesk] = None


def get_scalp_desk() -> ScalpDesk:
    global _DESK
    if _DESK is None:
        _DESK = ScalpDesk()
    return _DESK
