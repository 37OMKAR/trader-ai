import asyncio
from packages.market_data import live_board as LB, upstox


def test_buildup_and_pct():
    assert LB._buildup(1.0, 10) == "Long build-up"
    assert LB._buildup(-1.0, 10) == "Short build-up"
    assert LB._buildup(1.0, -10) == "Short covering"
    assert LB._buildup(-1.0, -10) == "Long unwinding"
    assert LB._pct({"last_price": 110, "net_change": 10}) == 10.0
    assert LB._pct({"last_price": 99, "prev_close_price": 100}) == -1.0


def test_futures_board(monkeypatch):
    LB._CACHE.clear()
    monkeypatch.setattr(upstox, "near_futures", lambda: {"RELIANCE": {"instrument_key": "NSE_FO|1", "trading_symbol": "RELIANCE FUT", "lot_size": 500, "expiry_ms": 0}})
    monkeypatch.setattr(upstox, "key_for", lambda s: "NSE_EQ|R")

    async def fq(keys):
        return {"NSE_FO|1": {"last_price": 1240, "prev_close_price": 1230, "oi": 1100, "previous_oi": 1000, "volume": 5},
                "NSE_EQ|R": {"last_price": 1235}}
    monkeypatch.setattr(upstox, "full_quotes", fq)
    out = asyncio.run(LB.futures())
    r = out["rows"][0]
    assert r["buildup"] == "Long build-up" and r["oi_change_pct"] == 10.0 and r["basis_pct"] == round((1240 / 1235 - 1) * 100, 3)
