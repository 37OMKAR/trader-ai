"""
Trader Pro — intraday (day-trading) desk. Paper money only.

Runs inside the always-on Sentinel, so nobody has to open a page to start it. Every 5 minutes while an
exchange is open it reads live 5-minute bars for the most liquid large and mid caps of that market and
trades a rule-based intraday momentum system on its own paper book (separate from the swing fund):

  Universe   the 100 most traded stocks of the latest whole-market scan (NIFTY 100 + Midcap 150, or
             S&P 500 + 400); before the first scan, the built-in large-cap list.
  Long entry price above session VWAP, EMA(9) above EMA(21) on 5-min bars, the bar closes at a new
             6-bar (30-min) high, bar volume at least 1.3x the 20-bar average, and the stock is up on the day.
  Short      the mirror image (below VWAP, EMA9 < EMA21, new 30-min low, down on the day). Intraday
             shorts are normal for cash equities in India (MIS) and the US (margin), and are settled the
             same day here.
  Risk       stop = the wider of 1.5 x ATR(14) of 5-min bars and a floor of 0.6% (India) / 0.4% (US) of
             price, so normal noise and costs (about 0.1% a round trip) don't decide the trade; target = 2R;
             once +1R, the stop moves to entry plus costs, so that exit really is break-even.
             Size = 0.5% of desk capital at risk per trade, capped at 20% of capital per position;
             at most 2 new entries per 5-minute bar and 2 open positions per industry, so one sector
             move is not placed five times;
             at most 8 open positions per market; at most two entries per stock per day.
  Clock      no new entries in the last 45 minutes; everything is squared off 15 minutes before the close.
  Costs      0.05% per side in India (brokerage, STT, exchange and GST, approx.), 0.01% per side in the US.
  Stop-loss  the desk stops opening trades for the day after losing 2% of its capital.
  AI check   every signal that passes the rules goes to an Intraday Risk Officer (LongCat Flash) with the
             readings and the latest headlines; it can veto the trade (e.g. results due, fresh bad news, a
             move already exhausted). If LongCat is unreachable the rules alone decide, and the log says so.

Fills are at the live price when the rule fires (Yahoo 5-minute bars; Indian intraday data can lag a few
minutes). This is a test of a published-style intraday system on real data, not a promise of daily profit:
most intraday systems lose money after costs, and the book shows exactly how this one does.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from packages.market_data.universe import INDIAN_EQUITY_UNIVERSE, US_EQUITY_UNIVERSE, to_yahoo

logger = logging.getLogger("market_ai.daytrading")

CAPITAL = {"IN": 1_000_000.0, "US": 100_000.0}
COST = {"IN": 0.0005, "US": 0.0001}
RISK_PER_TRADE = 0.005
MAX_POS_FRACTION = 0.20
MAX_OPEN = 8
MAX_ENTRIES_PER_STOCK = 2          # overridden by the Sentinel setting day_max_entries_per_stock
INCLUDE_SMALL = False               # overridden by the Sentinel setting day_include_small_caps
SMALL_SLIPPAGE = {"IN": 0.0015, "US": 0.0005}
AI_GATE = True                      # overridden by the Sentinel setting day_ai_gate

GATE_SCHEMA = """{"decision": "TAKE | SKIP", "reason": "one or two sentences citing the readings or a headline"}"""


def _lessons(sym: str) -> List[str]:
    try:
        from agents.firm_brain import get_firm_memory
        return [f"[{l.get('symbol')}] {l.get('lesson')}" for l in get_firm_memory().lessons(sym, 5) if l.get("lesson")]
    except Exception:  # noqa: BLE001
        return []


async def ai_gate(sym: str, side: str, snap: Dict[str, Any]) -> Dict[str, Any]:
    """Intraday Risk Officer: a fast LongCat check of a rule signal against context the rules can't see."""
    from agents.llm_provider import LLMClient, LLMUnavailableError
    from packages.market_data import intel
    try:
        news = await asyncio.wait_for(intel.get_news(sym, 5), 8)
    except Exception:  # noqa: BLE001
        news = []
    heads = [n.get("title") for n in news if isinstance(n, dict) and n.get("title")][:5]
    try:
        out = await LLMClient().generate_json(
            "You are the Intraday Risk Officer of a day-trading desk. A rule-based momentum signal fired. "
            "Approve (TAKE) unless you see a concrete reason the trade is likely to fail today: results or a "
            "board meeting due, fresh news that contradicts the direction, a move that is already stretched far "
            "from VWAP, or a circuit-limit risk. Do not veto just because the future is uncertain.",
            json.dumps({"symbol": sym, "side": side, "readings": snap, "headlines": heads,
                        "lessons_from_past_trades": _lessons(sym)}, default=str),
            GATE_SCHEMA, temperature=0.1, agent="Intraday Risk Officer", deep=False)
        d = str(out.get("decision", "TAKE")).upper()
        return {"decision": "SKIP" if d.startswith("SKIP") else "TAKE", "reason": str(out.get("reason", ""))[:300],
                "headlines": heads}
    except (LLMUnavailableError, Exception) as exc:  # noqa: BLE001 — rules alone decide when the brain is down
        return {"decision": "TAKE", "reason": f"AI check unavailable ({str(exc)[:80]}); rules alone decided.",
                "headlines": heads, "unavailable": True}  # extra cost per side on small caps (wider spreads, thin books)
