"""
Market AI — Neutral Risk Arbiter.
Half-Kelly sizing is computed in code from the trade's real reward:risk, the
trader's calibrated win probability and the live India VIX. LongCat then
weighs the two debators against that number and writes the committee verdict.
"""

from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list, clamp

SCHEMA = """{
  "approved_allocation_pct": 0-15,
  "consensus_summary": "2-3 sentences explaining the final size and why",
  "conditions": ["..."]
}"""


def half_kelly(entry: float, stop: float, target: float, win_prob: float, vix: Optional[float]) -> Dict[str, float]:
    risk = max(1e-6, abs(entry - stop) / entry)
    reward = max(1e-6, abs(target - entry) / entry)
    b = reward / risk
    p = clamp(win_prob, 0.05, 0.95, 0.5)
    kelly = max(0.0, (p * b - (1 - p)) / b)
    hk = min(15.0, kelly * 50.0)  # half-Kelly in %
    if vix is None:
        mult = 0.8
    else:
        mult = 1.0 if vix < 16 else (0.8 if vix < 22 else 0.6)
    return {"b_ratio": round(b, 2), "win_prob": round(p, 2), "kelly_fraction": round(kelly, 3),
            "half_kelly_pct": round(hk, 2), "vix_multiplier": mult, "kelly_allocation_pct": round(hk * mult, 2)}


class NeutralRiskArbiter(BaseAgent):
    deep = True
    name = "Neutral Risk Arbiter"
    role = ("Chair of the risk committee. Weigh the aggressive and conservative arguments against the half-Kelly "
            "number computed by the firm's engine. Your final size should normally sit at or below the Kelly "
            "number; explain any deviation.")

    async def arbitrate(self, symbol: str, trade_proposal: Dict[str, Any], aggressive_case: Dict[str, Any],
                        conservative_case: Dict[str, Any], india_vix: Optional[float] = None,
                        win_prob: Optional[float] = None) -> Dict[str, Any]:
        if trade_proposal.get("action") not in ("BUY", "SELL"):
            return {"agent": self.name, "verdict": "NO_TRADE", "approved_allocation_pct": 0.0,
                    "consensus_summary": "Trader recommends HOLD — no position to size."}
        k = half_kelly(trade_proposal["entry_price"], trade_proposal["stop_loss"], trade_proposal["target_1"],
                       win_prob if win_prob is not None else trade_proposal.get("confidence", 0.5), india_vix)
        out = await self.think(
            f"Set the final position size for {symbol}.",
            {"trade": trade_proposal, "aggressive": aggressive_case, "conservative": conservative_case,
             "kelly_engine": k, "india_vix": india_vix},
            SCHEMA, symbol=symbol, temperature=0.2,
        )
        notes = []
        try:
            alloc = max(0.0, min(15.0, float(out.get("approved_allocation_pct"))))
        except (TypeError, ValueError):
            alloc = k["kelly_allocation_pct"]
            notes.append(f"arbiter gave no size; used the Kelly engine's {alloc}%")
        # The arbiter may not exceed 1.25x the engine's Kelly size.
        cap = max(1.0, k["kelly_allocation_pct"] * 1.25)
        if alloc > cap:
            notes.append(f"arbiter size {alloc}% capped at 1.25x Kelly ({round(cap, 2)}%)")
            alloc = cap
        return {
            "agent": self.name,
            "verdict": "CONSENSUS_APPROVED" if alloc > 0 else "CONSENSUS_NO_SIZE",
            "approved_allocation_pct": round(alloc, 2),
            "kelly_fraction": k["kelly_fraction"],
            "kelly_engine": k,
            "vix_adjustment_factor": k["vix_multiplier"],
            "india_vix": india_vix,
            "consensus_summary": out.get("consensus_summary", ""),
            "conditions": as_list(out.get("conditions")),
            "notes": notes,
        }
