"""
Market AI — Option chain & derivatives REST endpoints (live NSE data).
"""

import logging

from fastapi import APIRouter, Query

from packages.derivatives_engine.option_chain import fetch_live_option_chain
from packages.market_data.universe import INDIAN_EQUITY_UNIVERSE

logger = logging.getLogger("market_ai.derivatives")

router = APIRouter(prefix="/derivatives", tags=["Derivatives & Options"])


@router.get("/option-chain/{symbol}")
async def get_option_chain(
    symbol: str,
    num_strikes: int = Query(15, ge=5, le=41, description="Number of strikes around ATM"),
    strikes: int = Query(None, ge=5, le=41, description="Alias of num_strikes (web client)"),
    expiry: str = Query(None, description="YYYY-MM-DD; default the nearest expiry"),
):
    """Live NSE option chain: real OI, OI change, volume and IV; Greeks computed from NSE IV.
    Returns HTTP 503 if NSE cannot be reached (no synthetic chain is ever served)."""
    return await fetch_live_option_chain(symbol, num_strikes=strikes or num_strikes, expiry=expiry)


@router.get("/fno-universe")
async def get_fno_universe():
    """F&O underlyings tracked by the platform (lot sizes are reference values; NSE revises them)."""
    indices = [
        {"symbol": "NIFTY", "name": "NIFTY 50 Index", "type": "INDEX", "lot": None},
        {"symbol": "BANKNIFTY", "name": "NIFTY Bank Index", "type": "INDEX", "lot": None},
        {"symbol": "FINNIFTY", "name": "NIFTY Financial Services", "type": "INDEX", "lot": None},
        {"symbol": "MIDCPNIFTY", "name": "NIFTY Midcap Select", "type": "INDEX", "lot": None},
    ]
    stocks = [{"symbol": s["symbol"], "name": s["name"], "type": "STOCK", "lot": s["lot"]} for s in INDIAN_EQUITY_UNIVERSE]
    return indices + stocks
