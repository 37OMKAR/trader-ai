"""
Trader Pro — the morning session, run by Hermes before the day desk may trade.

  1. Roll call: Hermes checks every agent on the company map and names any that are stopped.
  2. Yesterday: the last end-of-day board pack is read back (P&L, post-mortem verdicts, risk and audit views).
  3. Brainstorm: five heads give their view at the same time (Chief Risk Officer, News & Macro Analyst,
     Day-Trading Desk, Lead Trader, Backtest Chief Auditor): what to keep, what to change, what to avoid today.
  4. Hermes decides today's plan: direction bias, stocks and sectors to avoid, a cap on new day trades,
     and the briefing to the team. The plan is applied to the day desk, then the desk is cleared to trade.
Everything is logged on the floor and saved as a Markdown file with the other reports.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("market_ai.morning")

VOICES = {
    "Chief Risk Officer": "You own risk. Look at losses, stops hit, fees, concentration and rule breaks.",
    "News & Macro Analyst": "You read the macro and news backdrop: global cues, rates, currency, FII flows, sector news.",
    "Day-Trading Desk": "You are the head intraday trader. Judge which setups, sides and sectors worked and which bled.",
    "Lead Trader": "You run the swing committees. Judge the open swing positions and which ideas to pursue.",
    "Backtest Chief Auditor": "You are independent audit. Say which agents' calls are proving wrong and what must stop.",
}
VIEW_SCHEMA = """{
  "view": "2-3 sentences, numbers first",
  "keep": ["what to keep doing"], "change": ["what to change today"],
  "avoid_symbols": ["NSE or US symbols to avoid today, if any"], "avoid_sectors": ["sectors to avoid, if any"],
  "bias": "LONG | SHORT | BOTH"
}"""
PLAN_SCHEMA = """{
  "briefing": "the briefing to the whole team, 5-8 short lines, numbers first",
  "side_bias": "LONG | SHORT | BOTH",
  "avoid_symbols": ["..."], "avoid_sectors": ["..."],
  "max_new_day_trades": 12,
  "focus": ["3 concrete priorities for today"],
  "accepted": ["which heads' points you accept"], "rejected": ["which you reject and why"]
}"""


def _yesterday_pack(reports_dir: Path, market: str, today: str) -> Optional[Dict[str, Any]]:
    best = None
    for f in reports_dir.glob(f"*-{market}-*.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if r.get("kind") not in ("close", "now") or str(r.get("created_at", ""))[:10] >= today:
            continue
        if not best or str(r["created_at"]) > str(best["created_at"]):
            best = r
    return best


async def run_morning(sentinel, market: str, now: datetime) -> Dict[str, Any]:
    from agents.llm_provider import LLMClient
    from agents.org import company_map
    from agents.sentinel import REPORTS_DIR, _market_open
    from services.daytrading.desk import get_desk

    log = sentinel._log
    name = "India" if market == "IN" else "US"
    today = now.date().isoformat()
    await log({"agent": "Hermes", "stage": "morning", "message": f"Good morning. Opening the {name} morning session before trading starts."})

    # 1. roll call
    # before the open nobody is expected to be busy: only an agent whose last message was an error is flagged
    org = company_map(sentinel.state["log"], now, False, bool(sentinel.config.get("enabled")))
    stopped = [n["agent"] for n in org["nodes"] if n["status"] == "stopped" and n["agent"] != "Owner"]
    await log({"agent": "Hermes (Chief Supervisor)", "stage": "morning",
               "message": f"Roll call: {org['counts']['working']} working, {org['counts']['standby']} ready, "
                          f"{len(stopped)} not responding{': ' + ', '.join(stopped[:12]) if stopped else ''}. "
                          f"Every desk reports in through this session."})

    # 2. yesterday
    pack = _yesterday_pack(REPORTS_DIR, market, today)
    desk = get_desk().status()[market]
    last_day = next((d for d in reversed(desk["days"]) if d["date"] < today), None)
    pms = (pack or {}).get("postmortems") or []
    verdicts: Dict[str, int] = {}
    for p in pms:
        v = str((p.get("review") or {}).get("verdict") or p.get("verdict") or "?").split(" ")[0]
        verdicts[v] = verdicts.get(v, 0) + 1
    lessons: List[str] = []
    try:
        from agents.firm_brain import get_firm_memory
        lessons = [f"[{l.get('symbol')}] {l.get('lesson')}" for l in get_firm_memory().lessons(None, 12) if l.get("lesson")]
    except Exception:  # noqa: BLE001
        pass
    skipped: Dict[str, int] = {}
    for s in desk.get("skipped") or []:
        k = str(s.get("why", "")).split(":")[0][:40]
        skipped[k] = skipped.get(k, 0) + 1
    yesterday = {
        "day_desk_last_session": last_day, "day_desk_since_start": {k: desk.get(k) for k in ("total_realized", "trades", "win_rate_pct")},
        "postmortem_verdicts": verdicts, "lessons": lessons, "skip_reasons": skipped,
        "board_pack": (pack or {}).get("text", "no end-of-day board pack found")[:6000],
        "risk_team_view": str((pack or {}).get("risk_view") or "")[:2500],
        "audit_team_view": str((pack or {}).get("audit_view") or "")[:2500],
        "house_view_today": getattr(getattr(sentinel, "brain", None), "house_view", None),
    }
    await log({"agent": "Post-Mortem Analyst", "stage": "morning",
               "message": (f"Yesterday's day desk: {last_day['trades']} trades, {last_day['wins']} wins, "
                           f"realised {last_day['realized']:+,.0f} after {last_day['fees']:,.0f} fees. " if last_day else "No day-desk session yesterday. ")
                          + (f"Post-mortem verdicts: {', '.join(f'{k} {v}' for k, v in verdicts.items())}. " if verdicts else "")
                          + f"{len(lessons)} lessons on file are shared with the team."})

    # 3. brainstorm, all heads at once
    llm = LLMClient()

    async def voice(agent: str, role: str) -> Dict[str, Any]:
        await log({"agent": agent, "stage": "morning", "kind": "thinking", "message": "preparing my view for the morning session…"})
        try:
            out = await llm.generate_json(
                f"You are the {agent} of an AI paper-trading firm, at the morning session before the {name} market opens. "
                f"{role} Use only the facts given; be specific and critical.",
                json.dumps(yesterday, default=str)[:16000], VIEW_SCHEMA, temperature=0.2, agent=agent, deep=False)
        except Exception as exc:  # noqa: BLE001
            out = {"view": f"no view ({str(exc)[:80]})", "keep": [], "change": [], "bias": "BOTH"}
        await log({"agent": agent, "stage": "morning", "message": f"{out.get('view', '')} Change today: "
                   f"{'; '.join(map(str, out.get('change') or [])) or 'nothing'}."})
        return {"agent": agent, **out}

    views = await asyncio.gather(*(voice(a, r) for a, r in VOICES.items()))

    # 4. Hermes decides
    await log({"agent": "Hermes", "stage": "morning", "kind": "thinking", "message": "Weighing every head's view into today's plan…"})
    try:
        plan = await llm.generate_json(
            "You are Hermes, head of an AI paper-trading firm, closing the morning session. Turn yesterday's facts and "
            "the heads' views into today's plan for the day desk and committees. Prefer fewer, better trades; the firm "
            "lost money when it chased moves and traded against its own research. Use only what is given.",
            json.dumps({"yesterday": yesterday, "views": views}, default=str)[:20000], PLAN_SCHEMA,
            temperature=0.2, agent="Hermes", deep=True)
    except Exception as exc:  # noqa: BLE001
        plan = {"briefing": f"Plan unavailable ({str(exc)[:80]}); the desk trades on its standing rules.", "side_bias": "BOTH",
                "avoid_symbols": [], "avoid_sectors": [], "max_new_day_trades": 12, "focus": []}
    plan["side_bias"] = str(plan.get("side_bias", "BOTH")).upper() if str(plan.get("side_bias", "")).upper() in ("LONG", "SHORT", "BOTH") else "BOTH"
    try:
        plan["max_new_day_trades"] = max(1, min(int(plan.get("max_new_day_trades") or 12), 40))
    except (TypeError, ValueError):
        plan["max_new_day_trades"] = 12
    plan["avoid_symbols"] = [str(s).upper().replace(".NS", "") for s in (plan.get("avoid_symbols") or [])][:40]
    plan["avoid_sectors"] = [str(s) for s in (plan.get("avoid_sectors") or [])][:15]

    from services.daytrading import desk as desk_mod
    desk_mod.DAY_PLAN[market] = {"date": today, **{k: plan[k] for k in ("side_bias", "avoid_symbols", "avoid_sectors", "max_new_day_trades")}}
    desk_mod.BRIEFED[market] = today
    await log({"agent": "Hermes", "stage": "morning", "message": f"Today's plan ({name}): {plan.get('briefing', '')} "
               f"Bias {plan['side_bias']}, at most {plan['max_new_day_trades']} new day trades"
               f"{', avoiding ' + ', '.join(plan['avoid_symbols'][:10]) if plan['avoid_symbols'] else ''}"
               f"{', sectors ' + ', '.join(plan['avoid_sectors'][:5]) if plan['avoid_sectors'] else ''}. "
               f"Day desk cleared to trade."[:1500]})

    rep = {"id": f"{today}-{market}-morning-{now.strftime('%H%M')}", "market": market, "kind": "morning",
           "created_at": now.isoformat(), "text": plan.get("briefing", ""), "plan": plan, "views": views,
           "roll_call": org["counts"], "stopped": stopped, "yesterday": {k: v for k, v in yesterday.items() if k != "board_pack"}}
    try:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        md = [f"# Morning session — {name} — {today} {now:%H:%M}", "",
              f"Roll call: {org['counts']['working']} working, {org['counts']['standby']} ready, {len(stopped)} not responding"
              + (f" ({', '.join(stopped)})" if stopped else ""), "", "## Yesterday", "",
              f"- Day desk: {json.dumps(last_day) if last_day else 'no session'}",
              f"- Post-mortem verdicts: {verdicts or 'none'}", f"- Day-desk skip reasons: {skipped or 'none'}", "",
              "## Brainstorm", ""]
        for v in views:
            md += [f"### {v['agent']}", "", str(v.get("view", "")), "",
                   f"- Keep: {'; '.join(map(str, v.get('keep') or [])) or '—'}",
                   f"- Change: {'; '.join(map(str, v.get('change') or [])) or '—'}",
                   f"- Avoid: {', '.join(map(str, (v.get('avoid_symbols') or []) + (v.get('avoid_sectors') or []))) or '—'}",
                   f"- Bias: {v.get('bias', 'BOTH')}", ""]
        md += ["## Hermes's plan", "", str(plan.get("briefing", "")), "",
               f"- Bias: {plan['side_bias']}", f"- Max new day trades: {plan['max_new_day_trades']}",
               f"- Avoid stocks: {', '.join(plan['avoid_symbols']) or '—'}", f"- Avoid sectors: {', '.join(plan['avoid_sectors']) or '—'}",
               f"- Focus: {'; '.join(map(str, plan.get('focus') or [])) or '—'}",
               f"- Accepted: {'; '.join(map(str, plan.get('accepted') or [])) or '—'}",
               f"- Rejected: {'; '.join(map(str, plan.get('rejected') or [])) or '—'}", ""]
        md_dir = REPORTS_DIR / "md"
        md_dir.mkdir(parents=True, exist_ok=True)
        (md_dir / f"{rep['id']}.md").write_text("\n".join(md), encoding="utf-8")
        rep["markdown_file"] = str(md_dir / f"{rep['id']}.md")
        (REPORTS_DIR / f"{rep['id']}.json").write_text(json.dumps(rep, default=str, indent=1), encoding="utf-8")
    except OSError:
        logger.exception("could not save the morning session")
    return rep


async def efficiency_check(sentinel, now: datetime, market_open: bool) -> None:
    """Hermes's half-hourly efficiency check during market hours."""
    from agents.org import company_map
    org = company_map(sentinel.state["log"], now, market_open, bool(sentinel.config.get("enabled")))
    stopped = [n for n in org["nodes"] if n["status"] == "stopped" and n["agent"] != "Owner"]
    busy = sorted((n for n in org["nodes"] if n["today"]), key=lambda n: -n["today"])[:3]
    stop_txt = " (" + ", ".join(f"{n['agent']}: {n['why']}" for n in stopped[:8]) + ")" if stopped else ""
    busy_txt = ", ".join(f"{n['agent']} {n['today']}" for n in busy) or "none"
    await sentinel._log({"agent": "Hermes (Chief Supervisor)", "stage": "efficiency",
                         "message": f"Efficiency check: {org['counts']['working']} working, {org['counts']['standby']} ready, "
                                    f"{len(stopped)} not responding{stop_txt}. Busiest today: {busy_txt}."})
