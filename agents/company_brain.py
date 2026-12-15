"""
Market AI — Company Brain: the firm's shared mind you can talk to.

* house_view()  — LongCat reads the live market (indices, breadth, sectors,
                  flows, macro) and sets the firm's house view, which every
                  agent sees in its prompt from then on.
* ask()         — chat with the firm. It answers with the live market snapshot,
                  the firm's memory (decisions, lessons, house view) and, if a
                  symbol is given, that stock's live data.
* reflect()     — grade past decisions against what actually happened.
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from agents import data_room as dr
from agents.firm_brain import BaseAgent, FirmMemory, as_list, get_firm_memory
from agents.llm_provider import LLMClient
from agents.reflection import Reflector
from packages.market_data import intel
from packages.market_data.factory import get_market_provider

HOUSE_VIEW_SCHEMA = """{
  "stance": "RISK_ON | NEUTRAL | RISK_OFF",
  "summary": "3-4 sentences on the Indian market right now, citing the figures",
  "favoured_sectors": ["..."],
  "avoid_sectors": ["..."],
  "key_risks": ["..."],
  "playbook": ["2-4 concrete rules the trading desk should follow this week"]
}"""

ASK_SCHEMA = """{
  "answer": "clear answer in plain English (markdown allowed)",
  "key_points": ["..."],
  "data_used": ["which DATA blocks you relied on"],
  "suggested_followups": ["three useful next questions"]
}"""


async def _safe(coro):
    try:
        return await coro
    except Exception as exc:  # noqa: BLE001
        return {"unavailable": str(exc)[:200]}


def _dump(x):
    if hasattr(x, "model_dump"):
        return x.model_dump(mode="json")
    if isinstance(x, list):
        return [_dump(i) for i in x]
    return x


class CompanyBrain(BaseAgent):
    name = "Company Brain"
    role = ("The collective mind of the firm. You know every past committee decision and lesson in FIRM MEMORY "
            "and the live market in DATA. Answer the owner's questions directly and practically; teach when asked. "
            "If live data is missing for something, say so instead of guessing.")

    def __init__(self, llm: Optional[LLMClient] = None, memory: Optional[FirmMemory] = None):
        super().__init__(llm or LLMClient(), memory or get_firm_memory())

    async def market_snapshot(self) -> Dict[str, Any]:
        p = get_market_provider()
        indices, breadth, sectors, fii, macro = await asyncio.gather(
            _safe(p.get_index_quotes()), _safe(p.get_market_breadth()), _safe(p.get_sector_performance()),
            _safe(p.get_fii_dii_activity()), _safe(intel.get_macro_snapshot()),
        )
        return {"indices": _dump(indices), "breadth": _dump(breadth), "sectors": _dump(sectors),
                "fii_dii": _dump(fii), "macro": macro}

    async def house_view(self) -> Dict[str, Any]:
        snap = await self.market_snapshot()
        out = await self.think("Set the firm's house view for Indian equities for the coming week.",
                               snap, HOUSE_VIEW_SCHEMA, temperature=0.3)
        view = {
            "stance": str(out.get("stance", "NEUTRAL")).upper(),
            "summary": out.get("summary", ""),
            "favoured_sectors": as_list(out.get("favoured_sectors")),
            "avoid_sectors": as_list(out.get("avoid_sectors")),
            "key_risks": as_list(out.get("key_risks")),
            "playbook": as_list(out.get("playbook")),
        }
        await self.memory.set_house_view(view)
        return {**self.memory.house_view, "market_snapshot": snap}

    async def ask(self, question: str, symbol: Optional[str] = None,
                  history: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        data: Dict[str, Any] = {"market": await self.market_snapshot()}
        if symbol:
            try:
                room = await dr.build(symbol, include_news=True)
                data["symbol_data"] = {k: room[k] for k in ("symbol", "company_name", "sector", "quote",
                                                            "technicals", "fundamentals", "news")}
            except Exception as exc:  # noqa: BLE001
                data["symbol_data"] = {"unavailable": str(exc)[:200]}
        if history:
            data["conversation_so_far"] = history[-8:]
        out = await self.think(f"Owner's question: {question}", data, ASK_SCHEMA, symbol=symbol, temperature=0.4, max_tokens=6000)
        answer = str(out.get("answer", "")).strip()
        await self.memory.add_chat(question, answer)
        return {
            "question": question,
            "symbol": symbol,
            "response": answer,
            "key_points": as_list(out.get("key_points"), 8),
            "data_used": as_list(out.get("data_used"), 8),
            "suggested_followups": as_list(out.get("suggested_followups"), 3),
        }

    async def reflect(self, min_age_days: float = 3.0) -> List[Dict[str, Any]]:
        return await Reflector(self.llm, self.memory).review_due_decisions(min_age_days)


_BRAIN: Optional[CompanyBrain] = None


def get_company_brain() -> CompanyBrain:
    global _BRAIN
    if _BRAIN is None:
        _BRAIN = CompanyBrain()
    return _BRAIN
