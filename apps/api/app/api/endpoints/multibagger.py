"""
Market AI — Multibagger Discovery Agency endpoints.
    POST /multibagger/scan           {"symbols": [...] (optional), "top_n": 3} -> run_id (background)
    GET  /multibagger/runs/{run_id}  live events + result
    GET  /multibagger/latest         last finished report
    GET  /multibagger/picks          every pick ever made (graded by the Backtest Agency)
    GET  /multibagger/universe       default universe + the 12 lenses
"""

import asyncio
import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from agents import token_budget
from agents.multibagger.agency import EST_TOKENS_PER_CANDIDATE, MultibaggerAgency, latest_run, load_picks
from agents.multibagger.lenses import LENSES
from agents.multibagger.agency import MAX_FUNDAMENTAL_SCAN, MIN_ADTV_CR
from agents.multibagger.universe import INDEX_LISTS
from apps.api.app.core.security import require_api_key
from packages.market_calendar.calendar import IST_TIMEZONE

router = APIRouter(prefix="/multibagger", tags=["Multibagger Agency"])
_RUNS: Dict[str, Dict[str, Any]] = {}
_TASKS: set = set()
RUN_TIMEOUT_S = int(os.getenv("MULTIBAGGER_RUN_TIMEOUT_S", "5400"))


class ScanRequest(BaseModel):
    symbols: Optional[List[str]] = None
    top_n: int = 3
    market: str = "IN"


@router.post("/scan", dependencies=[Depends(require_api_key)])
async def scan(req: ScanRequest):
    if req.market.upper() not in ("IN", "US"):
        raise HTTPException(400, "market must be IN or US")
    try:
        token_budget.check()
    except token_budget.BudgetExhausted as exc:
        raise HTTPException(429, str(exc))
    if any(r["status"] == "RUNNING" for r in _RUNS.values()):
        raise HTTPException(409, "A multibagger scan is already running.")
    rid = f"MBR-{datetime.now(IST_TIMEZONE):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    run = {"run_id": rid, "status": "RUNNING", "events": [], "result": None, "error": None,
           "started_at": datetime.now(IST_TIMEZONE).isoformat(),
           "estimated_tokens": EST_TOKENS_PER_CANDIDATE * max(1, min(req.top_n, 5))}
    _RUNS[rid] = run
    for old in [k for k in _RUNS if _RUNS[k]["status"] != "RUNNING"][:-20]:
        _RUNS.pop(old, None)

    run["offset"] = 0  # number of events dropped from the front (polling uses absolute indices)

    async def on_event(ev):
        run["events"].append(ev)
        if len(run["events"]) > 800:
            drop = len(run["events"]) - 800
            del run["events"][:drop]
            run["offset"] += drop

    async def go():
        try:
            run["result"] = await asyncio.wait_for(MultibaggerAgency().run(req.symbols, req.top_n, on_event, market=req.market.upper()), RUN_TIMEOUT_S)
            run["status"] = "DONE"
        except asyncio.TimeoutError:
            run["status"], run["error"] = "ERROR", f"scan exceeded {RUN_TIMEOUT_S // 60} minutes and was stopped"
        except BaseException as exc:  # noqa: BLE001 — includes cancellation on shutdown/reload
            run["status"], run["error"] = "ERROR", f"{type(exc).__name__}: {exc}"
            if isinstance(exc, asyncio.CancelledError):
                raise
        finally:
            if run["status"] == "RUNNING":
                run["status"], run["error"] = "ERROR", "scan ended unexpectedly"

    task = asyncio.create_task(go())
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return {"run_id": rid, "estimated_tokens": run["estimated_tokens"]}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, since: int = 0):
    r = _RUNS.get(run_id)
    if not r:
        raise HTTPException(404, "Unknown run")
    off = r.get("offset", 0)
    return {**r, "events": r["events"][max(0, since - off):], "next": off + len(r["events"])}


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
    from agents.multibagger.universe import US_INDEX_PAGES
    return {"default_universe": [n for n, _ in INDEX_LISTS], "default_universe_us": [n for n, _ in US_INDEX_PAGES], "min_liquidity_cr_per_day": MIN_ADTV_CR,
            "max_fundamental_scan": MAX_FUNDAMENTAL_SCAN,
            "lenses": [{k: l[k] for k in ("key", "name", "inspired_by")} for l in LENSES],
            "estimated_tokens_per_candidate": EST_TOKENS_PER_CANDIDATE}
