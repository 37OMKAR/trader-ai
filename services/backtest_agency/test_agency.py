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
                                       "target_1": 1060.0 if act == "BUY" else 940.0, "confidence": 0.55, "pm_decision": "APPROVE", "data_mode": "SIMULATED_TEST_DATA",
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


@pytest.mark.anyio
async def test_multibagger_picks_graded_fairly(tmp_path, monkeypatch):
    """Entry = next open; NIFTY over the same sessions; delisted picks graded as losses; repeats counted once."""
    import json
    import agents.multibagger.agency as mb
    import services.backtest_agency.agency as ag
    monkeypatch.setattr(mb, "DIR", tmp_path)
    picked = IST_TIMEZONE.localize(datetime(2026, 1, 5, 18, 0))
    picks = [{"run_id": "R1", "symbol": "GOOD", "picked_at": picked.isoformat(), "price_at_pick": 100.0,
              "verdict": "STARTER_POSITION", "expected_multiple": 2.0, "views": {"Moat": "YES"}},
             {"run_id": "R2", "symbol": "GOOD", "picked_at": picked.isoformat(), "price_at_pick": 100.0,
              "verdict": "STARTER_POSITION", "expected_multiple": 2.0, "views": {"Moat": "YES"}},
             {"run_id": "R1", "symbol": "GONE", "picked_at": picked.isoformat(), "price_at_pick": 50.0,
              "verdict": "STARTER_POSITION", "expected_multiple": 2.0, "views": {}}]
    (tmp_path / "picks.json").write_text(json.dumps(picks))
    start = datetime(2026, 1, 1)
    good = bars(start, [(100, 100, 100, 100)] * 4 + [(110, 112, 108, 110)] + [(110, 220, 110, 200)] * 60)
    nifty = bars(start, [(1000, 1000, 1000, 1000)] * 4 + [(1050, 1050, 1050, 1050)] + [(1050, 1100, 1050, 1100)] * 60)
    gone = bars(start, [(50, 50, 50, 40)] * 4)          # stopped trading the day before the pick

    class P:
        provider_name = "test"

        async def get_history(self, sym, tf, start_date=None, limit=100, **k):
            return {"GOOD": good, "NIFTY 50": nifty, "GONE": gone}[sym]
    agency = ag.BacktestAgency.__new__(ag.BacktestAgency)
    agency.provider, agency._bars, agency._since, agency.data_errors = P(), {}, {}, {}
    r = await agency._multibagger([])
    g = [x for x in r["picks"] if x["symbol"] == "GOOD"][0]
    assert g["entry_next_open"] == 110 and g["multiple_so_far"] == round(200 / 110, 2)
    assert g["nifty_pct"] == round((1100 / 1050 - 1) * 100, 1)     # same window: next open -> last close
    gone_row = [x for x in r["picks"] if x["symbol"] == "GONE"][0]
    assert gone_row["status"] == "NO_TRADING_ASSUMED_LOSS" and gone_row["return_pct"] == -20.0
    v = r["by_verdict"]["STARTER_POSITION"]
    assert v["stocks"] == 2 and v["assumed_losses"] == 1             # GOOD once despite two runs


@pytest.mark.anyio
async def test_vanished_ticker_counts_as_loss(tmp_path, monkeypatch):
    import json
    import agents.multibagger.agency as mb
    import services.backtest_agency.agency as ag
    monkeypatch.setattr(mb, "DIR", tmp_path)
    picked = IST_TIMEZONE.localize(datetime(2026, 1, 5, 18, 0))
    (tmp_path / "picks.json").write_text(json.dumps([{"run_id": "R", "symbol": "DELISTED", "picked_at": picked.isoformat(),
                                                      "price_at_pick": 10.0, "verdict": "STARTER_POSITION",
                                                      "expected_multiple": 2.0, "views": {"Moat": "YES"}}]))
    nifty = bars(datetime(2026, 1, 1), [(1000, 1000, 1000, 1000)] * 4 + [(1000, 1100, 1000, 1100)] * 60)

    class P:
        provider_name = "test"

        async def get_history(self, sym, tf, start_date=None, limit=100, **k):
            if sym == "DELISTED":
                raise RuntimeError("Yahoo returned no history")
            return nifty
    agency = ag.BacktestAgency.__new__(ag.BacktestAgency)
    agency.provider, agency._bars, agency._since, agency.data_errors = P(), {}, {}, {}
    r = await agency._multibagger([])
    row = r["picks"][0]
    assert row["status"] == "NO_TRADING_ASSUMED_LOSS" and row["return_pct"] == -100.0
    assert row["alpha_pct"] is not None and row["alpha_pct"] < -100
    assert r["by_verdict"]["STARTER_POSITION"]["assumed_losses"] == 1
    assert r["lens_yes_beat_nifty"]["Moat"]["hit_rate_pct"] == 0.0
