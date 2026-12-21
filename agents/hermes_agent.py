"""
Market AI — Hermes Agent runtime (modelled on Nous Research's Hermes Agent), brain = LongCat 2.5.

How it works (same shape as Hermes Agent):
  * AGENT LOOP   — context = system rules + MEMORY.md + USER.md + relevant skills + chat history.
                   LongCat returns either ONE tool call or a final answer. The runtime (never the
                   model) runs the tool, feeds the result back, and repeats (max HERMES_MAX_STEPS).
  * TOOLS        — live market data, the 14-agent trading committee, paper portfolio/orders,
                   alerts, Telegram, scheduling, memory, skills, session search.
  * DELEGATION   — delegate_task spawns isolated child agents in parallel (up to 5). A child
                   gets only the goal + context you pass, the same tools minus delegation,
                   and returns a short summary — its intermediate steps stay out of your context.
  * MEMORY       — two small curated files injected every session:
                   artifacts/hermes/MEMORY.md (facts about the market/firm) and USER.md (the owner).
  * SKILLS       — procedural memory: markdown files in artifacts/hermes/skills/ that the agent
                   creates/updates with skill_manage after solving something; only relevant
                   skills are loaded into context.
  * SESSIONS     — every conversation is stored; session_search recalls past ones.
  * CRON         — schedule_task registers a recurring prompt that the Sentinel runs.
  * GATEWAY      — the same agent answers in the dashboard and on Telegram (see telegram_gateway.py).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from agents.llm_provider import LLMClient, extract_json
from packages.market_calendar.calendar import IST_TIMEZONE

logger = logging.getLogger("market_ai.hermes_agent")

HOME = Path(os.getenv("HERMES_HOME", "artifacts/hermes"))
MEMORY_LIMIT = 2200
USER_LIMIT = 1400
MAX_STEPS = int(os.getenv("HERMES_MAX_STEPS", "16"))
MAX_CHILDREN = 5

EventFn = Optional[Callable[[Dict[str, Any]], Awaitable[None]]]


def _now() -> str:
    return datetime.now(IST_TIMEZONE).isoformat()


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return ""


def _short(x: Any, n: int = 6000) -> str:
    t = x if isinstance(x, str) else json.dumps(x, default=str, ensure_ascii=False)
    return t if len(t) <= n else t[:n] + "…(truncated)"


_NATIVE_CALL = re.compile(r"<longcat_tool_call>\s*([A-Za-z_][\w]*)(.*?)(?:</longcat_tool_call>|$)", re.DOTALL)
_NATIVE_ARG = re.compile(r"<longcat_arg_key>\s*(.*?)\s*</longcat_arg_key>\s*<longcat_arg_value>\s*(.*?)\s*(?:</longcat_arg_value>|(?=<longcat_arg_key>)|$)", re.DOTALL)


def parse_native_tool_call(text: str) -> Optional[Dict[str, Any]]:
    """LongCat sometimes answers in its own tool-call markup instead of our JSON; accept that too."""
    m = _NATIVE_CALL.search(text or "")
    if not m:
        return None
    args: Dict[str, Any] = {}
    for k, v in _NATIVE_ARG.findall(m.group(2)):
        v = v.strip()
        try:
            args[k.strip()] = json.loads(v)
        except ValueError:
            args[k.strip()] = v
    return {"thought": (text[: m.start()] or "").strip()[:300], "tool": m.group(1), "args": args}


def _dump(x):
    if hasattr(x, "model_dump"):
        return x.model_dump(mode="json")
    if isinstance(x, list):
        return [_dump(i) for i in x]
    if isinstance(x, dict):
        return {k: _dump(v) for k, v in x.items()}
    return x


# ─────────────────────────────────────────────────────────────────────────────
# Memory, skills, sessions (all plain files under artifacts/hermes)
# ─────────────────────────────────────────────────────────────────────────────
class HermesStore:
    def __init__(self, home: Path = HOME):
        self.home = home
        self.skills_dir = home / "skills"
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self.sessions = home / "sessions.jsonl"
        self.jobs_file = home / "jobs.json"

    # memory
    def memory(self, target: str) -> str:
        return _read(self.home / ("USER.md" if target == "user" else "MEMORY.md")).strip()

    def memory_write(self, target: str, text: str, mode: str = "append") -> str:
        p = self.home / ("USER.md" if target == "user" else "MEMORY.md")
        limit = USER_LIMIT if target == "user" else MEMORY_LIMIT
        cur = _read(p).strip()
        new = text.strip() if mode == "replace" else (cur + "\n- " + text.strip()).strip()
        if len(new) > limit:
            return f"REFUSED: {p.name} would be {len(new)} chars (limit {limit}). Rewrite it shorter with mode=replace."
        p.write_text(new + "\n", encoding="utf-8")
        return f"saved to {p.name} ({len(new)}/{limit} chars)"

    # skills
    def _skill_path(self, name: str) -> Path:
        slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:60] or "skill"
        return self.skills_dir / f"{slug}.md"

    def skills(self) -> List[Dict[str, str]]:
        out = []
        for p in sorted(self.skills_dir.glob("*.md")):
            text = _read(p)
            m = re.search(r"^description:\s*(.+)$", text, re.MULTILINE)
            out.append({"name": p.stem, "description": m.group(1).strip() if m else "", "body": text})
        return out

    def relevant_skills(self, query: str, k: int = 3) -> List[Dict[str, str]]:
        words = {w for w in re.findall(r"[a-z0-9]{3,}", query.lower())}
        scored = []
        for s in self.skills():
            hay = (s["name"] + " " + s["description"]).lower()
            score = sum(1 for w in words if w in hay)
            if score:
                scored.append((score, s))
        return [s for _, s in sorted(scored, key=lambda x: -x[0])[:k]]

    def skill_manage(self, op: str, name: str, description: str = "", body: str = "") -> str:
        p = self._skill_path(name)
        if op in ("create", "update"):
            if not body.strip():
                return "REFUSED: body is required"
            p.write_text(f"---\nname: {p.stem}\ndescription: {description.strip()}\nupdated: {_now()}\n---\n\n{body.strip()}\n",
                         encoding="utf-8")
            return f"skill '{p.stem}' {'created' if op == 'create' else 'updated'}"
        if op == "delete":
            if p.exists():
                p.unlink()
                return f"skill '{p.stem}' deleted"
            return "no such skill"
        if op == "view":
            return _read(p) or "no such skill"
        if op == "list":
            return "\n".join(f"- {s['name']}: {s['description']}" for s in self.skills()) or "no skills yet"
        return "unknown op (use create|update|delete|view|list)"

    # sessions
    def save_session(self, session_id: str, question: str, answer: str, tools: List[str]) -> None:
        with self.sessions.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": _now(), "session_id": session_id, "q": question, "a": answer[:2000],
                                "tools": tools}, ensure_ascii=False) + "\n")

    def history(self, session_id: str, limit: int = 6) -> List[Dict[str, str]]:
        rows = [json.loads(l) for l in _read(self.sessions).splitlines() if l.strip()]
        rows = [r for r in rows if r.get("session_id") == session_id][-limit:]
        msgs: List[Dict[str, str]] = []
        for r in rows:
            msgs += [{"role": "user", "content": r["q"]}, {"role": "assistant", "content": r["a"]}]
        return msgs

    def session_search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        words = [w for w in re.findall(r"[a-z0-9]{3,}", query.lower())]
        rows = [json.loads(l) for l in _read(self.sessions).splitlines() if l.strip()]
        scored = [(sum((r["q"] + " " + r["a"]).lower().count(w) for w in words), r) for r in rows]
        return [{"at": r["at"], "q": r["q"], "a": r["a"][:600]} for s, r in sorted(scored, key=lambda x: -x[0])[:limit] if s]

    # cron jobs (run by the Sentinel)
    def jobs(self) -> List[Dict[str, Any]]:
        try:
            return json.loads(_read(self.jobs_file) or "[]")
        except ValueError:
            return []

    def save_jobs(self, jobs: List[Dict[str, Any]]) -> None:
        self.jobs_file.write_text(json.dumps(jobs, indent=2), encoding="utf-8")


# ─────────────────────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────────────────────
TOOL_DOCS = """
SYMBOLS: Indian stocks are NSE codes (RELIANCE, TCS). US stocks end in ".US" (AAPL.US, NVDA.US, BRK-B.US).
market_overview(market)                        live indices, breadth, sectors, flows (IN), macro, regime; market "IN" or "US"
quote(symbol)                                  live quote for an Indian or US stock or index
technicals(symbol)                             indicators from 1y of live daily candles
fundamentals(symbol)                           valuation/quality/growth from company data
news(symbol)                                   latest headlines
option_chain(symbol)                           live NSE option chain summary (PCR, max pain, OI walls)
run_committee(symbol)                          full 14-agent trading committee (slow, 3-8 min) -> decision + memo
paper_portfolio()                              the paper account: cash, positions, P&L
paper_order(symbol, action, quantity)          place a PAPER order (BUY/SELL) at the live price
set_alert(symbol, rule_type, threshold, message)  rule_type: PRICE_ABOVE|PRICE_BELOW|RSI_OVERSOLD|RSI_OVERBOUGHT|DRAWDOWN_BREACH
send_telegram(text)                            message the owner on Telegram
schedule_task(prompt, every_minutes, market_hours_only)  recurring job the Sentinel runs with this prompt
list_tasks() / cancel_task(job_id)
memory_write(target, text, mode)               target: memory|user ; mode: append|replace (files are small, keep them curated)
skill_manage(op, name, description, body)      op: create|update|delete|view|list — save HOW you solved a recurring task
session_search(query)                          recall past conversations
web_search(query, news)                        live Google results via Decodo (news=true for the news tab); cite the urls
autopilot_status()                             the always-on fund: on/off, mode, last decisions, both paper accounts
autopilot(on, mode, interval_minutes, per_bucket, watchlist, web_research, day_trading)  switch the whole firm on/off (swing fund + intraday desk); mode "scan" = whole market (large+mid+small caps), "watchlist" = fixed list
market_scan(market)                            screen every large/mid/small-cap stock now (no LLM tokens) -> best candidates per size bucket
run_multibagger(market, top_n)                 start the 12-analyst Multibagger desk on market IN|US (background; check multibagger_report later)
multibagger_report()                           latest Multibagger Agency picks (12-lens analysis, honest odds)
backtest_report(run_new)                       independent agency's audit of every firm call (hit rates, alpha, per-agent scorecard)
delegate_task(tasks)                           tasks: [{"goal": str, "context": str}] up to 5, run in parallel by isolated subagents
"""


class HermesAgent:
    def __init__(self, llm: Optional[LLMClient] = None, store: Optional[HermesStore] = None, hermes_committee=None):
        self.llm = llm or LLMClient()
        self.store = store or HermesStore()
        self._committee = hermes_committee

    @property
    def committee(self):
        if self._committee is None:
            from agents.hermes_brain import HermesSupervisorBrain
            self._committee = HermesSupervisorBrain(llm=self.llm)
        return self._committee

    # ── prompt ───────────────────────────────────────────────────────────
    def _system(self, task: str, child: bool) -> str:
        from agents.firm_brain import FIRM_CHARTER, get_firm_memory
        skills = self.store.relevant_skills(task)
        skills_txt = "\n\n".join(f"### Skill: {s['name']}\n{s['body'][:2500]}" for s in skills) or "(none relevant)"
        hv = get_firm_memory().house_view or {}
        tools = TOOL_DOCS if not child else TOOL_DOCS.replace(
            'delegate_task(tasks)                           tasks: [{"goal": str, "context": str}] up to 5, run in parallel by isolated subagents\n', "")
        role = ("You are a SUBAGENT. Finish your one goal with the tools, then give a concise final summary for your parent."
                if child else
                "You are Hermes, the chief agent of the firm and the owner's assistant. Plan, use tools, delegate "
                "parallel research to subagents, and act. After solving something non-trivial and reusable, save a "
                "skill. Save durable facts with memory_write. Be concise in final answers.")
        return f"""{FIRM_CHARTER}

