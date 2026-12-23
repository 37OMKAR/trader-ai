"""Live market boards (Upstox data, read-only): market watch, futures OI, commodities."""

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/live", tags=["Live market"])


def _need_upstox():
    from packages.market_data import upstox
    if not upstox.configured():
        raise HTTPException(400, "Add the Upstox Analytics Token in Settings → Connections to see live boards.")


@router.get("/market")
async def live_market():
    _need_upstox()
    from packages.market_data import live_board
    return await live_board.market()


@router.get("/futures")
async def live_futures():
    _need_upstox()
    from packages.market_data import live_board
    return await live_board.futures()


@router.get("/commodities")
async def live_commodities():
    _need_upstox()
    from packages.market_data import live_board
    return await live_board.commodities()
