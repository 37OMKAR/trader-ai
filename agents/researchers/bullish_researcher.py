"""Market AI — Bullish Researcher (LongCat 2.5): the strongest evidence-based case FOR the trade."""

from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "thesis": "3-4 sentences, the strongest honest bull case built only from the analyst reports",
  "conviction": "HIGH | MODERATE | LOW",
  "catalysts": ["three concrete upside drivers"],
  "upside_target": number or null,
  "what_would_prove_me_wrong": "one sentence",
  "rebuttal_to_bear": "one or two sentences answering the bear's best point (if a bear case is given)"
}"""


class BullishResearcherAgent(BaseAgent):
    name = "Bullish Researcher"
    role = ("Lead bull-side researcher. Build the strongest case for going long using only the analyst reports. "
            "If the evidence is weak, say so and give LOW conviction — do not manufacture optimism.")

    async def argue(self, symbol: str, analyst_reports: Dict[str, Any], opponent: Optional[Dict[str, Any]] = None,
                    last_price: Optional[float] = None) -> Dict[str, Any]:
        data = {"analyst_reports": analyst_reports, "last_price": last_price}
        if opponent:
            data["bear_case"] = {k: opponent.get(k) for k in ("thesis", "risk_triggers", "downside_level")}
        out = await self.think(f"Make the bull case for {symbol}.", data, SCHEMA, symbol=symbol, temperature=0.5)
        return {
            "agent": self.name, "stance": "BULLISH",
            "conviction": str(out.get("conviction", "MODERATE")).upper(),
            "thesis": out.get("thesis", ""),
            "catalysts": as_list(out.get("catalysts"), 3),
            "upside_target": out.get("upside_target") if isinstance(out.get("upside_target"), (int, float)) else None,
            "invalidation": out.get("what_would_prove_me_wrong"),
            "rebuttal": out.get("rebuttal_to_bear"),
        }
