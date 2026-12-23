import os
from packages.market_data import upstox


def test_limiter_caps_per_second():
    lim = upstox._Limiter(per_sec=3, per_min=100, per_30min=1000)
    assert [lim.wait() == 0 for _ in range(3)] == [True, True, True]
    assert lim.wait() > 0


def test_candles_sorted_and_frame():
    js = {"data": {"candles": [["2026-12-23T09:20:00+05:30", 2, 3, 1, 2.5, 100, 0], ["2026-12-23T09:15:00+05:30", 1, 2, 1, 2, 50, 0]]}}
    rows = upstox._candles(js)
    assert rows[0][0].endswith("09:15:00+05:30")
    df = upstox.to_frame(rows)
    assert list(df.columns) == ["Open", "High", "Low", "Close", "Volume"] and df["Close"].iloc[-1] == 2.5


def test_keys_without_network(monkeypatch):
    monkeypatch.setattr(upstox, "_MASTER", {"day": __import__("datetime").date.today().isoformat(),
                                            "eq": {"RELIANCE": "NSE_EQ|INE002A01018"},
                                            "mcx": {"CRUDEOIL": [{"instrument_key": "MCX_FO|1", "expiry_ms": 0}]}})
    assert upstox.key_for("RELIANCE") == "NSE_EQ|INE002A01018"
    assert upstox.key_for("^NSEI") == "NSE_INDEX|Nifty 50"
    assert upstox.key_for("MCX:CRUDEOIL") == "MCX_FO|1"
    assert upstox.key_for("AAPL.US") is None
    os.environ.pop("UPSTOX_ANALYTICS_TOKEN", None)
    assert not upstox.configured()
