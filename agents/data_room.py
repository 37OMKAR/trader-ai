"""
Market AI — Data room: collects every real input the agents are allowed to use.

Each block is either real data with its source, or {"unavailable": "<reason>"}.
Agents are told by the firm charter to treat unavailable blocks as missing,
never to fill them in.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict

from agents import indicators
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.factory import get_market_provider, is_simulated
from packages.market_data import intel
from packages.market_data.universe import index_definition, normalize_symbol, stock_info

logger = logging.getLogger("market_ai.agents.data_room")


async def _safe(coro, label: str):
    try:
        return await coro
    except (MarketDataUnavailable, Exception) as exc:  # noqa: BLE001 — every source failure is reported, not hidden
        logger.warning("data room: %s unavailable: %s", label, exc)
        return {"unavailable": f"{label}: {exc}"[:300]}


def _dump(x):
    if hasattr(x, "model_dump"):
        return x.model_dump(mode="json")
    if isinstance(x, list):
        return [_dump(i) for i in x]
    return x


async def build(symbol: str, include_news: bool = True) -> Dict[str, Any]:
    provider = get_market_provider()
    sym = normalize_symbol(symbol)
    is_index = index_definition(sym) is not None

    quote, candles, bench, indices, breadth, fii, macro = await asyncio.gather(
        _safe(provider.get_quote(sym), "quote"),
        _safe(provider.get_history(sym, timeframe="1D", limit=260), "price history"),
        _safe(provider.get_history("NIFTY 50", timeframe="1D", limit=260), "NIFTY history"),
        _safe(provider.get_index_quotes(), "index quotes"),
        _safe(provider.get_market_breadth(), "market breadth"),
        _safe(provider.get_fii_dii_activity(), "FII/DII flows"),
        _safe(intel.get_macro_snapshot(), "macro snapshot"),
    )
    if isinstance(quote, dict) and "unavailable" in quote:
        raise MarketDataUnavailable(f"Cannot analyse {sym}: {quote['unavailable']}")

    fundamentals = {"unavailable": "indices have no company fundamentals"} if is_index else \
        await _safe(intel.get_fundamentals(sym), "fundamentals")
    news = await _safe(intel.get_news(sym, limit=10), "news") if include_news else []

    candle_list = candles if isinstance(candles, list) else []
    bench_list = bench if isinstance(bench, list) else None
    tech = indicators.compute(candle_list, bench_list) if candle_list else {"available": False, **candles}

    vix_value = None
    if isinstance(indices, list):
        vix = next((i for i in indices if "VIX" in i.symbol), None)
        vix_value = vix.current_value if vix else None

    meta = stock_info(sym) or {}
    return {
        "symbol": sym,
        "is_index": is_index,
        "company_name": meta.get("name") or (fundamentals.get("company_name") if isinstance(fundamentals, dict) else None) or sym,
        "sector": meta.get("sector") or (fundamentals.get("sector") if isinstance(fundamentals, dict) else None),
        "data_mode": "SIMULATED_TEST_DATA" if is_simulated() else "LIVE",
        "provider": provider.provider_name,
        "quote": _dump(quote),
        "technicals": tech,
        "fundamentals": fundamentals,
        "news": news if isinstance(news, list) else news,
        "market": {
            "indices": _dump(indices),
            "breadth": _dump(breadth),
            "fii_dii": _dump(fii),
            "india_vix": vix_value,
        },
        "macro": macro,
    }
