"""
Market AI — News & Macro Analyst (LongCat 2.5).
Reads live macro instruments (US 10Y, Brent, USD/INR, DXY, gold, S&P 500,
India VIX), FII/DII flows, market breadth and index moves.
"""

from typing import Any, Dict

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "macro_bias": "FAVORABLE | NEUTRAL | UNFAVORABLE",
  "confidence": 0.0-1.0,
  "summary": "2-3 sentences citing the actual figures",
  "tailwinds": ["..."],
  "headwinds": ["..."],
  "sector_sensitivity": "how this macro backdrop affects this stock's sector specifically"
}"""


class NewsMacroAnalystAgent(BaseAgent):
    name = "News & Macro Analyst"
    role = ("Macro and cross-asset strategist covering India and the US (the DATA says which market). Interpret bond yields, crude, the rupee, the dollar, "
            "global equities, India VIX, FII/DII cash flows and market breadth, and explain what they mean for the "
            "given stock's sector. Do not quote RBI policy or GDP figures unless they appear in DATA.")

    async def analyze(self, symbol: str, data_room: Dict[str, Any]) -> Dict[str, Any]:
        macro = data_room.get("macro") or {}
        market = data_room.get("market") or {}
        out = await self.think(
            f"Assess the macro backdrop for {symbol} (sector: {data_room.get('sector') or 'unknown'}).",
            {"macro": macro, "market": market, "sector": data_room.get("sector")}, SCHEMA, symbol=symbol,
        )
        indicators = {}
        if isinstance(macro, dict) and "unavailable" not in macro:
            for k in ("us_10y_yield", "brent_crude_usd", "usdinr", "dollar_index", "gold_usd", "sp500"):
                v = macro.get(k)
                indicators[k] = v.get("value") if isinstance(v, dict) else None
        fii = market.get("fii_dii") or {}
        if isinstance(fii, dict) and "fii_net" in fii:
            indicators["fii_net_cr"] = fii["fii_net"]
            indicators["dii_net_cr"] = fii["dii_net"]
        indicators["india_vix"] = market.get("india_vix")
        return {
            "agent": self.name,
            "symbol": symbol,
            "macro_bias": str(out.get("macro_bias", "NEUTRAL")).upper(),
            "confidence": clamp(out.get("confidence"), 0, 1, 0.5),
            "indicators": indicators,
            "summary": out.get("summary", ""),
            "tailwinds": as_list(out.get("tailwinds")),
            "headwinds": as_list(out.get("headwinds")),
            "sector_sensitivity": out.get("sector_sensitivity"),
            "data_source": "Yahoo Finance macro instruments + NSE flows/breadth",
        }
