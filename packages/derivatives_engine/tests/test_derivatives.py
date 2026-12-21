"""
Unit tests for Black-Scholes Greeks and Option Chain Engine.
"""

import pytest
from packages.derivatives_engine.greeks import BlackScholesGreeks
from packages.derivatives_engine.option_chain import parse_nse_option_chain


def test_black_scholes_greeks_call_and_put():
    calc = BlackScholesGreeks()
    spot = 24500.0
    strike = 24500.0  # ATM
    t_years = 7.0 / 365.0  # 7 days to expiry
    iv = 0.15  # 15%

    ce = calc.calculate_greeks(spot, strike, t_years, iv, option_type="CE")
    pe = calc.calculate_greeks(spot, strike, t_years, iv, option_type="PE")

    assert ce["price"] > 0
    assert pe["price"] > 0
    assert 0.45 <= ce["delta"] <= 0.55
    assert -0.55 <= pe["delta"] <= -0.45
    assert ce["gamma"] > 0
    assert ce["theta"] < 0
    assert ce["vega"] > 0


def test_parse_real_nse_payload_shape():
    """Parser on the shape NSE returns (fixture from conftest), not a synthetic generator."""
    from conftest import _nse_chain_payload
    chain = parse_nse_option_chain("NIFTY", _nse_chain_payload(), num_strikes=11)
    assert chain["spot_price"] == 24512.3 and chain["atm_strike"] == 24500
    assert len(chain["strikes"]) == 11 and any(s["is_atm"] for s in chain["strikes"])
    assert chain["pcr_oi"] > 0 and chain["max_pain"] is not None
    leg = chain["strikes"][5]["call"]
    assert leg["change_pct"] == 2.1 and leg["delta"] is not None   # NSE's own pChange, not invented
