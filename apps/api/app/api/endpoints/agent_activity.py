"""
Market AI — Agent Activity Center. Runs the full Hermes firm (all agents on LongCat 2.5).

A committee run takes several minutes, so the UI starts it as a background job and
watches the agents talk in real time:
    POST /agent-hub/runs/{symbol}          -> {"run_id": ...}
    GET  /agent-hub/runs/{run_id}?since=N  -> status + new discussion messages (+ result when done)
"""

import asyncio
import uuid
from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Query

from agents.hermes_brain import HermesSupervisorBrain
from apps.api.app.core.event_bus import manager
from apps.api.app.core.security import caller_id, require_api_key
from packages.market_calendar.calendar import IST_TIMEZONE

router = APIRouter(prefix="/agent-hub", tags=["Agent Activity Center"])

hermes_brain = HermesSupervisorBrain()
_RUNS: Dict[str, Dict[str, Any]] = {}
_MAX_RUNS = 30


async def _execute(run_id: str, symbol: str, research: bool, execute_paper: bool, user: str) -> None:
    run = _RUNS[run_id]

    async def on_event(ev: Dict[str, Any]) -> None:
        run["events"].append(ev)
        await manager.broadcast({"event_type": "AGENT_EVENT", "run_id": run_id, **{k: v for k, v in ev.items() if k != "data"}})

    try:
        run["result"] = await hermes_brain.execute_supervisory_workflow(
            symbol=symbol, conduct_web_research=research, execute_paper=execute_paper,
            paper_user=user, on_event=on_event)
        run["status"] = "DONE"
    except Exception as exc:  # noqa: BLE001 — surfaced to the UI
        run["status"] = "FAILED"
        run["error"] = f"{type(exc).__name__}: {exc}"
        run["events"].append({"time": datetime.now(IST_TIMEZONE).isoformat(), "stage": "error", "agent": "Hermes",
                              "kind": "error", "message": run["error"], "data": None})
    finally:
        run["finished_at"] = datetime.now(IST_TIMEZONE).isoformat()


@router.post("/runs/{symbol}", dependencies=[Depends(require_api_key)])
async def start_run(symbol: str, research: bool = Query(True), execute_paper: bool = Query(False),
                    user: str = Depends(caller_id), _auth: None = Depends(require_api_key)):
    """Start a committee run in the background and return its id immediately."""
    run_id = f"RUN-{uuid.uuid4().hex[:8].upper()}"
    _RUNS[run_id] = {"run_id": run_id, "symbol": symbol.upper(), "status": "RUNNING", "events": [],
                     "result": None, "error": None, "started_at": datetime.now(IST_TIMEZONE).isoformat()}
    for old in list(_RUNS)[:-_MAX_RUNS]:
        _RUNS.pop(old, None)
    asyncio.create_task(_execute(run_id, symbol, research, execute_paper, user))
    return {"run_id": run_id, "status": "RUNNING"}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, since: int = Query(0, ge=0)):
    run = _RUNS.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Unknown run id (the API may have restarted).")
    events = [{k: v for k, v in e.items() if k != "data"} for e in run["events"][since:]]
    return {"run_id": run_id, "symbol": run["symbol"], "status": run["status"], "error": run["error"],
            "started_at": run["started_at"], "finished_at": run.get("finished_at"),
            "next_since": len(run["events"]), "events": events,
            "result": run["result"] if run["status"] == "DONE" else None}


@router.get("/runs")
async def list_runs():
    return [{k: r[k] for k in ("run_id", "symbol", "status", "started_at")} for r in reversed(list(_RUNS.values()))]


@router.get("/deliberations/{symbol}", dependencies=[Depends(require_api_key)])
async def get_agent_deliberations(
    symbol: str,
    research: bool = Query(True, description="Add live web search results (needs TAVILY_API_KEY or TINYFISH_API_KEY)"),
    portfolio_value: float = Query(1_000_000.0, ge=10_000),
):
    """Full committee run in one blocking request (slow). The dashboard uses /runs instead."""
    return await hermes_brain.execute_supervisory_workflow(
        symbol=symbol, portfolio_value=portfolio_value, conduct_web_research=research)


@router.post("/deliberations/{symbol}/execute", dependencies=[Depends(require_api_key)])
async def run_and_paper_trade(symbol: str, research: bool = Query(True), user: str = Depends(caller_id)):
    """Full committee run; if the PM approves, the order is booked in YOUR PAPER account at the live price."""
    return await hermes_brain.execute_supervisory_workflow(
        symbol=symbol, conduct_web_research=research, execute_paper=True, paper_user=user)


@router.get("/roster")
async def roster():
    return {"brain": "LongCat 2.5", "agents": hermes_brain.roster, "status": hermes_brain.llm.status()}