NO_ENTRY_MIN = 45
SQUARE_OFF_MIN = 15
DAILY_STOP = 0.02
MIN_STOP_PCT = {"IN": 0.006, "US": 0.004}
MAX_NEW_PER_BAR = 2
MAX_PER_INDUSTRY = 2
UNIVERSE_SIZE = 100
BAR_SECONDS = 300


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def signal(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, prev_close: float) -> Dict[str, Any]:
    """Pure rule check on today's 5-minute bars (unit-tested). Returns {side: LONG|SHORT|None, atr, vwap, ...}."""
    n = len(c)
    out: Dict[str, Any] = {"side": None}
    if n < 22 or prev_close <= 0:
        return out
    tp = (h + l + c) / 3
    vwap = float(np.sum(tp * v) / max(np.sum(v), 1.0))
    e9, e21 = _ema(c, 9)[-1], _ema(c, 21)[-1]
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    atr = float(np.mean(tr[-14:]))
    vol_ok = v[-1] >= 1.3 * max(float(np.mean(v[-21:-1])), 1.0)
    day = c[-1] / prev_close - 1
    out.update(vwap=round(vwap, 2), atr=round(atr, 4), ema9=round(float(e9), 2), ema21=round(float(e21), 2),
               day_change=round(float(day) * 100, 2), vol_ratio=round(float(v[-1] / max(np.mean(v[-21:-1]), 1.0)), 2))
    if atr <= 0:
        return out
    if c[-1] > vwap and e9 > e21 and c[-1] >= np.max(h[-7:-1]) and vol_ok and day > 0:
        out["side"] = "LONG"
    elif c[-1] < vwap and e9 < e21 and c[-1] <= np.min(l[-7:-1]) and vol_ok and day < 0:
        out["side"] = "SHORT"
    return out


