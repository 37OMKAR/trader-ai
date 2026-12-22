"""
Market AI — Deep Corporate Research REST Endpoints
Conducts automated web & filings intelligence research using TinyFish.
"""

from apps.api.app.core.security import require_api_key
from fastapi import Depends, APIRouter
from services.research_agent.researcher import CorporateResearchAgent

router = APIRouter(prefix="/research", tags=["Corporate Research Agent"])

research_agent = CorporateResearchAgent()


@router.get("/deep-dive/{symbol}", dependencies=[Depends(require_api_key)])
async def get_deep_research(symbol: str):
    """Executes automated multi-query research for an Indian company."""
    return await research_agent.conduct_deep_research(symbol)


@router.get("/web-search", dependencies=[Depends(require_api_key)])
async def web_search_check(q: str = "NIFTY 50 today", news: bool = True):
    """Live check of the configured web-search provider (Decodo / Tavily / TinyFish). Shows which key works."""
    from agents import web_research
    res = await web_research.web_search(q, 5, news=news)
    return {"provider": web_research.provider_name(), "configured": web_research.configured(),
            "results": res, "working": bool(res), "error": None if res else web_research.LAST_ERROR.get("decodo")}


@router.get("/backup-quote", dependencies=[Depends(require_api_key)])
async def backup_quote(symbol: str):
    """Check the Decodo (Google Finance) backup price feed for one symbol."""
    from packages.market_data.decodo_quote import LAST, quote
    from packages.market_data.universe import market_of
    return {"symbol": symbol, "decodo": await quote(symbol.upper(), market_of(symbol.upper())), "debug": LAST}
