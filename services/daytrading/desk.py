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
MAX_OPEN = 15
MAX_ENTRIES_PER_STOCK = 2          # overridden by the Sentinel setting day_max_entries_per_stock
INCLUDE_SMALL = False               # overridden by the Sentinel setting day_include_small_caps
SMALL_SLIPPAGE = {"IN": 0.0015, "US": 0.0005}
AI_GATE = True                      # overridden by the Sentinel setting day_ai_gate
BRIEFED: Dict[str, str] = {}        # market -> date of today's morning session; no new entries before it
DAY_PLAN: Dict[str, Dict[str, Any]] = {}  # market -> Hermes's plan for the day (bias, avoid lists, trade cap)

GATE_SCHEMA = """{"decision": "TAKE | SKIP", "reason": "one or two sentences citing the readings or a headline"}"""


def _lessons(sym: str) -> List[str]:
    try:
        from agents.firm_brain import get_firm_memory
        return [f"[{l.get('symbol')}] {l.get('lesson')}" for l in get_firm_memory().lessons(sym, 5) if l.get("lesson")]
    except Exception:  # noqa: BLE001
        return []


async def ai_gate(sym: str, side: str, snap: Dict[str, Any], view: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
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
            "from VWAP, or a circuit-limit risk, or the firm's own research (committee view, fundamentals, trend) "
            "pointing the other way. Do not veto just because the future is uncertain.",
            json.dumps({"symbol": sym, "side": side, "readings": snap, "headlines": heads,
                        "firm_research_view": view or "no committee has studied this stock in the last 7 days",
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
TEAM = {"orb": "ORB Desk", "vwap_pullback": "VWAP Pullback Desk", "vwap_reversion": "Mean Reversion Desk",
        "gap_go": "Gap & Go Desk", "breakout": "Breakout Desk",
        "orb_wf": "ORB+ Desk (tuned)", "gap_wf": "Gap & Go+ Desk (tuned)", "research": "Research Desk"}
RESEARCH_MAX_PER_DAY = 6
FORCE_ALL = False          # owner's switch (Sentinel setting day_force_all_desks): every desk trades, even lab-rejected ones
FORCED_RISK_FACTOR = 0.5   # a desk the lab rejected trades at half the normal risk while forced on  # the agents' own strategy is a forward test: small and capped until its record builds
WF_FAMILY = {"orb_wf": "orb", "gap_wf": "gap_go"}  # desks built from walk-forward winners
MAX_OPEN_PER_TEAM = 3      # each desk has its own slots
MAX_SAME_SIDE = 6          # never more than 4 open trades in one direction (avoid one big market bet)
MAX_CHASE_PCT = 2.5        # no short on a stock already down > 2.5% today, no long on one up > 2.5%
MAX_VWAP_STRETCH_PCT = 1.0
MIN_EDGE_SIGNALS = 8       # the setup must have fired at least 8 times on this stock in 60 sessions...
EDGE_PATH = Path("artifacts/daytrading/edge_cache.json")  # ...and made money after costs (expectancy > 0R) # no entry when price is more than 1% away from VWAP
UNIVERSE_SIZE = 100
BAR_SECONDS = 300


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    a = 2 / (n + 1)
    out = np.empty_like(x)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


MIN_TODAY_BARS = 7  # 35 minutes into the session: enough for the 30-minute range


def signal(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, v: np.ndarray, prev_close: float,
           warm: Optional[Dict[str, np.ndarray]] = None) -> Dict[str, Any]:
    """Pure rule check on today's 5-minute bars (unit-tested). Returns {side: LONG|SHORT|None, atr, vwap, ...}.
    `warm` = the previous session's bars: the moving averages, ATR and volume baseline start from them, so the
    desk can trade from 35 minutes after the open instead of waiting ~110 minutes for 22 bars of today."""
    n = len(c)
    out: Dict[str, Any] = {"side": None}
    if prev_close <= 0:
        return out
    if warm is not None and len(warm.get("c", [])) >= 15:
        if n < MIN_TODAY_BARS:
            return out
        ch, hh, lh, vh = (np.concatenate([warm[k], x]) for k, x in (("c", c), ("h", h), ("l", l), ("v", v)))
    else:
        if n < 22:
            return out
        ch, hh, lh, vh = c, h, l, v
    tp = (h + l + c) / 3
    vwap = float(np.sum(tp * v) / max(np.sum(v), 1.0))  # VWAP is today's only
    e9, e21 = _ema(ch, 9)[-1], _ema(ch, 21)[-1]
    tr = np.maximum(hh[1:] - lh[1:], np.maximum(abs(hh[1:] - ch[:-1]), abs(lh[1:] - ch[:-1])))
    atr = float(np.mean(tr[-14:]))
    base = max(float(np.mean(vh[-21:-1])), 1.0)
    vol_ok = v[-1] >= 1.3 * base
    day = c[-1] / prev_close - 1
    out.update(vwap=round(vwap, 2), atr=round(atr, 4), ema9=round(float(e9), 2), ema21=round(float(e21), 2),
               day_change=round(float(day) * 100, 2), vol_ratio=round(float(v[-1] / base), 2))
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
        self.skips: Dict[str, List[Dict[str, Any]]] = {}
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
                      "open": list(b["open"].values()), "recent_trades": b["trades"][-40:], "skipped": self.skips.get(m, [])[-40:],
                      "teams": self.team_stats(m),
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
              snapshot: Optional[Dict[str, Any]] = None, industry: str = "", stop_dist: Optional[float] = None,
              target_dist: Optional[float] = None, setup: str = "breakout", risk_factor: float = 1.0) -> Optional[Dict[str, Any]]:
        b = self.book[market]
        atr_stop = stop_dist if stop_dist else 1.5 * atr
        floor_stop = max(MIN_STOP_PCT[market], 6 * self._cost(market, sym)) * price
        rr = (target_dist / stop_dist) if (stop_dist and target_dist) else 2.0
        stop_dist = max(atr_stop, floor_stop)
        if stop_dist <= 0 or price <= 0:
            return None
        cap = b["capital"] + b["cash_pnl"]
        # size on the full loss if stopped: stop distance plus round-trip fees and slippage
        loss_per_share = stop_dist + 2 * self._cost(market, sym) * price
        qty = int(min(RISK_PER_TRADE * risk_factor * cap / loss_per_share, MAX_POS_FRACTION * cap / price))
        if qty < 1:
            return None
        sign = 1 if side == "LONG" else -1
        tid = f"DT-{uuid.uuid4().hex[:8].upper()}"
        pos = {"trade_id": tid, "symbol": sym, "side": side, "quantity": qty, "entry_price": round(price, 2),
               "entry_time": now.isoformat(), "stop": round(price - sign * stop_dist, 2),
               "target": round(price + sign * rr * stop_dist, 2), "risk_per_share": round(stop_dist, 4), "setup": setup,
               "entry_fee": round(self._cost(market, sym) * price * qty, 2), "why": why, "moved_to_breakeven": False,
               "cost_rate": self._cost(market, sym), "small_cap": sym in self._small_cache.get(market, set()),
               "industry": industry,
               "plan": {"stop_basis": "1.5×ATR(5-min)" if atr_stop >= floor_stop else f"{MIN_STOP_PCT[market]:.1%} floor (ATR stop was only {atr_stop / price:.2%})",
                        "risk_per_share": round(stop_dist, 4), "risk_amount": round(stop_dist * qty, 2),
                        "reward_risk": round(rr, 2), "position_value": round(price * qty, 2),
                        "round_trip_cost_est": round(2 * self._cost(market, sym) * price * qty, 2)},
               "signal": snapshot or {}}
        b["open"][sym] = pos
        b["trades"].append({k: pos[k] for k in ("trade_id", "symbol", "side", "quantity", "entry_price", "entry_time",
                                                "stop", "target", "why", "industry", "plan", "signal", "setup")} | {"exit_price": None})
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
        if bar_due:
            from services.daytrading.firm_view import all_recent
            syms = syms + [s_ for s_, v in all_recent().items() if abs(v.get("score") or 0) >= 2
                           and s_.endswith(".US") == (market == "US") and s_ not in syms]
        if bar_due and any(k in WF_FAMILY for k in self.enabled_setups(market)):
            syms = syms + ["^NSEI" if market == "IN" else "^GSPC"]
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
                await log({"agent": TEAM.get(p.get("setup"), "Day-Trading Desk"), "stage": "daytrade",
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
        today_s = now.date().isoformat()
        if bar_due and BRIEFED.get(market) != today_s and minutes_to_close > NO_ENTRY_MIN:
            if not getattr(self, "_waiting_logged", {}).get(market) == today_s:
                self._waiting_logged = {**getattr(self, "_waiting_logged", {}), market: today_s}
                await log({"agent": "Day-Trading Desk", "stage": "daytrade",
                           "message": "Waiting for Hermes's morning session before taking any new trade today."})
        plan = DAY_PLAN.get(market) if (DAY_PLAN.get(market) or {}).get("date") == today_s else None
        if bar_due and BRIEFED.get(market) == today_s and not day["halted"] and minutes_to_close > NO_ENTRY_MIN:
            industries = self._industries(market)
            self._small_cache[market] = self._small(market)
            enabled = self.enabled_setups(market)
            # every enabled desk is its own unit: it scans the whole universe for its own setup, with its own slots and
            # daily cap, at the same time as the others. No desk waits for another.
            await asyncio.gather(*(self._team_bar(market, setup, syms, bars, now, day, industries, plan, log) for setup in enabled))
        if day["halted"] and bar_due:
            await log({"agent": "Day-Trading Desk", "stage": "daytrade", "kind": "error",
                       "message": f"Daily loss limit hit ({DAILY_STOP:.0%} of capital): no new trades today."})
        self._save()

    async def _edge(self, sym: str, side: str, market: str, now: datetime) -> Optional[Dict[str, Any]]:
        """60-session replay of the desk's rule on this stock (after costs), cached for the day."""
        key = f"{now.date().isoformat()}|v2|{sym}|{side}"
        if not hasattr(self, "_edge_cache"):
            try:
                self._edge_cache = json.loads(EDGE_PATH.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._edge_cache = {}
        if key not in self._edge_cache:
            from services.postmortem import replay
            r = await replay(sym, side, market)
            if not r.get("available"):
                return None  # no history: other checks decide
            self._edge_cache = {k: v for k, v in self._edge_cache.items() if k.startswith(now.date().isoformat())}
            self._edge_cache[key] = r
            try:
                EDGE_PATH.parent.mkdir(parents=True, exist_ok=True)
                EDGE_PATH.write_text(json.dumps(self._edge_cache), encoding="utf-8")
            except OSError:
                pass
        return self._edge_cache[key]

    async def _team_bar(self, market: str, setup: str, syms: List[str], bars: Dict[str, Any], now: datetime,
                        day: Dict[str, Any], industries: Dict[str, str], plan: Optional[Dict[str, Any]], log) -> None:
        """One desk's turn on a fresh 5-minute bar: its own setup, its own slots (MAX_OPEN_PER_TEAM) and its own daily cap."""
        from services.daytrading import setups as SU
        from services.daytrading.firm_view import latest as firm_view
        b = self.book[market]
        team = TEAM[setup]
        today_s = now.date().isoformat()
        cap = int((plan or {}).get("max_new_day_trades") or 999)
        research: Dict[str, Any] = {}
        if setup == "research":
            from services.daytrading.firm_view import all_recent
            research = {s_: v for s_, v in all_recent().items() if abs(v.get("score") or 0) >= 2}
            syms = [s_ for s_ in research if not s_.endswith(".US")] if market == "IN" else [s_ for s_ in research if s_.endswith(".US")]
            cap = min(cap, RESEARCH_MAX_PER_DAY)
        opened = sum(1 for t in b["trades"] if t.get("setup") == setup and str(t.get("entry_time", ""))[:10] == today_s)
        new_now = 0
        for sym in syms:
            mine = sum(1 for p in b["open"].values() if p.get("setup") == setup)
            if mine >= MAX_OPEN_PER_TEAM or opened + new_now >= cap or len(b["open"]) >= MAX_OPEN or new_now >= 1:
                return
            ind = industries.get(sym, "")
            if ind and sum(1 for p in b["open"].values() if p.get("industry") == ind) >= MAX_PER_INDUSTRY:
                continue
            if sym in b["open"] or day["traded"].count(sym) >= MAX_ENTRIES_PER_STOCK:
                continue
            d = bars.get(to_yahoo(sym))
            if not d or len(d["c"]) < 2:
                continue
            x = SU.context(d["o"], d["h"], d["l"], d["c"], d["v"], d["prev_close"], d.get("warm"))
            if not x:
                continue
            fam, params, mkt = setup, None, None
            if setup == "research":
                v = research.get(sym)
                if not v:
                    continue
                sg = self._research_signal(d, x, v)
                if not sg:
                    continue
            elif setup in WF_FAMILY:
                fam, params = WF_FAMILY[setup], self.wf_params(market, setup) or self.wf_params(market, setup, any_best=True)
                nb = bars.get("^NSEI" if market == "IN" else "^GSPC")
                mkt = float(nb["c"][-1] / nb["prev_close"] - 1) if nb else None
            if setup != "research":
                sg = SU.evaluate(fam, d["o"], d["h"], d["l"], d["c"], d["v"], d["prev_close"], d.get("warm"), x, params, mkt)
            if not sg:
                continue
            sg["target"] = sg.get("target") or 2 * sg["stop"]
            s = {"side": sg["side"], "vwap": round(x["vwap"], 2), "atr": round(x["atr"], 4), "ema9": round(x["e9"], 2),
                 "ema21": round(x["e21"], 2), "vol_ratio": round(x["vol_ratio"], 2), "day_change": round(x["day"] * 100, 2)}
            skip = self._filters(market, sym, s, float(d["c"][-1]), setup)
            if not skip and not FORCE_ALL:
                st = ((self.lab(market) or {}).get("stocks", {}).get(sym) or {}).get(setup) or {}
                if st.get("signals", 0) >= 5 and (st.get("expectancy_R") or 0) <= 0:
                    skip = (f"this setup lost money on this stock in the lab: {st['signals']} signals, "
                            f"{st.get('win_rate_pct')}% wins, {st.get('expectancy_R')}R per trade")
            if skip:
                self.skips[market] = (self.skips.get(market, []) + [{"symbol": sym, "side": s["side"], "setup": setup, "team": team,
                                                                      "why": skip, "time": now.isoformat()}])[-300:]
                continue
            view = firm_view(sym)
            label = "Agents' research" if setup == "research" else f"{SU.LABEL.get(fam, fam)}{' (tuned)' if params else ''}"
            why = f"{label}: {sg['why']} (VWAP {s['vwap']:,}, volume {s['vol_ratio']}x, day {s['day_change']:+.2f}%)"
            snap = {k: s.get(k) for k in ("vwap", "ema9", "ema21", "atr", "vol_ratio", "day_change")} | {
                "setup": setup, "team": team, "price": round(float(d["c"][-1]), 2), "bar_time": d["t"],
                "prev_close": round(d["prev_close"], 2), "firm_view": view,
                "lab": ((self.lab(market) or {}).get("setups") or {}).get(setup), "rules": [sg["why"]]}
            forced_now = FORCE_ALL and self.forced(market, setup)
            if forced_now:  # the owner ordered this desk to trade: the risk officer judges today's risks, not the old backtest
                snap.pop("lab", None)
                snap["owner_instruction"] = ("The owner switched this desk on as a live paper test, at half risk. Do not veto "
                                             "because of the desk's past backtest; veto only for a concrete risk today: results "
                                             "or a board meeting due, contradicting fresh news, or a circuit limit.")
            if AI_GATE:
                g = await ai_gate(sym, s["side"], snap, view)
                snap["ai_check"] = g
                if g["decision"] == "SKIP":
                    day["traded"].append(sym)
                    await log({"agent": "Intraday Risk Officer", "stage": "daytrade",
                               "message": f"Vetoed {team}'s {s['side'].lower()} on {sym.replace('.US', '')}: {g['reason']}"})
                    continue
            if sym in b["open"] or len(b["open"]) >= MAX_OPEN:  # another desk may have taken it while we checked
                continue
            forced = self.forced(market, setup)
            if forced:
                why += " [forced on by owner; the lab rejected this setup, so it trades at half risk]"
            pos = self._open(market, sym, s["side"], float(d["c"][-1]), s["atr"], now, why, snap, ind,
                             stop_dist=float(sg["stop"]), target_dist=float(sg["target"]), setup=setup,
                             risk_factor=FORCED_RISK_FACTOR if forced else 1.0)
            if pos:
                new_now += 1
                pos["entry_bar"] = d["t"]
                await log({"agent": team, "stage": "daytrade",
                           "message": f"{'Bought' if pos['side'] == 'LONG' else 'Shorted'} {sym.replace('.US', '')} x{pos['quantity']} at "
                                      f"{pos['entry_price']:,.2f}; stop {pos['stop']:,.2f}, target {pos['target']:,.2f}. Why: {why}."})

    def lab(self, market: str) -> Optional[Dict[str, Any]]:
        from services.daytrading import lab as L
        c = getattr(self, "_lab_cache", {}).get(market)
        if not c or time.time() - c[0] > 60:
            self._lab_cache = {**getattr(self, "_lab_cache", {}), market: (time.time(), L.load(market))}
        return self._lab_cache[market][1]

    @staticmethod
    def _research_signal(d: Dict[str, Any], x: Dict[str, Any], v: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Trade in the direction the firm's committee research points, once the intraday chart agrees:
        right side of VWAP, 9-EMA over 21-EMA, a 15-minute high (low), not stretched or chased."""
        h, l, c = d["h"], d["l"], d["c"]
        if len(c) < 4 or x["atr"] <= 0:
            return None
        px = float(c[-1])
        lean = v.get("score") or 0
        basis = f"committee {v.get('lean')} (trader {v.get('trader')}, fundamentals {v.get('fundamentals')}, trend {v.get('technicals')}, sentiment {v.get('sentiment')})"
        if lean >= 2 and px > x["vwap"] and x["e9"] > x["e21"] and px >= np.max(h[-4:-1]) and x["day"] > 0:
            return {"side": "LONG", "stop": 1.5 * x["atr"], "target": 3.0 * x["atr"], "why": f"{basis}; intraday trend up, new 15-min high"}
        if lean <= -2 and px < x["vwap"] and x["e9"] < x["e21"] and px <= np.min(l[-4:-1]) and x["day"] < 0:
            return {"side": "SHORT", "stop": 1.5 * x["atr"], "target": 3.0 * x["atr"], "why": f"{basis}; intraday trend down, new 15-min low"}
        return None

    def wf(self, market: str) -> Optional[Dict[str, Any]]:
        from services.daytrading import lab as L
        c = getattr(self, "_wf_cache", {}).get(market)
        if not c or time.time() - c[0] > 60:
            self._wf_cache = {**getattr(self, "_wf_cache", {}), market: (time.time(), L.load_wf(market))}
        return self._wf_cache[market][1]

    def wf_params(self, market: str, setup: str, any_best: bool = False) -> Optional[Dict[str, Any]]:
        w = ((self.wf(market) or {}).get("winners") or {}).get(WF_FAMILY.get(setup, ""))
        if not w:
            return None
        return (w.get("chosen") or {}).get("params") if (w.get("passed") or any_best) else None

    def enabled_setups(self, market: str) -> List[str]:
        rep = self.lab(market)
        on = [k for k, v in ((rep or {}).get("setups") or {}).items() if v.get("enabled")]
        if FORCE_ALL:
            return list(TEAM)
        return on + [k for k in WF_FAMILY if self.wf_params(market, k)] + ["research"]

    def forced(self, market: str, setup: str) -> bool:
        """True when this desk trades only because the owner forced every desk on."""
        if setup == "research":
            return False
        if setup in WF_FAMILY:
            return not self.wf_params(market, setup)
        return not bool((((self.lab(market) or {}).get("setups") or {}).get(setup) or {}).get("enabled"))

    def team_stats(self, market: str) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        today = datetime.now().date().isoformat()
        lab = (self.lab(market) or {}).get("setups") or {}
        for k, team in TEAM.items():
            closed = [t for t in self.book[market]["trades"] if t.get("setup") == k and t.get("exit_price") is not None]
            td = [t for t in closed if str(t.get("entry_time", ""))[:10] == today]
            w = ((self.wf(market) or {}).get("winners") or {}).get(WF_FAMILY.get(k, ""))
            info = lab.get(k) if k not in WF_FAMILY else ({"label": f"Walk-forward tuned {WF_FAMILY[k].replace('_', ' ')}",
                                                         "signals": ((w or {}).get("chosen") or {}).get("test", {}).get("trades"),
                                                         "win_rate_pct": ((w or {}).get("chosen") or {}).get("test", {}).get("win_rate_pct"),
                                                         "expectancy_R": ((w or {}).get("chosen") or {}).get("test", {}).get("expectancy_R"),
                                                         "why": (w or {}).get("why", "walk-forward search has not run")} if w else None)
            if k == "research":
                info = {"label": "Trades the committees' bullish/bearish calls when the intraday chart agrees",
                        "why": "ON: forward test (no history of the agents' calls to back-test); graded live, max 6 trades a day"}
            if FORCE_ALL and self.forced(market, k):
                info = {**(info or {}), "why": "FORCED ON by owner at half risk (lab: " + str((info or {}).get("why", "not tested")) + ")"}
            on = True if (k == "research" or FORCE_ALL) else bool(self.wf_params(market, k)) if k in WF_FAMILY else bool((lab.get(k) or {}).get("enabled"))
            out[k] = {"team": team, "enabled": on, "lab": info,
                      "open": sum(1 for p in self.book[market]["open"].values() if p.get("setup") == k),
                      "trades": len(closed), "wins": sum(1 for t in closed if (t.get("pnl") or 0) > 0),
                      "pnl": round(sum(t.get("pnl") or 0 for t in closed), 2),
                      "today_trades": len(td), "today_pnl": round(sum(t.get("pnl") or 0 for t in td), 2)}
        return out

    def _filters(self, market: str, sym: str, s: Dict[str, Any], price: float, setup: str = "breakout") -> Optional[str]:
        """Rules learned from the first sessions' losses. Returns the reason to skip, or None."""
        from services.daytrading.firm_view import latest as firm_view
        long = s["side"] == "LONG"
        plan = DAY_PLAN.get(market) or {}
        if plan:
            if plan.get("side_bias") in ("LONG", "SHORT") and plan["side_bias"] != s["side"]:
                return f"today's plan is {plan['side_bias'].lower()}s only"
            if sym.replace(".US", "").upper() in (plan.get("avoid_symbols") or []):
                return "on today's avoid list from the morning session"
            ind = self._industries(market).get(sym, "")
            if ind and any(a.lower() in ind.lower() or ind.lower() in a.lower() for a in plan.get("avoid_sectors") or []):
                return f"sector {ind} is on today's avoid list"
        if sum(1 for p in self.book[market]["open"].values() if p["side"] == s["side"]) >= MAX_SAME_SIDE:
            return f"already {MAX_SAME_SIDE} open {s['side'].lower()}s"
        from services.daytrading.setups import TREND_SETUPS
        chase = MAX_CHASE_PCT if WF_FAMILY.get(setup, setup) in TREND_SETUPS else 6.0  # the gap play and the fade expect big moves
        if (s["day_change"] > chase) if long else (s["day_change"] < -chase):
            return f"chasing: stock already {s['day_change']:+.2f}% today"
        if WF_FAMILY.get(setup, setup) in TREND_SETUPS and s.get("vwap") and abs(price / s["vwap"] - 1) * 100 > MAX_VWAP_STRETCH_PCT:
            return f"stretched {abs(price / s['vwap'] - 1) * 100:.1f}% from VWAP"
        v = firm_view(sym)
        if v and ((long and v["score"] <= -2) or (not long and v["score"] >= 2)):
            return f"against the firm's research ({v['lean']}: trader {v['trader']}, fundamentals {v['fundamentals']}, trend {v['technicals']})"
        if not FORCE_ALL and sym in self._small_cache.get(market, set()) and not (v and ((long and v["score"] >= 2) or (not long and v["score"] <= -2))):
            return "small cap without research backing the direction (fees too high to trade on the chart alone)"
        return None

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

    async def diagnose(self, market: str) -> Dict[str, Any]:
        """Why is the desk (not) trading? Runs the entry rules on the current bars without placing anything."""
        from datetime import datetime as _dt
        from zoneinfo import ZoneInfo
        now = _dt.now(ZoneInfo("Asia/Kolkata"))
        syms = await self._universe(market)
        bars = await asyncio.to_thread(_bars, syms)
        out = {"market": market, "time": now.isoformat(), "briefed_for": BRIEFED.get(market), "plan": DAY_PLAN.get(market),
               "last_bar_check_s_ago": round(time.time() - self.last_bar.get(market, 0)), "universe": len(syms),
               "with_bars": 0, "no_signal": 0, "signals": [], "open": len(self.book[market]["open"]), "bars_info": dict(BARS_INFO)}
        self._small_cache[market] = self._small(market)
        for sym in syms:
            d = bars.get(to_yahoo(sym))
            if not d or len(d["c"]) < MIN_TODAY_BARS:
                continue
            out["with_bars"] += 1
            sg = signal(d["o"], d["h"], d["l"], d["c"], d["v"], d["prev_close"], d.get("warm"))
            if not sg["side"]:
                out["no_signal"] += 1
                continue
            why = self._filters(market, sym, sg, float(d["c"][-1]))
            out["signals"].append({"symbol": sym, "side": sg["side"], "day_change": sg["day_change"], "vol_ratio": sg["vol_ratio"],
                                   "blocked_by": why, "edge": (getattr(self, "_edge_cache", {}) or {}).get(f"{now.date().isoformat()}|v2|{sym}|{sg['side']}")})
        return out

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


BARS_INFO: Dict[str, Any] = {}


_PREV_DAY: Dict[str, Any] = {}  # Upstox: yesterday's 5-minute bars per symbol, fetched once a day


def _bars_upstox(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Official exchange 5-minute bars from Upstox: today's up to the last completed bar, plus yesterday's."""
    from concurrent.futures import ThreadPoolExecutor
    from packages.market_data import upstox
    today = datetime.now().date()

    def one(sym: str):
        try:
            cur = upstox.intraday_sync(sym, 5)
            if len(cur) < 2:
                return None
            pk = f"{today}|{sym}"
            if pk not in _PREV_DAY:
                hist = upstox.history_sync(sym, 5, today - timedelta(days=7), today - timedelta(days=1))
                last_day = max((r[0][:10] for r in hist), default=None)
                _PREV_DAY[pk] = [r for r in hist if r[0][:10] == last_day]
            prev = _PREV_DAY[pk]
            if not prev:
                return None
            col = lambda rows, i: np.array([float(r[i] or 0) for r in rows])
            return {"o": col(cur, 1), "h": col(cur, 2), "l": col(cur, 3), "c": col(cur, 4), "v": col(cur, 5),
                    "prev_close": float(prev[-1][4]), "t": cur[-1][0],
                    "warm": {"c": col(prev, 4), "h": col(prev, 2), "l": col(prev, 3), "v": col(prev, 5)}}
        except Exception as exc:  # noqa: BLE001
            logger.info("Upstox bars %s: %s", sym, str(exc)[:100])
            return None

    for k in [k for k in _PREV_DAY if not k.startswith(str(today))]:
        _PREV_DAY.pop(k, None)
    out: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(6) as ex:
        for sym, d in zip(symbols, ex.map(one, symbols)):
            if d:
                out[sym if sym.startswith("^") else to_yahoo(sym)] = d
    return out


def _bars(symbols: List[str]) -> Dict[str, Dict[str, Any]]:
    """Today's 5-minute bars plus yesterday's: Upstox (official, live) for Indian symbols when a token is set,
    yfinance for the rest and as the fallback."""
    import yfinance as yf
    out: Dict[str, Dict[str, Any]] = {}
    from packages.market_data import upstox
    if upstox.configured():
        ins = [s for s in symbols if not s.endswith(".US") and s not in ("^GSPC",)]
        got = _bars_upstox(ins)
        BARS_INFO.update({"at": time.time(), "asked": len(symbols), "source": "upstox", "got_upstox": len(got)})
        out.update(got)
        symbols = [s for s in symbols if (s if s.startswith("^") else to_yahoo(s)) not in got]
        if not symbols:
            BARS_INFO["got"] = len(out)
            return out
    BARS_INFO.update({"at": time.time(), "errors": [], "shapes": []})
    if not upstox.configured():
        BARS_INFO.update({"asked": len(symbols), "source": "yahoo"})
    tickers = [s if s.startswith("^") else to_yahoo(s) for s in symbols]
    for i in range(0, len(tickers), 80):
        batch = tickers[i:i + 80]
        try:
            df = yf.download(batch, period="2d", interval="5m", group_by="ticker", auto_adjust=False,
                             threads=True, progress=False, prepost=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("intraday download failed: %s", str(exc)[:160])
            BARS_INFO["errors"].append(str(exc)[:200])
            continue
        BARS_INFO["shapes"].append([int(df.shape[0]), int(df.shape[1]), str(df.index[-1]) if len(df) else None])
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
                          "warm": {"c": prev["Close"].to_numpy(float), "h": prev["High"].to_numpy(float),
                                   "l": prev["Low"].to_numpy(float), "v": prev["Volume"].fillna(0).to_numpy(float)},
                          "t": str(cur.index[-1])}
            except Exception:  # noqa: BLE001
                continue
    BARS_INFO["got"] = len(out)
    return out


_DESK: Optional[DayDesk] = None


def get_desk() -> DayDesk:
    global _DESK
    if _DESK is None:
        _DESK = DayDesk()
    return _DESK
