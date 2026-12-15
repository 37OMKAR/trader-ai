"""Backtest Agency tests: synthetic bars (test fixtures) to check fills, exits, costs and no look-ahead."""

from datetime import datetime, timedelta

import pytest

from packages.market_calendar.calendar import IST_TIMEZONE
from packages.shared_types.market_types import Candle
from services.backtest_agency.agency import COST_PCT, BacktestAgency


def bars(start, rows):
    out = []
    for i, (o, h, l, c) in enumerate(rows):
        out.append(Candle(timestamp=IST_TIMEZONE.localize(start + timedelta(days=i)), open=o, high=h, low=l, close=c, volume=1))
    return out


def test_buy_hits_target_after_costs_and_no_lookahead():
    d0 = datetime(2026, 12, 7)  # Monday
    b = bars(d0, [(100, 130, 90, 100),   # call day: huge range must be IGNORED (look-ahead guard)
                  (100, 103, 99, 102), (102, 107, 101, 106)])
    call = {"symbol": "X", "action": "BUY", "entry_price": 100, "stop_loss": 97, "target_1": 106,
            "recorded_at": IST_TIMEZONE.localize(d0.replace(hour=11)).isoformat(), "confidence": 0.6, "pm_decision": "APPROVE"}
    r = BacktestAgency.simulate(BacktestAgency.__new__(BacktestAgency), call, b, b)
    assert r["exit_reason"] == "TARGET_1" and r["exit_price"] == 106
    assert r["net_return_pct"] == round(6 - COST_PCT, 2)


def test_stop_first_when_both_touched_and_next_open_fill_after_hours():
    d0 = datetime(2026, 12, 7)
    b = bars(d0, [(100, 100, 100, 100), (101, 110, 95, 100)])
    call = {"symbol": "X", "action": "BUY", "entry_price": 100, "stop_loss": 97, "target_1": 106,
            "recorded_at": IST_TIMEZONE.localize(d0.replace(hour=21)).isoformat()}
    r = BacktestAgency.simulate(BacktestAgency.__new__(BacktestAgency), call, b, b)
    assert r["entry_fill"] == 101 and r["exit_reason"] == "STOP" and r["exit_price"] == 97


@pytest.mark.anyio
async def test_full_audit_report(tmp_path, monkeypatch):
    import services.backtest_agency.agency as ag
    from agents.firm_brain import FirmMemory
    mem = FirmMemory(str(tmp_path / "m.json"))
    monkeypatch.setattr(ag, "get_firm_memory", lambda: mem)
    monkeypatch.setattr(ag, "REPORT_DIR", tmp_path / "bt")
    past = (datetime.now(IST_TIMEZONE) - timedelta(days=40)).replace(hour=11)
    for sym, act in (("TCS", "BUY"), ("INFY", "SELL"), ("RELIANCE", "HOLD")):
        e = await mem.record_decision({"symbol": sym, "action": act, "entry_price": 1000.0, "stop_loss": 970.0 if act == "BUY" else 1030.0,
                                       "target_1": 1060.0 if act == "BUY" else 940.0, "confidence": 0.55, "pm_decision": "APPROVE",
                                       "views": {"Technical Analyst": "BULLISH", "Lead Trader": act}})
        e["recorded_at"] = past.isoformat()
    from agents.tests import fake_longcat
    r = await ag.BacktestAgency(llm=fake_longcat.fake_llm()).run()
    assert r["counts"]["calls_recorded"] == 3
    assert "Technical Analyst" in r["agent_scorecard"]
    assert "# Independent Backtest Report" in r["markdown"]
    assert (tmp_path / "bt" / "latest.json").exists()
    assert r["counts"]["graded"] >= 2, r["counts"]
    assert r["agent_scorecard"]["Technical Analyst"]["5d"]["graded"] == 3
