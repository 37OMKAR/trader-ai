"""
Market AI — Hermes Agent runtime endpoints (chat with the agency) and single-subagent calls.

    POST /hermes/chat                 {message, session_id}  -> {run_id}
    GET  /hermes/runs/{run_id}?since  -> live steps (tool calls, subagents, committee) + answer
    GET  /hermes/state                -> MEMORY.md, USER.md, skills, scheduled jobs
    POST /hermes/agent/{role}/{symbol} -> run ONE specialist agent (used by the real Hermes Agent via MCP)
"""

import asyncio
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from apps.api.app.core.security import require_api_key
from fastapi import Depends, APIRouter, HTTPException, Query
from pydantic import BaseModel

from agents import data_room as dr
from agents.hermes_agent import get_hermes_agent
from apps.api.app.api.endpoints.agent_activity import hermes_brain
from packages.market_calendar.calendar import IST_TIMEZONE

router = APIRouter(prefix="/hermes", tags=["Hermes Agent"])
_RUNS: Dict[str, Dict[str, Any]] = {}


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "dashboard"


@router.post("/chat", dependencies=[Depends(require_api_key)])
async def chat(req: ChatRequest):
    run_id = f"HRM-{uuid.uuid4().hex[:8].upper()}"
    run = {"run_id": run_id, "status": "RUNNING", "events": [], "answer": None, "error": None,
           "started_at": datetime.now(IST_TIMEZONE).isoformat()}
    _RUNS[run_id] = run
    for old in list(_RUNS)[:-50]:
        _RUNS.pop(old, None)

    async def on_event(ev):
        run["events"].append({k: v for k, v in ev.items() if k != "data"})

    async def go():
        try:
            r = await get_hermes_agent().run(req.message, session_id=req.session_id or "dashboard", on_event=on_event)
            run.update(answer=r["answer"], tools_used=r["tools_used"], status="DONE")
        except Exception as exc:  # noqa: BLE001
            run.update(status="FAILED", error=f"{type(exc).__name__}: {exc}")

    asyncio.create_task(go())
    return {"run_id": run_id}


@router.get("/runs/{run_id}")
async def get_run(run_id: str, since: int = Query(0, ge=0)):
    run = _RUNS.get(run_id)
    if not run:
        raise HTTPException(404, "Unknown run id (the API may have restarted).")
    return {**{k: v for k, v in run.items() if k != "events"}, "events": run["events"][since:], "next_since": len(run["events"])}


@router.get("/state")
async def state():
    a = get_hermes_agent()
    return {"memory": a.store.memory("memory"), "user": a.store.memory("user"),
            "skills": [{"name": s["name"], "description": s["description"]} for s in a.store.skills()],
            "jobs": a.store.jobs()}


_ROLES = {
    "fundamentals": lambda s, room: hermes_brain.fundamentals_agent.analyze(s, room),
    "technicals": lambda s, room: hermes_brain.technical_agent.analyze(s, room),
    "sentiment": lambda s, room: hermes_brain.sentiment_agent.analyze(s, room),
    "macro": lambda s, room: hermes_brain.macro_agent.analyze(s, room),
}


@router.post("/agent/{role}/{symbol}", dependencies=[Depends(require_api_key)])
async def run_one_agent(role: str, symbol: str):
    """Run one specialist subagent on live data. Roles: fundamentals | technicals | sentiment | macro."""
    if role not in _ROLES:
        raise HTTPException(400, f"role must be one of {sorted(_ROLES)}")
    room = await dr.build(symbol)
    return await _ROLES[role](room["symbol"], room)
