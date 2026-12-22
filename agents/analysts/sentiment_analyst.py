"""
Market AI — Sentiment Analyst (LongCat 2.5).
Scores real news headlines, price/volume behaviour and (for F&O names, when NSE
responds) the live option-chain put-call ratio.
"""

from typing import Any, Dict

from agents.firm_brain import BaseAgent, as_list, clamp
from packages.market_data.errors import MarketDataUnavailable

SCHEMA = """{
  "sentiment_score": 0-100,
  "sentiment_classification": "BULLISH | NEUTRAL | BEARISH",
  "confidence": 0.0-1.0,
  "summary": "2-3 sentences",
  "headline_reads": [{"title": "...", "tone": "positive|neutral|negative", "why": "..."}],
  "contrarian_risk": "one sentence"
}"""


class SentimentAnalystAgent(BaseAgent):
    name = "Sentiment Analyst"
    role = ("Quantitative sentiment and positioning analyst for Indian and US markets. Judge the tone of the actual "
            "headlines given, crowd behaviour in price and volume, and options positioning (PCR) if provided. "
            "Flag euphoria or panic as contrarian risk.")

    async def analyze(self, symbol: str, data_room: Dict[str, Any]) -> Dict[str, Any]:
        news = data_room.get("news") if isinstance(data_room.get("news"), list) else []
        options = await self._options_positioning(symbol)
        tech = data_room.get("technicals") or {}
        inputs = {
            "headlines": [{"title": n["title"], "publisher": n.get("publisher"), "published_at": n.get("published_at"),
                           "summary": n.get("summary")} for n in news],
            "price_behaviour": {k: tech.get(k) for k in ("return_1w_pct", "return_1m_pct", "volume_vs_20d_avg", "rsi_14")},
            "options_positioning": options,
            "quote": data_room["quote"],
            "market_wide_mood_today": [{"title": m.get("title"), "snippet": m.get("snippet")}
                                       for m in (data_room.get("market_mood") or [])],
        }
        if not news and "unavailable" in options:
            inputs["note"] = "No headlines and no option data were available."
        out = await self.think(f"Score market sentiment for {symbol}.", inputs, SCHEMA, symbol=symbol)
        return {
            "agent": self.name,
            "symbol": symbol,
            "sentiment_score": (int(clamp(out.get("sentiment_score"), 0, 100, 0))
                                if isinstance(out.get("sentiment_score"), (int, float)) else None),
            "sentiment_classification": str(out.get("sentiment_classification", "NEUTRAL")).upper(),
            "confidence": clamp(out.get("confidence"), 0, 1, 0.4),
            "pcr_ratio": options.get("pcr_oi"),
            "options_positioning": options,
            "headlines_analysed": len(news),
            "headline_reads": out.get("headline_reads", [])[:8],
            "contrarian_risk": out.get("contrarian_risk"),
            "summary": out.get("summary", ""),
            "data_source": ("Yahoo + Decodo web news" if any("Decodo" in str(n.get("publisher")) for n in news) else "Yahoo Finance news")
                           + (" + NSE option chain" if "unavailable" not in options else ""),
        }

    async def _options_positioning(self, symbol: str) -> Dict[str, Any]:
        if str(symbol).upper().endswith(".US"):
            return {"unavailable": "option-chain positioning is wired to NSE only; not used for US stocks"}
        try:
            from packages.derivatives_engine.option_chain import fetch_live_option_chain
            chain = await fetch_live_option_chain(symbol, num_strikes=21)
            return {"pcr_oi": chain["pcr_oi"], "pcr_volume": chain["pcr_volume"], "max_pain": chain["max_pain"],
                    "expiry": chain["expiry_date"], "source": chain["data_source"]}
        except (MarketDataUnavailable, Exception) as exc:  # noqa: BLE001
            return {"unavailable": f"option chain: {exc}"[:200]}
