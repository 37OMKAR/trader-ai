"""
Market AI — LongCat token budget ledger.

Every LongCat answer's tokens are counted here and saved to disk, so usage survives restarts.
Two limits protect the prepaid budget:
    LONGCAT_TOKEN_BUDGET        total tokens bought (default 52,000,000)
    LONGCAT_DAILY_TOKEN_LIMIT   max tokens per IST day (default 1,500,000; 0 = no daily cap)
When a limit is reached, LLM calls stop with a clear message instead of silently spending.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from packages.market_calendar.calendar import IST_TIMEZONE

_LOCK = threading.Lock()


def _path() -> Path:
    return Path(os.getenv("TOKEN_LEDGER_PATH", "artifacts/memory/token_ledger.json"))


def budget() -> int:
    return int(float(os.getenv("LONGCAT_TOKEN_BUDGET", "52000000")))


def daily_limit() -> int:
    return int(float(os.getenv("LONGCAT_DAILY_TOKEN_LIMIT", "1500000")))


def _today() -> str:
    return datetime.now(IST_TIMEZONE).date().isoformat()


def _load() -> Dict[str, Any]:
    p = _path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {"total": 0, "calls": 0, "by_day": {}, "by_agent": {}, "committees": 0, "committee_tokens": 0}


def _save(d: Dict[str, Any]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


def record(agent: str, tokens: int) -> None:
    if tokens <= 0:
        return
    with _LOCK:
        d = _load()
        d["total"] += tokens
        d["calls"] += 1
        day = _today()
        d["by_day"][day] = d["by_day"].get(day, 0) + tokens
        d["by_day"] = dict(sorted(d["by_day"].items())[-90:])
        a = agent.split(":")[0]
        d["by_agent"][a] = d["by_agent"].get(a, 0) + tokens
        _save(d)


def record_committee(tokens: int) -> None:
    """Called once per finished committee run, so the portal can estimate the cost of a run."""
    with _LOCK:
        d = _load()
        d["committees"] = d.get("committees", 0) + 1
        d["committee_tokens"] = d.get("committee_tokens", 0) + max(0, tokens)
        _save(d)


def check() -> None:
    """Raise if the budget or today's cap is used up. Called before every LongCat request."""
    d = _load()
    if d["total"] >= budget():
        raise BudgetExhausted(f"LongCat token budget used up ({d['total']:,} of {budget():,}). "
                              "Raise LONGCAT_TOKEN_BUDGET in .env after topping up.")
    lim = daily_limit()
    today = d["by_day"].get(_today(), 0)
    if lim and today >= lim:
        raise BudgetExhausted(f"Today's LongCat token limit reached ({today:,} of {lim:,}). "
                              "It resets at midnight IST; change LONGCAT_DAILY_TOKEN_LIMIT in .env to allow more.")


def status() -> Dict[str, Any]:
    d = _load()
    days = d["by_day"]
    recent = list(days.values())[-7:]
    avg_day = sum(recent) / len(recent) if recent else 0
    left = max(0, budget() - d["total"])
    per_committee = round(d["committee_tokens"] / d["committees"]) if d.get("committees") else None
    return {
        "budget": budget(), "used": d["total"], "remaining": left,
        "used_pct": round(d["total"] / budget() * 100, 2) if budget() else None,
        "today": days.get(_today(), 0), "daily_limit": daily_limit(),
        "avg_per_day_7d": round(avg_day),
        "days_left_at_current_rate": round(left / avg_day) if avg_day else None,
        "calls": d["calls"], "tokens_per_committee": per_committee,
        "committees_left": (left // per_committee) if per_committee else None,
        "by_agent": dict(sorted(d["by_agent"].items(), key=lambda kv: -kv[1])),
        "by_day": days,
    }


class BudgetExhausted(Exception):
    pass
