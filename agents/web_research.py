"""
Market AI — optional live web search for the agents.

Uses Tavily (TAVILY_API_KEY) or TinyFish (TINYFISH_API_KEY) if a key is set in
.env. With no key, or if the service fails, it returns an empty list — it never
returns made-up "results".
"""

import logging
import os
from typing import Any, Dict, List

import httpx

logger = logging.getLogger("market_ai.web_research")


def configured() -> bool:
    return bool(os.getenv("TAVILY_API_KEY") or os.getenv("TINYFISH_API_KEY"))


async def web_search(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    if os.getenv("TAVILY_API_KEY"):
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.post("https://api.tavily.com/search", json={
                    "api_key": os.environ["TAVILY_API_KEY"], "query": query, "max_results": limit,
                    "search_depth": "basic", "topic": "news",
                })
                r.raise_for_status()
                return [{"title": i.get("title"), "snippet": (i.get("content") or "")[:400], "url": i.get("url"),
                         "source": "Tavily"} for i in r.json().get("results", [])[:limit]]
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Tavily search failed: %s", exc)
    if os.getenv("TINYFISH_API_KEY"):
        from agents.tinyfish_client import TinyFishClient
        return await TinyFishClient().search(query, limit)
    return []