class DayDesk:
    def __init__(self, path: Optional[str] = None):
        self.path = Path(path or os.getenv("DAYTRADE_PATH", "artifacts/daytrading/book.json"))
        self.book: Dict[str, Any] = {"IN": self._fresh("IN"), "US": self._fresh("US")}
        self.last_bar: Dict[str, float] = {}
        self._small_cache: Dict[str, set] = {}
        self._load()

    # ── persistence ─────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _fresh(market: str) -> Dict[str, Any]:
        return {"capital": CAPITAL[market], "cash_pnl": 0.0, "open": {}, "trades": [], "days": {}}

    def _load(self) -> None:
        if self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                for m in ("IN", "US"):
                    if m in d:
                        self.book[m] = {**self._fresh(m), **d[m]}
            except (OSError, ValueError):
                bad = self.path.with_suffix(f".corrupt-{int(time.time())}")
                self.path.replace(bad)
                logger.error("day-trading book unreadable; moved to %s and started fresh", bad)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.book, indent=1, default=str), encoding="utf-8")
        tmp.replace(self.path)

    def _day(self, market: str, day: str) -> Dict[str, Any]:
        return self.book[market]["days"].setdefault(day, {"realized": 0.0, "trades": 0, "wins": 0, "fees": 0.0,
                                                          "traded": [], "halted": False})

    # ── reporting ───────────────────────────────────────────────────────────────────────────────────
    def status(self) -> Dict[str, Any]:
        out = {}
        for m, b in self.book.items():
            days = b["days"]
            closed = [t for t in b["trades"] if t.get("exit_price") is not None]
            wins = sum(1 for t in closed if t["pnl"] > 0)
            out[m] = {"capital": b["capital"], "equity": round(b["capital"] + b["cash_pnl"], 2),
                      "total_realized": round(b["cash_pnl"], 2),
                      "return_pct": round(b["cash_pnl"] / b["capital"] * 100, 3),
                      "trades": len(closed), "win_rate_pct": round(wins / len(closed) * 100, 1) if closed else None,
                      "open": list(b["open"].values()), "recent_trades": b["trades"][-40:],
                      "days": [{"date": d, **{k: v for k, v in x.items() if k != "traded"}} for d, x in sorted(days.items())][-30:]}
        return out

    def reset(self, market: str) -> None:
        self.book[market] = self._fresh(market)
        self._save()

    # ── trading ─────────────────────────────────────────────────────────────────────────────────────
    def _close(self, market: str, sym: str, price: float, reason: str, now: datetime) -> Dict[str, Any]:
        b = self.book[market]
        p = b["open"].pop(sym)
        sign = 1 if p["side"] == "LONG" else -1
        gross = sign * (price - p["entry_price"]) * p["quantity"]
        fee = p.get("cost_rate", COST[market]) * price * p["quantity"]
        pnl = gross - p["entry_fee"] - fee
        b["cash_pnl"] += pnl
        t = next(t for t in reversed(b["trades"]) if t["trade_id"] == p["trade_id"])
        t.update(exit_price=round(price, 2), exit_time=now.isoformat(), exit_reason=reason,
                 pnl=round(pnl, 2), pnl_pct=round(sign * (price / p["entry_price"] - 1) * 100, 3), fees=round(p["entry_fee"] + fee, 2))
        d = self._day(market, now.date().isoformat())
        d["realized"] = round(d["realized"] + pnl, 2)
        d["fees"] = round(d["fees"] + p["entry_fee"] + fee, 2)
        d["trades"] += 1
        d["wins"] += 1 if pnl > 0 else 0
        if d["realized"] <= -DAILY_STOP * b["capital"]:
            d["halted"] = True
        return t

    def _open(self, market: str, sym: str, side: str, price: float, atr: float, now: datetime, why: str,
              snapshot: Optional[Dict[str, Any]] = None, industry: str = "") -> Optional[Dict[str, Any]]:
        b = self.book[market]
        atr_stop = 1.5 * atr
        floor_stop = max(MIN_STOP_PCT[market], 6 * self._cost(market, sym)) * price
        stop_dist = max(atr_stop, floor_stop)
        if stop_dist <= 0 or price <= 0:
            return None
        cap = b["capital"] + b["cash_pnl"]
        qty = int(min(RISK_PER_TRADE * cap / stop_dist, MAX_POS_FRACTION * cap / price))
        if qty < 1:
            return None
        sign = 1 if side == "LONG" else -1
        tid = f"DT-{uuid.uuid4().hex[:8].upper()}"
        pos = {"trade_id": tid, "symbol": sym, "side": side, "quantity": qty, "entry_price": round(price, 2),
               "entry_time": now.isoformat(), "stop": round(price - sign * stop_dist, 2),
               "target": round(price + sign * 2 * stop_dist, 2), "risk_per_share": round(stop_dist, 4),
               "entry_fee": round(self._cost(market, sym) * price * qty, 2), "why": why, "moved_to_breakeven": False,
               "cost_rate": self._cost(market, sym), "small_cap": sym in self._small_cache.get(market, set()),
               "industry": industry,
               "plan": {"stop_basis": "1.5×ATR(5-min)" if atr_stop >= floor_stop else f"{MIN_STOP_PCT[market]:.1%} floor (ATR stop was only {atr_stop / price:.2%})",
                        "risk_per_share": round(stop_dist, 4), "risk_amount": round(stop_dist * qty, 2),
                        "reward_risk": 2.0, "position_value": round(price * qty, 2),
                        "round_trip_cost_est": round(2 * self._cost(market, sym) * price * qty, 2)},
               "signal": snapshot or {}}
        b["open"][sym] = pos
        b["trades"].append({k: pos[k] for k in ("trade_id", "symbol", "side", "quantity", "entry_price", "entry_time",
                                                "stop", "target", "why", "industry", "plan", "signal")} | {"exit_price": None})
        b["trades"] = b["trades"][-5000:]
        self._day(market, now.date().isoformat())["traded"].append(sym)
        return pos

    async def tick(self, market: str, now: datetime, minutes_to_close: float, log) -> None:
        """Called every minute by the Sentinel while `market` is open."""
        b = self.book[market]
        day = self._day(market, now.date().isoformat())
        # carry-over safety: anything left open from an earlier session is closed at the first price seen
        stale = [s for s, p in b["open"].items() if p["entry_time"][:10] != now.date().isoformat()]

        bar_due = time.time() - self.last_bar.get(market, 0) >= BAR_SECONDS - 5
        if not b["open"] and not bar_due:
            return
        syms = await self._universe(market) if bar_due else list(b["open"])
        syms = list(dict.fromkeys(list(b["open"]) + syms))
        bars = await asyncio.to_thread(_bars, syms)
        if bar_due:
            self.last_bar[market] = time.time()

        # 1) manage open positions on the latest price (every minute)
        for sym in list(b["open"]):
            d = bars.get(to_yahoo(sym))
            if not d:
                continue
            p = b["open"][sym]
            px, hi, lo = float(d["c"][-1]), float(d["h"][-1]), float(d["l"][-1])
            if d["t"] == p.get("entry_bar"):  # the entry bar's own range happened before the fill
                hi = lo = px
            long = p["side"] == "LONG"
            reason = None
            if sym in stale or minutes_to_close <= SQUARE_OFF_MIN:
                reason = "SQUARE_OFF"
            elif (lo <= p["stop"]) if long else (hi >= p["stop"]):
                px, reason = p["stop"], "STOP"
            elif (hi >= p["target"]) if long else (lo <= p["target"]):
                px, reason = p["target"], "TARGET"
            if reason:
                t = self._close(market, sym, px, reason, now)
                await log({"agent": "Day-Trading Desk", "stage": "daytrade",
                           "message": f"Closed {p['side']} {sym.replace('.US', '')} x{p['quantity']} at {px:,.2f} ({reason}): "
                                      f"P&L {t['pnl']:+,.2f} ({t['pnl_pct']:+.2f}%)."})
                continue
            r = (px - p["entry_price"]) if long else (p["entry_price"] - px)
            if not p["moved_to_breakeven"] and r >= p["risk_per_share"]:
                cost = 2 * p.get("cost_rate", COST[market]) * p["entry_price"]  # round-trip fees per share
                p["stop"] = round(p["entry_price"] + cost if long else p["entry_price"] - cost, 2)
                p["moved_to_breakeven"] = True
                await log({"agent": "Day-Trading Desk", "stage": "daytrade",
                           "message": f"{sym.replace('.US', '')} is +1R; stop moved to {p['stop']:,.2f} (entry plus fees), so the trade can no longer lose."})

        # 2) new entries on a fresh 5-minute bar
        if bar_due and not day["halted"] and minutes_to_close > NO_ENTRY_MIN:
            new_this_bar = 0
            industries = self._industries(market)
            self._small_cache[market] = self._small(market)
            for sym in syms:
                if len(b["open"]) >= MAX_OPEN or new_this_bar >= MAX_NEW_PER_BAR:
                    break
                ind = industries.get(sym, "")
                if ind and sum(1 for p in b["open"].values() if p.get("industry") == ind) >= MAX_PER_INDUSTRY:
                    continue
                if sym in b["open"] or day["traded"].count(sym) >= MAX_ENTRIES_PER_STOCK:
                    continue
                d = bars.get(to_yahoo(sym))
                if not d or len(d["c"]) < 22:
                    continue
                s = signal(d["o"], d["h"], d["l"], d["c"], d["v"], d["prev_close"])
                if not s["side"]:
                    continue
                why = (f"{'above' if s['side'] == 'LONG' else 'below'} VWAP {s['vwap']:,}, EMA9/21 {s['ema9']:,}/{s['ema21']:,}, "
                       f"30-min {'high' if s['side'] == 'LONG' else 'low'} on {s['vol_ratio']}x volume, day {s['day_change']:+.2f}%")
                snap = {k: s.get(k) for k in ("vwap", "ema9", "ema21", "atr", "vol_ratio", "day_change")} | {
                    "price": round(float(d["c"][-1]), 2), "bar_time": d["t"], "prev_close": round(d["prev_close"], 2),
                    "range_30m": [round(float(np.min(d["l"][-7:-1])), 2), round(float(np.max(d["h"][-7:-1])), 2)],
                    "rules": ["price above VWAP" if s["side"] == "LONG" else "price below VWAP",
                              "EMA9 above EMA21" if s["side"] == "LONG" else "EMA9 below EMA21",
                              "close at a new 30-min high" if s["side"] == "LONG" else "close at a new 30-min low",
                              f"volume {s['vol_ratio']}× the 20-bar average (needs 1.3×)",
                              f"stock {'up' if s['side'] == 'LONG' else 'down'} on the day ({s['day_change']:+.2f}%)"]}
                if AI_GATE:
                    g = await ai_gate(sym, s["side"], snap)
                    snap["ai_check"] = g
                    if g["decision"] == "SKIP":
                        day["traded"].append(sym)  # counts as this bar's look at the stock
                        await log({"agent": "Intraday Risk Officer", "stage": "daytrade",
                                   "message": f"Vetoed {s['side'].lower()} {sym.replace('.US', '')}: {g['reason']}"})
                        continue
                pos = self._open(market, sym, s["side"], float(d["c"][-1]), s["atr"], now, why, snap, ind)
                if pos:
                    new_this_bar += 1
                    pos["entry_bar"] = d["t"]
                    await log({"agent": "Day-Trading Desk", "stage": "daytrade",
                               "message": f"{'Bought' if pos['side'] == 'LONG' else 'Shorted'} {sym.replace('.US', '')} x{pos['quantity']} at "
                                          f"{pos['entry_price']:,.2f}; stop {pos['stop']:,.2f}, target {pos['target']:,.2f}. Why: {why}."})
        if day["halted"] and bar_due:
            await log({"agent": "Day-Trading Desk", "stage": "daytrade", "kind": "error",
                       "message": f"Daily loss limit hit ({DAILY_STOP:.0%} of capital): no new trades today."})
        self._save()

    def _small(self, market: str) -> set:
        from agents import scanner
        res = scanner._SCANS.get(market) or scanner.last_saved(market) or {}
        return {r["symbol"] for r in res.get("rows", []) if r["bucket"] == "small"}

    def _cost(self, market: str, sym: str) -> float:
        return COST[market] + (SMALL_SLIPPAGE[market] if sym in self._small_cache.get(market, set()) else 0.0)

    def _industries(self, market: str) -> Dict[str, str]:
        from agents import scanner
        res = scanner._SCANS.get(market) or scanner.last_saved(market) or {}
        return {r["symbol"]: r.get("industry") or "" for r in res.get("rows", [])}

    async def _universe(self, market: str) -> List[str]:
        from agents import scanner
        res = scanner._SCANS.get(market) or scanner.last_saved(market)
        if res and res.get("rows"):
            rows = [r for r in res["rows"] if r["bucket"] in ("large", "mid")]
            rows.sort(key=lambda r: -r.get("adtv", 0))
            out = [r["symbol"] for r in rows[:UNIVERSE_SIZE]]
            if INCLUDE_SMALL:
                small = sorted((r for r in res["rows"] if r["bucket"] == "small"), key=lambda r: -r.get("adtv", 0))
                out += [r["symbol"] for r in small[:80]]
            return out
        return [s["symbol"] for s in (US_EQUITY_UNIVERSE if market == "US" else INDIAN_EQUITY_UNIVERSE)]


