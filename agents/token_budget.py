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
import logging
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


def _paused_marker() -> Path:
    return _path().with_suffix(".PAUSED")


def _empty() -> Dict[str, Any]:
    return {"total": 0, "calls": 0, "by_day": {}, "by_agent": {}, "committees": 0, "committee_tokens": 0}


def _load() -> Dict[str, Any]:
    """Fails CLOSED: an unreadable ledger is moved aside and spending stops until a person checks it."""
    p = _path()
    if not p.exists():
        return _empty()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        bad = p.with_suffix(f".corrupt-{datetime.now(IST_TIMEZONE):%Y%m%d%H%M%S}.json")
        try:
            p.replace(bad)
        except OSError:
            pass
        _paused_marker().write_text(f"Ledger unreadable ({exc}); moved to {bad.name}. Delete this file to resume.",
                                    encoding="utf-8")
        raise BudgetExhausted(f"Token ledger was unreadable ({exc}); moved to {bad.name}. Spending is paused: "
                              f"restore it or delete it to start a new count.") from exc


class _FileLock:
    """Cross-process lock (API, CLI and the Hermes MCP server share one ledger)."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.path, "a+")
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    self.f.seek(0)
                    msvcrt.locking(self.f.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    continue
        else:
            import fcntl
            fcntl.flock(self.f.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        try:
            if os.name == "nt":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_UN)
        finally:
            self.f.close()


def _save(d: Dict[str, Any]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(p)


def record(agent: str, tokens: int) -> None:
    """Never lets a bookkeeping error lose an answer that was already paid for (logs loudly instead)."""
    try:
        _record(agent, tokens)
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("market_ai.token_budget").error("could not record %s tokens for %s: %s", tokens, agent, exc)


def _record(agent: str, tokens: int) -> None:
    if tokens <= 0:
        return
    if _paused_marker().exists():  # never rebuild a ledger from zero while a person is checking the old one
        with open(_path().with_suffix(".while_paused.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"agent": agent, "tokens": tokens, "at": datetime.now(IST_TIMEZONE).isoformat()}) + "\n")
        return
    with _LOCK, _FileLock(_path().with_suffix(".lock")):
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
    with _LOCK, _FileLock(_path().with_suffix(".lock")):
        d = _load()
        d["committees"] = d.get("committees", 0) + 1
        d["committee_tokens"] = d.get("committee_tokens", 0) + max(0, tokens)
        _save(d)


def check() -> None:
    """Raise if the budget or today's cap is used up. Called before every LongCat request."""
    if _paused_marker().exists():
        raise BudgetExhausted("Token spending is PAUSED: " + _paused_marker().read_text(encoding="utf-8")[:300])
    with _LOCK, _FileLock(_path().with_suffix(".lock")):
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
    try:
        if _paused_marker().exists():
            raise BudgetExhausted("PAUSED: " + _paused_marker().read_text(encoding="utf-8")[:300])
        with _LOCK, _FileLock(_path().with_suffix(".lock")):
            d = _load()
    except BudgetExhausted as exc:
        return {"error": str(exc), "budget": budget(), "used": None, "remaining": None, "today": None,
                "daily_limit": daily_limit(), "by_agent": {}, "by_day": {}}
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
