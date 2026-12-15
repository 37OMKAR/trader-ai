"""
Market AI — Portfolio risk on REAL holdings and REAL price history.
Holdings default to the caller's paper account; VaR uses 1 year of live daily returns.
"""

import asyncio
from typing import Any, Dict, List, Optional

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from apps.api.app.core.security import caller_id
from packages.market_data.factory import get_market_provider
from services.paper_trading.registry import get_account
from services.portfolio_intelligence.risk_engine import PortfolioRiskEngine

router = APIRouter(prefix="/risk", tags=["Portfolio Risk & Intelligence"])
risk_engine = PortfolioRiskEngine()


class RiskAnalysisRequest(BaseModel):
    holdings: Optional[List[Dict[str, Any]]] = None
    portfolio_value: Optional[float] = None


def _returns(candles) -> Dict[str, float]:
    out = {}
    for prev, cur in zip(candles, candles[1:]):
        if prev.close > 0:
            out[cur.timestamp.date().isoformat()] = cur.close / prev.close - 1
    return out


@router.post("/portfolio-analysis")
async def analyze_portfolio(req: RiskAnalysisRequest, user: str = Depends(caller_id)):
    account = get_account(user)
    holdings = req.holdings or [
        {"symbol": p["symbol"], "quantity": p["quantity"], "average_price": p["average_price"],
         "invested_value": p["quantity"] * p["average_price"]}
        for p in account.positions.values()
    ]
    invested = sum(h.get("invested_value", h["quantity"] * h["average_price"]) for h in holdings)
    portfolio_value = req.portfolio_value or (account.cash_balance + invested)
    if not holdings:
        return {**risk_engine.analyze_portfolio_risk([], portfolio_value),
                "source": "paper account", "message": "No open positions in your paper account."}

    provider = get_market_provider()
    histories = await asyncio.gather(*[provider.get_history(h["symbol"], "1D", limit=252) for h in holdings],
                                     provider.get_history("NIFTY 50", "1D", limit=252))
    nifty = _returns(histories[-1])
    series = [_returns(c) for c in histories[:-1]]
    days = sorted(set(nifty).intersection(*[set(s) for s in series]))
    if len(days) < 30:
        raise HTTPException(status_code=503, detail="Not enough overlapping live price history for VaR.")
    mat = np.array([[s[d] for s in series] for d in days])
    n = np.array([nifty[d] for d in days])
    betas = [float(np.cov(mat[:, i], n)[0, 1] / np.var(n)) if np.var(n) > 0 else 1.0 for i in range(mat.shape[1])]
    result = risk_engine.analyze_portfolio_risk(holdings, portfolio_value, asset_returns=mat, betas=betas)
    result["holdings"] = [{**h, "beta_vs_nifty": round(b, 2)} for h, b in zip(holdings, betas)]
    result["source"] = "request" if req.holdings else "paper account"
    return result
