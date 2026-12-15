"""
Market AI — Deep Corporate Research Agent (LongCat 2.5).
Live inputs: quote, fundamentals, Yahoo news, optional Tavily/TinyFish web search.
"""

from datetime import datetime
from typing import Any, Dict, Optional

from agents import data_room as dr
from agents.firm_brain import BaseAgent, as_list
from agents.llm_provider import LLMClient
from agents.web_research import web_search
from packages.market_calendar.calendar import IST_TIMEZONE

SCHEMA = """{
  "executive_findings": ["3-5 findings, each tied to a source or figure"],
  "management_and_guidance": ["what the sources say about management / guidance; empty if nothing"],
  "identified_risk_factors": ["2-4 risks"],
  "research_grade": "BUY | ACCUMULATE | HOLD | REDUCE | SELL | INSUFFICIENT_EVIDENCE",
  "synthesis": "one-paragraph analyst note"
}"""


class CorporateResearchAgent(BaseAgent):
    name = "Corporate Research Agent"
    role = ("Corporate intelligence analyst. Turn the live sources into a concise research note. Every finding "
            "must be traceable to a headline, a search result or a figure in DATA.")

    def __init__(self, llm: Optional[LLMClient] = None):
        super().__init__(llm or LLMClient())

    async def conduct_deep_research(self, symbol: str) -> Dict[str, Any]:
        room = await dr.build(symbol, include_news=True)
        sym, name = room["symbol"], room["company_name"]
        web = await web_search(f"{name} {sym} quarterly results management guidance", limit=6)
        news = room["news"] if isinstance(room["news"], list) else []
        sources = [{"title": n["title"], "snippet": n.get("summary"), "url": n.get("url"),
                    "source": n.get("publisher") or "Yahoo Finance"} for n in news] + web
        out = await self.think(
            f"Write a research note on {name} ({sym}).",
            {"quote": room["quote"], "fundamentals": room["fundamentals"], "technicals": room["technicals"],
             "sources": sources},
            SCHEMA, symbol=sym, max_tokens=5000,
        )
        q = room["quote"]
        return {
            "symbol": sym,
            "company_name": name,
            "sector": room["sector"],
            "current_price": q["last_price"],
            "percent_change": q["percent_change"],
            "timestamp": datetime.now(IST_TIMEZONE).isoformat(),
            "research_sources": sources,
            "executive_findings": as_list(out.get("executive_findings"), 6),
            "management_guidance": as_list(out.get("management_and_guidance"), 5),
            "identified_risk_factors": as_list(out.get("identified_risk_factors"), 5),
            "llm_synthesis": out.get("synthesis", ""),
            "research_grade": str(out.get("research_grade", "INSUFFICIENT_EVIDENCE")).upper(),
            "fundamentals": room["fundamentals"],
            "data_mode": room["data_mode"],
        }
