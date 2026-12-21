import numpy as np

from agents import scanner


def _series(n, drift, vol=1e6, start=100.0):
    c = start * np.cumprod(np.full(n, 1 + drift))
    return c, np.full(n, vol)


def test_score_universe_ranks_within_buckets_and_filters():
    stocks = [
        {"symbol": "UP", "bucket": "large", "index": "NIFTY 100"},
        {"symbol": "DOWN", "bucket": "large", "index": "NIFTY 100"},
        {"symbol": "THIN", "bucket": "small", "index": "NIFTY SMALLCAP 250"},
        {"symbol": "SHORT", "bucket": "mid", "index": "NIFTY MIDCAP 150"},
        {"symbol": "GONE", "bucket": "mid", "index": "NIFTY MIDCAP 150"},
    ]
    px = {
        "UP.NS": _series(260, 0.002),
        "DOWN.NS": _series(260, -0.002),
        "THIN.NS": _series(260, 0.003, vol=10),          # ₹ traded value far below ₹5 cr
        "SHORT.NS": _series(50, 0.002),                   # not enough history
    }
    bench = _series(260, 0.0005)[0]
    rows, funnel = scanner.score_universe(stocks, px, bench, "IN")
    assert funnel == {"universe": 5, "no_data": 1, "illiquid_or_short": 2, "below_trend": 1, "candidates": 1}
    by = {r["symbol"]: r for r in rows}
    assert by["UP"]["score"] > by["DOWN"]["score"]
    assert by["UP"]["above_sma50"] and not by["DOWN"]["above_sma50"]
    res = {"rows": rows}
    assert [p["symbol"] for p in scanner.pick(res, 2, set())] == ["UP"]      # downtrend never proposed
    assert scanner.pick(res, 2, {"UP"}) == []                               # held / recently reviewed skipped


def test_us_symbols_map_to_yahoo():
    stocks = [{"symbol": "BRK-B.US", "bucket": "large", "index": "S&P 500"}]
    px = {"BRK-B": _series(260, 0.001, vol=1e6)}
    rows, funnel = scanner.score_universe(stocks, px, None, "US")
    assert funnel["no_data"] == 0 and rows[0]["symbol"] == "BRK-B.US"
