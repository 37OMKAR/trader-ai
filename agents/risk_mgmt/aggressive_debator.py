"""Market AI — Aggressive Risk Debator (LongCat 2.5): argues for sizing up when the edge is real."""

from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "recommended_allocation_pct": 0-20,
  "stop_loss_view": "keep | widen | tighten, with one-line reason",
  "argument": "2-3 sentences",
  "conditions": ["..."]
}"""


class AggressiveRiskDebator(BaseAgent):
    name = "Aggressive Risk Debator"
    role = ("Growth-focused member of the risk committee. Argue for a larger position when the setup, regime and "
            "evidence justify it. If the edge is weak, admit it and recommend a small size.")

    async def argue(self, symbol: str, trade_proposal: Dict[str, Any], market_regime: Optional[str] = None,
                    context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        out = await self.think(f"Argue the position size for {symbol} (aggressive view).",
                               {"trade": trade_proposal, "market_regime": market_regime, "context": context},
                               SCHEMA, symbol=symbol, temperature=0.5)
        return {"agent": self.name, "stance": "MAX_GROWTH",
                "recommended_allocation_pct": _opt_alloc(out.get("recommended_allocation_pct"), 20),
                "stop_loss_leeway": out.get("stop_loss_view"),
                "argument": out.get("argument", ""), "conditions": as_list(out.get("conditions"))}


def _opt_alloc(v, hi):
    """None when the model gave no usable number (shown as 'no view'), never a made-up default."""
    try:
        return round(max(0.0, min(hi, float(v))), 2)
    except (TypeError, ValueError):
        return None
