"""
Trader Pro — trade post-mortems: every closed trade is audited, back-tested and turned into a lesson.

For each day-desk trade:
  1. Replay test: the same entry rule is replayed on the stock's last ~60 sessions of 5-minute bars (first
     signal each day, same side, same stop / 2R target / square-off rules, same costs). This shows whether the
     setup has worked on this stock before, or whether today's result was luck either way.
  2. Post-Mortem Analyst (LongCat): reads the entry logic, the readings, the AI risk officer's check, the
     outcome and the replay, and writes: what went right, what went wrong, verdict, and a one-line lesson.
  3. The lesson is saved to firm memory. Every committee agent and the Intraday Risk Officer read the latest
     lessons for a stock (and firm-wide) before deciding, so the firm learns from its own trades.
For swing trades opened today the record notes the committee's logic and the open P&L; the Post-Trade
Reflector grades them once they have had time to work.
Everything is written to a Markdown file per market per day (artifacts/reports/md/) for review and training.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Dict, List

import numpy as np

logger = logging.getLogger("market_ai.postmortem")

PM_SCHEMA = """{
  "verdict": "GOOD_TRADE (right process, right result) | GOOD_LOSS (right process, unlucky) | LUCKY_WIN (bad process, won anyway) | BAD_TRADE (bad process, lost)",
  "what_went_right": "1-2 sentences",
  "what_went_wrong": "1-2 sentences, or 'nothing material'",
  "lesson": "one concrete, reusable rule of thumb for this stock or setup (max 30 words)",
  "rule_change": "a specific change to test in the desk's rules, or 'none'"
}"""


def _replay(sym: str, side: str, market: str) -> Dict[str, Any]:
    """Replay the desk's entry rule on ~60 sessions of 5-minute bars."""
    import yfinance as yf
    from packages.market_data.universe import to_yahoo
    from services.daytrading import desk as D
    df = yf.download(to_yahoo(sym), period="60d", interval="5m", auto_adjust=False, progress=False)
    if df is None or df.empty:
        return {"available": False, "reason": "no 5-minute history"}
    if hasattr(df.columns, "levels"):
        df.columns = [c[0] for c in df.columns]
    df = df.dropna(subset=["Close"])
    days = sorted(set(df.index.date))
    cost = D.COST[market]
    results: List[float] = []
    outcomes = {"TARGET": 0, "STOP": 0, "SQUARE_OFF": 0}
    prev_close = None
    warm = None
    for day in days:
        g = df[df.index.date == day]
        o, h, l, c, v = (g[k].to_numpy(float) for k in ("Open", "High", "Low", "Close", "Volume"))
        if prev_close is not None and len(c) > 30:
            for i in range(D.MIN_TODAY_BARS - 1, len(c) - 4):  # the desk does not enter near the close
                s = D.signal(o[:i + 1], h[:i + 1], l[:i + 1], c[:i + 1], v[:i + 1], prev_close, warm)
                if s["side"] != side:
                    continue
                entry = c[i]
                dist = max(1.5 * s["atr"], max(D.MIN_STOP_PCT[market], 6 * cost) * entry)
                sign = 1 if side == "LONG" else -1
                stop, target = entry - sign * dist, entry + sign * 2 * dist
                exit_px, why = c[-1], "SQUARE_OFF"
                for j in range(i + 1, len(c)):
                    if (l[j] <= stop) if sign > 0 else (h[j] >= stop):
                        exit_px, why = stop, "STOP"
                        break
                    if (h[j] >= target) if sign > 0 else (l[j] <= target):
                        exit_px, why = target, "TARGET"
                        break
                r = (sign * (exit_px - entry) - cost * (entry + exit_px)) / dist
                results.append(float(r))
                outcomes[why] += 1
                break  # first signal of the day only
        prev_close = c[-1] if len(c) else prev_close
        if len(c):
            warm = {"c": c, "h": h, "l": l, "v": v}
    n = len(results)
    if not n:
        return {"available": True, "sessions": len(days), "signals": 0, "note": "the rule never fired on this stock"}
    return {"available": True, "sessions": len(days), "signals": n, **{k.lower(): v for k, v in outcomes.items()},
            "win_rate_pct": round(100 * sum(1 for r in results if r > 0) / n, 1),
            "expectancy_R": round(float(np.mean(results)), 2), "total_R": round(float(np.sum(results)), 2)}


async def replay(sym: str, side: str, market: str) -> Dict[str, Any]:
    try:
        return await asyncio.wait_for(asyncio.to_thread(_replay, sym, side, market), 60)
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": str(exc)[:160]}


