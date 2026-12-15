"""Market AI — Bearish Researcher (LongCat 2.5): stress-tests the idea and finds how it fails."""

from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list

SCHEMA = """{
  "thesis": "3-4 sentences, the strongest honest bear/risk case built only from the analyst reports",
  "conviction": "HIGH | MODERATE | LOW",
  "risk_triggers": ["three concrete things that would make the trade fail"],
  "downside_level": number or null,
  "what_would_prove_me_wrong": "one sentence",
  "rebuttal_to_bull": "one or two sentences answering the bull's best point (if a bull case is given)"
}"""


class BearishResearcherAgent(BaseAgent):
    name = "Bearish Researcher"
    role = ("Chief skeptic. Stress-test the idea: valuation risk, technical failure points, macro and flow "
            "headwinds, negative news. Use only the analyst reports. If the risks are minor, say so honestly.")

    async def argue(self, symbol: str, analyst_reports: Dict[str, Any], opponent: Optional[Dict[str, Any]] = None,
                    last_price: Optional[float] = None) -> Dict[str, Any]:
        data = {"analyst_reports": analyst_reports, "last_price": last_price}
        if opponent:
            data["bull_case"] = {k: opponent.get(k) for k in ("thesis", "catalysts", "upside_target")}
        out = await self.think(f"Make the bear case for {symbol}.", data, SCHEMA, symbol=symbol, temperature=0.5)
        return {
            "agent": self.name, "stance": "BEARISH",
            "conviction": str(out.get("conviction", "MODERATE")).upper(),
            "thesis": out.get("thesis", ""),
            "risk_triggers": as_list(out.get("risk_triggers"), 3),
            "downside_level": out.get("downside_level") if isinstance(out.get("downside_level"), (int, float)) else None,
            "invalidation": out.get("what_would_prove_me_wrong"),
            "rebuttal": out.get("rebuttal_to_bull"),
        }
