import numpy as np
import pandas as pd
from services.daytrading import lab as L, setups as S


def _frame(days=6, seed=1):
    rng = np.random.default_rng(seed)
    idx, rows, px = [], [], 100.0
    for d in range(days):
        day = pd.Timestamp("2026-12-01", tz="Asia/Kolkata") + pd.Timedelta(days=d)
        px *= 1 + rng.normal(0, 0.012)  # overnight gap
        for i in range(75):
            t = day + pd.Timedelta(hours=9, minutes=15 + 5 * i)
            o = px
            px *= 1 + rng.normal(0.0002, 0.003)
            h, l = max(o, px) * (1 + abs(rng.normal(0, 0.001))), min(o, px) * (1 - abs(rng.normal(0, 0.001)))
            idx.append(t); rows.append((o, h, l, px, float(rng.integers(500, 5000))))
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx), columns=["Open", "High", "Low", "Close", "Volume"])


def test_replay_runs_every_setup():
    res = L.replay_stock(_frame(), 0.0005)
    assert set(res) == set(S.SETUPS)
    assert sum(r.get("signals", 0) for r in res.values()) > 0
    for r in res.values():
        if r.get("signals"):
            assert r["signals"] >= r["targets"] + r["stops"]


def test_walk_forward_variants_replay():
    vs = L.variants()
    assert len(vs) == 84
    res = L.replay_variants(_frame(10), 0.0005, vs, {})
    assert set(res) == {v["id"] for v in vs}
    assert all(not rows for v in vs if v["params"]["mf"] for rows in [res[v["id"]]])  # no Nifty data: market-filter variants stay out
