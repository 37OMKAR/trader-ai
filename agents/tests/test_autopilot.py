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
    monkeypatch.setattr(sn, "_market_open", lambda market, now: market == "IN")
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
    monkeypatch.setenv("LONGCAT_DAILY_FREE_TOKENS", "0")
    tb.record("Lead Trader", 400)
    tb.check()
    tb.record("Lead Trader", 200)
    with pytest.raises(tb.BudgetExhausted):
        tb.check()
    st = tb.status()
    assert st["used"] == 600 and st["remaining"] == 400 and st["by_agent"]["Lead Trader"] == 600


def test_daily_free_credit_does_not_touch_the_package(tmp_path, monkeypatch):
    from agents import token_budget as tb
    monkeypatch.setenv("TOKEN_LEDGER_PATH", str(tmp_path / "l.json"))
    monkeypatch.setenv("LONGCAT_TOKEN_BUDGET", "1000")
    monkeypatch.setenv("LONGCAT_DAILY_TOKEN_LIMIT", "0")
    monkeypatch.setenv("LONGCAT_DAILY_FREE_TOKENS", "5000")
    tb.record("Hermes", 4000)
    st = tb.status()
    assert st["used"] == 0 and st["remaining"] == 1000 and st["free_left_today"] == 1000
    tb.record("Hermes", 1500)          # 500 over the free credit
    st = tb.status()
    assert st["used"] == 500 and st["remaining"] == 500 and st["today"] == 5500
    tb.check()
    tb.record("Hermes", 600)
    with pytest.raises(tb.BudgetExhausted):
        tb.check()


def test_billed_tokens_cache_and_flash():
    from agents.llm_provider import billed_tokens
    u = {"prompt_tokens": 1000, "completion_tokens": 200, "prompt_tokens_details": {"cached_tokens": 800}}
    assert billed_tokens(u, "LongCat-2.5") == 400
    assert billed_tokens(u, "LongCat-2.6-Flash-Preview") == 200
    assert billed_tokens({"total_tokens": 50}, "LongCat-2.5") == 50
