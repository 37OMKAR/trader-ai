"""
Market AI — Hermes Sentinel: the always-on mode.

When switched on, Sentinel runs inside the API process and, on its own schedule:
  * once per trading day: refreshes the firm's house view and grades past calls (learning loop)
  * every N minutes during NSE market hours: runs the full LongCat committee on each
    watchlist symbol, one after another, and keeps the live discussion
  * sends a Telegram message for every BUY/SELL the Portfolio Manager approves (if Telegram is set)
  * optionally books approved trades in the PAPER account (off by default)

Settings persist in artifacts/memory/sentinel.json so it resumes after a restart.
Token use: one committee run is ~15 LongCat calls. Keep the watchlist short.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from packages.market_calendar.calendar import IST_TIMEZONE, IndianMarketCalendar

logger = logging.getLogger("market_ai.sentinel")

DEFAULTS: Dict[str, Any] = {
    "enabled": False,
    "watchlist": ["RELIANCE", "HDFCBANK", "INFY"],
    "interval_minutes": 120,
    "market_hours_only": True,
    "auto_paper_trade": False,
    "telegram_alerts": True,
    "web_research": False,
    "daily_backtest_audit": True,
    "max_holding_days": 20,
    # "scan": every cycle the whole-market scanner (large + mid + small caps) picks the committee's stocks;
    # "watchlist": the committee reviews the fixed watchlist instead.
    "universe_mode": "watchlist",
    "scan_per_bucket": 1,
    "day_trading": False,          # intraday desk (rule-based, no LLM tokens), squares off before the close
    "weekend_multibagger": True,   # Saturday: India multibagger desk, Sunday: US (uses the idle token allowance)
    "parallel_committees": 3,      # committees debating different stocks at the same time
    "day_max_entries_per_stock": 1000,  # intraday re-entries allowed per stock per day (each needs a new signal)
    "day_include_small_caps": True,     # intraday universe also covers the most liquid small caps
    "day_ai_gate": True,                # LongCat Flash risk officer can veto each intraday signal
    "daily_multibagger": True,          # multibagger desk after each market's close on trading days
    "offhours_research": False,         # off by default: when no market is open the committees rest (saves tokens)
    "offhours_interval_minutes": 30,
    "day_force_all_desks": False,
}
PAPER_USER = "public"
CASES_DIR = Path(os.getenv("CASES_DIR", "artifacts/committee"))
REPORTS_DIR = Path(os.getenv("REPORTS_DIR", "artifacts/reports"))
TRANSCRIPTS_DIR = Path(os.getenv("TRANSCRIPTS_DIR", "artifacts/transcripts"))
LOG_PATH = Path(os.getenv("SENTINEL_LOG_PATH", "artifacts/memory/sentinel_log.jsonl"))


def _case_markdown(r: Dict[str, Any], summary: Dict[str, Any], chat: List[Dict[str, Any]]) -> str:
    t, pm = r.get("trade_proposal") or {}, r.get("portfolio_decision") or {}
    cur = "$" if str(r.get("symbol", "")).endswith(".US") else "₹"
    L = [f"# Committee — {str(r.get('symbol', '')).replace('.US', '')} ({r.get('company_name', '')}) — {str(summary.get('started_at', ''))[:16].replace('T', ' ')}",
         "", f"Decision `{r.get('decision_id')}` · **{t.get('action')}** · portfolio manager **{pm.get('decision')}**"
         f"{' · order ' + str(summary.get('paper')) if summary.get('paper') else ''}", "",
         f"- Entry {cur}{t.get('entry_price')} · stop {t.get('stop_loss')} · target {t.get('target_1')} / {t.get('target_2')} · confidence {t.get('confidence')}",
         f"- Live price at the start: {cur}{(r.get('quote') or {}).get('last_price')} · regime {(r.get('market_regime') or {}).get('regime')}", "",
         "## The discussion", ""]
    for e in chat:
        msg = str(e.get("message", "")).replace("\n", "\n  ")
        L.append(f"- `{str(e.get('time', ''))[11:19]}` **{e.get('agent', '?')}**: {msg}")
    L += ["", "## Trader's rationale", "", str(t.get("rationale") or "—"), "",
          "## Portfolio manager's memo", "", str(pm.get("executive_memo") or "—"), ""]
    if r.get("hermes_executive_briefing"):
        L += ["## Hermes briefing", "", str(r["hermes_executive_briefing"]), ""]
    return "\n".join(L)


def _save_case(r: Dict[str, Any], summary: Dict[str, Any], chat: Optional[List[Dict[str, Any]]] = None) -> None:
    """Keep the committee's complete reasoning for a decision, so every trade can be audited later."""
    try:
        CASES_DIR.mkdir(parents=True, exist_ok=True)
        case = {"summary": summary, **{k: r.get(k) for k in (
            "decision_id", "symbol", "company_name", "timestamp", "quote", "market_regime", "news", "web_research",
            "analyst_reports", "debate", "trade_proposal", "risk_committee", "risk_evaluation", "portfolio_decision",
            "hermes_executive_briefing", "past_reflections")}}
        case["brain"] = {k: v for k, v in (r.get("brain") or {}).items() if k != "agents"}
        tmp = CASES_DIR / f"{r['decision_id']}.json.tmp"
        tmp.write_text(json.dumps(case, default=str, indent=1), encoding="utf-8")
        tmp.replace(CASES_DIR / f"{r['decision_id']}.json")
        md_dir = CASES_DIR / "md" / str(summary.get("started_at", ""))[:10]
        md_dir.mkdir(parents=True, exist_ok=True)
        (md_dir / f"{str(r.get('symbol', '')).replace('.US', '-US').replace('&', 'and')}-{r['decision_id']}.md").write_text(
            _case_markdown(r, summary, chat or []), encoding="utf-8")
    except Exception:  # noqa: BLE001 — never block trading on an archive write
        logger.exception("could not save committee case")
PAPER_USERS = {"IN": "public", "US": "public_us"}


def _market_open(market: str, now: datetime) -> bool:
    from packages.market_calendar.us_calendar import calendar_for
    st, _ = calendar_for(market).get_session_status(now)
    return st.value in ("OPEN", "SPECIAL_SESSION")


def _mkt(sym: str) -> str:
    from packages.market_data.universe import market_of
    return market_of(sym)


