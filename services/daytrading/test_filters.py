import os, tempfile, json
from pathlib import Path
d = tempfile.mkdtemp(); os.environ["CASES_DIR"] = d
from services.daytrading import firm_view
firm_view.CASES_DIR = Path(d)
from services.daytrading.desk import DayDesk
from datetime import datetime, timezone


def _case(sym, action, fund, trend, sent):
    Path(d, f"{sym}.json").write_text(json.dumps({"symbol": sym, "decision_id": sym, "timestamp": datetime.now(timezone.utc).isoformat(),
        "trade_proposal": {"action": action}, "analyst_reports": {"fundamentals": {"rating": fund}, "technicals": {"trend": trend},
        "sentiment": {"sentiment_classification": sent}}}))


def test_filters():
    _case("GOOD", "BUY", "BUY", "UPTREND", "BULLISH")
    firm_view._INDEX["built"] = 0
    desk = DayDesk(tempfile.mktemp())
    sig = {"side": "SHORT", "day_change": -1.0, "vwap": 100.0}
    assert "against the firm" in desk._filters("IN", "GOOD", sig, 99.8)
    assert "chasing" in desk._filters("IN", "X", {**sig, "day_change": -3.8}, 99.8)
    assert "stretched" in desk._filters("IN", "X", sig, 98.0)
    assert desk._filters("IN", "X", sig, 99.8) is None
    desk._small_cache["IN"] = {"X"}
    assert "small cap" in desk._filters("IN", "X", sig, 99.8)
    assert desk._filters("IN", "GOOD", {**sig, "side": "LONG", "day_change": 1.0}, 100.2) is None


def test_signal_trades_early_with_warmup():
    import numpy as np
    from services.daytrading.desk import signal
    rng = np.arange(8, dtype=float)
    c = 100 + rng * 0.3; h = c + 0.1; l = c - 0.2; o = c - 0.1
    v = np.full(8, 1000.0); v[-1] = 5000
    warm = {"c": np.full(70, 99.0), "h": np.full(70, 99.2), "l": np.full(70, 98.8), "v": np.full(70, 900.0)}
    assert signal(o, h, l, c, v, 99.0)["side"] is None          # 8 bars alone: too early
    assert signal(o, h, l, c, v, 99.0, warm)["side"] == "LONG"  # with yesterday's bars it can trade
