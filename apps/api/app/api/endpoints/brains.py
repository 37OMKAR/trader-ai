"""Trader Pro — which LongCat brain each agent uses (deep / fast / flash), switchable from Settings."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from agents import brains
from apps.api.app.core.security import require_api_key

router = APIRouter(prefix="/brains", tags=["Brains"])


@router.get("")
async def list_brains():
    return {"tiers": {"deep": "LongCat-2.5, full reasoning", "fast": "LongCat-2.5, reasoning off",
                      "flash": "LongCat-2.6-Flash-Preview, half price"},
            "agents": brains.roster(), "chart_reader": brains.chart_reader_on()}


class TierUpdate(BaseModel):
    agent: str
    tier: str


@router.post("", dependencies=[Depends(require_api_key)])
async def set_brain(req: TierUpdate):
    try:
        return brains.set_tier(req.agent, req.tier)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


class Toggle(BaseModel):
    on: bool


@router.post("/chart-reader", dependencies=[Depends(require_api_key)])
async def chart_reader(req: Toggle):
    brains.set_chart_reader(req.on)
    return {"chart_reader": brains.chart_reader_on()}
