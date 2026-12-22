"""
Market AI — optional live web search for the agents.

Uses Decodo (DECODO_API_KEY, Google results), Tavily (TAVILY_API_KEY) or TinyFish (TINYFISH_API_KEY),
whichever keys are set in .env, in that order. With no key, or if every service fails, it returns an empty
list — it never returns made-up "results".
"""

import logging
import os
from typing import Any, Dict, List

import httpx

logger = logging.getLogger("market_ai.web_research")


LAST_ERROR: Dict[str, Any] = {"decodo": None}


def configured() -> bool:
    return bool(os.getenv("DECODO_API_KEY") or os.getenv("TAVILY_API_KEY") or os.getenv("TINYFISH_API_KEY"))


def provider_name() -> str:
    return ("Decodo" if os.getenv("DECODO_API_KEY") else "Tavily" if os.getenv("TAVILY_API_KEY")
            else "TinyFish" if os.getenv("TINYFISH_API_KEY") else "none")


def _organic(payload: Any) -> List[Dict[str, Any]]:
    """Find the parsed result list in a Decodo response: 'organic' for web search, 'main' (or 'news') for the
    news tab, whichever nesting the API version uses."""
    try:
        node = payload["results"][0]["content"]
    except (KeyError, IndexError, TypeError):
        return []
    for _ in range(5):
        if not isinstance(node, dict):
            return []
        for k in ("organic", "main", "news", "top_stories"):
            v = node.get(k)
            if isinstance(v, list) and any(isinstance(i, dict) and i.get("url") for i in v):
                return [i for i in v if isinstance(i, dict) and i.get("url")]
        node = node.get("results")
    return []


async def _decodo(query: str, limit: int, news: bool) -> List[Dict[str, Any]]:
    key = os.environ["DECODO_API_KEY"].strip()
    body: Dict[str, Any] = {"target": "google_search", "query": query, "parse": True,
                            "page_from": "1", "page_count": 1, "google_results_language": "en"}
    if news:
        body["google_tbm"] = "nws"
    attempts = [("https://data.decodo.com/v1/scrape", f"Bearer {key}"),   # current API
                ("https://scraper-api.decodo.com/v2/scrape", f"Basic {key}")]  # older accounts (basic-auth token)
    errors: List[str] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=15.0)) as c:
        for url, auth in attempts:
            try:
                r = await c.post(url, json=body, headers={"Authorization": auth, "Accept": "application/json",
                                                         "Content-Type": "application/json"})
            except httpx.HTTPError as exc:
                errors.append(f"{url}: {type(exc).__name__} {exc}".strip())
                logger.warning("Decodo search failed: %s", errors[-1])
                continue
            if r.status_code != 200:
                errors.append(f"{url}: HTTP {r.status_code} {r.text[:200]}")
                logger.warning("Decodo search failed: %s", errors[-1])
                continue
            try:
                payload = r.json()
            except ValueError:
                errors.append(f"{url}: not JSON: {r.text[:200]}")
                logger.warning("Decodo search failed: %s", errors[-1])
                continue
            items = _organic(payload)
            if not items:
                errors.append(f"{url}: answered but no organic results; keys {list(payload)[:6]} {str(payload)[:200]}")
                logger.warning("Decodo search: %s", errors[-1])
                continue
            LAST_ERROR["decodo"] = None
            return [{"title": i.get("title"), "snippet": (i.get("desc") or i.get("description") or "")[:400],
                     "url": i.get("url"), "source": "Decodo (Google)"} for i in items[:limit] if i.get("url")]
    LAST_ERROR["decodo"] = " | ".join(errors) or None
    return []


async def web_search(query: str, limit: int = 5, news: bool = False) -> List[Dict[str, Any]]:
    if os.getenv("DECODO_API_KEY"):
        res = await _decodo(query, limit, news)
        if res:
            return res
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


_MOOD: Dict[str, Any] = {}


async def market_mood(market: str) -> List[Dict[str, Any]]:
    """Today's market-wide sentiment headlines (cached 30 min per market), via Decodo/Google News."""
    import time
    hit = _MOOD.get(market)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    q = "stock market today Wall Street S&P 500 Nasdaq" if market == "US" else "Sensex Nifty today market sentiment FII"
    res = await web_search(q, limit=8, news=True)
    if res:
        _MOOD[market] = (time.time(), res)
    return res
