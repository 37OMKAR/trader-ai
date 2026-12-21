"""
Market AI — Fundamentals Analyst (LongCat 2.5).
Reads real valuation, profitability, leverage and growth figures (Yahoo Finance)
and gives a rating. Missing figures are reported as missing, never estimated.
"""

from typing import Any, Dict

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "rating": "STRONG_BUY | BUY | NEUTRAL | SELL | STRONG_SELL | INSUFFICIENT_DATA",
  "confidence": 0.0-1.0,
  "valuation": "CHEAP | FAIR | EXPENSIVE | UNKNOWN",
  "quality": "HIGH | MEDIUM | LOW | UNKNOWN",
  "summary": "2-3 sentences citing the actual figures",
  "strengths": ["..."],
  "concerns": ["..."],
  "missing_data": ["fields that were not available"]
}"""


class FundamentalsAnalystAgent(BaseAgent):
    name = "Fundamentals Analyst"
    role = ("Senior equity fundamental analyst for Indian and US stocks. Judge valuation (P/E, forward P/E, P/B vs sector norms), "
            "quality (ROE, margins), balance-sheet risk (debt/equity) and growth (revenue, earnings). "
            "Compare against what is normal for the company's sector in its own market (India or the US).")

    async def analyze(self, symbol: str, data_room: Dict[str, Any]) -> Dict[str, Any]:
        f = data_room.get("fundamentals") or {}
        if "unavailable" in f:
            return {
                "agent": self.name, "symbol": symbol, "rating": "INSUFFICIENT_DATA", "confidence": 0.0,
                "metrics": {}, "data_source": f["unavailable"],
                "summary": f"Fundamentals not available for {symbol} ({f['unavailable']}).",
                "strengths": [], "concerns": [], "missing_data": ["all fundamentals"],
            }
        out = await self.think(
            f"Assess the fundamentals of {symbol} ({data_room.get('company_name')}). Price {data_room.get('currency_symbol', '₹')}{data_room['quote'].get('last_price')}.",
            {"fundamentals": f, "quote": data_room["quote"]},
            SCHEMA, symbol=symbol,
        )
        metrics = {k: v for k, v in f.items() if k not in ("business_summary", "data_source", "symbol", "company_name")}
        return {
            "agent": self.name,
            "symbol": symbol,
            "rating": str(out.get("rating", "NEUTRAL")).upper(),
            "confidence": clamp(out.get("confidence"), 0, 1, 0.5),
            "valuation": out.get("valuation"),
            "quality": out.get("quality"),
            "metrics": metrics,
            "data_source": f.get("data_source"),
            "summary": out.get("summary", ""),
            "strengths": as_list(out.get("strengths")),
            "concerns": as_list(out.get("concerns")),
            "missing_data": as_list(out.get("missing_data"), 20),
        }
