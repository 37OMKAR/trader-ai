"""
Trader Pro — the company map: who sits where, who passes work to whom, and who is working right now.

Status of each agent comes from the live floor log:
  working  (green)  spoke or started thinking in the last 3 minutes
  standby  (yellow) ready: active earlier today, a scheduled role between runs, or the market is closed
  stopped  (red)    its last message was an error, or a role that should be busy has been silent for 90 minutes
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

# Departments in the order the work flows. `scheduled` roles only run at set times (morning, close, weekends).
DEPARTMENTS: List[Dict[str, Any]] = [
    {"id": "board", "name": "Owner", "agents": ["Owner"]},
    {"id": "lead", "name": "Leadership", "agents": ["Hermes", "Hermes (Chief Supervisor)", "Company Brain", "Sentinel"]},
    {"id": "scan", "name": "Market scanning", "agents": ["Market Scanner", "Web Researcher"]},
    {"id": "research", "name": "Research agency", "agents": ["Fundamentals Analyst", "Technical Analyst", "Sentiment Analyst",
                                                           "News & Macro Analyst", "Chart Reader"]},
    {"id": "debate", "name": "Debate chamber", "agents": ["Bullish Researcher", "Bearish Researcher"]},
    {"id": "trading", "name": "Trading desk", "agents": ["Lead Trader"]},
    {"id": "risk", "name": "Risk agency", "agents": ["Aggressive Risk Debator", "Conservative Risk Debator",
                                                    "Neutral Risk Arbiter", "Risk Manager", "Chief Risk Officer"]},
    {"id": "pm", "name": "Portfolio", "agents": ["Portfolio Manager"]},
    {"id": "exec", "name": "Order desk", "agents": ["Autopilot", "Execution Desk"]},
    {"id": "day", "name": "Day-trading head office", "agents": ["Day-Trading Desk", "Intraday Risk Officer"]},
    {"id": "desks", "name": "Day-trading desks (each its own unit)", "agents": ["Strategy Lab", "ORB Desk", "VWAP Pullback Desk",
                                                                             "Mean Reversion Desk", "Gap & Go Desk", "Breakout Desk",
                                                                             "ORB+ Desk (tuned)", "Gap & Go+ Desk (tuned)", "Research Desk"]},
    {"id": "scalp", "name": "Scalping desks (own book)", "agents": ["Scalping Desk", "Nifty Futures Scalping Desk"]},
    {"id": "mcx", "name": "MCX commodities desks (own book, 09:00-23:55)", "agents": ["MCX Energy Desk", "MCX Metals Desk"]},
    {"id": "audit", "name": "Audit & learning", "agents": ["Post-Mortem Analyst", "Post-Trade Reflector", "Backtest Agency",
                                                          "Backtest Chief Auditor"]},
    {"id": "long", "name": "Long-term desk", "agents": ["Multibagger Desk", "Chief Multibagger Strategist",
                                                       "Corporate Research Agent"]},
]

# Who hands work to whom (used to animate messages on the map).
FLOWS: List[List[str]] = [
    ["Sentinel", "Market Scanner"], ["Market Scanner", "Web Researcher"],
    ["Web Researcher", "Fundamentals Analyst"], ["Web Researcher", "Technical Analyst"],
    ["Web Researcher", "Sentiment Analyst"], ["Web Researcher", "News & Macro Analyst"], ["Web Researcher", "Chart Reader"],
    ["Fundamentals Analyst", "Bullish Researcher"], ["Technical Analyst", "Bearish Researcher"],
    ["Sentiment Analyst", "Bullish Researcher"], ["News & Macro Analyst", "Bearish Researcher"],
    ["Chart Reader", "Bullish Researcher"],
    ["Bullish Researcher", "Lead Trader"], ["Bearish Researcher", "Lead Trader"], ["Company Brain", "Lead Trader"],
    ["Lead Trader", "Aggressive Risk Debator"], ["Lead Trader", "Conservative Risk Debator"],
    ["Aggressive Risk Debator", "Neutral Risk Arbiter"], ["Conservative Risk Debator", "Neutral Risk Arbiter"],
    ["Neutral Risk Arbiter", "Risk Manager"], ["Risk Manager", "Portfolio Manager"],
    ["Portfolio Manager", "Hermes (Chief Supervisor)"], ["Hermes (Chief Supervisor)", "Autopilot"],
    ["Autopilot", "Execution Desk"],
    ["Sentinel", "Day-Trading Desk"], ["Strategy Lab", "Day-Trading Desk"],
    ["Day-Trading Desk", "ORB Desk"], ["Day-Trading Desk", "VWAP Pullback Desk"], ["Day-Trading Desk", "Mean Reversion Desk"],
    ["Day-Trading Desk", "Gap & Go Desk"], ["Day-Trading Desk", "Breakout Desk"],
    ["ORB Desk", "Intraday Risk Officer"], ["VWAP Pullback Desk", "Intraday Risk Officer"], ["Mean Reversion Desk", "Intraday Risk Officer"],
    ["Gap & Go Desk", "Intraday Risk Officer"], ["Breakout Desk", "Intraday Risk Officer"],
    ["Day-Trading Desk", "ORB+ Desk (tuned)"], ["Day-Trading Desk", "Gap & Go+ Desk (tuned)"], ["Day-Trading Desk", "Research Desk"],
    ["Portfolio Manager", "Research Desk"], ["ORB+ Desk (tuned)", "Intraday Risk Officer"], ["Gap & Go+ Desk (tuned)", "Intraday Risk Officer"],
    ["Research Desk", "Intraday Risk Officer"],
    ["Day-Trading Desk", "Post-Mortem Analyst"], ["Day-Trading Desk", "Hermes"],
    ["Strategy Lab", "Scalping Desk"], ["Strategy Lab", "Nifty Futures Scalping Desk"],
    ["Scalping Desk", "Day-Trading Desk"], ["MCX Energy Desk", "Day-Trading Desk"], ["MCX Metals Desk", "Day-Trading Desk"],
    ["Strategy Lab", "MCX Energy Desk"], ["Strategy Lab", "MCX Metals Desk"], ["Nifty Futures Scalping Desk", "Day-Trading Desk"], ["Execution Desk", "Post-Trade Reflector"],
    ["Post-Mortem Analyst", "Hermes"], ["Post-Trade Reflector", "Hermes"], ["Backtest Agency", "Backtest Chief Auditor"],
    ["Backtest Chief Auditor", "Hermes"], ["Chief Risk Officer", "Hermes"],
    ["Multibagger Desk", "Chief Multibagger Strategist"], ["Corporate Research Agent", "Chief Multibagger Strategist"],
    ["Chief Multibagger Strategist", "Hermes"],
    ["Hermes", "Owner"], ["Hermes", "Sentinel"], ["Hermes", "Company Brain"],
]

SCHEDULED = {"Post-Mortem Analyst", "Post-Trade Reflector", "Backtest Agency", "Backtest Chief Auditor", "Chief Risk Officer",
             "Multibagger Desk", "Chief Multibagger Strategist", "Corporate Research Agent", "Owner", "Execution Desk",
             "Autopilot", "Company Brain"}
ON_CALL = {"Day-Trading Desk", "Intraday Risk Officer", "Web Researcher", "Chart Reader", "Strategy Lab", "ORB Desk", "VWAP Pullback Desk",
           "Mean Reversion Desk", "Gap & Go Desk", "Breakout Desk", "Scalping Desk", "Nifty Futures Scalping Desk",
           "ORB+ Desk (tuned)", "Gap & Go+ Desk (tuned)", "Research Desk", "MCX Energy Desk", "MCX Metals Desk"}  # only called when another agent needs them
WORKING = timedelta(minutes=3)
SILENT_LIMIT = timedelta(minutes=90)


def _t(s: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s))
    except ValueError:
        return None


def company_map(log: List[Dict[str, Any]], now: datetime, market_open: bool, enabled: bool,
                overrides: Optional[Dict[str, tuple]] = None) -> Dict[str, Any]:
    day = now.date().isoformat()
    last: Dict[str, Dict[str, Any]] = {}
    spoke: Dict[str, Dict[str, Any]] = {}
    today: Dict[str, int] = {}
    for ev in log:
        a = ev.get("agent")
        if not a:
            continue
        last[a] = ev
        if ev.get("kind") != "thinking":
            spoke[a] = ev
            if str(ev.get("time", ""))[:10] == day:
                today[a] = today.get(a, 0) + 1

    nodes = []
    counts = {"working": 0, "standby": 0, "stopped": 0}
    for dept in DEPARTMENTS:
        for a in dept["agents"]:
            ev = last.get(a)
            t = _t(ev.get("time")) if ev else None
            age = (now - t) if t else None
            if a == "Owner":
                status, why = "standby", "you"
            elif not enabled:
                status, why = "stopped", "autopilot is off"
            elif overrides and a in overrides and not (age is not None and age < WORKING):
                status, why = overrides[a]
            elif ev and ev.get("kind") == "error" and age is not None and age < timedelta(minutes=10):
                status, why = "stopped", "last message was an error"
            elif age is not None and age < WORKING:
                status, why = "working", "thinking now" if ev.get("kind") == "thinking" else "just reported"
            elif a in SCHEDULED or a in ON_CALL or not market_open:
                status, why = "standby", ("runs at set times" if a in SCHEDULED else "on call: works when a trade or committee needs it"
                                          if a in ON_CALL else "market closed")
            elif age is not None and age < SILENT_LIMIT:
                status, why = "standby", f"between jobs ({int(age.total_seconds() // 60)} min ago)"
            else:
                status, why = "stopped", "silent for 90+ minutes in market hours" if age else "no activity yet"
            counts[status] += 1
            s = spoke.get(a)
            nodes.append({"agent": a, "dept": dept["id"], "status": status, "why": why,
                          "last_at": ev.get("time") if ev else None, "today": today.get(a, 0),
                          "last_message": (str(s.get("message", ""))[:240] if s else None),
                          "symbol": (s or {}).get("symbol")})

    # recent hand-offs: an event from agent B shortly after one from A, where A -> B is a known flow
    flows = {(a, b) for a, b in FLOWS}
    recent = [e for e in log[-400:] if (t := _t(e.get("time"))) and now - t < timedelta(minutes=2)]
    moving = []
    for i, e in enumerate(recent):
        b = e.get("agent")
        for prev in reversed(recent[max(0, i - 25):i]):
            if (prev.get("agent"), b) in flows:
                moving.append({"from": prev["agent"], "to": b, "at": e.get("time"), "symbol": e.get("symbol")})
                break
    return {"generated_at": now.isoformat(), "market_open": market_open, "enabled": enabled,
            "departments": [{"id": d["id"], "name": d["name"], "agents": d["agents"]} for d in DEPARTMENTS],
            "flows": FLOWS, "nodes": nodes, "counts": counts, "moving": moving[-60:]}
