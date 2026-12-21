"""
Market AI — Chief Risk Officer.
Hard limits are deterministic code (the engine is the source of truth);
LongCat writes the risk opinion and mandatory conditions.

Limits (override in .env):
    RISK_MIN_RR=1.5              minimum reward:risk to target_1
    RISK_MAX_STOP_PCT=6          maximum stop distance in %
    RISK_MAX_POSITION_PCT=15     maximum position size in % of portfolio
    RISK_MAX_TRADE_RISK_PCT=1.0  maximum loss at stop in % of portfolio
"""

import os
from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list

SCHEMA = """{
  "verdict": "one or two sentences",
  "mandatory_conditions": ["..."],
  "key_risk": "the single biggest risk"
}"""


class RiskManagementAgent(BaseAgent):
    name = "Risk Manager"
    role = ("Chief Risk Officer. Explain the risk verdict that the firm's hard limits produced and list the "
            "conditions the trade must respect. You cannot override the hard limits.")

    def __init__(self, llm, memory=None):
        super().__init__(llm, memory)
        self.min_rr = float(os.getenv("RISK_MIN_RR", "1.5"))
        self.max_stop_pct = float(os.getenv("RISK_MAX_STOP_PCT", "6"))
        self.max_position_pct = float(os.getenv("RISK_MAX_POSITION_PCT", "15"))
        self.max_trade_risk_pct = float(os.getenv("RISK_MAX_TRADE_RISK_PCT", "1.0"))

    def check(self, trade: Dict[str, Any], portfolio_value: float, allocation_pct: Optional[float] = None) -> Dict[str, Any]:
        action = trade.get("action")
        if action not in ("BUY", "SELL"):
            return {"approved": False, "status": "NO_TRADE", "max_approved_shares": 0,
                    "capital_allocated_inr": 0.0, "max_drawdown_risk_inr": 0.0, "risk_of_portfolio_pct": 0.0,
                    "risk_checks": {}, "summary": "Trader recommends HOLD — nothing to approve."}
        entry, stop, t1 = trade["entry_price"], trade["stop_loss"], trade["target_1"]
        risk_ps, reward_ps = abs(entry - stop), abs(t1 - entry)
        risk_pct = risk_ps / entry * 100
        rr = reward_ps / max(risk_ps, 0.01)
        base = allocation_pct if allocation_pct is not None else trade.get("suggested_allocation_pct")
        alloc = min(self.max_position_pct, base if base is not None else 0.0)
        shares = int(portfolio_value * alloc / 100 / entry)
        notes = []
        max_risk_inr = portfolio_value * self.max_trade_risk_pct / 100
        if shares * risk_ps > max_risk_inr and risk_ps > 0:
            shares = int(max_risk_inr / risk_ps)
            notes.append(f"size cut so loss at stop ≤ {self.max_trade_risk_pct}% of portfolio")
        checks = {
            "risk_reward_acceptable": rr >= self.min_rr,
            "stop_distance_prudent": risk_pct <= self.max_stop_pct,
            "position_size_within_limits": alloc <= self.max_position_pct,
            "non_zero_size": shares > 0,
        }
        approved = all(checks.values())
        total_risk = round(shares * risk_ps, 2)
        return {
            "approved": approved,
            "status": ("APPROVED_WITH_SIZE_CUT" if notes else "APPROVED") if approved else "REJECTED",
            "max_approved_shares": shares if approved else 0,
            "approved_allocation_pct": round(alloc, 2),
            "capital_allocated_inr": round(shares * entry, 2) if approved else 0.0,
            "max_drawdown_risk_inr": total_risk if approved else 0.0,
            "risk_of_portfolio_pct": round(total_risk / portfolio_value * 100, 2) if approved else 0.0,
            "measured": {"risk_pct": round(risk_pct, 2), "reward_risk": round(rr, 2)},
            "limits": {"min_rr": self.min_rr, "max_stop_pct": self.max_stop_pct,
                       "max_position_pct": self.max_position_pct, "max_trade_risk_pct": self.max_trade_risk_pct},
            "risk_checks": checks,
            "size_notes": notes,
            "summary": (
                f"{'Approved' if approved else 'Rejected'}: R:R 1:{rr:.2f} (min {self.min_rr}), stop {risk_pct:.2f}% "
                f"(max {self.max_stop_pct}%), {shares if approved else 0} shares, risk {total_risk if approved else 0:,.0f} (stock currency)."
            ),
        }

    async def evaluate_risk(self, symbol: str, trade_proposal: Dict[str, Any], portfolio_value: float = 1_000_000.0,
                            allocation_pct: Optional[float] = None) -> Dict[str, Any]:
        result = self.check(trade_proposal, portfolio_value, allocation_pct)
        if trade_proposal.get("action") in ("BUY", "SELL"):
            out = await self.think(
                f"Explain the risk decision for {symbol}.",
                {"trade": trade_proposal, "hard_limit_result": result, "portfolio_value": portfolio_value},
                SCHEMA, symbol=symbol, use_memory=False,
            )
            result["llm_assessment"] = out.get("verdict")
            result["mandatory_conditions"] = as_list(out.get("mandatory_conditions"))
            result["key_risk"] = out.get("key_risk")
        return {"agent": self.name, **result}