class Sentinel:
    def __init__(self, hermes, company_brain, broadcast: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
                 path: Optional[str] = None):
        self.hermes = hermes
        self.brain = company_brain
        self.broadcast = broadcast
        self.path = Path(path or os.getenv("SENTINEL_PATH", "artifacts/memory/sentinel.json"))
        self.calendar = IndianMarketCalendar()
        self.config: Dict[str, Any] = dict(DEFAULTS)
        self.state: Dict[str, Any] = {"last_cycle_at": None, "last_daily_at": None, "last_audit_at": None, "activity": "idle",
                                      "current_symbol": None, "runs": [], "log": []}
        self._task: Optional[asyncio.Task] = None
        self._fast: Optional[asyncio.Task] = None
        self._mb_task: Optional[asyncio.Task] = None
        self._exit_task: Optional[asyncio.Task] = None
        self._lab_task: Optional[asyncio.Task] = None
        self._load_log()
        self._wake = asyncio.Event()
        self._load()

    # ── persistence ──────────────────────────────────────────────────────
    def _load_log(self) -> None:
        try:
            if LOG_PATH.exists():
                lines = LOG_PATH.read_text(encoding="utf-8").splitlines()[-2000:]
                self.state["log"] = [json.loads(x) for x in lines if x.strip()]
                if LOG_PATH.stat().st_size > 20_000_000:  # keep the file bounded
                    LOG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
            else:
                LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            self._backfill_transcripts()
        except (OSError, ValueError):
            logger.warning("sentinel log unreadable; starting a fresh transcript")

    def _backfill_transcripts(self) -> None:
        """Write a floor transcript for any day in the saved log that has none yet."""
        days: Dict[str, List[Dict[str, Any]]] = {}
        for ev in self.state["log"]:
            if ev.get("kind") != "thinking" and ev.get("time"):
                days.setdefault(str(ev["time"])[:10], []).append(ev)
        TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
        for day, evs in days.items():
            f = TRANSCRIPTS_DIR / f"{day}-floor.md"
            if f.exists():
                continue
            lines = [f"# Trading floor transcript — {day}", "", "_Everything the firm's agents said, in order. Paper trading._", ""]
            for ev in evs:
                sym = f" · {str(ev['symbol']).replace('.US', '')}" if ev.get("symbol") else ""
                msg = str(ev.get("message", "")).replace("\n", "\n  ")
                lines.append(f"- `{str(ev['time'])[11:19]}` **{ev.get('agent', '?')}**{sym}: {msg}")
            f.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _load(self) -> None:
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                self.config.update(saved.get("config", {}))
                for k in ("last_cycle_at", "last_daily_at", "last_audit_at", "last_audit_attempt", "runs", "reviewed",
                          "weekend_mb", "eod_review", "hourly_report", "morning", "plans"):
                    if k in saved.get("state", {}):
                        self.state[k] = saved["state"][k]
            except (ValueError, OSError):
                logger.warning("sentinel settings unreadable; using defaults")

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"config": self.config,
                "state": {k: self.state.get(k) for k in ("last_cycle_at", "last_daily_at", "last_audit_at", "last_audit_attempt", "runs", "reviewed",
                                                 "weekend_mb", "eod_review", "hourly_report", "morning", "plans")}}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        tmp.replace(self.path)

    # ── control ──────────────────────────────────────────────────────────
    def start_background(self) -> None:
        loop = asyncio.get_running_loop()
        if self._task is None or self._task.done() or self._task.get_loop() is not loop:
            self._wake = asyncio.Event()
            self._task = asyncio.create_task(self._loop())
        if self._fast is None or self._fast.done() or self._fast.get_loop() is not loop:
            self._fast = asyncio.create_task(self._fast_loop())

    async def stop_background(self) -> None:
        if self._fast:
            self._fast.cancel()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def update_config(self, changes: Dict[str, Any]) -> Dict[str, Any]:
        for k, v in changes.items():
            if k not in DEFAULTS or v is None:
                continue
            if k == "watchlist":
                v = [s.strip().upper() for s in (v if isinstance(v, list) else str(v).split(",")) if s.strip()][:10]
            if k == "interval_minutes":
                try:
                    v = int(v)
                    v = 0 if v <= 0 else max(5, min(v, 24 * 60))  # 0 = continuous: next cycle starts as soon as one ends
                except (TypeError, ValueError):
                    raise ValueError("interval_minutes must be a whole number")
            if k == "universe_mode" and v not in ("scan", "watchlist"):
                raise ValueError("universe_mode must be 'scan' or 'watchlist'")
            if k == "day_max_entries_per_stock":
                try:
                    v = max(1, min(int(v), 1000))
                except (TypeError, ValueError):
                    raise ValueError("day_max_entries_per_stock must be a whole number")
            if k == "parallel_committees":
                try:
                    v = max(1, min(int(v), 20))
                except (TypeError, ValueError):
                    raise ValueError("parallel_committees must be a whole number")
            if k == "scan_per_bucket":
                try:
                    v = max(1, min(int(v), 20))
                except (TypeError, ValueError):
                    raise ValueError("scan_per_bucket must be a whole number")
            if k == "max_holding_days":
                try:
                    v = max(1, min(int(v), 120))
                except (TypeError, ValueError):
                    raise ValueError("max_holding_days must be a whole number")
            self.config[k] = v
        self._save()
        self._wake.set()
        return self.status()

    def run_now(self) -> None:
        self.state["force"] = True
        self._wake.set()

    def status(self) -> Dict[str, Any]:
        now = datetime.now(IST_TIMEZONE)
        st, session = self.calendar.get_session_status(now)
        next_at = None
        if self.state["last_cycle_at"]:
            next_at = (datetime.fromisoformat(self.state["last_cycle_at"])
                       + timedelta(minutes=self.config["interval_minutes"])).isoformat()
        return {"config": self.config, "activity": self.state["activity"],
                "current_symbol": self.state["current_symbol"], "market_session": session,
                "market_open": st.value in ("OPEN", "SPECIAL_SESSION"),
                "last_cycle_at": self.state["last_cycle_at"], "next_cycle_at": next_at,
                "last_daily_at": self.state["last_daily_at"], "last_audit_at": self.state.get("last_audit_at"),
                "runs": self.state["runs"][-20:][::-1], "log": self.state["log"][-150:],
                "multibagger_running": self.state.get("mb_running"),
                "token_budget": __import__("agents.token_budget", fromlist=["status"]).status()}

    # ── internals ────────────────────────────────────────────────────────
    async def _log(self, ev: Dict[str, Any]) -> None:
        ev = {k: v for k, v in ev.items() if k != "data"}
        ev.setdefault("time", datetime.now(IST_TIMEZONE).isoformat())
        try:  # the transcript survives restarts
            with open(LOG_PATH, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(ev, default=str) + "\n")
            if ev.get("kind") != "thinking":  # human-readable daily record of the floor
                TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
                day_md = TRANSCRIPTS_DIR / f"{str(ev['time'])[:10]}-floor.md"
                new = not day_md.exists()
                with open(day_md, "a", encoding="utf-8") as fh:
                    if new:
                        fh.write(f"# Trading floor transcript — {str(ev['time'])[:10]}\n\n_Everything the firm's agents said, in order. Paper trading._\n\n")
                    sym = f" · {str(ev['symbol']).replace('.US', '')}" if ev.get("symbol") else ""
                    msg = str(ev.get("message", "")).replace("\n", "\n  ")
                    fh.write(f"- `{str(ev['time'])[11:19]}` **{ev.get('agent', '?')}**{sym}{' (error)' if ev.get('kind') == 'error' else ''}: {msg}\n")
        except OSError:
            pass
        self.state["log"].append(ev)
        self.state["log"] = self.state["log"][-2000:]
        if self.broadcast:
            try:
                await self.broadcast({"event_type": "SENTINEL", **ev})
            except Exception:  # noqa: BLE001
                pass

    def _due(self, now: datetime) -> bool:
        if self.state.pop("force", False):
            self.state["forced_cycle"] = True
            return True
        self.state["forced_cycle"] = False
        if not self.config["enabled"]:
            return False
        self.state["offhours"] = False
        interval = self.config["interval_minutes"]
        if self.config["market_hours_only"]:
            markets = ({"IN", "US"} if self.config.get("universe_mode") == "scan"
                       else {_mkt(s) for s in self.config["watchlist"]} or {"IN"})
            if not any(_market_open(m, now) for m in markets):
                if not self.config.get("offhours_research"):
                    return False
                self.state["offhours"] = True
                interval = int(self.config.get("offhours_interval_minutes", 30))
        last = self.state["last_cycle_at"]
        if not last:
            return True
        return now - datetime.fromisoformat(last) >= timedelta(minutes=interval)

    async def _loop(self) -> None:
        await self._log({"agent": "Sentinel", "stage": "sentinel", "message": "Sentinel online."})
        while True:
            try:
                now = datetime.now(IST_TIMEZONE)
                if self.config["enabled"]:
                    await self._shift_note(now)
                    await self._morning(now)
                if self._due(now):
                    await self._cycle(now)
                if self.config["enabled"]:
                    await self._run_jobs(now)
                    await self._daily_audit(now)
                    await self._eod_review(now)
                    if not (self._mb_task and not self._mb_task.done()):
                        self._mb_task = asyncio.create_task(self._weekend_multibagger(now))
                if self._due(datetime.now(IST_TIMEZONE)):
                    continue  # continuous mode: no gap between cycles
                self._wake.clear()
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=60)
                except asyncio.TimeoutError:
                    pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — keep the sentinel alive
                logger.exception("sentinel cycle failed")
                self.state["activity"] = "idle"
                await self._log({"agent": "Sentinel", "stage": "error", "kind": "error", "message": str(exc)[:300]})
                await asyncio.sleep(60)

    def shift(self, now: datetime) -> Dict[str, Any]:
        """Which markets are trading now, and so which teams are on shift."""
        from services.daytrading.commodity import session as mcx_session
        mcx = mcx_session(now)
        return {"IN": _market_open("IN", now), "US": _market_open("US", now), "MCX": mcx["open"], "mcx_close": mcx.get("close")}

    async def _shift_note(self, now: datetime) -> None:
        """Hermes announces each change of shift: who works, who rests."""
        sh = self.shift(now)
        key = f"{int(sh['IN'])}{int(sh['US'])}{int(sh['MCX'])}"
        if self.state.get("shift_key") == key:
            return
        first = self.state.get("shift_key") is None
        self.state["shift_key"] = key
        if first and not any((sh["IN"], sh["US"], sh["MCX"])):
            return
        parts = []
        parts.append("NSE open: committees, the stock day desks and the scalping desks are on shift." if sh["IN"] else "NSE closed: Indian committees and stock desks stand down.")
        parts.append(f"MCX open until {sh['mcx_close']}: the MCX Energy and Metals desks trade commodities." if sh["MCX"] else "MCX closed.")
        parts.append("US market open: the committees move to US stocks and the US day desks trade." if sh["US"] else "US market closed.")
        if not any((sh["IN"], sh["US"], sh["MCX"])):
            parts.append("Every market is closed, so the agents rest to save tokens until the morning session.")
        await self._log({"agent": "Hermes (Chief Supervisor)", "stage": "sentinel", "message": "Shift change. " + " ".join(parts)})

    async def _cycle(self, now: datetime) -> None:
        self.state["last_cycle_at"] = now.isoformat()
        self._save()
        today = now.date().isoformat()
        if (self.state["last_daily_at"] or "")[:10] != today:
            self.state["activity"] = "daily briefing"
            await self._log({"agent": "Company Brain", "stage": "daily", "kind": "thinking",
                             "message": "Setting today's house view from the live market…"})
            try:
                hv = await self.brain.house_view()
                await self._log({"agent": "Company Brain", "stage": "daily",
                                 "message": f"House view {hv.get('stance')}: {hv.get('summary')}"})
                lessons = await self.brain.reflect(min_age_days=3)
                await self._log({"agent": "Post-Trade Reflector", "stage": "daily",
                                 "message": f"Graded {len(lessons)} past decision(s) against live prices."})
            except Exception as exc:  # noqa: BLE001
                await self._log({"agent": "Company Brain", "stage": "daily", "kind": "error", "message": str(exc)[:300]})
            self.state["last_daily_at"] = now.isoformat()
            self._save()

        from agents import token_budget
        forced = self.state.get("forced_cycle", False)
        symbols = (await self._scan_targets(now, forced) if self.config.get("universe_mode") == "scan"
                   else list(self.config["watchlist"]))
        may_skip_hours = forced and not self.config["auto_paper_trade"]
        # Each stock only during its own market's hours (NSE or NYSE). A forced "run now" may analyse a
        # closed market, but never while paper trading is on: orders must fill at live prices only.
        offhours = self.state.get("offhours", False)
        todo = [s for s in symbols
                if offhours or not (self.config["market_hours_only"] and not may_skip_hours and not _market_open(_mkt(s), now))]
        if offhours and todo:
            await self._log({"agent": "Hermes (Chief Supervisor)", "stage": "sentinel",
                             "message": "Markets are closed: off-hours research on the next session's candidates. "
                                        "Analysis only, no orders until the market opens."})
        sem = asyncio.Semaphore(max(1, int(self.config.get("parallel_committees", 3))))
        working: List[str] = []
        stop = {"budget": False}

        async def one(sym: str) -> None:
            async with sem:
                if stop["budget"]:
                    return
                try:
                    token_budget.check()
                except token_budget.BudgetExhausted as exc:
                    if not stop["budget"]:
                        stop["budget"] = True
                        await self._log({"agent": "Sentinel", "stage": "budget", "kind": "error", "message": str(exc)})
                    return
                working.append(sym)
                self.state["activity"] = f"committee on {', '.join(working)}"
                self.state["current_symbol"] = sym
                started = datetime.now(IST_TIMEZONE).isoformat()

                chat: List[Dict[str, Any]] = []

                async def on_event(ev: Dict[str, Any], _sym=sym) -> None:
                    if ev.get("kind") != "thinking":
                        chat.append({"time": datetime.now(IST_TIMEZONE).isoformat(), **{k: v for k, v in ev.items() if k != "data"}})
                    await self._log({**ev, "symbol": _sym})

                try:
                    r = await self.hermes.execute_supervisory_workflow(
                        sym, conduct_web_research=self.config["web_research"],
                        execute_paper=self.config["auto_paper_trade"] and _market_open(_mkt(sym), now),
                        on_event=on_event)
                    t, pm = r["trade_proposal"], r["portfolio_decision"]
                    summary = {"symbol": sym, "started_at": started, "decision_id": r["decision_id"],
                               "action": t["action"], "entry_price": t["entry_price"], "stop_loss": t.get("stop_loss"),
                               "target_1": t.get("target_1"), "confidence": t.get("confidence"),
                               "pm_decision": pm["decision"], "paper": (pm.get("paper_execution") or {}).get("status"),
                               "memo": pm.get("executive_memo", "")[:400]}
                    self.state["runs"].append(summary)
                    self.state["runs"] = self.state["runs"][-100:]
                    self._save()
                    _save_case(r, summary, chat)
                    if summary["paper"]:
                        await self._log({"agent": "Execution Desk", "stage": "order", "symbol": sym,
                                         "message": f"Paper order {summary['paper']}: {t['action']} {sym.replace('.US', '')} at "
                                                    f"{t['entry_price']}, stop {t.get('stop_loss')}, target {t.get('target_1')}."})
                    if pm["decision"] == "APPROVE" and t["action"] in ("BUY", "SELL") and self.config["telegram_alerts"]:
                        await self._telegram(summary)
                except Exception as exc:  # noqa: BLE001
                    await self._log({"agent": "Sentinel", "stage": "error", "kind": "error", "symbol": sym,
                                     "message": f"{sym}: {exc}"[:300]})
                finally:
                    if sym in working:
                        working.remove(sym)
                    self.state["activity"] = f"committee on {', '.join(working)}" if working else "idle"

        if todo:
            await self._log({"agent": "Hermes (Chief Supervisor)", "stage": "sentinel",
                             "message": f"Convening {len(todo)} committee(s), {min(len(todo), int(self.config.get('parallel_committees', 3)))} at a time: "
                                        f"{', '.join(s.replace('.US', '') for s in todo)}."})
        await asyncio.gather(*(one(s) for s in todo))
        self.state["activity"] = "idle"
        self.state["current_symbol"] = None
        await self._log({"agent": "Sentinel", "stage": "sentinel",
                         "message": "Cycle complete. Starting the next one now." if not self.config['interval_minutes'] else f"Cycle complete. Next in {self.config['interval_minutes']} min."})

    async def _fast_loop(self) -> None:
        """Every minute, independent of the (slow) committee cycle: swing-fund exits at stop/target/time,
        and the intraday desk (entries on each 5-minute bar, exits every minute, square-off before the close)."""
        from packages.market_calendar.us_calendar import calendar_for
        while True:
            try:
                now = datetime.now(IST_TIMEZONE)
                if self.config["enabled"] and self.config["auto_paper_trade"] and not (self._exit_task and not self._exit_task.done()):
                    # swing exits run on their own so a slow quote can never hold up the day desk
                    self._exit_task = asyncio.create_task(self._manage_positions(now))
                if self.config["enabled"] and self.config.get("day_trading"):
                    from services.daytrading import desk as desk_mod
                    from services.daytrading.desk import get_desk
                    desk_mod.MAX_ENTRIES_PER_STOCK = int(self.config.get("day_max_entries_per_stock", 2))
                    desk_mod.INCLUDE_SMALL = bool(self.config.get("day_include_small_caps", False))
                    desk_mod.AI_GATE = bool(self.config.get("day_ai_gate", True))
                    desk_mod.FORCE_ALL = bool(self.config.get("day_force_all_desks", False))
                    desk = get_desk()
                    # MCX commodities desk: trades 09:00 to 23:30/23:55 IST, so the firm keeps trading after NSE closes
                    from services.daytrading.commodity import get_commodity_desk
                    try:
                        await get_commodity_desk().tick(now, desk_mod.BRIEFED.get("IN") == now.date().isoformat(), self._log)
                    except Exception as exc:  # noqa: BLE001 — the commodities desk must not stop the others
                        logger.exception("commodities desk failed")
                        await self._log({"agent": "MCX Energy Desk", "stage": "commodity", "kind": "error", "message": str(exc)[:200]})
                    for market in ("IN", "US"):
                        if not _market_open(market, now):
                            continue
                        cal = calendar_for(market)
                        to_close = (cal.get_next_market_close(now) - now).total_seconds() / 60
                        await desk.tick(market, now, to_close, self._log)
                        if market == "IN":
                            from services.daytrading.scalp import get_scalp_desk
                            try:
                                await get_scalp_desk().tick(now, to_close, desk_mod.BRIEFED.get("IN") == now.date().isoformat(),
                                                            (await desk._universe("IN"))[:30], self._log)
                            except Exception as exc:  # noqa: BLE001 — the scalping desk must not stop the day desk
                                logger.exception("scalping desk failed")
                                await self._log({"agent": "Scalping Desk", "stage": "scalp", "kind": "error", "message": str(exc)[:200]})
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 — keep the fast loop alive
                logger.exception("sentinel fast loop failed")
                await self._log({"agent": "Sentinel", "stage": "error", "kind": "error", "message": f"fast loop: {exc}"[:300]})
            await asyncio.sleep(60)

    async def report(self, market: str, kind: str, now: Optional[datetime] = None) -> Dict[str, Any]:
        """Hermes reports to the owner: a written briefing built only from the firm's own records.
        kind: "hourly" (during a session), "close" (after the close) or "now" (asked for from the portal)."""
        from agents.llm_provider import LLMClient
        from services.daytrading.desk import get_desk
        from services.paper_trading.registry import get_account
        now = now or datetime.now(IST_TIMEZONE)
        day = now.date().isoformat()
        d = get_desk().status()[market]
        acc = get_account(PAPER_USERS[market])
        from packages.market_data.factory import get_market_provider
        quotes: Dict[str, float] = {}
        for sym in list(acc.positions):
            try:
                quotes[sym] = (await get_market_provider().get_quote(sym)).last_price
            except Exception:  # noqa: BLE001 — reported as unpriced, never guessed
                pass
        summ = acc.get_portfolio_summary(current_quotes=quotes)
        decisions = [r for r in self.state["runs"] if (r.get("started_at") or "")[:10] == day
                     and r.get("symbol", "").endswith(".US") == (market == "US")]
        agents_today: Dict[str, int] = {}
        for l in self.state["log"]:
            if str(l.get("time", "")).startswith(day) and l.get("kind") != "thinking":
                agents_today[l.get("agent", "?")] = agents_today.get(l.get("agent", "?"), 0) + 1
        vetoes = [l["message"] for l in self.state["log"] if l.get("agent") == "Intraday Risk Officer"
                  and str(l.get("time", "")).startswith(day)][-8:]
        scans = [l["message"] for l in self.state["log"] if l.get("agent") == "Market Scanner"
                 and str(l.get("time", "")).startswith(day) and l.get("kind") != "thinking"][-3:]
        facts = {
            "market": market, "date": day, "time": now.strftime("%H:%M IST"), "report_type": kind,
            "day_desk_today": next((x for x in d["days"] if x["date"] == day), None),
            "day_desk_trades_today": [{k: t.get(k) for k in ("symbol", "side", "quantity", "entry_price", "exit_price",
                                                             "exit_reason", "pnl", "why")}
                                      for t in d["recent_trades"] if str(t.get("entry_time", ""))[:10] == day],
            "day_desk_open_now": [{k: p.get(k) for k in ("symbol", "side", "quantity", "entry_price", "stop", "target")} for p in d["open"]],
            "day_desk_since_start": {k: d[k] for k in ("equity", "total_realized", "return_pct", "trades", "win_rate_pct")},
            "swing_fund": {k: summ.get(k) for k in ("total_portfolio_value", "total_pnl", "total_pnl_pct", "realized_pnl",
                                                    "unrealized_pnl", "total_fees_paid", "open_positions_count")},
            "swing_positions": [{k: p.get(k) for k in ("symbol", "quantity", "average_price", "current_price",
                                                       "unrealized_pnl", "unrealized_pnl_pct", "stop_loss", "target")}
                                for p in summ.get("positions", [])],
            "committee_decisions_today": [{k: r.get(k) for k in ("symbol", "action", "confidence", "pm_decision", "paper", "memo")}
                                          for r in decisions[-20:]],
            "scanner_today": scans, "intraday_vetoes": vetoes,
            "agent_activity_today": dict(sorted(agents_today.items(), key=lambda kv: -kv[1])[:25]),
        }
        # ── agency scorecards: what each did and how its calls are doing ──────────────────────────
        open_px = {p.get("symbol"): p for p in summ.get("positions", [])}
        bought = [r for r in decisions if r.get("paper") == "FILLED"]
        facts["agency_scorecards"] = {
            "Market Scanner": {"scans": len(scans), "stocks_sent_to_committee": len(decisions)},
            "Committees": {
                "decisions": len(decisions),
                "by_action": {a: sum(1 for r in decisions if r.get("action") == a) for a in ("BUY", "SELL", "HOLD")},
                "approved_and_filled": len(bought),
                "filled_positions_now": [{"symbol": r["symbol"], "confidence": r.get("confidence"),
                                          "unrealized_pnl": (open_px.get(r["symbol"]) or {}).get("unrealized_pnl"),
                                          "unrealized_pnl_pct": (open_px.get(r["symbol"]) or {}).get("unrealized_pnl_pct")}
                                         for r in bought]},
            "Day-Trading Desk": facts["day_desk_today"],
            "Intraday Risk Officer": {"vetoes": len(vetoes)},
        }
        full = kind in ("close", "now")
        risk_view = audit_view = None
        postmortems: List[Dict[str, Any]] = []
        if full:
            from services.postmortem import day_postmortems
            await self._log({"agent": "Post-Mortem Analyst", "stage": "report", "kind": "thinking",
                             "message": "Auditing and replay-testing every trade closed today…"})
            try:
                postmortems = await day_postmortems(market, day, LLMClient())
            except Exception as exc:  # noqa: BLE001
                await self._log({"agent": "Post-Mortem Analyst", "stage": "report", "kind": "error",
                                 "message": f"post-mortems failed: {exc}"[:300]})
            if postmortems:
                verdicts: Dict[str, int] = {}
                for p in postmortems:
                    verdicts[p["review"].get("verdict", "?")] = verdicts.get(p["review"].get("verdict", "?"), 0) + 1
                await self._log({"agent": "Post-Mortem Analyst", "stage": "report",
                                 "message": f"{len(postmortems)} trades reviewed: " + ", ".join(f"{v} {k}" for k, v in verdicts.items())
                                            + ". Lessons saved to firm memory."})
            facts["trade_postmortems"] = [{"symbol": p["trade"]["symbol"], "side": p["trade"]["side"], "pnl": p["trade"].get("pnl"),
                                           "exit": p["trade"].get("exit_reason"), "verdict": p["review"].get("verdict"),
                                           "wrong": p["review"].get("what_went_wrong"), "right": p["review"].get("what_went_right"),
                                           "lesson": p["review"].get("lesson"),
                                           "replay_expectancy_R": p["replay"].get("expectancy_R"),
                                           "replay_win_rate_pct": p["replay"].get("win_rate_pct")} for p in postmortems]
        audit_metrics = None
        if full:
            llm = LLMClient()

            async def risk_review() -> str:
                return await llm.generate(
                    "You are the Chief Risk Officer of an AI paper-trading firm, independent of the trading desks. "
                    "Review today's facts and report to the board: exposure and concentration (by stock and sector), "
                    "position sizes against limits, losses and their causes, costs vs edge, any rule that was bent, "
                    "and 3 concrete risk actions for tomorrow. Be specific and critical; use only the facts.",
                    json.dumps(facts, default=str)[:20000], temperature=0.2, agent="Chief Risk Officer")

            async def audit_review() -> Any:
                from services.backtest_agency.agency import BacktestAgency, latest_report
                rep = latest_report()
                if not rep or str(rep.get("generated_at", ""))[:10] != day:
                    rep = await BacktestAgency(llm=llm).run()
                return rep
            results = await asyncio.gather(risk_review(), audit_review(), return_exceptions=True)
            risk_view = results[0] if isinstance(results[0], str) else f"Risk review unavailable: {results[0]}"
            if isinstance(results[1], dict):
                audit_metrics = {k: results[1].get(k) for k in ("generated_at", "counts", "metrics", "agent_scorecard",
                                                                 "ml_predictions", "paper_fund")}
                try:
                    audit_view = await llm.generate(
                        "You are the Chief Auditor of an independent audit team. You did not make any of these calls. "
                        "Using the audit metrics (every past call graded against later prices, costs included) and today's "
                        "facts, give the board your view: which agencies' calls are proving right or wrong, win rates, "
                        "alpha vs the index, which agent's track record is weakest, whether today's activity was sound, "
                        "and what you would stop or change. Be blunt and use numbers.",
                        json.dumps({"audit": audit_metrics, "today": facts}, default=str)[:24000],
                        temperature=0.2, agent="Backtest Chief Auditor")
                except Exception as exc:  # noqa: BLE001
                    audit_view = f"Audit opinion unavailable: {exc}"
            else:
                audit_view = f"Audit run unavailable: {results[1]}"
            facts["risk_team_view"] = risk_view
            facts["audit_team_view"] = audit_view

        text = await LLMClient().generate(
            "You are Hermes, head of an AI paper-trading firm, reporting to the owner (your boss). Write the report in "
            "plain, direct English with these sections, each short:\n"
            "1. Headline: one line, numbers first (P&L in the market's currency).\n"
            "2. Money: day desk and swing fund, realised vs open, fees.\n"
            "3. What each agency did: scanner, committees (decisions and why), day desk, risk officers' vetoes.\n"
            "4. What worked and what lost money, with the reason from the facts.\n"
            "5. Open risk now.\n"
            "6. Plan for the next session, and any decision you need from the boss.\n"
            "If the facts include the risk team's and audit team's views, respond to their findings in section 6: "
            "say which you accept and what you will change.\n"
            "Use only the facts given; say when something is not in them. Paper money; not investment advice.",
            json.dumps(facts, default=str)[:20000], temperature=0.3, agent="Hermes")
        rep = {"id": f"{day}-{market}-{kind}-{now.strftime('%H%M')}", "market": market, "kind": kind,
               "created_at": now.isoformat(), "text": text, "risk_view": risk_view, "audit_view": audit_view,
               "scorecards": facts["agency_scorecards"], "audit_metrics": audit_metrics, "facts": facts}
        rep["postmortems"] = postmortems
        try:
            REPORTS_DIR.mkdir(parents=True, exist_ok=True)
            (REPORTS_DIR / f"{rep['id']}.json").write_text(json.dumps(rep, default=str, indent=1), encoding="utf-8")
            if full:
                from services.postmortem import markdown
                md_dir = REPORTS_DIR / "md"
                md_dir.mkdir(parents=True, exist_ok=True)
                md_path = md_dir / f"{rep['id']}.md"
                md_path.write_text(markdown(rep), encoding="utf-8")
                rep["markdown_file"] = str(md_path)
                (REPORTS_DIR / f"{rep['id']}.json").write_text(json.dumps(rep, default=str, indent=1), encoding="utf-8")
        except OSError:
            logger.exception("could not save report")
        label = {"hourly": "hourly report", "close": "end-of-day report", "now": "report"}[kind]
        await self._log({"agent": "Hermes", "stage": "report",
                         "message": f"{'India' if market == 'IN' else 'US'} {label} to the boss: {text}"[:1500]})
        if self.config["telegram_alerts"]:
            try:
                from services.notification_connectors.telegram_connector import TelegramConnector
                await TelegramConnector().send_message(f"Hermes {label} ({market}, {now:%d %b %H:%M})\n{text}"[:3800])
            except Exception:  # noqa: BLE001
                pass
        return rep

    async def _morning(self, now: datetime) -> None:
        """Before each session: Hermes's morning session (roll call, yesterday, brainstorm, plan), then the
        day desk may trade. Starts up to 45 minutes before the open, or at once if the market is already open.
        During the session: Hermes's efficiency check every 30 minutes."""
        from packages.market_calendar.us_calendar import calendar_for
        from services.daytrading import desk as desk_mod
        from agents.morning import efficiency_check, run_morning
        done = self.state.setdefault("morning", {})
        today = now.date().isoformat()
        any_open = False
        for market in ("IN", "US"):
            if done.get(market) == today:
                desk_mod.BRIEFED[market] = today
                if self.state.get("plans", {}).get(market, {}).get("date") == today:
                    desk_mod.DAY_PLAN[market] = self.state["plans"][market]
            is_open = _market_open(market, now)
            any_open = any_open or is_open
            if done.get(market) == today:
                continue
            try:
                to_open = (calendar_for(market).get_next_market_open(now) - now).total_seconds() / 60
            except Exception:  # noqa: BLE001
                to_open = 9999
            if not (is_open or 0 < to_open <= 45):
                continue
            self.state["activity"] = f"{'India' if market == 'IN' else 'US'} morning session"
            try:
                await run_morning(self, market, now)
            except Exception as exc:  # noqa: BLE001 — never leave the desk blocked all day
                logger.exception("morning session failed")
                desk_mod.BRIEFED[market] = today
                await self._log({"agent": "Hermes", "stage": "morning", "kind": "error",
                                 "message": f"Morning session failed ({str(exc)[:160]}); desk trades on standing rules."})
            done[market] = today
            if desk_mod.DAY_PLAN.get(market, {}).get("date") == today:
                self.state.setdefault("plans", {})[market] = desk_mod.DAY_PLAN[market]
            self.state["activity"] = "idle"
            self._save()
        if self.config.get("day_trading") and not (self._lab_task and not self._lab_task.done()):
            from services.daytrading import lab as L
            for market in ("IN",):
                rep = L.load(market)
                if not rep or str(rep.get("run_at", ""))[:10] != today:
                    self._lab_task = asyncio.create_task(self._run_lab(market))
                    break
            else:
                from services.daytrading import scalp as SC
                srep = SC.load_lab()
                wrep = L.load_wf("IN")
                if not srep or str(srep.get("run_at", ""))[:10] != today:
                    self._lab_task = asyncio.create_task(self._run_scalp_lab())
                elif not wrep or str(wrep.get("run_at", ""))[:10] != today:
                    self._lab_task = asyncio.create_task(self._run_walk_forward("IN"))
        last = self.state.get("last_efficiency_at")
        if any_open and (not last or now - datetime.fromisoformat(last) >= timedelta(minutes=30)):
            self.state["last_efficiency_at"] = now.isoformat()
            try:
                await efficiency_check(self, now, True)
            except Exception:  # noqa: BLE001
                logger.exception("efficiency check failed")

    async def _run_lab(self, market: str) -> Dict[str, Any]:
        """The Strategy Lab: replay every day-desk setup on ~60 sessions, switch on only the profitable ones."""
        from services.daytrading import lab as L
        from services.daytrading.desk import TEAM, get_desk
        desk = get_desk()
        self.state["lab_running"] = True
        await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "thinking",
                         "message": f"Testing all {len(TEAM)} day-desk setups on the last ~60 sessions of the 80 most liquid stocks, after costs…"})
        try:
            syms = (await desk._universe(market))[:80]
            rep = await asyncio.to_thread(L.run, market, syms, lambda s: desk._cost(market, s))
            L.save(rep)
            desk._lab_cache = {}
            on = [f"{TEAM[k]} ({v['signals']} trades, {v['win_rate_pct']}% wins, {v['expectancy_R']:+.2f}R)" for k, v in rep["setups"].items() if v["enabled"]]
            off = [f"{TEAM[k]} ({v['signals']} trades, {v['expectancy_R'] if v['expectancy_R'] is not None else 'n/a'}R)" for k, v in rep["setups"].items() if not v["enabled"]]
            await self._log({"agent": "Strategy Lab", "stage": "lab",
                             "message": f"Tested {rep['stocks_tested']} stocks in {rep['seconds']:.0f}s. Switched ON: {', '.join(on) or 'none'}. "
                                        f"Switched OFF (lost money after costs): {', '.join(off) or 'none'}."})
            return rep
        except Exception as exc:  # noqa: BLE001
            logger.exception("strategy lab failed")
            await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "error", "message": f"Lab run failed: {exc}"[:300]})
            return {}
        finally:
            self.state["lab_running"] = False

    async def _run_scalp_lab(self) -> Dict[str, Any]:
        from services.daytrading import scalp as SC
        from services.daytrading.desk import get_desk
        desk = get_desk()
        self.state["scalp_lab_running"] = True
        await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "thinking",
                         "message": "Testing the scalping desks on 1-minute bars (last ~7 sessions): the 30 most traded stocks and Nifty futures, after costs…"})
        try:
            syms = (await desk._universe("IN"))[:30]
            rep = await asyncio.to_thread(SC.run_lab, syms, lambda s: desk._cost("IN", s))
            SC.save_lab(rep)
            SC.get_scalp_desk()._lab = (0.0, None)
            parts = []
            for u, v in rep["units"].items():
                parts.append(f"{v['desk']}: {'ON' if v['enabled'] else 'OFF'} — {v['trades']} trades over {v['sessions']} sessions "
                             f"({v['trades_per_day']}/day), {v['win_rate_pct']}% wins, {v['expectancy_R']}R per trade, "
                             f"about ₹{v['rupees_per_day_avg']:,.0f} a day (worst ₹{v['rupees_worst_day']:,.0f})"
                             if v["trades"] else f"{v['desk']}: OFF — no trades in the test")
            await self._log({"agent": "Strategy Lab", "stage": "lab", "message": "Scalping test done. " + " | ".join(parts)})
            return rep
        except Exception as exc:  # noqa: BLE001
            logger.exception("scalp lab failed")
            await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "error", "message": f"Scalping test failed: {exc}"[:300]})
            return {}
        finally:
            self.state["scalp_lab_running"] = False

    async def _run_walk_forward(self, market: str = "IN") -> Dict[str, Any]:
        from services.daytrading import lab as L
        from services.daytrading.desk import get_desk
        desk = get_desk()
        self.state["wf_running"] = True
        await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "thinking",
                         "message": "Walk-forward search: 84 versions of ORB and Gap & Go, tuned on the older sessions, checked on the newest 20 they never saw…"})
        try:
            syms = (await desk._universe(market))[:80]
            rep = await asyncio.to_thread(L.walk_forward, market, syms, lambda s: desk._cost(market, s))
            L.save_wf(rep)
            desk._wf_cache = {}
            parts = []
            for fam, w in rep["winners"].items():
                c = w.get("chosen")
                parts.append(f"{'ORB' if fam == 'orb' else 'Gap & Go'}: {w['why']}"
                             + (f" (older sessions {c['train']['trades']} trades {c['train']['expectancy_R']:+}R; newest {c['test']['trades']} trades "
                                f"{(c['test']['expectancy_R'] or 0):+}R)" if c else ""))
            await self._log({"agent": "Strategy Lab", "stage": "lab", "message": "Walk-forward search done. " + " | ".join(parts)})
            return rep
        except Exception as exc:  # noqa: BLE001
            logger.exception("walk-forward failed")
            await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "error", "message": f"Walk-forward failed: {exc}"[:300]})
            return {}
        finally:
            self.state["wf_running"] = False

    def run_walk_forward_now(self, market: str = "IN") -> bool:
        if self._lab_task and not self._lab_task.done():
            return False
        self._lab_task = asyncio.create_task(self._run_walk_forward(market))
        return True

    async def _run_commodity_lab(self) -> Dict[str, Any]:
        from services.daytrading import lab as L
        self.state["commodity_lab_running"] = True
        await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "thinking",
                         "message": "Testing every setup on MCX commodity futures (crude oil, natural gas, gold, silver, copper, zinc, aluminium), after costs…"})
        try:
            rep = await asyncio.to_thread(L.run_commodities)
            L.save(rep)
            parts = [f"{v['label']}: {'ON' if v['enabled'] else 'OFF'} ({v['signals']} trades, {v['expectancy_R']}R)" for v in rep["setups"].values()]
            await self._log({"agent": "Strategy Lab", "stage": "lab",
                             "message": f"Commodities test on {rep['stocks_tested']} contracts: " + "; ".join(parts)})
            return rep
        except Exception as exc:  # noqa: BLE001
            logger.exception("commodity lab failed")
            await self._log({"agent": "Strategy Lab", "stage": "lab", "kind": "error", "message": f"Commodities test failed: {exc}"[:300]})
            return {}
        finally:
            self.state["commodity_lab_running"] = False

    def run_commodity_lab_now(self) -> bool:
        if self._lab_task and not self._lab_task.done():
            return False
        self._lab_task = asyncio.create_task(self._run_commodity_lab())
        return True

    def run_scalp_lab_now(self) -> bool:
        if self._lab_task and not self._lab_task.done():
            return False
        self._lab_task = asyncio.create_task(self._run_scalp_lab())
        return True

    def run_lab_now(self, market: str = "IN") -> bool:
        if self._lab_task and not self._lab_task.done():
            return False
        self._lab_task = asyncio.create_task(self._run_lab(market))
        return True

    def run_morning_now(self, market: str) -> None:
        self.state.setdefault("morning", {}).pop(market, None)
        self._wake.set()

    def company(self) -> Dict[str, Any]:
        from agents.org import company_map
        now = datetime.now(IST_TIMEZONE)
        over: Dict[str, tuple] = {}
        try:
            from services.daytrading.desk import TEAM, get_desk
            rep = get_desk().lab("IN")
            for k, team in TEAM.items():
                st = ((rep or {}).get("setups") or {}).get(k)
                if not self.config.get("day_trading"):
                    over[team] = ("stopped", "day trading is switched off")
                elif self.config.get("day_force_all_desks"):
                    continue
                elif not rep:
                    over[team] = ("standby", "waiting for the Strategy Lab's first test")
                elif k == "research":
                    continue
                elif k in ("orb_wf", "gap_wf"):
                    if not get_desk().wf_params("IN", k):
                        w = ((get_desk().wf("IN") or {}).get("winners") or {}).get("orb" if k == "orb_wf" else "gap_go")
                        over[team] = ("stopped", w["why"]) if w else ("standby", "waiting for the walk-forward search")
                elif not (st or {}).get("enabled"):
                    over[team] = ("stopped", f"switched off by the lab: {st.get('signals', 0)} signals, "
                                             f"{st.get('expectancy_R')}R per trade after costs" if st else "not tested")
        except Exception:  # noqa: BLE001
            pass
        try:
            from services.daytrading import scalp as SC
            srep = SC.load_lab()
            for u, name in SC.UNITS.items():
                st = ((srep or {}).get("units") or {}).get(u)
                if self.config.get("day_force_all_desks"):
                    continue
                if not srep:
                    over[name] = ("standby", "waiting for its first 1-minute test")
                elif not (st or {}).get("enabled"):
                    over[name] = ("stopped", f"switched off by the lab: {st.get('trades', 0)} trades, {st.get('expectancy_R')}R per trade after costs"
                                  if st else "not tested")
        except Exception:  # noqa: BLE001
            pass
        if self.state.get("lab_running") or self.state.get("scalp_lab_running") or self.state.get("wf_running"):
            over["Strategy Lab"] = ("working", "testing every setup on 60 sessions")
        sh = self.shift(now)
        for name in ("MCX Energy Desk", "MCX Metals Desk"):
            if not sh["MCX"]:
                over[name] = ("standby", "MCX closed: off shift")
            elif not self.config.get("day_force_all_desks"):
                over[name] = ("stopped", "off: every commodity setup lost money in the 6-month test")
            else:
                over[name] = ("working", f"on shift: scanning MCX contracts every 5 minutes until {sh['mcx_close']}")
        if not sh["IN"]:
            for name in ("ORB Desk", "VWAP Pullback Desk", "Mean Reversion Desk", "Gap & Go Desk", "Breakout Desk",
                         "ORB+ Desk (tuned)", "Gap & Go+ Desk (tuned)", "Research Desk", "Scalping Desk", "Nifty Futures Scalping Desk"):
                if name not in over or over[name][0] != "stopped":
                    over[name] = ("standby", "NSE closed: off shift" + (" (US desks trade under the same teams)" if sh["US"] else ""))
        return company_map(self.state["log"], now, any(_market_open(m, now) for m in ("IN", "US")) or sh["MCX"],
                           bool(self.config.get("enabled")), over)

    async def _eod_review(self, now: datetime) -> None:
        """Hermes reports to the owner every hour of each session and once after each close."""
        from packages.market_calendar.us_calendar import calendar_for
        from agents import token_budget
        done = self.state.setdefault("eod_review", {})
        hourly = self.state.setdefault("hourly_report", {})
        for market in ("IN", "US"):
            cal = calendar_for(market)
            local = now.astimezone(cal.tz)
            day = local.date().isoformat()
            if not cal.is_trading_day(local.date()):
                continue
            kind = None
            close = cal.get_next_market_close(local.replace(hour=0, minute=0))
            if done.get(market) != day and close + timedelta(minutes=5) <= local <= close + timedelta(hours=8):
                kind = "close"
            elif _market_open(market, now) and hourly.get(market) != local.strftime("%Y-%m-%dT%H"):
                if local.minute >= 50 or hourly.get(market, "")[:10] != day:  # hourly, near the top of each hour
                    kind = "hourly"
            if not kind:
                continue
            try:
                token_budget.check()
                await self.report(market, kind, now)
                if kind == "close":
                    done[market] = day
                else:
                    hourly[market] = local.strftime("%Y-%m-%dT%H")
                self._save()
            except Exception as exc:  # noqa: BLE001
                await self._log({"agent": "Hermes", "stage": "report", "kind": "error",
                                 "message": f"report failed: {exc}"[:300]})

    async def _weekend_multibagger(self, now: datetime) -> None:
        """Multibagger desk on a schedule, using the daily free LongCat credit:
        weekdays: India after 16:00 IST; US after its close (03:00-08:00 IST, Tue-Sat);
        weekends: Saturday India, Sunday US (if not already run that day)."""
        wd = now.weekday()
        market = None
        if self.config.get("daily_multibagger"):
            if wd < 5 and now.hour >= 16 and self.calendar.is_trading_day(now.date()):
                market = "IN"
            elif 1 <= wd <= 5 and 3 <= now.hour < 8:
                market = "US"
        if market is None and self.config.get("weekend_multibagger") and now.hour >= 9:
            market = "IN" if wd == 5 else "US" if wd == 6 else None
        if not market:
            return
        done = self.state.get("weekend_mb") or {}
        self.state["weekend_mb"] = done
        if done.get(market) == now.date().isoformat():
            return
        done[market] = now.date().isoformat()
        self._save()
        from agents import token_budget
        from agents.multibagger.agency import MultibaggerAgency
        try:
            token_budget.check()
        except token_budget.BudgetExhausted as exc:
            await self._log({"agent": "Multibagger Desk", "stage": "multibagger", "kind": "error", "message": str(exc)})
            return
        self.state["mb_running"] = market
        await self._log({"agent": "Hermes (Chief Supervisor)", "stage": "multibagger",
                         "message": f"Scheduled routine: starting the 12-analyst Multibagger desk on the {'Indian' if market == 'IN' else 'US'} small/mid-cap universe."})

        async def ev(e: Dict[str, Any]) -> None:
            if e.get("kind") in ("error",) or e.get("stage") in ("funnel", "decision", "done"):
                await self._log({**{k: v for k, v in e.items() if k != "data"}, "agent": e.get("agent", "Multibagger Desk")})
        try:
            r = await MultibaggerAgency().run(None, 3, ev, market=market)
            picks = ", ".join(f"{p['symbol'].replace('.US', '')} {p['decision'].get('verdict')}" for p in r.get("picks", []))
            await self._log({"agent": "Multibagger Desk", "stage": "multibagger", "message": f"Multibagger scan done: {picks or 'no picks'}."})
        except Exception as exc:  # noqa: BLE001
            await self._log({"agent": "Multibagger Desk", "stage": "multibagger", "kind": "error", "message": f"{exc}"[:300]})
        finally:
            self.state["mb_running"] = None

    async def _scan_targets(self, now: datetime, forced: bool) -> list:
        """Whole-market mode: scan every open market and send the best large/mid/small-cap candidates
        (not held, not reviewed in the last 24 h) to the committee."""
        from agents import scanner
        from services.paper_trading.registry import get_account
        reviewed = self.state.setdefault("reviewed", {})
        cutoff = now - timedelta(hours=6)  # a stock can come back to the committee after 6 hours
        for k in [k for k, t in reviewed.items() if datetime.fromisoformat(t) < cutoff]:
            reviewed.pop(k, None)
        out = []
        for market in ("IN", "US"):
            if not _market_open(market, now) and not (forced and not self.config["auto_paper_trade"]) \
                    and not self.state.get("offhours"):
                continue
            self.state["activity"] = f"scanning the {'NSE' if market == 'IN' else 'US'} market"
            await self._log({"agent": "Market Scanner", "stage": "scan", "kind": "thinking",
                             "message": f"Screening every {'NIFTY 100 / Midcap 150 / Smallcap 250' if market == 'IN' else 'S&P 500 / 400 / 600'} stock…"})
            try:
                res = await scanner.scan(market)
            except Exception as exc:  # noqa: BLE001
                await self._log({"agent": "Market Scanner", "stage": "scan", "kind": "error",
                                 "message": f"{market} scan failed: {exc}"[:300]})
                continue
            try:
                held = set(get_account(PAPER_USERS[market]).positions)
            except RuntimeError:  # locked account file — the exit manager reports it
                held = set()
            n = int(self.config.get("scan_per_bucket", 1))
            picks = scanner.pick(res, n, held | set(reviewed))
            if len(picks) < n:  # never leave the committees idle: re-check the longest-ago reviewed names
                again = [r for r in res["rows"] if r["above_sma50"] and r["symbol"] not in held
                         and r["symbol"] in reviewed and r not in picks]
                again.sort(key=lambda r: reviewed.get(r["symbol"], ""))
                picks += again[: max(0, 3 * n - len(picks))]
            f = res["funnel"]
            names = "; ".join(f"{p['symbol'].replace('.US', '')} ({p['bucket']}-cap, score {p.get('score')}, "
                              f"12-1m {p['mom_12_1'] * 100:+.0f}%)" for p in picks) or "none"
            await self._log({"agent": "Market Scanner", "stage": "scan",
                             "message": f"{f['universe']} stocks, {f['universe'] - f['no_data'] - f['illiquid_or_short']} liquid, "
                                        f"{f['candidates']} in an uptrend ({res['seconds']}s). To the committee: {names}."})
            for p in picks:
                reviewed[p["symbol"]] = now.isoformat()
                out.append(p["symbol"])
        self._save()
        return out

    async def _manage_positions(self, now: datetime) -> None:
        """Autopilot exits: every minute in market hours, close paper positions that hit their stop or
        target at the live price, or have been held longer than max_holding_days."""
        from packages.market_data.factory import get_market_provider
        from services.paper_trading.registry import get_account
        for market, user in PAPER_USERS.items():
            if not _market_open(market, now):
                continue
            try:
                acc = get_account(user)
            except RuntimeError as exc:  # locked account file: say so, don't trade it
                await self._log({"agent": "Autopilot", "stage": "exit", "kind": "error", "message": str(exc)[:300]})
                continue
            await self._manage_account(acc, now, get_market_provider())

    async def _manage_account(self, acc, now: datetime, provider) -> None:
        for sym, pos in list(acc.positions.items()):
            try:
                px = (await provider.get_quote(sym)).last_price
                self.state.setdefault("quote_misses", {}).pop(sym, None)
            except Exception as exc:  # noqa: BLE001 — never skip a stop check silently
                misses = self.state.setdefault("quote_misses", {})
                misses[sym] = misses.get(sym, 0) + 1
                if misses[sym] in (1, 5) or misses[sym] % 30 == 0:
                    await self._log({"agent": "Autopilot", "stage": "exit", "kind": "error", "symbol": sym,
                                     "message": f"Could not get a live price for {sym} ({str(exc)[:120]}): stop/target "
                                                f"NOT checked ({misses[sym]} misses in a row)"})
                    if misses[sym] >= 5 and self.config["telegram_alerts"]:
                        try:
                            from services.notification_connectors.telegram_connector import TelegramConnector
                            await TelegramConnector().send_message(f"⚠️ Autopilot cannot price {sym}: stop-loss not being checked")
                        except Exception as t_exc:  # noqa: BLE001
                            logger.warning("telegram alert failed: %s", t_exc)
                continue
            since = pos.get("last_added_time") or pos.get("entry_time")
            held_days = (now - datetime.fromisoformat(since)).days if since else 0
            why = None
            if pos.get("stop_loss") and px <= pos["stop_loss"]:
                why = f"stop-loss hit (LTP {px} ≤ stop {pos['stop_loss']})"
            elif pos.get("target") and px >= pos["target"]:
                why = f"target hit (LTP {px} ≥ target {pos['target']})"
            elif held_days >= self.config["max_holding_days"]:
                why = f"time exit after {held_days} days"
            if not why:
                continue
            res = acc.place_order(sym, "SELL", pos["quantity"], px, source="autopilot", reason=why)
            pnl = (res.get("order") or {}).get("pnl")
            await self._log({"agent": "Autopilot", "stage": "exit", "symbol": sym,
                             "message": f"SELL {pos['quantity']} {sym} @ {px}: {why}. P&L ₹{pnl}" if res.get("status") == "FILLED"
                             else f"Exit of {sym} failed: {res.get('reason')}"})
            if res.get("status") == "FILLED" and self.config["telegram_alerts"]:
                try:
                    from services.notification_connectors.telegram_connector import TelegramConnector
                    await TelegramConnector().send_message(f"🤖 Autopilot paper exit: SELL {sym} @ {px} — {why}. P&L ₹{pnl}")
                except Exception:  # noqa: BLE001
                    pass

    async def _daily_audit(self, now: datetime) -> None:
        """After the close (16:15 IST) on trading days, the independent Backtest Agency grades every call."""
        if not self.config.get("daily_backtest_audit", True):
            return
        if not self.calendar.is_trading_day(now.date()) or now.time() < datetime.strptime("16:15", "%H:%M").time():
            return  # NSE holidays included
        if (self.state.get("last_audit_at") or "")[:10] == now.date().isoformat():
            return
        last_try = self.state.get("last_audit_attempt")
        if last_try and now - datetime.fromisoformat(last_try) < timedelta(hours=1):
            return  # a failed audit is retried after an hour, not every minute
        self.state["last_audit_attempt"] = now.isoformat()
        self._save()
        await self._log({"agent": "Backtest Agency", "stage": "audit", "kind": "thinking",
                         "message": "Independent audit of all firm calls started…"})
        try:
            from services.backtest_agency.agency import BacktestAgency
            r = await BacktestAgency().run()
            a = r["metrics"]["all_directional_calls"]
            msg = (f"Audit done: {r['counts']['graded']} graded calls, win rate {a.get('win_rate_pct')}%, "
                   f"avg net {a.get('avg_net_return_pct')}%, alpha vs NIFTY {a.get('avg_alpha_vs_nifty_pct')}%.")
            await self._log({"agent": "Backtest Agency", "stage": "audit", "message": msg})
            self.state["last_audit_at"] = now.isoformat()  # only marked done when it succeeded
            self._save()
            if self.config["telegram_alerts"]:
                from services.notification_connectors.telegram_connector import TelegramConnector
                await TelegramConnector().send_message("📊 Independent Backtest Agency\n" + msg + "\n\n" + r["auditor_opinion"][:2500])
        except Exception as exc:  # noqa: BLE001
            await self._log({"agent": "Backtest Agency", "stage": "audit", "kind": "error", "message": str(exc)[:300]})

    async def _run_jobs(self, now: datetime) -> None:
        """Run Hermes scheduled tasks (created by the agent's schedule_task tool) that are due."""
        from agents.hermes_agent import get_hermes_agent
        agent = get_hermes_agent()
        jobs = agent.store.jobs()
        st, _ = self.calendar.get_session_status(now)
        changed = False
        for job in jobs:
            if job.get("market_hours_only", True) and st.value not in ("OPEN", "SPECIAL_SESSION"):
                continue
            last = job.get("last_run")
            if last and now - datetime.fromisoformat(last) < timedelta(minutes=int(job["every_minutes"])):
                continue
            job["last_run"] = now.isoformat()
            changed = True
            agent.store.save_jobs(jobs)
            await self._log({"agent": "Hermes", "stage": "job", "message": f"Running scheduled task {job['job_id']}: {job['prompt'][:200]}"})
            try:
                r = await agent.run(job["prompt"], session_id=f"job:{job['job_id']}")
                await self._log({"agent": "Hermes", "stage": "job", "message": r["answer"][:1500]})
                if self.config["telegram_alerts"]:
                    from services.notification_connectors.telegram_connector import TelegramConnector
                    await TelegramConnector().send_message(f"🛰 Hermes task {job['job_id']}\n{r['answer'][:3500]}")
            except Exception as exc:  # noqa: BLE001
                await self._log({"agent": "Hermes", "stage": "job", "kind": "error", "message": f"{job['job_id']}: {exc}"[:300]})
        if changed:
            agent.store.save_jobs(jobs)

    async def _telegram(self, s: Dict[str, Any]) -> None:
        from services.notification_connectors.telegram_connector import TelegramConnector
        tg = TelegramConnector()
        text = (f"🛰 Hermes Sentinel — {s['symbol']}\n{s['action']} @ ₹{s['entry_price']}\n"
                f"Stop ₹{s['stop_loss']} | Target ₹{s['target_1']} | confidence {s['confidence']}\n"
                f"PM: {s['pm_decision']}{' | paper: ' + s['paper'] if s.get('paper') else ''}\n{s['memo'][:300]}\n"
                f"(Paper trading only — not investment advice)")
        sent = await tg.send_message(text)
        await self._log({"agent": "Sentinel", "stage": "alert",
                         "message": f"Telegram alert {'sent' if sent else 'not sent (Telegram not configured)'} for {s['symbol']}."})
