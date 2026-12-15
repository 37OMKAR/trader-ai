"""
Market AI — Hermes Sentinel endpoints (always-on autonomous mode).
"""

from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from agents.company_brain import get_company_brain
from agents.sentinel import Sentinel
from apps.api.app.api.endpoints.agent_activity import hermes_brain
from apps.api.app.core.event_bus import manager
from apps.api.app.core.security import require_api_key

router = APIRouter(prefix="/sentinel", tags=["Hermes Sentinel"])

sentinel = Sentinel(hermes_brain, get_company_brain(), broadcast=manager.broadcast)


class SentinelConfig(BaseModel):
    enabled: Optional[bool] = None
    watchlist: Optional[List[str]] = None
    interval_minutes: Optional[int] = None
    market_hours_only: Optional[bool] = None
    auto_paper_trade: Optional[bool] = None
    telegram_alerts: Optional[bool] = None
    web_research: Optional[bool] = None
    daily_backtest_audit: Optional[bool] = None
    max_holding_days: Optional[int] = None


@router.get("/status")
async def status():
    return sentinel.status()


@router.post("/config", dependencies=[Depends(require_api_key)])
async def configure(cfg: SentinelConfig):
    return sentinel.update_config(cfg.model_dump(exclude_none=True))


@router.post("/run-now", dependencies=[Depends(require_api_key)])
async def run_now():
    """Run one full cycle immediately (ignores market hours and the interval)."""
    sentinel.run_now()
    return {"status": "queued", **sentinel.status()}


class AutopilotRequest(BaseModel):
    on: bool = True
    watchlist: Optional[List[str]] = None


@router.post("/autopilot", dependencies=[Depends(require_api_key)])
async def autopilot(req: AutopilotRequest):
    """One switch for the fully autonomous paper fund: committee cycles on the watchlist, paper orders on
    approval, automatic stop/target/time exits, daily house view, reflection and independent audit."""
    if not req.on:
        return sentinel.update_config({"enabled": False, "auto_paper_trade": False})
    changes = {"enabled": True, "auto_paper_trade": True, "daily_backtest_audit": True, "market_hours_only": True}
    if req.watchlist:
        changes["watchlist"] = req.watchlist
    out = sentinel.update_config(changes)
    sentinel.run_now()
    return out
