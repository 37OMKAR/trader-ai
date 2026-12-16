"""
Market AI — Multibagger Discovery Agency endpoints.
    POST /multibagger/scan           {"symbols": [...] (optional), "top_n": 3} -> run_id (background)
    GET  /multibagger/runs/{run_id}  live events + result
    GET  /multibagger/latest         last finished report
    GET  /multibagger/picks          every pick ever made (graded by the Backtest Agency)
    GET  /multibagger/universe       default hunting ground + the 10 lenses
"""

import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from agents import token_budget
from agents.multibagger.agency import EST_TOKENS_PER_CANDIDATE, MultibaggerAgency, latest_run, load_picks
from agents.multibagger.lenses import LENSES
from agents.multibagger.universe import GROWTH_UNIVERSE
from apps.api.app.core.security import require_api_key
from packages.market_calendar.calendar import IST_TIMEZONE

router = APIRouter(prefix="/multibagger", tags=["Multibagger Agency"])
_RUNS: Dict[str, Dict[str, Any]] = {}


class ScanRequest(BaseModel):
    symbols: Optional[List[str]] = None
    top_n: int = 3


@router.post("/scan", dependencies=[Depends(require_api_key)])
async def scan(req: ScanRequest):
    try:
        token_budget.check()
    except token_budget.BudgetExhausted as exc:
        raise HTTPException(429, str(exc))
    if any(r["status"] == "RUNNING" for r in _RUNS.values()):
        raise HTTPException(409, "A multibagger scan is already running.")
    rid = f"MBR-{datetime.now(IST_TIMEZONE).strftime('%H%M%S')}"
    run = {"run_id": rid, "status": "RUNNING", "events": [], "result": None, "error": None,
           "estimated_tokens": EST_TOKENS_PER_CANDIDATE * max(1, min(req.top_n, 5))}
    _RUNS[rid] = run

    async def on_event(ev):
        run["events"].append(ev)

    async def go():
        try:
            run["result"] = await MultibaggerAgency().run(req.symbols, req.top_n, on_event)
            run["status"] = "DONE"
        except Exception as exc:  # noqa: BLE001
            run["status"], run["error"] = "ERROR", f"{type(exc).__name__}: {exc}"

    asyncio.create_task(go())
    return {"run_id": rid, "estimated_tokens": run["estimated_tokens"]}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, since: int = 0):
    r = _RUNS.get(run_id)
    if not r:
        raise HTTPException(404, "Unknown run")
    return {**r, "events": r["events"][since:], "next": len(r["events"])}


@router.get("/latest")
async def latest():
    r = latest_run()
    if not r:
        raise HTTPException(404, "No multibagger scan yet.")
    return r


@router.get("/picks")
async def picks():
    return load_picks()


@router.get("/universe")
async def universe():
    return {"symbols": GROWTH_UNIVERSE, "lenses": [{k: l[k] for k in ("key", "name", "inspired_by")} for l in LENSES],
            "estimated_tokens_per_candidate": EST_TOKENS_PER_CANDIDATE}
