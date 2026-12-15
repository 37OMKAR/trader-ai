"""Market AI — Conservative Risk Debator (LongCat 2.5): argues for capital preservation."""

from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "recommended_allocation_pct": 0-15,
  "stop_loss_view": "keep | widen | tighten, with one-line reason",
  "argument": "2-3 sentences",
  "conditions": ["..."]
}"""


class ConservativeRiskDebator(BaseAgent):
    name = "Conservative Risk Debator"
    role = ("Capital-preservation member of the risk committee. Argue for smaller size and strict stops when "
            "volatility, flows, valuation or news add tail risk. If risk is genuinely low, say so.")

    async def argue(self, symbol: str, trade_proposal: Dict[str, Any], market_regime: Optional[str] = None,
                    context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        out = await self.think(f"Argue the position size for {symbol} (conservative view).",
                               {"trade": trade_proposal, "market_regime": market_regime, "context": context},
                               SCHEMA, symbol=symbol, temperature=0.5)
        return {"agent": self.name, "stance": "CAPITAL_PRESERVATION",
                "recommended_allocation_pct": round(clamp(out.get("recommended_allocation_pct"), 0, 15, 5), 2),
                "stop_loss_leeway": out.get("stop_loss_view"),
                "argument": out.get("argument", ""), "conditions": as_list(out.get("conditions"))}