async def day_postmortems(market: str, day: str, llm) -> List[Dict[str, Any]]:
    """Audit, replay-test and learn from every day-desk trade closed on `day`."""
    from agents.firm_brain import get_firm_memory
    from services.daytrading.desk import get_desk
    trades = [t for t in get_desk().status()[market]["recent_trades"]
              if str(t.get("entry_time", ""))[:10] == day and t.get("exit_price") is not None]
    mem = get_firm_memory()
    sem = asyncio.Semaphore(4)

    async def one(t: Dict[str, Any]) -> Dict[str, Any]:
        async with sem:
            rp = await replay(t["symbol"], t["side"], market)
            facts = {"trade": {k: t.get(k) for k in ("symbol", "side", "quantity", "entry_price", "entry_time", "stop",
                                                    "target", "exit_price", "exit_time", "exit_reason", "pnl", "pnl_pct",
                                                    "fees", "why", "plan", "signal")},
                     "replay_of_same_rule_last_60_sessions": rp,
                     "past_lessons": [l.get("lesson") for l in mem.lessons(t["symbol"], 3)]}
            try:
                pm = await llm.generate_json(
                    "You are the Post-Mortem Analyst of an intraday desk. Judge the PROCESS separately from the RESULT. "
                    "Use the entry readings, the risk plan, the AI check, how it exited and the replay of the same rule "
                    "on this stock's last 60 sessions (positive expectancy_R means the setup has an edge here). "
                    "Be specific and short; the lesson must be reusable.",
                    json.dumps(facts, default=str)[:9000], PM_SCHEMA, temperature=0.2, agent="Post-Mortem Analyst",
                    deep=False)
            except Exception as exc:  # noqa: BLE001
                pm = {"verdict": "UNREVIEWED", "what_went_right": "", "what_went_wrong": f"review failed: {exc}"[:200],
                      "lesson": "", "rule_change": "none"}
            if pm.get("lesson"):
                await mem.add_lesson({"symbol": t["symbol"], "source": "day desk post-mortem", "setup": f"intraday {t['side'].lower()}",
                                      "verdict": pm.get("verdict"), "pnl": t.get("pnl"), "lesson": pm["lesson"],
                                      "rule_change": pm.get("rule_change")})
            return {"trade": facts["trade"], "replay": rp, "review": pm}
    return list(await asyncio.gather(*(one(t) for t in trades)))


def _money(v: Any, cur: str) -> str:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return "—"
    return f"{'-' if n < 0 else ''}{cur}{abs(n):,.2f}"


def markdown(rep: Dict[str, Any]) -> str:
    """The full board pack as Markdown: report, risk view, audit view, every trade's post-mortem, raw facts."""
    m = rep["market"]
    cur = "$" if m == "US" else "₹"
    f = rep.get("facts", {})
    L: List[str] = [f"# Trader Pro board pack — {'India' if m == 'IN' else 'US'} — {rep['created_at'][:16].replace('T', ' ')}",
                    "", "_Paper trading only. Written from the firm's own records._", ""]
    L += ["## 1. Hermes reports to the owner", "", rep.get("text") or "—", ""]
    if rep.get("risk_view"):
        L += ["## 2. Risk team review (Chief Risk Officer)", "", rep["risk_view"], ""]
    if rep.get("audit_view"):
        L += ["## 3. Audit team review (independent Chief Auditor)", "", rep["audit_view"], ""]
        am = rep.get("audit_metrics") or {}
        if am.get("metrics"):
            L += ["### Audit metrics", "", "```json", json.dumps({k: am.get(k) for k in ("counts", "metrics", "agent_scorecard")}, indent=1, default=str)[:12000], "```", ""]
    L += ["## 4. Agency scorecards", "", "```json", json.dumps(rep.get("scorecards"), indent=1, default=str), "```", ""]
    pms = rep.get("postmortems") or []
    L += [f"## 5. Trade post-mortems — day desk ({len(pms)} closed trades)", ""]
    for i, p in enumerate(pms, 1):
        t, rp, rv = p["trade"], p["replay"], p["review"]
        sig = t.get("signal") or {}
        L += [f"### {i}. {t['symbol']} — {'Long' if t['side'] == 'LONG' else 'Short'} x{t['quantity']} — {rv.get('verdict')} — P&L {_money(t.get('pnl'), cur)}",
              "",
              f"- **Entry** {t.get('entry_time', '')[11:16]} at {t.get('entry_price')}; stop {t.get('stop')}, target {t.get('target')}",
              f"- **Exit** {str(t.get('exit_time', ''))[11:16]} at {t.get('exit_price')} ({t.get('exit_reason')}); fees {_money(t.get('fees'), cur)}",
              f"- **Logic at entry**: {t.get('why')}"]
        if sig.get("rules"):
            L.append("- **Rules that fired**: " + "; ".join(sig["rules"]))
        if (t.get("plan") or {}).get("stop_basis"):
            pl = t["plan"]
            L.append(f"- **Risk plan**: stop basis {pl.get('stop_basis')}, money at risk {_money(pl.get('risk_amount'), cur)}, "
                     f"position {_money(pl.get('position_value'), cur)}, est. round-trip fees {_money(pl.get('round_trip_cost_est'), cur)}")
        if sig.get("ai_check"):
            L.append(f"- **AI risk officer**: {sig['ai_check'].get('decision')} — {sig['ai_check'].get('reason')}")
        if rp.get("available") and rp.get("signals"):
            L.append(f"- **Replay test (same rule, last {rp['sessions']} sessions)**: {rp['signals']} signals, win rate {rp['win_rate_pct']}%, "
                     f"expectancy {rp['expectancy_R']}R per trade (targets {rp.get('target', 0)}, stops {rp.get('stop', 0)}, square-offs {rp.get('square_off', 0)})")
        else:
            L.append(f"- **Replay test**: {rp.get('note') or rp.get('reason') or 'not available'}")
        L += [f"- **What went right**: {rv.get('what_went_right')}",
              f"- **What went wrong**: {rv.get('what_went_wrong')}",
              f"- **Lesson saved to memory**: {rv.get('lesson')}",
              f"- **Rule change to test**: {rv.get('rule_change')}", ""]
    swings = f.get("committee_decisions_today") or []
    L += [f"## 6. Committee decisions ({len(swings)})", ""]
    for r in swings:
        L.append(f"- **{r.get('symbol')}** {r.get('action')} (confidence {r.get('confidence')}) → {r.get('pm_decision')}"
                 f"{' · order ' + str(r.get('paper')) if r.get('paper') else ''}: {str(r.get('memo') or '')[:400]}")
    L += ["", "## 7. Raw facts", "", "```json", json.dumps({k: v for k, v in f.items() if k not in ("risk_team_view", "audit_team_view")},
                                                           indent=1, default=str)[:40000], "```", ""]
    return "\n".join(L)
