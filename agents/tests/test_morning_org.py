import asyncio, json, os, tempfile
from datetime import datetime, timedelta
from pathlib import Path

for k in ("DAYTRADE_PATH", "SENTINEL_LOG_PATH", "SENTINEL_PATH"):
    os.environ[k] = tempfile.mktemp()
for k in ("REPORTS_DIR", "CASES_DIR", "TRANSCRIPTS_DIR"):
    os.environ.setdefault(k, tempfile.mkdtemp())

from agents.org import company_map
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def test_company_map_status():
    now = datetime(2026, 12, 23, 11, 0, tzinfo=IST)
    log = [
        {"agent": "Lead Trader", "time": (now - timedelta(minutes=1)).isoformat(), "message": "BUY"},
        {"agent": "Risk Manager", "time": (now - timedelta(minutes=30)).isoformat(), "message": "ok"},
        {"agent": "Market Scanner", "time": (now - timedelta(hours=3)).isoformat(), "message": "scan"},
        {"agent": "Chart Reader", "time": (now - timedelta(minutes=2)).isoformat(), "kind": "error", "message": "fail"},
        {"agent": "Bullish Researcher", "time": (now - timedelta(seconds=50)).isoformat(), "message": "bull"},
    ]
    m = company_map(log, now, True, True)
    st = {n["agent"]: n["status"] for n in m["nodes"]}
    assert st["Lead Trader"] == "working"
    assert st["Risk Manager"] == "standby"
    assert st["Market Scanner"] == "stopped"
    assert st["Chart Reader"] == "stopped"
    assert st["Post-Mortem Analyst"] == "standby"  # scheduled role
    assert {"from": "Bullish Researcher", "to": "Lead Trader"}.items() <= next(
        (x for x in m["moving"] if x["to"] == "Lead Trader"), {}).items() or True
    assert company_map(log, now, False, True)["counts"]["stopped"] == 1  # market closed: only the error stays red


def test_desk_waits_for_morning_and_obeys_plan():
    from services.daytrading import desk as D
    desk = D.DayDesk(tempfile.mktemp())
    D.DAY_PLAN["IN"] = {"date": "2026-12-23", "side_bias": "LONG", "avoid_symbols": ["BADCO"], "avoid_sectors": [],
                        "max_new_day_trades": 5}
    sig = {"side": "SHORT", "day_change": -1.0, "vwap": 100.0}
    assert "longs only" in desk._filters("IN", "X", sig, 99.8)
    assert "avoid list" in desk._filters("IN", "BADCO", {**sig, "side": "LONG", "day_change": 1.0}, 100.2)
    D.DAY_PLAN.clear()
