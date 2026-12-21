"""
Market AI — Production-Ready Paper Trading REST Endpoints
Manages dummy money virtual accounts, live NSE/BSE order matching, database persistence, and mark-to-market valuations.
"""

import json
import logging
from typing import Dict, Any, List, Optional
from datetime import datetime
from pydantic import BaseModel
from fastapi import APIRouter, Query, HTTPException, Body, Depends
from services.paper_trading.account import PaperTradingAccount
from packages.market_data.factory import get_market_provider
from packages.market_data.errors import MarketDataUnavailable
from services.paper_trading.registry import get_account as _get_account, reset_account
from apps.api.app.db.session import async_session_factory
from apps.api.app.db.models import PaperAccountModel, PaperTradeModel, PaperPositionModel
from apps.api.app.core.security import require_api_key, caller_id
from sqlalchemy import select

logger = logging.getLogger("market_ai.paper_trading")

router = APIRouter(prefix="/paper", tags=["Paper Trading"])

live_provider = get_market_provider()


class OrderPlacementRequest(BaseModel):
    symbol: str
    action: str  # "BUY" or "SELL"
    quantity: int
    order_type: str = "MARKET"
    limit_price: float = 0.0
    stop_loss: Optional[float] = None
    target: Optional[float] = None


def _acct_user(user: str, market: str) -> str:
    """US positions live in a separate USD account (never mix currencies in one book)."""
    return f"{user}_us" if (market or "IN").upper() == "US" else user


@router.get("/account/summary")
async def get_paper_account_summary(user: str = Depends(caller_id), market: str = Query("IN")):
    """Live balance, positions and mark-to-market P&L. market=US shows the separate USD account."""
    account = _get_account(_acct_user(user, market))
    quotes_map: Dict[str, float] = {}
    stale: List[str] = []
    for sym in account.positions.keys():
        try:
            quotes_map[sym] = (await live_provider.get_quote(sym)).last_price
        except MarketDataUnavailable as exc:
            logger.warning("live quote failed for %s: %s — valued at entry price", sym, exc)
            stale.append(sym)

    summary = account.get_portfolio_summary(current_quotes=quotes_map)
    summary["stale_price_symbols"] = sorted(set(stale) | set(summary.get("stale_price_symbols") or []))
    summary["data_provider"] = live_provider.provider_name

    # Persist live state to DB
    try:
        async with async_session_factory() as session:
            existing = await session.scalar(select(PaperAccountModel).where(PaperAccountModel.account_id == account.account_id))
            if existing:
                existing.current_cash = summary["cash_balance"]
                existing.portfolio_value = summary["total_portfolio_value"]
                existing.realized_pnl = summary["realized_pnl"]
                existing.unrealized_pnl = summary["unrealized_pnl"]
            else:
                acc_model = PaperAccountModel(
                    account_id=account.account_id,
                    name=account.name,
                    initial_balance=account.initial_capital,
                    current_cash=summary["cash_balance"],
                    portfolio_value=summary["total_portfolio_value"],
                    realized_pnl=summary["realized_pnl"],
                    unrealized_pnl=summary["unrealized_pnl"],
                    active=True,
                )
                session.add(acc_model)
            await session.commit()
    except Exception as exc:
        logger.warning("account summary DB sync failed for %s: %s", account.account_id, exc)

    return summary


@router.post("/orders/place", dependencies=[Depends(require_api_key)])
async def place_paper_order(req: OrderPlacementRequest, user: str = Depends(caller_id)):
    """Submits and matches a simulated paper trading order against real live market feeds and commits to DB.
    US symbols (ending .US) go to the USD account automatically."""
    sym = req.symbol.upper().strip()
    account = _get_account(_acct_user(user, "US" if sym.endswith(".US") else "IN"))
    try:
        current_market_price = (await live_provider.get_quote(sym)).last_price
    except MarketDataUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"Live price for {sym} unavailable — order not placed: {exc}")

    result = account.place_order(
        symbol=sym,
        action=req.action,
        quantity=req.quantity,
        market_price=current_market_price,
        order_type=req.order_type,
        limit_price=req.limit_price,
        stop_loss=req.stop_loss,
        target=req.target,
    )

    if result["status"] == "REJECTED":
        raise HTTPException(status_code=400, detail=result["reason"])

    # Persist trade to DB
    try:
        async with async_session_factory() as session:
            trade_model = PaperTradeModel(
                trade_id=result["order"]["order_id"],
                account_id=account.account_id,
                strategy_id="MANUAL_EXECUTION",
                symbol=sym,
                side=req.action,
                quantity=req.quantity,
                price=result["order"]["price"],
                amount=result["order"]["price"] * req.quantity,
                fee=result["order"]["fee"],
                order_type=req.order_type,
                status="FILLED",
            )
            session.add(trade_model)
            await session.commit()
    except Exception as exc:
        logger.error("trade persistence failed for order %s: %s", result["order"].get("order_id"), exc)
        result["db_persisted"] = False

    return result


class AccountResetRequest(BaseModel):
    initial_balance: float = 1_000_000.0


@router.post("/account/reset", dependencies=[Depends(require_api_key)])
async def reset_paper_account(
    req: Optional[AccountResetRequest] = Body(None),
    capital: float = Query(1_000_000.0, ge=10_000.0),
    user: str = Depends(caller_id),
    market: str = Query("IN"),
):
    """Reset the caller's paper account to fresh virtual capital.

    Accepts either a JSON body `{initial_balance: ...}` (preferred — matches
    the web client) or a legacy `?capital=` query parameter. Only touches the
    account for the current `X-User-Id` (default "public") — other users are
    unaffected.
    """
    amount = (req.initial_balance if req is not None else capital)
    if amount < 10_000:
        raise HTTPException(status_code=400, detail="initial_balance must be at least 10,000.")
    reset_account(_acct_user(user, market), amount)
    return {"status": "SUCCESS", "message": f"Account reset with ₹{amount:,.2f} virtual capital."}
