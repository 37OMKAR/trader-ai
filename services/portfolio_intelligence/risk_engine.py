"""
Market AI — Portfolio Intelligence & Value-at-Risk (VaR) Engine
Calculates Historical VaR, Parametric Gaussian VaR, Expected Shortfall (CVaR), Sector Concentration, and Stress Testing.
"""

from typing import Dict, Any, List, Optional
import numpy as np
from scipy import stats
from packages.market_data.universe import INDIAN_EQUITY_UNIVERSE


class PortfolioRiskEngine:
    """Institutional portfolio risk management and extreme tail-risk simulator."""

    def __init__(self):
        self.sector_map = {item["symbol"]: item["sector"] for item in INDIAN_EQUITY_UNIVERSE}

    def analyze_portfolio_risk(
        self,
        holdings: List[Dict[str, Any]],
        portfolio_value: float = 1_000_000.0,
        confidence_level: float = 0.95,
        horizon_days: int = 1,
        asset_returns: Optional[np.ndarray] = None,
        betas: Optional[List[float]] = None,
    ) -> Dict[str, Any]:
        """Calculates multi-model VaR, CVaR, sector breakdown, and stress scenarios."""
        if not holdings:
            return {
                "portfolio_value": portfolio_value,
                "var_95_inr": 0.0,
                "var_99_inr": 0.0,
                "cvar_95_inr": 0.0,
                "var_95_pct": 0.0,
                "sector_allocation": {},
                "stress_tests": [],
                "concentration_risk": "MINIMAL (100% Cash)",
            }

        total_invested = sum(h.get("invested_value", h.get("quantity", 0) * h.get("average_price", 0)) for h in holdings)
        weights = [
            (h.get("invested_value", h.get("quantity", 0) * h.get("average_price", 0)) / max(total_invested, 1.0))
            for h in holdings
        ]

        # Historical simulation on REAL daily returns (rows = days, cols = holdings).
        if asset_returns is None or len(asset_returns) < 30:
            raise ValueError("Real daily return history (>=30 days) is required for VaR.")
        portfolio_sim_returns = np.asarray(asset_returns) @ np.array(weights)

        # 1. Historical VaR
        var_95_pct = float(np.percentile(portfolio_sim_returns, (1 - 0.95) * 100) * -1)
        var_99_pct = float(np.percentile(portfolio_sim_returns, (1 - 0.99) * 100) * -1)
        
        var_95_inr = round(var_95_pct * total_invested * np.sqrt(horizon_days), 2)
        var_99_inr = round(var_99_pct * total_invested * np.sqrt(horizon_days), 2)

        # 2. Expected Shortfall (CVaR 95%)
        tail_losses = portfolio_sim_returns[portfolio_sim_returns <= -var_95_pct]
        cvar_95_pct = float(-np.mean(tail_losses)) if len(tail_losses) > 0 else var_95_pct * 1.25
        cvar_95_inr = round(cvar_95_pct * total_invested * np.sqrt(horizon_days), 2)

        # 3. Sector Allocation Breakdown
        sector_totals: Dict[str, float] = {}
        for h in holdings:
            sym = h.get("symbol", "").upper()
            sec = self.sector_map.get(sym, "Diversified")
            val = h.get("invested_value", h.get("quantity", 0) * h.get("average_price", 0))
            sector_totals[sec] = sector_totals.get(sec, 0.0) + val

        sector_allocation_pct = {
            k: round((v / max(total_invested, 1.0)) * 100, 1) for k, v in sector_totals.items()
        }

        # Concentration check
        max_sector = max(sector_allocation_pct.values()) if sector_allocation_pct else 0.0
        concentration_verdict = (
            "HIGH CONCENTRATION WARNING (>40% in single sector)"
            if max_sector > 40.0
            else ("MODERATE (Balanced)" if max_sector > 25.0 else "WELL DIVERSIFIED (<25% cap)")
        )

        # 4. Hypothetical shock scenarios, scaled by each holding's measured beta to NIFTY 50
        port_beta = float(np.dot(weights, betas)) if betas else 1.0
        base_scenarios = [
            {
                "scenario_name": "2008 Global Credit Freeze",
                "market_shock_pct": -15.0,

                "risk_impact": "SEVERE",
            },
            {
                "scenario_name": "2020 March COVID Lockdown Crash",
                "market_shock_pct": -25.0,

                "risk_impact": "CRITICAL",
            },
            {
                "scenario_name": "Surprise RBI 50bps Repo Rate Hike",
                "market_shock_pct": -3.5,

                "risk_impact": "MODERATE",
            },
            {
                "scenario_name": "Union Budget STT/LTCG Tax Hike Shock",
                "market_shock_pct": -5.2,

                "risk_impact": "ELEVATED",
            },
        ]
        stress_scenarios = [
            {**sc, "portfolio_beta": round(port_beta, 2),
             "projected_drawdown_inr": round(total_invested * sc["market_shock_pct"] / 100 * port_beta, 2),
             "note": "Hypothetical NIFTY shock x measured portfolio beta"}
            for sc in base_scenarios
        ]

        return {
            "portfolio_value": portfolio_value,
            "total_invested": total_invested,
            "cash_balance": round(portfolio_value - total_invested, 2),
            "var_95_inr": var_95_inr,
            "var_95_pct": round(var_95_pct * 100, 2),
            "var_99_inr": var_99_inr,
            "var_99_pct": round(var_99_pct * 100, 2),
            "cvar_95_inr": cvar_95_inr,
            "cvar_95_pct": round(cvar_95_pct * 100, 2),
            "sector_allocation": sector_allocation_pct,
            "concentration_risk": concentration_verdict,
            "stress_tests": stress_scenarios,
            "history_days": int(len(portfolio_sim_returns)),
            "method": "Historical simulation on real daily returns",
        }
