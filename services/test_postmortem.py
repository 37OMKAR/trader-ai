import numpy as np
import pandas as pd

from services import postmortem as P


def _fake_5m(days=5, up=True):
    rows, idx = [], []
    rng = np.random.default_rng(3)
    px = 100.0
    for d in range(days):
        day = pd.Timestamp("2026-12-01") + pd.Timedelta(days=d)
        for i in range(75):
            t = day + pd.Timedelta(hours=9, minutes=15 + 5 * i)
            px *= 1 + (0.0015 if up else -0.0015) + rng.normal(0, 0.0005)
            vol = 5000 if i % 10 == 9 else 1000
            rows.append((px * 0.999, px * 1.002, px * 0.998, px, vol))
            idx.append(t)
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx), columns=["Open", "High", "Low", "Close", "Volume"])


def test_replay_counts_one_signal_per_day_and_scores_r(monkeypatch):
    import yfinance as yf
    monkeypatch.setattr(yf, "download", lambda *a, **k: _fake_5m(6, up=True))
    r = P._replay("TCS", "LONG", "IN")
    assert r["available"] and r["sessions"] == 6
    assert 1 <= r["signals"] <= 5                      # first day has no previous close
    assert r["target"] + r["stop"] + r["square_off"] == r["signals"]
    assert r["expectancy_R"] > 0                        # steady uptrend: the long rule should pay


def test_markdown_contains_every_section():
    rep = {"market": "IN", "created_at": "2026-12-21T15:50:00+05:30", "text": "Hermes says hi",
           "risk_view": "Risk says careful", "audit_view": "Audit says ok", "audit_metrics": {"metrics": {"x": 1}},
           "scorecards": {"Committees": {"decisions": 3}},
           "postmortems": [{"trade": {"symbol": "SBIN", "side": "SHORT", "quantity": 10, "entry_price": 100, "stop": 101,
                                      "target": 98, "exit_price": 101, "exit_reason": "STOP", "pnl": -12.5, "fees": 2,
                                      "entry_time": "2026-12-21T14:24:00", "exit_time": "2026-12-21T14:31:00",
                                      "why": "below VWAP", "signal": {"rules": ["price below VWAP"]}},
                            "replay": {"available": True, "sessions": 59, "signals": 20, "win_rate_pct": 40.0,
                                       "expectancy_R": -0.1, "target": 8, "stop": 10, "square_off": 2},
                            "review": {"verdict": "GOOD_LOSS", "what_went_right": "a", "what_went_wrong": "b",
                                       "lesson": "PSU banks squeeze after 14:00", "rule_change": "none"}}],
           "facts": {"committee_decisions_today": [{"symbol": "NYKAA", "action": "BUY", "confidence": 0.55,
                                                    "pm_decision": "APPROVE", "paper": "FILLED", "memo": "m"}]}}
    md = P.markdown(rep)
    for part in ("Hermes reports", "Risk team review", "Audit team review", "Agency scorecards",
                 "SBIN — Short x10 — GOOD_LOSS", "Replay test (same rule, last 59 sessions)",
                 "Lesson saved to memory**: PSU banks", "NYKAA** BUY", "Raw facts"):
        assert part in md, part
