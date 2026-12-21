"""
Trader Pro — Chart Reader: LongCat-2.5 looks at the price chart the way a human trader does.

The committee's other analysts read numbers. This one receives an image of the last ~120 daily candles with
the 20/50/200-day averages and volume, and reports the pattern it sees, key levels and its read of the trend.
If the LongCat endpoint does not accept images, it says so once and the switch turns itself off.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from agents import brains
from agents.llm_provider import LLMClient

logger = logging.getLogger("market_ai.chart_reader")

SCHEMA = """{
  "pattern": "what the chart shows, e.g. uptrend pullback to the 20-day, double top, base breakout, range",
  "trend": "UP | DOWN | SIDEWAYS",
  "support": number or null,
  "resistance": number or null,
  "volume_read": "one sentence on what volume says",
  "bias": "BULLISH | BEARISH | NEUTRAL",
  "confidence": 0.0-1.0,
  "summary": "2-3 sentences a trader would say looking at this chart"
}"""


class ChartReader:
    name = "Chart Reader"

    def __init__(self, llm: LLMClient | None = None):
        self.llm = llm or LLMClient()

    async def analyze(self, symbol: str, room: Dict[str, Any]) -> Dict[str, Any]:
        from services.chart_render import render_b64
        bars = room.get("_candles") or []
        if len(bars) < 30:
            return {"agent": self.name, "bias": "INSUFFICIENT_DATA", "summary": "Not enough price history to draw a chart."}
        img = render_b64(bars)
        cur = room.get("currency_symbol", "₹")
        try:
            out = await self.llm.generate_json(
                "You are the Chart Reader on a trading committee. You are shown a daily candlestick chart: green "
                "candles up, red down; blue line 20-day average, amber 50-day, grey 200-day; volume bars at the "
                "bottom. Describe only what you can see. Give levels in the stock's price units.",
                f"{symbol} daily chart, last {min(len(bars), 120)} sessions. Last close {cur}{bars[-1].close}. "
                "The y-axis has no labels: estimate levels from the last close.",
                SCHEMA, temperature=0.2, agent=self.name, deep=True, images=[img])
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)
            if any(k in msg.lower() for k in ("image", "vision", "multimodal", "content type", "unsupported")):
                brains.set_chart_reader(False)
                logger.warning("Chart Reader switched off: the LongCat endpoint did not accept images (%s)", msg[:200])
                return {"agent": self.name, "bias": "UNAVAILABLE",
                        "summary": "The LongCat API did not accept a chart image, so the Chart Reader switched itself off."}
            raise
        out.setdefault("agent", self.name)
        return out
