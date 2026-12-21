import asyncio
from datetime import datetime

import numpy as np

from packages.market_calendar.calendar import IST_TIMEZONE
from services.daytrading import desk as D


def _bars(n=40, up=True):
    base = np.linspace(100, 104 if up else 96, n)
    c = base.copy()
    h, l, o = c + 0.2, c - 0.2, c - (0.05 if up else -0.05)
    v = np.full(n, 1000.0)
    v[-1] = 5000.0
    if up:
        c[-1] = h[-1] = h[:-1].max() + 0.3
    else:
        c[-1] = l[-1] = l[:-1].min() - 0.3
    return o, h, l, c, v


def test_signal_long_short_and_none():
    assert D.signal(*_bars(up=True), prev_close=99.0)["side"] == "LONG"
    assert D.signal(*_bars(up=False), prev_close=101.0)["side"] == "SHORT"
    o, h, l, c, v = _bars(up=True)
    v[-1] = 1000.0  # no volume confirmation
    assert D.signal(o, h, l, c, v, prev_close=99.0)["side"] is None
    assert D.signal(*_bars(n=10), prev_close=99.0)["side"] is None  # too few bars


def test_open_close_pnl_and_costs(tmp_path):
    d = D.DayDesk(path=str(tmp_path / "book.json"))
    now = datetime(2026, 12, 21, 11, 0, tzinfo=IST_TIMEZONE)
    pos = d._open("IN", "TCS", "SHORT", 100.0, 1.0, now, "test")
    assert pos["stop"] == 101.5 and pos["target"] == 97.0
    qty = pos["quantity"]
    assert qty == int(min(0.005 * 1_000_000 / 1.5, 0.2 * 1_000_000 / 100))
    t = d._close("IN", "TCS", 97.0, "TARGET", now)
    expect = 3.0 * qty - 0.0005 * 100 * qty - 0.0005 * 97 * qty
    assert abs(t["pnl"] - round(expect, 2)) < 0.02
    st = d.status()["IN"]
    assert st["trades"] == 1 and st["win_rate_pct"] == 100.0 and not st["open"]


def test_daily_loss_halts_new_entries(tmp_path):
    d = D.DayDesk(path=str(tmp_path / "book.json"))
    now = datetime(2026, 12, 21, 11, 0, tzinfo=IST_TIMEZONE)
    d._open("IN", "INFY", "LONG", 100.0, 10.0, now, "test")
    d.book["IN"]["open"]["INFY"]["quantity"] = 2000
    d._close("IN", "INFY", 85.0, "STOP", now)   # -30,000 on 10 lakh = -3%
    assert d._day("IN", "2026-12-21")["halted"] is True
