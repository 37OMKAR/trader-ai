"""
Market AI — Company Brain endpoints: status, chat, house view, memory, learning loop.
"""

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from agents.company_brain import get_company_brain
from agents.firm_brain import get_firm_memory
from apps.api.app.core.security import require_api_key

router = APIRouter(prefix="/brain", tags=["Company Brain (LongCat 2.5)"])


class AskRequest(BaseModel):
    question: str
    symbol: Optional[str] = None
    history: Optional[List[Dict[str, str]]] = None


@router.get("/status")
async def brain_status():
    """Which model is wired in, token usage so far, and memory size."""
    brain = get_company_brain()
    return {**brain.llm.status(), "memory": get_firm_memory().stats()}


@router.post("/ask", dependencies=[Depends(require_api_key)])
async def ask_brain(req: AskRequest):
    """Talk to the firm. Uses the live market, the firm's memory and (optionally) one stock's live data."""
    return await get_company_brain().ask(req.question, req.symbol, req.history)


@router.get("/house-view")
async def get_house_view():
    return get_firm_memory().house_view or {"stance": None, "summary": "No house view yet — POST /brain/house-view to create one."}


@router.post("/house-view", dependencies=[Depends(require_api_key)])
async def refresh_house_view():
    """LongCat reads the live market and sets the house view that every agent then follows."""
    return await get_company_brain().house_view()


@router.get("/memory")
async def memory(symbol: Optional[str] = None, limit: int = Query(20, ge=1, le=200)):
    m = get_firm_memory()
    return {"stats": m.stats(), "house_view": m.house_view,
            "decisions": m.decisions(symbol, limit), "lessons": m.lessons(symbol, limit)}


@router.post("/reflect", dependencies=[Depends(require_api_key)])
async def reflect(min_age_days: float = Query(3.0, ge=0.0, le=90.0)):
    """Grade past decisions against live prices and store the lessons (the firm learns)."""
    lessons = await get_company_brain().reflect(min_age_days)
    return {"reviewed": len(lessons), "lessons": lessons}
