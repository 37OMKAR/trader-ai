"""The firm's latest research view per stock, built from the committee case files, for the day desk."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

CASES_DIR = Path(os.getenv("CASES_DIR", "artifacts/committee"))
MAX_AGE_DAYS = 7
_INDEX: Dict[str, Any] = {"built": 0.0, "views": {}, "seen": set()}

BULL = ("BUY", "STRONG_BUY", "BULLISH", "UPTREND", "STRONG_UPTREND", "ACCUMULATE", "OVERWEIGHT", "POSITIVE")
BEAR = ("SELL", "STRONG_SELL", "BEARISH", "DOWNTREND", "STRONG_DOWNTREND", "REDUCE", "UNDERWEIGHT", "NEGATIVE", "AVOID")


def _lean(v: Any) -> int:
    s = str(v or "").upper().replace(" ", "_")
    if any(s.startswith(b) for b in BULL):
        return 1
    if any(s.startswith(b) for b in BEAR):
        return -1
    return 0


def view_from_case(c: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    sym = c.get("symbol")
    if not sym:
        return None
    rep = c.get("analyst_reports") or {}
    t, pm = c.get("trade_proposal") or {}, c.get("portfolio_decision") or {}
    v = {"symbol": sym, "at": c.get("timestamp") or (c.get("summary") or {}).get("started_at"),
         "decision_id": c.get("decision_id"),
         "trader": t.get("action"), "pm": pm.get("decision"),
         "fundamentals": (rep.get("fundamentals") or {}).get("rating"),
         "technicals": (rep.get("technicals") or {}).get("trend"),
         "sentiment": (rep.get("sentiment") or {}).get("sentiment_classification"),
         "chart": (rep.get("chart") or {}).get("bias")}
    votes = [_lean(v["trader"]), _lean(v["fundamentals"]), _lean(v["technicals"]), _lean(v["sentiment"]), _lean(v["chart"])]
    v["score"] = sum(votes)  # -5 (all bearish) .. +5 (all bullish)
    v["lean"] = "BULLISH" if v["score"] >= 2 else "BEARISH" if v["score"] <= -2 else "MIXED"
    return v


def _rebuild() -> None:
    if time.time() - _INDEX["built"] < 60 or not CASES_DIR.exists():
        return
    for f in CASES_DIR.glob("*.json"):
        if f.name in _INDEX["seen"]:
            continue
        try:
            v = view_from_case(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
        _INDEX["seen"].add(f.name)
        if v and (v["symbol"] not in _INDEX["views"] or str(v["at"]) > str(_INDEX["views"][v["symbol"]]["at"])):
            _INDEX["views"][v["symbol"]] = v
    _INDEX["built"] = time.time()


def latest(sym: str) -> Optional[Dict[str, Any]]:
    _rebuild()
    v = _INDEX["views"].get(sym)
    if not v or not v.get("at"):
        return None
    try:
        at = datetime.fromisoformat(str(v["at"]))
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - at > timedelta(days=MAX_AGE_DAYS):
            return None
    except ValueError:
        return None
    return v


def all_recent() -> Dict[str, Dict[str, Any]]:
    """Every stock with a committee view from the last 7 days."""
    _rebuild()
    return {sym: v for sym in list(_INDEX["views"]) if (v := latest(sym))}
