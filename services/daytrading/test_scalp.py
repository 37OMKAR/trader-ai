import tempfile
import numpy as np
import pandas as pd
from services.daytrading import scalp as SC


def _frame(days=4, seed=3, vol=True):
    rng = np.random.default_rng(seed)
    idx, rows, px = [], [], 1000.0
    for d in range(days):
        day = pd.Timestamp("2026-12-14", tz="Asia/Kolkata") + pd.Timedelta(days=d)
        drift = rng.choice([-1, 1]) * 0.00015
        for i in range(375):
            t = day + pd.Timedelta(hours=9, minutes=15 + i)
            o = px
            px *= 1 + drift + rng.normal(0, 0.0007)
            h, l = max(o, px) * 1.0002, min(o, px) * 0.9998
            idx.append(t); rows.append((o, h, l, px, float(rng.integers(100, 900)) if vol else 0.0))
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx), columns=["Open", "High", "Low", "Close", "Volume"])


def test_replay_and_index_without_volume():
    rows = SC.replay(_frame(), 0.0005)
    assert rows and all(r[1] in ("STOP", "TARGET", "TIME") for r in rows)
    assert SC.replay(_frame(vol=False), 0.00025)  # the index has no volume


def test_desk_book_math():
    d = SC.ScalpDesk(tempfile.mktemp())
    from datetime import datetime
    now = datetime(2026, 12, 23, 11, 0)
    d.book["open"]["X"] = {"trade_id": "SC-1", "unit": "shares", "symbol": "X", "side": "LONG", "quantity": 100,
                           "entry_price": 100.0, "entry_time": now.isoformat(), "stop": 99.0, "target": 101.5,
                           "cost_rate": 0.0005, "entry_fee": 5.0}
    d.book["trades"].append({**d.book["open"]["X"], "exit_price": None})
    t = d._close("X", 101.5, "TARGET", now)
    assert round(t["pnl"], 2) == round(150 - 5 - 0.0005 * 101.5 * 100, 2)
