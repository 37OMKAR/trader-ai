"""Backup live price via Decodo: scrapes the Google Finance quote page when Yahoo returns nothing."""
from __future__ import annotations

import logging
import os
import re
import time
from typing import Dict, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)
LAST: Dict[str, str] = {}
_CACHE: Dict[str, Tuple[float, Dict[str, float]]] = {}
_PRICE = re.compile(r'data-last-price="([0-9.]+)"')
_PRICE3 = re.compile(r'class="N6SYTe"><span[^>]*><span>[₹$]?([0-9,]+\.?[0-9]*)</span>')
_PRICE2 = re.compile(r'class="YMlKec fxKbKc">[₹$]?([0-9,]+\.?[0-9]*)<')
_PREV = re.compile(r'Previous close</div>.*?>([₹$]?[0-9,]+\.?[0-9]*)<', re.S)


def _num(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", "").lstrip("₹$"))
    except (ValueError, AttributeError):
        return None


def parse(html: str) -> Optional[Dict[str, float]]:
    m = _PRICE3.search(html or "") or _PRICE.search(html or "") or _PRICE2.search(html or "")
    if not m:
        return None
    last = _num(m.group(1))
    if not last:
        return None
    p = _PREV.search(html)
    return {"last_price": last, "prev_close": (_num(p.group(1)) if p else None) or last}


async def _scrape(url: str, key: str, geo: str = "India") -> Optional[str]:
    attempts = [("https://data.decodo.com/v1/scrape", f"Bearer {key}"),
                ("https://scraper-api.decodo.com/v2/scrape", f"Basic {key}")]
    async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as c:
        for api, auth in attempts:
            try:
                r = await c.post(api, json={"url": url, "headless": "html", "geo": geo},
                                 headers={"Authorization": auth, "Content-Type": "application/json"})
                LAST[api] = f"HTTP {r.status_code}: {r.text[:300]}"
                if r.status_code != 200:
                    continue
                res = (r.json().get("results") or [{}])[0]
                html = res.get("content") if isinstance(res, dict) else None
                if html:
                    h = str(html)
                    LAST[api] = f"HTTP 200, {len(h)} chars, {'verification page' if 'Verifying...' in h[:400] else 'quote page'}"
                    return html if isinstance(html, str) else str(html)
            except (httpx.HTTPError, ValueError) as exc:
                logger.warning("Decodo quote scrape failed: %s", exc)
    return None


async def quote(symbol: str, market: str) -> Optional[Dict[str, float]]:
    key = (os.getenv("DECODO_API_KEY") or "").strip()
    if not key:
        return None
    hit = _CACHE.get(symbol)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    base = symbol.replace(".US", "").replace(".NS", "")
    exchanges = ["NSE"] if market == "IN" else ["NASDAQ", "NYSE", "NYSEAMERICAN"]
    for ex in exchanges:
        for _try in range(3):  # Google sometimes serves a "Verifying..." page; a retry usually gets the real one
            html = await _scrape(f"https://www.google.com/finance/quote/{base}:{ex}?hl=en", key,
                                 "India" if market == "IN" else "United States")
            d = parse(html or "")
            if d:
                _CACHE[symbol] = (time.time(), d)
                return d
            if html and "Verifying..." not in html[:400]:
                break  # a real page without this listing: try the next exchange
    return None