{role}

CURRENT TIME: {_now()}
FIRM HOUSE VIEW: {hv.get('stance')} — {hv.get('summary', 'not set')}

MEMORY.md:
{self.store.memory('memory') or '(empty)'}

USER.md:
{self.store.memory('user') or '(empty)'}

RELEVANT SKILLS:
{skills_txt}

TOOLS:
{tools}
REPLY FORMAT — exactly one JSON object per turn, nothing else:
  {{"thought": "short reasoning", "tool": "<tool name>", "args": {{...}}}}
or when done:
  {{"thought": "short reasoning", "final": "your answer to the owner (markdown ok)"}}
Never invent numbers: get them from tools. Paper orders only (simulated money)."""

    # ── loop ─────────────────────────────────────────────────────────────
    async def run(self, message: str, session_id: str = "default", on_event: EventFn = None,
                  child: bool = False, depth: int = 0) -> Dict[str, Any]:
        async def emit(kind: str, text: str, data: Any = None):
            if on_event:
                try:
                    await on_event({"time": _now(), "kind": kind, "agent": "Subagent" if child else "Hermes",
                                    "message": text, "data": data})
                except Exception:  # noqa: BLE001
                    pass

        msgs: List[Dict[str, str]] = [] if child else self.store.history(session_id)
        msgs.append({"role": "user", "content": message})
        system = self._system(message, child)
        used: List[str] = []
        for step in range(MAX_STEPS):
            raw = await self.llm.generate(system, msgs[-1]["content"], temperature=0.3,
                                          messages=msgs[:-1], agent="Hermes" if not child else "Hermes subagent",
                                          deep=not child)
            act = parse_native_tool_call(raw) if "<longcat_tool_call>" in raw else None
            if act is None:
                try:
                    act = extract_json(raw)
                    if not isinstance(act, dict):
                        raise ValueError("not an object")
                except ValueError:
                    act = {"final": raw.strip()}
            if "final" in act or not act.get("tool"):
                answer = str(act.get("final") or raw).strip()
                await emit("final", answer)
                if not child:
                    self.store.save_session(session_id, message, answer, used)
                return {"answer": answer, "tools_used": used, "steps": step + 1}
            tool, args = str(act["tool"]), act.get("args") or {}
            used.append(tool)
            await emit("tool_call", f"{act.get('thought', '')} → {tool}({_short(args, 300)})")
            try:
                result = await self._tool(tool, args, on_event, child, depth)
            except Exception as exc:  # noqa: BLE001 — errors go back to the model
                result = {"error": f"{type(exc).__name__}: {exc}"}
            await emit("tool_result", f"{tool}: {_short(result, 400)}")
            msgs.append({"role": "assistant", "content": json.dumps(act, ensure_ascii=False)})
            msgs.append({"role": "user", "content": f"TOOL RESULT for {tool}:\n{_short(result)}\n\nContinue."})
        answer = "I ran out of steps before finishing. Here is what I found so far: " + _short(msgs[-1]["content"], 1500)
        await emit("final", answer)
        if not child:
            self.store.save_session(session_id, message, answer, used)
        return {"answer": answer, "tools_used": used, "steps": MAX_STEPS}

    # ── tool dispatch ────────────────────────────────────────────────────
    async def _tool(self, name: str, a: Dict[str, Any], on_event: EventFn, child: bool, depth: int) -> Any:
        from packages.market_data import intel
        from packages.market_data.factory import get_market_provider
        p = get_market_provider()
        sym = str(a.get("symbol", "")).upper().strip()

        if name == "market_overview":
            if str(a.get("market", "IN")).upper() == "US":
                from services.regime_engine.trend_regime import compute_regime
                return {"market": "US", "indices": _dump(await p.get_index_quotes("US")),
                        "sectors": _dump(await p.get_sector_performance("US")),
                        "breadth": _dump(await p.get_market_breadth("US")),
                        "regime": _dump(await compute_regime(p, "US"))}
            from agents.company_brain import get_company_brain
            snap = await get_company_brain().market_snapshot()
            return snap
        if name == "quote":
            return _dump(await p.get_quote(sym))
        if name == "technicals":
            from agents import indicators
            from packages.market_data.universe import MARKETS, market_of
            return indicators.compute(await p.get_history(sym, "1D", limit=260),
                                      await p.get_history(MARKETS[market_of(sym)]["benchmark"], "1D", limit=260))
        if name == "fundamentals":
            return await intel.get_fundamentals(sym)
        if name == "news":
            return await intel.get_news(sym, 10)
        if name == "option_chain":
            from packages.derivatives_engine.option_chain import fetch_live_option_chain
            c = await fetch_live_option_chain(sym, 15)
            rows = c["strikes"]
            top_ce = sorted(rows, key=lambda r: r["call"]["open_interest"] or 0, reverse=True)[:3]
            top_pe = sorted(rows, key=lambda r: r["put"]["open_interest"] or 0, reverse=True)[:3]
            return {k: c[k] for k in ("symbol", "spot_price", "expiry_date", "pcr_oi", "pcr_volume", "max_pain", "sentiment")} | {
                "call_oi_walls": [r["strike_price"] for r in top_ce], "put_oi_walls": [r["strike_price"] for r in top_pe]}
        if name == "run_committee":
            async def fwd(ev):
                if on_event:
                    await on_event({"time": ev["time"], "kind": "committee", "agent": ev["agent"],
                                    "message": f"[{ev['stage']}] {ev['message']}"})
            r = await self.committee.execute_supervisory_workflow(sym, conduct_web_research=False, on_event=fwd)
            t, pm = r["trade_proposal"], r["portfolio_decision"]
            return {"decision_id": r["decision_id"], "trade": {k: t.get(k) for k in (
                "action", "entry_price", "stop_loss", "target_1", "target_2", "confidence", "rationale")},
                    "risk": r["risk_evaluation"].get("summary"), "pm": pm.get("decision"),
                    "memo": r["hermes_executive_briefing"][:1500]}
        if name == "paper_portfolio":
            from services.paper_trading.registry import get_account
            out = {}
            for label, user in (("india_inr", "public"), ("us_usd", "public_us")):
                acc = get_account(user)
                quotes = {}
                for s in acc.positions:
                    try:
                        quotes[s] = (await p.get_quote(s)).last_price
                    except Exception:  # noqa: BLE001
                        pass
                out[label] = acc.get_portfolio_summary(current_quotes=quotes)
            return out
        if name == "web_search":
            from agents import web_research
            if not web_research.configured():
                return {"error": "no web search key set (add DECODO_API_KEY to .env)"}
            res = await web_research.web_search(str(a.get("query", ""))[:300], 8, news=bool(a.get("news")))
            return {"provider": web_research.provider_name(), "results": res} if res else {"results": [], "note": "search returned nothing"}
        if name in ("autopilot", "autopilot_status", "market_scan"):
            from apps.api.app.api.endpoints.sentinel import sentinel
            if name == "autopilot_status":
                from services.daytrading.desk import get_desk
                st = sentinel.status()
                dt = {m: {k: v for k, v in d.items() if k in ("equity", "total_realized", "return_pct", "trades", "win_rate_pct", "open")}
                      | {"today": (d["days"] or [None])[-1]} for m, d in get_desk().status().items()}
                return {"config": st["config"], "activity": st["activity"], "last_cycle_at": st["last_cycle_at"],
                        "next_cycle_at": st["next_cycle_at"], "recent_decisions": st["runs"][-10:],
                        "token_budget": st.get("token_budget"), "day_trading_desk": dt}
            if name == "market_scan":
                from agents import scanner
                m = str(a.get("market", "IN")).upper()
                res = scanner.summary(await scanner.scan(m))
                return {k: res[k] for k in ("market", "scanned_at", "funnel", "source")} | {
                    "top": {b: [{k: r[k] for k in ("symbol", "name", "score", "price", "mom_12_1", "rel_3m", "near_high")}
                                for r in rows[:6]] for b, rows in res["top"].items()}}
            if not a.get("on", True):
                return sentinel.update_config({"enabled": False, "auto_paper_trade": False})
            ch = {"enabled": True, "auto_paper_trade": True, "market_hours_only": True,
                  "day_trading": bool(a.get("day_trading", True))}
            if a.get("mode"):
                ch["universe_mode"] = str(a["mode"])
            if a.get("interval_minutes"):
                ch["interval_minutes"] = a["interval_minutes"]
            if a.get("per_bucket"):
                ch["scan_per_bucket"] = a["per_bucket"]
            if a.get("watchlist"):
                ch["watchlist"] = a["watchlist"]
            if "web_research" in a:
                ch["web_research"] = bool(a["web_research"])
            out = sentinel.update_config(ch)
            sentinel.run_now()
            return {"config": out["config"], "note": "autopilot on; a cycle starts now"}
        if name == "run_multibagger":
            from apps.api.app.api.endpoints.multibagger import ScanRequest, scan as mb_scan
            try:
                return await mb_scan(ScanRequest(market=str(a.get("market", "IN")).upper(), top_n=int(a.get("top_n", 3))))
            except Exception as exc:  # noqa: BLE001 — e.g. 409 already running, 429 budget
                return {"error": getattr(exc, "detail", str(exc))}
        if name == "paper_order":
            if os.getenv("HERMES_ALLOW_PAPER_ORDERS", "on").lower() == "off":
                return {"error": "paper orders by the agent are switched off (HERMES_ALLOW_PAPER_ORDERS=off)"}
            from services.paper_trading.registry import get_account
            q = await p.get_quote(sym)
            return get_account("public_us" if sym.endswith(".US") else "public").place_order(symbol=sym, action=str(a.get("action", "")).upper(),
                                                     quantity=int(a.get("quantity", 0)), market_price=q.last_price)
        if name == "set_alert":
            from apps.api.app.api.endpoints.alerts import engine
            from services.alert_engine.engine import AlertRule
            rule = AlertRule(rule_id=f"HERMES_{uuid.uuid4().hex[:6].upper()}", symbol=sym,
                             rule_type=str(a.get("rule_type")), threshold=float(a.get("threshold")),
                             message=str(a.get("message") or f"{sym} alert"))
            return _dump(engine.create_rule(rule))
        if name == "send_telegram":
            from services.notification_connectors.telegram_connector import TelegramConnector
            ok = await TelegramConnector().send_message(str(a.get("text", ""))[:3500])
            return {"sent": ok, "note": None if ok else "Telegram not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)"}
        if name == "schedule_task":
            jobs = self.store.jobs()
            job = {"job_id": f"JOB-{uuid.uuid4().hex[:6].upper()}", "prompt": str(a.get("prompt", "")),
                   "every_minutes": max(15, int(a.get("every_minutes", 60))),
                   "market_hours_only": bool(a.get("market_hours_only", True)), "last_run": None, "created": _now()}
            jobs.append(job)
            self.store.save_jobs(jobs)
            return {"scheduled": job, "note": "Runs only while Hermes Sentinel is switched on."}
        if name == "list_tasks":
            return self.store.jobs()
        if name == "cancel_task":
            jobs = [j for j in self.store.jobs() if j["job_id"] != a.get("job_id")]
            self.store.save_jobs(jobs)
            return {"remaining": jobs}
        if name == "memory_write":
            return self.store.memory_write(str(a.get("target", "memory")), str(a.get("text", "")), str(a.get("mode", "append")))
        if name == "skill_manage":
            return self.store.skill_manage(str(a.get("op", "list")), str(a.get("name", "")),
                                           str(a.get("description", "")), str(a.get("body", "")))
        if name == "multibagger_report":
            from agents.multibagger.agency import latest_run
            r = latest_run()
            if not r:
                return {"note": "No multibagger scan yet. The owner can start one on the Multibagger Agency page."}
            return {"finished_at": r["finished_at"], "picks": [{"symbol": p["symbol"], **{k: p["decision"][k] for k in (
                "verdict", "expected_multiple", "outcome_probabilities_pct", "thesis", "kill_criteria", "honest_note")}}
                for p in r["picks"]], "screen_top10": r["screen"][:10]}
        if name == "backtest_report":
            from services.backtest_agency.agency import BacktestAgency, latest_report
            r = await BacktestAgency(llm=self.llm).run() if a.get("run_new") or not latest_report() else latest_report()
            return {k: r[k] for k in ("generated_at", "counts", "metrics", "agent_scorecard", "ml_predictions", "auditor_opinion")}
        if name == "session_search":
            return self.store.session_search(str(a.get("query", "")))
        if name == "delegate_task":
            if child or depth >= 1:
                return {"error": "subagents cannot delegate further"}
            tasks = (a.get("tasks") or [])[:MAX_CHILDREN]
            if not tasks:
                return {"error": "tasks must be a non-empty list of {goal, context}"}

            async def one(i, t):
                async def ev(e):
                    if on_event:
                        await on_event({**e, "agent": f"Subagent {i + 1}"})
                goal = str(t.get("goal", t) if isinstance(t, dict) else t)
                ctx = str(t.get("context", "")) if isinstance(t, dict) else ""
                r = await self.run(f"GOAL: {goal}\nCONTEXT: {ctx}", on_event=ev, child=True, depth=depth + 1)
                return {"goal": goal, "summary": r["answer"], "tools_used": r["tools_used"]}

            return await asyncio.gather(*[one(i, t) for i, t in enumerate(tasks)])
        return {"error": f"unknown tool '{name}'"}


_AGENT: Optional[HermesAgent] = None


def get_hermes_agent() -> HermesAgent:
    global _AGENT
    if _AGENT is None:
        _AGENT = HermesAgent()
    return _AGENT
