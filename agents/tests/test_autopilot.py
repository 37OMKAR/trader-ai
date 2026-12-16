"""Autopilot: paper book persists across restarts and positions exit on stop/target automatically."""

from datetime import datetime
from types import SimpleNamespace

import pytest

from packages.market_calendar.calendar import IST_TIMEZONE


def test_paper_account_persists(tmp_path, monkeypatch):
    import services.paper_trading.registry as reg
    monkeypatch.setattr(reg, "PAPER_DIR", tmp_path)
    monkeypatch.setattr(reg, "_ACCOUNTS", {})
    acc = reg.get_account("fund")
    assert acc.place_order("TCS", "BUY", 10, 3000.0, source="committee", reason="test")["status"] == "FILLED"
    reg._ACCOUNTS.clear()  # simulate an API restart
    again = reg.get_account("fund")
    assert again.positions["TCS"]["quantity"] == 10
    assert again.trade_history[0]["source"] == "committee"


@pytest.mark.anyio
async def test_autopilot_exits_on_target(tmp_path, monkeypatch):
    import agents.sentinel as sn
    import services.paper_trading.registry as reg
    import packages.market_data.factory as fac
    monkeypatch.setattr(reg, "PAPER_DIR", tmp_path)
    monkeypatch.setattr(reg, "_ACCOUNTS", {})
    acc = reg.get_account("public")
    acc.place_order("INFY", "BUY", 5, 1000.0, stop_loss=970.0, target=1060.0)

    class P:
        async def get_quote(self, s):
            return SimpleNamespace(last_price=1065.0)
    monkeypatch.setattr(fac, "get_market_provider", lambda: P())
    s = sn.Sentinel(None, None, path=str(tmp_path / "s.json"))
    s.config.update(enabled=True, auto_paper_trade=True, telegram_alerts=False)
    monkeypatch.setattr(s.calendar, "get_session_status", lambda now: (SimpleNamespace(value="OPEN"), "Open"))
    await s._manage_positions(datetime.now(IST_TIMEZONE))
    assert "INFY" not in acc.positions
    sell = acc.trade_history[-1]
    assert sell["action"] == "SELL" and sell["source"] == "autopilot" and "target" in sell["reason"]
    assert any(l["agent"] == "Autopilot" for l in s.state["log"])


def test_token_budget_caps(tmp_path, monkeypatch):
    from agents import token_budget as tb
    monkeypatch.setenv("TOKEN_LEDGER_PATH", str(tmp_path / "l.json"))
    monkeypatch.setenv("LONGCAT_TOKEN_BUDGET", "1000")
    monkeypatch.setenv("LONGCAT_DAILY_TOKEN_LIMIT", "500")
    tb.record("Lead Trader", 400)
    tb.check()
    tb.record("Lead Trader", 200)
    with pytest.raises(tb.BudgetExhausted):
        tb.check()
    st = tb.status()
    assert st["used"] == 600 and st["remaining"] == 400 and st["by_agent"]["Lead Trader"] == 600
