"""
Market AI — TinyFish Official Integration Client
Provides real-time web search and live page extraction using official TinyFish APIs.
"""

import os
import logging
from typing import Dict, Any, List, Optional
import httpx

logger = logging.getLogger("market_ai.tinyfish")


class TinyFishClient:
    """Official client for TinyFish Search and Fetch APIs."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("TINYFISH_API_KEY", "")
        self.search_url = "https://api.search.tinyfish.ai"
        self.fetch_url = "https://api.fetch.tinyfish.ai"

    async def search(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Search the live web via official TinyFish Search API."""
        if not self.api_key:
            return []
        headers = {"X-API-Key": self.api_key}
        params = {"query": query, "location": "IN", "language": "en"}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(self.search_url, headers=headers, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    # Parse TinyFish structured response
                    results = []
                    raw_items = data.get("results", data.get("organic", data.get("items", [])))
                    if isinstance(raw_items, list):
                        for item in raw_items[:limit]:
                            results.append({
                                "title": item.get("title", f"Result for {query}"),
                                "snippet": item.get("snippet", item.get("description", "")),
                                "url": item.get("url", item.get("link", "")),
                                "source": item.get("source", item.get("domain", "TinyFish Live Search")),
                            })
                    if results:
                        return results
        except Exception as e:
            logger.warning(f"TinyFish live search call error: {e}")

        # No invented fallback results: an empty list means "nothing found".
        return []

    async def fetch_page(self, url: str) -> Dict[str, Any]:
        """Fetch and extract clean page content via official TinyFish Fetch API."""
        headers = {"X-API-Key": self.api_key, "Content-Type": "application/json"}
        payload = {"urls": [url]}

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(self.fetch_url, headers=headers, json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    return {"url": url, "content": data, "status": "OK"}
        except Exception as e:
            logger.warning(f"TinyFish fetch API error for {url}: {e}")

        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    return {"url": url, "content": resp.text[:3000], "status": "DIRECT_FETCH"}
        except Exception:
            pass

        return {"url": url, "content": None, "status": "UNAVAILABLE"}
