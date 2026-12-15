"""
Market AI — NSE India public JSON client.

nseindia.com serves its own website from JSON endpoints that need the cookies
set by a normal page visit. This client does that warm-up once, then calls:

* /api/fiidiiTradeReact            — FII / DII cash-market activity
* /api/equity-stockIndices?index=  — index constituents with live % change
* /api/option-chain-indices|equities — live option chain with OI

On any failure it raises MarketDataUnavailable. It never fabricates values.
"""

import asyncio
import logging
import time
from typing import Any, Dict, Optional
from urllib.parse import quote

import httpx

from packages.market_data.errors import MarketDataUnavailable

logger = logging.getLogger("market_ai.nse")

_BASE = "https://www.nseindia.com"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
_INDEX_OPTION_SYMBOLS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"}
_OPTION_ALIASES = {"NIFTY 50": "NIFTY", "NIFTY BANK": "BANKNIFTY", "NIFTY50": "NIFTY"}


def active_expiry(expiries):
    """First expiry that is still trading (today's expiry rolls over after 15:30 IST)."""
    from datetime import datetime, time
    from packages.market_calendar.calendar import IST_TIMEZONE
    now = datetime.now(IST_TIMEZONE)
    for e in expiries:
        try:
            d = datetime.strptime(e, "%d-%b-%Y").date()
        except ValueError:
            continue
        if d > now.date() or (d == now.date() and now.time() < time(15, 30)):
            return e
    return expiries[0]


class NSEClient:
    def __init__(self, timeout: float = 12.0) -> None:
        self._client: Optional[httpx.AsyncClient] = None
        self._warmed_at = 0.0
        self._timeout = timeout
        self._lock = asyncio.Lock()

    async def _session(self) -> httpx.AsyncClient:
        async with self._lock:
            if self._client is None:
                self._client = httpx.AsyncClient(
                    headers=_HEADERS, timeout=self._timeout, follow_redirects=True, http2=False
                )
            if time.monotonic() - self._warmed_at > 240:
                try:
                    await self._client.get(_BASE + "/option-chain")
                    self._warmed_at = time.monotonic()
                except httpx.HTTPError as exc:
                    raise MarketDataUnavailable(f"NSE warm-up failed: {exc}") from exc
            return self._client

    async def get_json(self, path: str) -> Any:
        client = await self._session()
        last_exc: Optional[Exception] = None
        for attempt in range(2):
            try:
                resp = await client.get(_BASE + path)
                if resp.status_code == 401 or resp.status_code == 403:
                    self._warmed_at = 0.0
                    client = await self._session()
                    continue
                resp.raise_for_status()
                data = resp.json()
                if not data:
                    raise MarketDataUnavailable(f"NSE returned an empty payload for {path}")
                return data
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                self._warmed_at = 0.0
                await asyncio.sleep(0.6 * (attempt + 1))
        raise MarketDataUnavailable(f"NSE request failed for {path}: {last_exc}")

    async def fii_dii(self) -> Any:
        return await self.get_json("/api/fiidiiTradeReact")

    async def index_constituents(self, index_name: str) -> Dict[str, Any]:
        return await self.get_json(f"/api/equity-stockIndices?index={quote(index_name)}")

    async def option_chain(self, symbol: str) -> Dict[str, Any]:
        s = symbol.upper().strip()
        s = _OPTION_ALIASES.get(s, s).replace(" ", "")
        is_index = s in _INDEX_OPTION_SYMBOLS
        # Legacy endpoint first; NSE moved to a v3 endpoint that needs an expiry.
        legacy = "option-chain-indices" if is_index else "option-chain-equities"
        try:
            data = await self.get_json(f"/api/{legacy}?symbol={quote(s)}")
            if data.get("records", {}).get("data"):
                return data
        except MarketDataUnavailable as exc:
            logger.info("legacy NSE option chain failed for %s (%s); trying v3", s, exc)
        info = await self.get_json(f"/api/option-chain-contract-info?symbol={quote(s)}")
        expiries = info.get("expiryDates") or info.get("records", {}).get("expiryDates") or []
        if not expiries:
            raise MarketDataUnavailable(f"NSE returned no option expiries for {s}")
        kind = "Indices" if is_index else "Equity"
        data = await self.get_json(
            f"/api/option-chain-v3?type={kind}&symbol={quote(s)}&expiry={quote(active_expiry(expiries))}"
        )
        if not data.get("records", {}).get("data"):
            raise MarketDataUnavailable(f"NSE option chain empty for {s}")
        data.setdefault("records", {}).setdefault("expiryDates", expiries)
        return data


nse_client = NSEClient()
