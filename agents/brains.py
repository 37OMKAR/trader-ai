"""
Trader Pro — brain allocation: which LongCat model each agent thinks with.

Three tiers:
  deep   LongCat-2.5 with its full reasoning: 1.6T-parameter model built for long, multi-step agent work.
         For the people who commit money or set direction.
  fast   LongCat-2.5 with the long hidden reasoning switched off: same model, quicker, fewer tokens.
         For arguments and checks that need judgement but not a long chain of thought.
  flash  LongCat-2.6-Flash-Preview: faster again and billed at half. For reading data and writing summaries.

Defaults below; the owner can change any agent from Settings -> Brains (saved to artifacts/memory/brains.json).
Agents not listed use "deep" if their code marks them deep, otherwise "fast".
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

TIERS = ("deep", "fast", "flash")
_LOCK = threading.Lock()

# (agent name or prefix, default tier, what it does)
ROSTER: List[tuple] = [
    ("Hermes", "deep", "Chief agent: plans, calls tools, runs the firm from chat"),
    ("Hermes subagent", "flash", "Parallel helpers Hermes spawns for one focused job"),
    ("Hermes (Chief Supervisor)", "fast", "Opens and closes each committee, writes the executive memo"),
    ("Company Brain", "deep", "Sets the daily house view from the live market"),
    ("Fundamentals Analyst", "flash", "Reads valuation, quality and growth numbers"),
    ("Technical Analyst", "flash", "Reads moving averages, momentum, levels"),
    ("Sentiment Analyst", "flash", "Reads price action, volume, options positioning"),
    ("News & Macro Analyst", "flash", "Reads headlines, flows, macro"),
    ("Corporate Research Agent", "flash", "Summarises web research (Decodo) on the company"),
    ("Chart Reader", "deep", "Looks at the price chart image (LongCat-2.5 vision)"),
    ("Bullish Researcher", "fast", "Argues the case for the trade"),
    ("Bearish Researcher", "fast", "Argues the case against"),
    ("Lead Trader", "deep", "Decides BUY / SELL / HOLD and the levels"),
    ("Aggressive Risk Debator", "fast", "Risk officer pushing for size"),
    ("Conservative Risk Debator", "fast", "Risk officer pushing for caution"),
    ("Neutral Risk Arbiter", "deep", "Settles the risk debate and the size"),
    ("Portfolio Manager", "deep", "Final approval; places the paper order"),
    ("Post-Trade Reflector", "fast", "Grades past decisions and writes lessons"),
    ("Intraday Risk Officer", "flash", "Vetoes day-desk signals on news or context"),
    ("Chief Multibagger Strategist", "deep", "Weighs the 12 lenses, sets honest long-term odds"),
    ("Multibagger lens analysts", "fast", "The 12 investor-style lenses on each finalist"),
    ("Backtest Chief Auditor", "deep", "Writes the independent audit opinion"),
    ("Chief Risk Officer", "deep", "Reviews the whole firm's risk for the board pack"),
    ("Post-Mortem Analyst", "fast", "Audits each closed trade: process vs result, lesson for memory"),
    ("Strategy Engineer", "flash", "Turns a plain-English idea into strategy rules"),
]
_MB_LENS_SUFFIXES = ("Analyst", "Hunter", "Specialist", "(Wipeout Risk)")


def _path() -> Path:
    return Path(os.getenv("BRAINS_PATH", "artifacts/memory/brains.json"))


def _overrides() -> Dict[str, str]:
    p = _path()
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _roster_key(agent: str) -> Optional[str]:
    names = [r[0] for r in ROSTER]
    if agent in names:
        return agent
    base = agent.split(":")[0].strip()
    if base in names:
        return base
    if base not in names and base.endswith(_MB_LENS_SUFFIXES) and not base.startswith(
            ("Fundamentals", "Technical", "Sentiment", "Forensic Accounting")):
        return "Multibagger lens analysts"
    return None


def tier_for(agent: str, code_default_deep: bool = True) -> str:
    """The tier an agent should use right now."""
    key = _roster_key(agent or "")
    ov = _overrides()
    if key and key in ov and ov[key] in TIERS:
        return ov[key]
    if agent in ov and ov[agent] in TIERS:
        return ov[agent]
    if key:
        return next(r[1] for r in ROSTER if r[0] == key)
    return "deep" if code_default_deep else "fast"


def roster() -> List[Dict[str, str]]:
    ov = _overrides()
    return [{"agent": n, "default": d, "tier": ov.get(n, d), "role": role} for n, d, role in ROSTER]


def set_tier(agent: str, tier: str) -> Dict[str, str]:
    if tier not in TIERS:
        raise ValueError(f"tier must be one of {TIERS}")
    if agent not in [r[0] for r in ROSTER]:
        raise ValueError("unknown agent")
    with _LOCK:
        ov = _overrides()
        default = next(r[1] for r in ROSTER if r[0] == agent)
        if tier == default:
            ov.pop(agent, None)
        else:
            ov[agent] = tier
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(ov, indent=1), encoding="utf-8")
        tmp.replace(p)
    return next(r for r in roster() if r["agent"] == agent)


def chart_reader_on() -> bool:
    return _overrides().get("__chart_reader") == "on"


def set_chart_reader(on: bool) -> None:
    with _LOCK:
        ov = _overrides()
        if on:
            ov["__chart_reader"] = "on"
        else:
            ov.pop("__chart_reader", None)
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(ov, indent=1), encoding="utf-8")