def _bars(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Today's 5-minute bars plus yesterday's close, batched through yfinance."""
    import yfinance as yf
    out: Dict[str, Dict[str, Any]] = {}
    tickers = [to_yahoo(s) for s in symbols]
    for i in range(0, len(tickers), 80):
        batch = tickers[i:i + 80]
        try:
            df = yf.download(batch, period="2d", interval="5m", group_by="ticker", auto_adjust=False,
                             threads=True, progress=False, prepost=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("intraday download failed: %s", str(exc)[:160])
            continue
        for t in batch:
            try:
                sub = (df[t] if len(batch) > 1 else df).dropna(subset=["Close"])
                if sub.empty:
                    continue
                dates = sub.index.date
                today = dates[-1]
                cur = sub[dates == today]
                prev = sub[dates < today]
                if len(cur) < 2 or prev.empty:
                    continue
                out[t] = {"o": cur["Open"].to_numpy(float), "h": cur["High"].to_numpy(float),
                          "l": cur["Low"].to_numpy(float), "c": cur["Close"].to_numpy(float),
                          "v": cur["Volume"].fillna(0).to_numpy(float), "prev_close": float(prev["Close"].iloc[-1]),
                          "t": str(cur.index[-1])}
            except Exception:  # noqa: BLE001
                continue
    return out


_DESK: Optional[DayDesk] = None


def get_desk() -> DayDesk:
    global _DESK
    if _DESK is None:
        _DESK = DayDesk()
    return _DESK
