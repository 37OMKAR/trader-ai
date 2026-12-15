"""Unit tests for the historical-simulation VaR engine (fixture returns, not market data)."""

import numpy as np
import pytest

from services.portfolio_intelligence.risk_engine import PortfolioRiskEngine


def test_portfolio_var_and_stress_testing():
    engine = PortfolioRiskEngine()
    holdings = [
        {"symbol": "RELIANCE", "quantity": 100, "average_price": 2500.0, "invested_value": 250000.0},
        {"symbol": "TCS", "quantity": 50, "average_price": 3800.0, "invested_value": 190000.0},
        {"symbol": "HDFCBANK", "quantity": 120, "average_price": 1600.0, "invested_value": 192000.0},
    ]
    rng = np.random.default_rng(7)  # test fixture only
    returns = rng.standard_t(4, size=(250, 3)) * 0.01
    analysis = engine.analyze_portfolio_risk(holdings, 1_000_000.0, asset_returns=returns, betas=[1.0, 0.8, 1.1])

    assert analysis["total_invested"] == 632000.0
    assert analysis["var_99_inr"] > analysis["var_95_inr"] > 0
    assert analysis["cvar_95_inr"] >= analysis["var_95_inr"]
    assert len(analysis["sector_allocation"]) >= 2
    assert len(analysis["stress_tests"]) == 4
    assert analysis["history_days"] == 250


def test_var_requires_real_history():
    with pytest.raises(ValueError):
        PortfolioRiskEngine().analyze_portfolio_risk(
            [{"symbol": "TCS", "quantity": 1, "average_price": 1.0}], 1000.0, asset_returns=None)
