"""
Market AI — Independent Backtest Agency.

An auditor that sits OUTSIDE the trading firm and grades every call the firm made.

Independence rules (enforced in code):
  1. It reads only the recorded calls (symbol, time, action, entry, stop, targets, each agent's
     directional view). It never reads the agents' reasoning, memos or firm memory.
  2. It uses only price bars that start strictly AFTER the call was recorded (no look-ahead).
     Calls made outside market hours fill at the next session's open, not at the quoted price.
  3. Fills are conservative: if a bar touches both stop and target, the stop is assumed first;
     gaps through a level fill at the open; round-trip costs are deducted.
  4. Its narrative is written by a separate LongCat "Chief Auditor" persona that gets only the
     computed numbers and is told to be skeptical of the firm. Numbers come from code, not the LLM.

What it grades:
  * every committee decision (Hermes Agent Hub, Sentinel, Hermes chat) — as simulated trades
  * HOLD calls — whether staying out was right (move stayed inside the hold band)
  * every agent's directional view — hit rate over 5 and 20 trading days
  * the rules-based ML prediction registry — direction hit rate per horizon
Output: a JSON + Markdown report in artifacts/backtests/ and in the portal.
"""

from __future__ import annotations

import json
import logging
import math
import os
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from agents.firm_brain import get_firm_memory
from agents.llm_provider import LLMClient, LLMUnavailableError
from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.factory import get_market_provider

logger = logging.getLogger("market_ai.backtest_agency")

REPORT_DIR = Path(os.getenv("BACKTEST_REPORT_DIR", "artifacts/backtests"))
COST_PCT = float(os.getenv("BACKTEST_COST_PCT", "0.15"))          # round-trip costs, % of notional
HORIZON_DAYS = int(os.getenv("BACKTEST_HORIZON_DAYS", "20"))       # max holding period, trading days
HOLD_BAND_PCT = float(os.getenv("BACKTEST_HOLD_BAND_PCT", "3.0"))  # HOLD is right if |move| stays below this
MARKET_OPEN, MARKET_CLOSE = time(9, 15), time(15, 30)

AUDITOR_PROMPT = """You are the Chief Auditor of an INDEPENDENT backtesting agency. You do not work for the
trading firm you are auditing and you have no stake in its success. You only see the measured results below,
computed by code from real prices after each call. Your job:
- State plainly whether the firm's calls made or lost money versus simply holding NIFTY 50.
- Say which agents add value and which do not, using the hit rates given. Call out agents near or below 50%.
- Flag statistical weakness: if a sample is small (< 30 graded calls) say the result is not yet reliable.
- Flag calibration problems (confidence vs actual hit rate).
- Give 3-5 concrete recommendations to the firm.
Never invent numbers. Use only the DATA. Write in clear, short English with markdown headings:
## Verdict, ## What worked, ## What failed, ## Agent scorecard, ## Reliability, ## Recommendations."""


def _ist(ts: str) -> datetime:
    d = datetime.fromisoformat(ts)
    return d.astimezone(IST_TIMEZONE) if d.tzinfo else IST_TIMEZONE.localize(d)


def _bar_date(c) -> Any:
    ts = c.timestamp
    return (ts.astimezone(IST_TIMEZONE) if ts.tzinfo else ts).date()


def _sign(x: float) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


_DIRECTION = {
    "STRONG_BUY": 1, "BUY": 1, "BULLISH": 1, "FAVORABLE": 1, "UP": 1,
    "STRONG_SELL": -1, "SELL": -1, "BEARISH": -1, "UNFAVORABLE": -1, "DOWN": -1,
}


_RUNNING = {"on": False}  # one audit at a time (Sentinel and the API share this)


