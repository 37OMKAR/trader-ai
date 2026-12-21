"""
Market AI — Technical Analyst (LongCat 2.5).
Indicators (SMA/EMA/RSI/MACD/ATR/volatility/relative strength) are computed
from real daily candles; LongCat reads them and calls the setup.
"""

from typing import Any, Dict

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "trend": "BULLISH | BEARISH | NEUTRAL",
  "setup": "BREAKOUT | PULLBACK_IN_UPTREND | RANGE | BREAKDOWN | REVERSAL_WATCH | NO_SETUP",
  "confidence": 0.0-1.0,
  "support_levels": [number, number],
  "resistance_levels": [number, number],
  "summary": "2-3 sentences citing the indicator values",
  "signals": ["..."]
}"""


class TechnicalAnalystAgent(BaseAgent):
    name = "Technical Analyst"
    role = ("Institutional technical analyst for NSE stocks and indices. Read trend (moving-average stack), "
            "momentum (RSI, MACD), volatility (ATR) and relative strength vs the market benchmark (NIFTY 50 or S&P 500). Support/resistance must be "
            "derived from the swing highs/lows, moving averages and look-back highs/lows in DATA.")

    async def analyze(self, symbol: str, data_room: Dict[str, Any]) -> Dict[str, Any]:
        tech = data_room.get("technicals") or {}
        last = float(data_room["quote"].get("last_price") or 0)
        if not tech.get("available"):
            return {"agent": self.name, "symbol": symbol, "trend": "NEUTRAL", "confidence": 0.0,
                    "indicators": tech, "summary": "Price history unavailable — no technical read.",
                    "data_source": "unavailable", "samples_used": 0}
        out = await self.think(
            f"Read the technical setup for {symbol}. Last price {data_room.get('currency_symbol', '₹')}{last}. Benchmark: {data_room.get('benchmark', 'NIFTY 50')}.",
            {"technicals": tech, "quote": data_room["quote"]}, SCHEMA, symbol=symbol,
        )
        sup = [float(x) for x in out.get("support_levels", []) if isinstance(x, (int, float)) and 0 < x < last * 1.0001]
        res = [float(x) for x in out.get("resistance_levels", []) if isinstance(x, (int, float)) and x > last * 0.9999]
        sup = sorted(sup, reverse=True)[:2] or [tech["swing_low_20d"]]
        res = sorted(res)[:2] or [tech["swing_high_20d"]]
        indicators = {k: tech.get(k) for k in (
            "sma_20", "sma_50", "sma_200", "ema_20", "rsi_14", "macd", "macd_signal", "macd_histogram",
            "atr_14", "volatility_20d_annualized_pct", "return_1m_pct", "return_3m_pct",
            "relative_strength_3m_vs_nifty_pct", "volume_vs_20d_avg", "ma_alignment")}
        indicators.update({
            "support_1": round(sup[0], 2), "support_2": round(sup[1], 2) if len(sup) > 1 else None,
            "resistance_1": round(res[0], 2), "resistance_2": round(res[1], 2) if len(res) > 1 else None,
        })
        return {
            "agent": self.name,
            "symbol": symbol,
            "trend": str(out.get("trend", "NEUTRAL")).upper(),
            "setup": out.get("setup"),
            "confidence": clamp(out.get("confidence"), 0, 1, 0.5),
            "indicators": indicators,
            "data_source": "computed from live daily candles",
            "samples_used": tech.get("bars"),
            "summary": out.get("summary", ""),
            "signals": as_list(out.get("signals")),
        }
