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
}
PAPER_USER = "public"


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
        self._wake = asyncio.Event()
        self._load()

    # ── persistence ──────────────────────────────────────────────────────
    def _load(self) -> None:
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                self.config.update(saved.get("config", {}))
                for k in ("last_cycle_at", "last_daily_at", "last_audit_at", "last_audit_attempt", "runs"):
                    if k in saved.get("state", {}):
                        self.state[k] = saved["state"][k]
            except (ValueError, OSError):
                logger.warning("sentinel settings unreadable; using defaults")

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"config": self.config,
                "state": {k: self.state.get(k) for k in ("last_cycle_at", "last_daily_at", "last_audit_at", "last_audit_attempt", "runs")}}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        tmp.replace(self.path)

    # ── control ──────────────────────────────────────────────────────────
    def start_background(self) -> None:
        loop = asyncio.get_running_loop()
        if self._task is None or self._task.done() or self._task.get_loop() is not loop:
            self._wake = asyncio.Event()
            self._task = asyncio.create_task(self._loop())

    async def stop_background(self) -> None:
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
                    v = max(15, min(int(v), 24 * 60))
                except (TypeError, ValueError):
                    raise ValueError("interval_minutes must be a whole number")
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
                "token_budget": __import__("agents.token_budget", fromlist=["status"]).status()}

    # ── internals ────────────────────────────────────────────────────────
    async def _log(self, ev: Dict[str, Any]) -> None:
        ev = {k: v for k, v in ev.items() if k != "data"}
        ev.setdefault("time", datetime.now(IST_TIMEZONE).isoformat())
        self.state["log"].append(ev)
        self.state["log"] = self.state["log"][-400:]
        if self.broadcast:
            try:
                await self.broadcast({"event_type": "SENTINEL", **ev})
            except Exception:  # noqa: BLE001
                pass

    def _due(self, now: datetime) -> bool:
        if self.state.pop("force", False):
            return True
        if not self.config["enabled"]:
            return False
        if self.config["market_hours_only"]:
            st, _ = self.calendar.get_session_status(now)
            if st.value not in ("OPEN", "SPECIAL_SESSION"):
                return False
        last = self.state["last_cycle_at"]
        if not last:
            return True
        return now - datetime.fromisoformat(last) >= timedelta(minutes=self.config["interval_minutes"])

    async def _loop(self) -> None:
        await self._log({"agent": "Sentinel", "stage": "sentinel", "message": "Sentinel online."})
        while True:
            try:
                now = datetime.now(IST_TIMEZONE)
                if self._due(now):
                    await self._cycle(now)
                if self.config["enabled"] and self.config["auto_paper_trade"]:
                    await self._manage_positions(now)
                if self.config["enabled"]:
                    await self._run_jobs(now)
                    await self._daily_audit(now)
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
        for sym in list(self.config["watchlist"]):
            try:
                token_budget.check()
            except token_budget.BudgetExhausted as exc:
                await self._log({"agent": "Sentinel", "stage": "budget", "kind": "error", "message": str(exc)})
                break
            self.state["activity"] = f"committee on {sym}"
            self.state["current_symbol"] = sym
            started = datetime.now(IST_TIMEZONE).isoformat()

            async def on_event(ev: Dict[str, Any], _sym=sym) -> None:
                await self._log({**ev, "symbol": _sym})

            try:
                r = await self.hermes.execute_supervisory_workflow(
                    sym, conduct_web_research=self.config["web_research"],
                    execute_paper=self.config["auto_paper_trade"], on_event=on_event)
                t, pm = r["trade_proposal"], r["portfolio_decision"]
                summary = {"symbol": sym, "started_at": started, "decision_id": r["decision_id"],
                           "action": t["action"], "entry_price": t["entry_price"], "stop_loss": t.get("stop_loss"),
                           "target_1": t.get("target_1"), "confidence": t.get("confidence"),
                           "pm_decision": pm["decision"], "paper": (pm.get("paper_execution") or {}).get("status"),
                           "memo": pm.get("executive_memo", "")[:400]}
                self.state["runs"].append(summary)
                self.state["runs"] = self.state["runs"][-100:]
                self._save()
                if pm["decision"] == "APPROVE" and t["action"] in ("BUY", "SELL") and self.config["telegram_alerts"]:
                    await self._telegram(summary)
            except Exception as exc:  # noqa: BLE001
                await self._log({"agent": "Sentinel", "stage": "error", "kind": "error", "symbol": sym,
                                 "message": f"{sym}: {exc}"[:300]})
        self.state["activity"] = "idle"
        self.state["current_symbol"] = None
        await self._log({"agent": "Sentinel", "stage": "sentinel",
                         "message": f"Cycle complete. Next in {self.config['interval_minutes']} min."})

    async def _manage_positions(self, now: datetime) -> None:
        """Autopilot exits: every minute in market hours, close paper positions that hit their stop or
        target at the live price, or have been held longer than max_holding_days."""
        st, _ = self.calendar.get_session_status(now)
        if st.value not in ("OPEN", "SPECIAL_SESSION"):
            return
        from packages.market_data.factory import get_market_provider
        from services.paper_trading.registry import get_account
        acc = get_account(PAPER_USER)
        for sym, pos in list(acc.positions.items()):
            try:
                px = (await get_market_provider().get_quote(sym)).last_price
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