class BacktestAgency:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm or LLMClient()
        self.provider = get_market_provider()
        self._bars: Dict[str, List[Any]] = {}
        self._since: Dict[str, List[Any]] = {}
        self.data_errors: Dict[str, str] = {}

    async def _history(self, symbol: str) -> List[Any]:
        if symbol not in self._bars:
            try:
                self._bars[symbol] = await self.provider.get_history(symbol, "1D", limit=500)
            except Exception as exc:  # noqa: BLE001
                logger.warning("no history for %s: %s", symbol, exc)
                self.data_errors[symbol] = str(exc)[:200]
                self._bars[symbol] = []
        return self._bars[symbol]

    async def _history_since(self, symbol: str, start: datetime) -> Optional[List[Any]]:
        """Full daily history from a start date (multi-year picks). None = data failure (not 'no bars yet')."""
        key = f"{symbol}|{start.date()}"
        if key not in self._since:
            try:
                self._since[key] = await self.provider.get_history(symbol, "1D", start_date=start, limit=100_000)
            except Exception as exc:  # noqa: BLE001
                self.data_errors[symbol] = str(exc)[:200]
                self._since[key] = None
        return self._since[key]

    # ── entry rule (no look-ahead) ───────────────────────────────────────
    @staticmethod
    def _entry(call_time: datetime, quoted: float, bars: List[Any]) -> Tuple[Optional[float], List[Any], str]:
        """Returns (fill price, bars to simulate on, fill rule). Only bars after the call are used."""
        in_session = call_time.weekday() < 5 and MARKET_OPEN <= call_time.time() <= MARKET_CLOSE
        if in_session:
            later = [b for b in bars if _bar_date(b) > call_time.date()]
            return quoted, later, "quoted price during session; exits checked from next session"
        later = [b for b in bars if _bar_date(b) > call_time.date()]
        if not later:
            return None, [], "waiting for next session"
        return later[0].open, later, "next session open (call made outside market hours)"

    # ── trade simulation ─────────────────────────────────────────────────
    def simulate(self, call: Dict[str, Any], bars: List[Any], bench: List[Any]) -> Dict[str, Any]:
        action = call.get("action")
        t0 = _ist(call["recorded_at"])
        fill, path, rule = self._entry(t0, float(call["entry_price"]), bars)
        base = {"decision_id": call.get("decision_id"), "symbol": call["symbol"], "action": action,
                "called_at": call["recorded_at"], "pm_decision": call.get("pm_decision"),
                "confidence": call.get("confidence"), "fill_rule": rule, "entry_fill": fill}
        if fill is None:
            return {**base, "status": "PENDING", "note": "no trading session after the call yet"}
        path = path[:HORIZON_DAYS]
        if not path:
            return {**base, "status": "PENDING", "note": "no completed bars after the call yet"}

        if action == "HOLD":
            last = path[-1].close
            move = (last / fill - 1) * 100
            complete = len(path) >= HORIZON_DAYS
            return {**base, "status": "GRADED" if complete else "OPEN", "bars": len(path),
                    "move_pct": round(move, 2), "hold_correct": abs(move) < HOLD_BAND_PCT,
                    "note": f"HOLD is judged right if the stock moved less than ±{HOLD_BAND_PCT}% over {HORIZON_DAYS} sessions"}

        sign = 1 if action == "BUY" else -1
        stop, t1 = call.get("stop_loss"), call.get("target_1")
        exit_px, reason, mae, mfe, n = None, None, 0.0, 0.0, 0
        for b in path:
            n += 1
            adverse = (b.low if sign > 0 else b.high)
            favour = (b.high if sign > 0 else b.low)
            mae = min(mae, sign * (adverse / fill - 1) * 100)
            mfe = max(mfe, sign * (favour / fill - 1) * 100)
            hit_stop = stop is not None and ((sign > 0 and b.low <= stop) or (sign < 0 and b.high >= stop))
            hit_t1 = t1 is not None and ((sign > 0 and b.high >= t1) or (sign < 0 and b.low <= t1))
            if hit_stop:  # conservative: stop first if both touched
                gap = (sign > 0 and b.open < stop) or (sign < 0 and b.open > stop)
                exit_px, reason = (b.open if gap else stop), "STOP"
                break
            if hit_t1:
                gap = (sign > 0 and b.open > t1) or (sign < 0 and b.open < t1)
                exit_px, reason = (b.open if gap else t1), "TARGET_1"
                break
        complete = exit_px is not None or len(path) >= HORIZON_DAYS
        if exit_px is None:
            exit_px, reason = path[-1].close, ("TIME_EXIT" if complete else "MARK_TO_MARKET")
        gross = sign * (exit_px / fill - 1) * 100
        net = gross - COST_PCT
        risk = abs(fill - stop) / fill * 100 if stop else None
        # benchmark: NIFTY over the same sessions
        d0, d1 = _bar_date(path[0]), _bar_date(path[n - 1])
        bw = [b for b in bench if d0 <= _bar_date(b) <= d1]
        prev = [b for b in bench if _bar_date(b) < d0]
        nifty = ((bw[-1].close / prev[-1].close - 1) * 100) if bw and prev else None
        return {**base, "status": "GRADED" if complete else "OPEN", "bars": n, "exit_reason": reason,
                "exit_price": round(exit_px, 2), "gross_return_pct": round(gross, 2), "net_return_pct": round(net, 2),
                "r_multiple": round(net / risk, 2) if risk else None, "mae_pct": round(mae, 2), "mfe_pct": round(mfe, 2),
                "nifty_same_period_pct": round(nifty, 2) if nifty is not None else None,
                "alpha_pct": round(net - sign * nifty, 2) if nifty is not None else None, "win": net > 0}

    # ── agent views ──────────────────────────────────────────────────────
    def score_views(self, calls: List[Dict[str, Any]], bars_by_sym: Dict[str, List[Any]]) -> Dict[str, Any]:
        out: Dict[str, Dict[str, Any]] = {}
        for c in calls:
            views = c.get("views") or {}
            bars = bars_by_sym.get(c["symbol"]) or []
            t0 = _ist(c["recorded_at"])
            after = [b for b in bars if _bar_date(b) > t0.date()]
            before = [b for b in bars if _bar_date(b) <= t0.date()]
            if not before:
                continue
            ref = before[-1].close
            for agent, view in views.items():
                d = _DIRECTION.get(str(view).upper())
                if d is None:
                    continue
                s = out.setdefault(agent, {"views": 0, "5d": [0, 0], "20d": [0, 0], "neutral_or_hold": 0})
                s["views"] += 1
                for key, h in (("5d", 5), ("20d", 20)):
                    if len(after) >= h:
                        ret = after[h - 1].close / ref - 1
                        s[key][1] += 1
                        s[key][0] += int(_sign(ret) == d)
        for agent, s in out.items():
            for key in ("5d", "20d"):
                hits, n = s[key]
                s[key] = {"graded": n, "hit_rate_pct": round(hits / n * 100, 1) if n else None}
        return out

    # ── ML prediction registry ───────────────────────────────────────────
    async def score_predictions(self) -> Dict[str, Any]:
        """Grade the signal model's logged calls: did the stock beat its benchmark over the horizon,
        measured from the close of the signal day (the features used that close)."""
        from packages.market_data.universe import MARKETS
        path = Path("artifacts/predictions/log.jsonl")
        if not path.exists():
            return {}
        preds = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                preds.append(json.loads(line))
            except ValueError:
                continue
        seen, uniq = set(), []
        for p in preds:  # one per symbol/horizon/signal day (the dashboard re-requests them)
            key = (p["symbol"], p["horizon"], p["as_of"])
            if key not in seen:
                seen.add(key)
                uniq.append(p)
        res: Dict[str, Dict[str, Any]] = {}
        for p in uniq:
            h = {"1D": 1, "5D": 5, "20D": 20}.get(p["horizon"], 5)
            r = res.setdefault(f"{p.get('market', 'IN')} {p['horizon']}", {"signals": 0, "graded": 0, "hits": 0, "no_edge_or_neutral": 0})
            r["signals"] += 1
            d = {"OUTPERFORM": 1, "UNDERPERFORM": -1}.get(p["direction"], 0)
            if d == 0:
                r["no_edge_or_neutral"] += 1
                continue
            bars = await self._history(p["symbol"])
            bench = await self._history(MARKETS[p.get("market", "IN")]["benchmark"])
            day = datetime.fromisoformat(p["as_of"]).date() if "T" in p["as_of"] else datetime.strptime(p["as_of"], "%Y-%m-%d").date()
            sb = [b for b in bars if _bar_date(b) <= day]
            sa = [b for b in bars if _bar_date(b) > day]
            bb = [b for b in bench if _bar_date(b) <= day]
            ba = [b for b in bench if _bar_date(b) > day]
            if sb and bb and len(sa) >= h and len(ba) >= h:
                excess = (sa[h - 1].close / sb[-1].close) - (ba[h - 1].close / bb[-1].close)
                r["graded"] += 1
                r["hits"] += int(_sign(excess) == d)
        for r in res.values():
            r["hit_rate_pct"] = round(r["hits"] / r["graded"] * 100, 1) if r["graded"] else None
        return res

    # ── full audit ───────────────────────────────────────────────────────
    async def run(self) -> Dict[str, Any]:
        if _RUNNING["on"]:
            raise RuntimeError("An audit is already running")
        _RUNNING["on"] = True
        try:
            return await self._run()
        finally:
            _RUNNING["on"] = False

    async def _run(self) -> Dict[str, Any]:
        started = datetime.now(IST_TIMEZONE)
        calls = [c for c in get_firm_memory().all_decisions() if c.get("entry_price") and c.get("recorded_at")]
        unknown_mode = [c for c in calls if not c.get("data_mode")]
        calls = [c for c in calls if c.get("data_mode") == "LIVE" or (os.getenv("DATA_PROVIDER") == "simulated" and c.get("data_mode"))]
        bench = await self._history("NIFTY 50")
        bars_by_sym = {s: await self._history(s) for s in {c["symbol"] for c in calls}}
        trades = [self.simulate(c, bars_by_sym[c["symbol"]], bench) for c in calls]

        def stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
            rs = [r["net_return_pct"] for r in rows]
            wins = [x for x in rs if x > 0]
            losses = [-x for x in rs if x <= 0]
            alpha = [r["alpha_pct"] for r in rows if r.get("alpha_pct") is not None]
            rm = [r["r_multiple"] for r in rows if r.get("r_multiple") is not None]
            cum = 0.0
            peak = dd = 0.0
            for x in rs:
                cum += x
                peak = max(peak, cum)
                dd = min(dd, cum - peak)
            sd = math.sqrt(sum((x - sum(rs) / len(rs)) ** 2 for x in rs) / (len(rs) - 1)) if len(rs) > 1 else None
            return {
                "trades": len(rs),
                "win_rate_pct": round(len(wins) / len(rs) * 100, 1) if rs else None,
                "avg_net_return_pct": round(sum(rs) / len(rs), 2) if rs else None,
                "total_net_return_pct": round(sum(rs), 2) if rs else None,
                "avg_alpha_vs_nifty_pct": round(sum(alpha) / len(alpha), 2) if alpha else None,
                "profit_factor": round(sum(wins) / sum(losses), 2) if losses and sum(losses) > 0 else None,
                "avg_r_multiple": round(sum(rm) / len(rm), 2) if rm else None,
                "max_drawdown_pct_sum": round(dd, 2),
                "per_trade_sharpe": round((sum(rs) / len(rs)) / sd, 2) if sd else None,
                "exit_reasons": {k: sum(1 for r in rows if r.get("exit_reason") == k) for k in ("TARGET_1", "STOP", "TIME_EXIT")},
            }

        directional = [t for t in trades if t["action"] in ("BUY", "SELL")]
        graded = [t for t in directional if t["status"] == "GRADED"]
        approved = [t for t in graded if t.get("pm_decision") == "APPROVE"]
        holds = [t for t in trades if t["action"] == "HOLD" and t["status"] == "GRADED"]
        calib = {}
        for lo, hi in ((0, 0.4), (0.4, 0.55), (0.55, 0.7), (0.7, 1.01)):
            bucket = [t for t in graded if t.get("confidence") is not None and lo <= float(t["confidence"]) < hi]
            if bucket:
                calib[f"{lo:.2f}-{min(hi, 1):.2f}"] = {"trades": len(bucket),
                                                        "win_rate_pct": round(sum(t["win"] for t in bucket) / len(bucket) * 100, 1)}
        metrics = {
            "all_directional_calls": stats(graded),
            "pm_approved_only": stats(approved),
            "open_positions_mark_to_market": stats([t for t in directional if t["status"] == "OPEN"]),
            "hold_calls": {"graded": len(holds),
                           "correct_pct": round(sum(t["hold_correct"] for t in holds) / len(holds) * 100, 1) if holds else None},
            "calibration": calib,
        }
        report = {
            "agency": "Independent Backtest Agency",
            "generated_at": started.isoformat(),
            "method": {"horizon_sessions": HORIZON_DAYS, "round_trip_cost_pct": COST_PCT, "hold_band_pct": HOLD_BAND_PCT,
                       "fills": "next-session open for calls outside market hours; stop assumed before target on the same bar; gaps fill at open",
                       "look_ahead": "only bars dated after the call are used", "data": self.provider.provider_name},
            "counts": {"excluded_no_data_provenance": len(unknown_mode), "calls_recorded": len(calls), "directional": len(directional), "graded": len(graded),
                       "open": sum(t["status"] == "OPEN" for t in directional),
                       "pending": sum(t["status"] == "PENDING" for t in trades),
                       "hold": sum(t["action"] == "HOLD" for t in trades)},
            "metrics": metrics,
            "agent_scorecard": self.score_views(calls, bars_by_sym),
            "ml_predictions": await self.score_predictions(),
            "trades": trades,
            "paper_fund": await self._paper_fund(),
            "multibagger_picks": await self._multibagger(bench),
        }
        report["auditor_opinion"] = await self._opinion(report)
        report["markdown"] = self._markdown(report)
        self._save(report)
        return report

    async def _multibagger(self, bench: List[Any]) -> Dict[str, Any]:
        """Grade every Multibagger Agency pick from the next session's open after the pick:
        multiple so far and return vs NIFTY over the SAME sessions (open to the stock's last close).
        Picks whose data vanished (delisted / suspended) are graded at the last known price, or as a total loss
        if there was none, instead of staying 'pending' (no survivorship bias). Each symbol counts once per verdict."""
        try:
            from agents.multibagger.agency import load_picks
            picks = load_picks()
        except Exception as exc:  # noqa: BLE001
            return {"unavailable": str(exc)}
        now = datetime.now(IST_TIMEZONE)
        rows, lens = [], {}
        for pk in picks:
            t0 = _ist(pk["picked_at"])
            from packages.market_data.universe import MARKETS, market_of
            bench_name = MARKETS[pk.get("market") or market_of(pk["symbol"])]["benchmark"]
            bars = await self._history_since(pk["symbol"], t0 - timedelta(days=7))
            nb_all = await self._history_since(bench_name, t0 - timedelta(days=7))
            age_days = (now - t0).days
            after = [b for b in (bars or []) if _bar_date(b) > t0.date()]
            if not after:
                if age_days <= 7:
                    rows.append({**pk, "status": "PENDING", "note": "no session completed since the pick"})
                elif bars is None and age_days <= 30:
                    rows.append({**pk, "status": "DATA_UNAVAILABLE", "note": self.data_errors.get(pk["symbol"], "")})
                elif bars is None:
                    # Yahoo dropped the ticker (typical after delisting): count it as a total loss, never ignore it
                    rows.append({**pk, "status": "NO_TRADING_ASSUMED_LOSS", "return_pct": -100.0,
                                 "note": f"no data for {age_days} days after the pick (likely delisted): graded as -100%"})
                else:
                    before = [b for b in bars if _bar_date(b) <= t0.date()]
                    last = before[-1].close if before else None
                    rows.append({**pk, "status": "NO_TRADING_ASSUMED_LOSS",
                                 "return_pct": round((last / pk["price_at_pick"] - 1) * 100, 1) if last else -100.0,
                                 "note": "no trading after the pick (suspended/delisted): graded at last known price or -100%"})
                continue
            gap = (_bar_date(after[0]) - t0.date()).days
            if gap > 7:
                rows.append({**pk, "status": "DATA_GAP", "note": f"first bar {gap} days after the pick"})
                continue
            entry, last = after[0].open, after[-1].close
            ret = (last / entry - 1) * 100
            nb = [b for b in (nb_all or []) if _bar_date(after[0]) <= _bar_date(b) <= _bar_date(after[-1])]
            nifty = (nb[-1].close / nb[0].open - 1) * 100 if nb else None
            days = (_bar_date(after[-1]) - _bar_date(after[0])).days
            stale = (now.date() - _bar_date(after[-1])).days > 10
            rows.append({**pk, "status": "STOPPED_TRADING" if stale else "TRACKING", "entry_next_open": round(entry, 2),
                         "last": round(last, 2), "multiple_so_far": round(last / entry, 2), "return_pct": round(ret, 1),
                         "days": days, "nifty_pct": round(nifty, 1) if nifty is not None else None,
                         "alpha_pct": round(ret - nifty, 1) if nifty is not None else None})
        # one row per (symbol, verdict): the first pick
        first: Dict[Any, Dict[str, Any]] = {}
        for r in rows:
            first.setdefault((r["symbol"], r.get("verdict")), r)
        # assumed losses are compared with NIFTY from the pick date to today, so they count against hit rates
        from packages.market_data.universe import MARKETS as _M, market_of as _mo
        for r in first.values():
            nifty_all = None
            if r["status"] == "NO_TRADING_ASSUMED_LOSS":
                nifty_all = await self._history_since(_M[r.get("market") or _mo(r["symbol"])]["benchmark"],
                                                      now - timedelta(days=4000))
            if r["status"] == "NO_TRADING_ASSUMED_LOSS" and nifty_all:
                d0 = _ist(r["picked_at"]).date()
                nb = [b for b in nifty_all if _bar_date(b) > d0]
                if nb:
                    r["nifty_pct"] = round((nb[-1].close / nb[0].open - 1) * 100, 1)
                    r["alpha_pct"] = round(r["return_pct"] - r["nifty_pct"], 1)
                    r["days"] = (now.date() - d0).days
        graded = [r for r in first.values() if r["status"] in ("TRACKING", "STOPPED_TRADING", "NO_TRADING_ASSUMED_LOSS")]
        for r in graded:
            if r.get("alpha_pct") is None or (r.get("days") or 0) < 30:
                continue
            for agent, v in (r.get("views") or {}).items():
                if v in ("YES", "STRONG_YES"):
                    s_ = lens.setdefault(agent, [0, 0])
                    s_[1] += 1
                    s_[0] += int(r["alpha_pct"] > 0)
        groups = {}
        for verdict in ("STARTER_POSITION", "WATCHLIST", "AVOID"):
            g = [r for r in graded if r.get("verdict") == verdict]
            if g:
                with_b = [r for r in g if r.get("alpha_pct") is not None]
                groups[verdict] = {"stocks": len(g), "avg_return_pct": round(sum(r["return_pct"] for r in g) / len(g), 1),
                                   "beat_nifty_pct": round(sum(r["alpha_pct"] > 0 for r in with_b) / len(with_b) * 100, 1) if with_b else None,
                                   "assumed_losses": sum(r["status"] == "NO_TRADING_ASSUMED_LOSS" for r in g),
                                   "data_unavailable": sum(1 for r in first.values() if r.get("verdict") == verdict
                                                           and r["status"] in ("DATA_UNAVAILABLE", "DATA_GAP")),
                                   "best": max(g, key=lambda r: r["return_pct"])["symbol"]}
        return {"picks": rows, "by_verdict": groups,
                "lens_yes_beat_nifty": {a: {"graded": n, "hit_rate_pct": round(h / n * 100, 1)} for a, (h, n) in lens.items()},
                "note": "Multibagger theses need 3-10 years; early numbers show direction only. AVOID picks are the control group. "
                        "Each stock counts once per verdict; delisted/suspended picks are graded as losses, not dropped."}

    async def _paper_fund(self) -> Dict[str, Any]:
        """The autonomous paper fund's actual book, marked to live prices (sanity check vs the simulation)."""
        try:
            from services.paper_trading.registry import get_account
            acc = get_account("public")
            quotes = {}
            for s in acc.positions:
                try:
                    quotes[s] = (await self.provider.get_quote(s)).last_price
                except Exception as exc:  # noqa: BLE001 — flagged below as a stale price, not hidden
                    logger.warning("paper fund: no live price for %s: %s", s, exc)
            p = acc.get_portfolio_summary(quotes)
            sells = [t for t in acc.trade_history if t.get("action") == "SELL" and t.get("pnl") is not None]
            return {k: p[k] for k in ("initial_capital", "total_portfolio_value", "realized_pnl", "unrealized_pnl",
                                       "total_pnl_pct", "open_positions_count", "total_fees_paid",
                                       "stale_price_symbols", "valuation_complete")} | {
                "orders": len(acc.trade_history), "closed_trades": len(sells),
                "closed_win_rate_pct": round(sum(t["pnl"] > 0 for t in sells) / len(sells) * 100, 1) if sells else None}
        except Exception as exc:  # noqa: BLE001
            return {"unavailable": str(exc)}

    async def _opinion(self, report: Dict[str, Any]) -> str:
        data = {k: report[k] for k in ("method", "counts", "metrics", "agent_scorecard", "ml_predictions", "paper_fund")}
        mb = report.get("multibagger_picks") or {}
        data["multibagger"] = {k: mb.get(k) for k in ("by_verdict", "lens_yes_beat_nifty")}
        if report["counts"]["graded"] == 0 and not (report.get("multibagger_picks") or {}).get("by_verdict") and not any(
                (s.get("5d") or {}).get("graded") for s in report["agent_scorecard"].values()):
            return ("Not enough history yet: no call has a completed trading session after it. "
                    "The agency will grade calls automatically as sessions complete.")
        try:
            return await self.llm.generate(AUDITOR_PROMPT, "DATA (JSON):\n" + json.dumps(data, default=str)[:20000],
                                           temperature=0.2, agent="Backtest Chief Auditor", deep=True)
        except Exception as exc:  # noqa: BLE001 — the numbers stand without the narrative
            return f"(Auditor narrative unavailable: {type(exc).__name__}: {exc}. All numbers above are computed independently of the LLM.)"

    @staticmethod
    def _markdown(r: Dict[str, Any]) -> str:
        m, c = r["metrics"], r["counts"]
        a, p = m["all_directional_calls"], m["pm_approved_only"]

        def v(x):
            return "—" if x is None else x
        lines = [
            f"# Independent Backtest Report — {r['generated_at'][:16].replace('T', ' ')} IST",
            "",
            f"Calls recorded: **{c['calls_recorded']}** · directional: {c['directional']} · graded: **{c['graded']}** · "
            f"open: {c['open']} · pending: {c['pending']} · HOLD: {c['hold']}",
            "",
            "## Results (graded BUY/SELL calls, after costs)",
            "| Metric | All calls | PM-approved only |",
            "|---|---|---|",
        ]
        for label, key in (("Trades", "trades"), ("Win rate %", "win_rate_pct"), ("Avg net return %", "avg_net_return_pct"),
                           ("Total net return %", "total_net_return_pct"), ("Avg alpha vs NIFTY %", "avg_alpha_vs_nifty_pct"),
                           ("Profit factor", "profit_factor"), ("Avg R multiple", "avg_r_multiple"),
                           ("Per-trade Sharpe", "per_trade_sharpe"), ("Max drawdown (sum of %)", "max_drawdown_pct_sum")):
            lines.append(f"| {label} | {v(a.get(key))} | {v(p.get(key))} |")
        lines += ["", f"HOLD calls graded: {m['hold_calls']['graded']} · correct: {v(m['hold_calls']['correct_pct'])}%", "",
                  "## Agent scorecard (direction hit rate)", "| Agent | Views | 5-day hit % (n) | 20-day hit % (n) |", "|---|---|---|---|"]
        for agent, s in r["agent_scorecard"].items():
            lines.append(f"| {agent} | {s['views']} | {v(s['5d']['hit_rate_pct'])} ({s['5d']['graded']}) | "
                         f"{v(s['20d']['hit_rate_pct'])} ({s['20d']['graded']}) |")
        if isinstance(r["ml_predictions"], dict) and r["ml_predictions"] and "unavailable" not in r["ml_predictions"]:
            lines += ["", "## Signal model (beat-the-benchmark calls)", "| Market & horizon | Signals | Graded | Hit % |", "|---|---|---|---|"]
            for h, s in r["ml_predictions"].items():
                lines.append(f"| {h} | {s['signals']} | {s['graded']} | {v(s['hit_rate_pct'])} |")
        if m["calibration"]:
            lines += ["", "## Calibration (trader confidence vs actual win rate)"]
            lines += [f"- confidence {k}: {x['win_rate_pct']}% wins over {x['trades']} trades" for k, x in m["calibration"].items()]
        pf = r.get("paper_fund") or {}
        if "unavailable" not in pf and pf:
            lines += ["", "## Autonomous paper fund (actual book)" + (
                "" if pf.get("valuation_complete", True) else f" — ⚠ valued at cost (no live price): {', '.join(pf['stale_price_symbols'])}"),
                      f"Value ₹{pf['total_portfolio_value']:,} from ₹{pf['initial_capital']:,} ({pf['total_pnl_pct']}%) · "
                      f"realized ₹{pf['realized_pnl']:,} · unrealized ₹{pf['unrealized_pnl']:,} · orders {pf['orders']} · "
                      f"closed {pf['closed_trades']} (win {v(pf['closed_win_rate_pct'])}%) · open {pf['open_positions_count']}"]
        mb = r.get("multibagger_picks") or {}
        if mb.get("picks"):
            lines += ["", "## Multibagger Agency picks", "| Picked | Symbol | Verdict | Exp. multiple | Return % | vs NIFTY % | Days |",
                      "|---|---|---|---|---|---|---|"]
            lines += [f"| {x['picked_at'][:10]} | {x['symbol']} | {x['verdict']} | {v(x.get('expected_multiple'))}"
                      f"{'x' if x.get('expected_multiple') is not None else ''} | "
                      f"{v(x.get('return_pct'))} | {v(x.get('alpha_pct'))} | {v(x.get('days'))} |" for x in mb["picks"]]
        lines += ["", "## Chief Auditor's opinion", r["auditor_opinion"], "", "## Method",
                  *[f"- {k}: {val}" for k, val in r["method"].items()], "",
                  "## Every call", "| Called | Symbol | Action | PM | Status | Fill | Exit | Net % | Alpha % |", "|---|---|---|---|---|---|---|---|---|"]
        for t in r["trades"]:
            lines.append(f"| {t['called_at'][:16].replace('T', ' ')} | {t['symbol']} | {t['action']} | {v(t.get('pm_decision'))} | "
                         f"{t['status']} | {v(t.get('entry_fill'))} | {v(t.get('exit_reason'))} | "
                         f"{v(t.get('net_return_pct', t.get('move_pct')))} | {v(t.get('alpha_pct'))} |")
        lines += ["", "_Paper-trading research. Not investment advice._"]
        return "\n".join(lines)

    @staticmethod
    def _save(report: Dict[str, Any]) -> None:
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(IST_TIMEZONE).strftime("%Y%m%d_%H%M%S")

        def atomic(path: Path, text: str) -> None:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
        body = json.dumps(report, indent=2, default=str)
        atomic(REPORT_DIR / f"backtest_report_{stamp}.json", body)
        atomic(REPORT_DIR / f"backtest_report_{stamp}.md", report["markdown"])
        atomic(REPORT_DIR / "latest.json", body)


def latest_report() -> Optional[Dict[str, Any]]:
    p = REPORT_DIR / "latest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def list_reports() -> List[str]:
    return sorted((p.name for p in REPORT_DIR.glob("backtest_report_*.md")), reverse=True) if REPORT_DIR.exists() else []
