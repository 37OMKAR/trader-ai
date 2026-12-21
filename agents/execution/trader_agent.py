"""
Market AI — Lead Trader (LongCat 2.5).
LongCat decides the action and levels from the analyst reports and the debate.
Deterministic guardrails then check the levels against live price and ATR so a
model mistake can never produce an impossible order.
"""

import os
from typing import Any, Dict, List, Optional

from agents.firm_brain import BaseAgent, clamp

SCHEMA = """{
  "action": "BUY | SELL | HOLD",
  "entry_price": number,
  "stop_loss": number,
  "target_1": number,
  "target_2": number,
  "suggested_allocation_pct": 0-15,
  "confidence": 0.0-1.0 (your probability that target_1 is hit before stop_loss),
  "time_horizon": "e.g. 2-4 weeks swing",
  "rationale": "3-4 sentences: why this action, why these levels, which side of the debate won"
}"""

MAX_ALLOC = float(os.getenv("RISK_MAX_POSITION_PCT", "15"))


def _levels_from_atr(action: str, price: float, atr: Optional[float]) -> Dict[str, float]:
    unit = atr if atr and atr > 0 else price * 0.02
    sign = 1 if action == "BUY" else -1
    return {
        "stop_loss": round(price - sign * 1.5 * unit, 2),
        "target_1": round(price + sign * 3.0 * unit, 2),
        "target_2": round(price + sign * 5.0 * unit, 2),
    }


def apply_guardrails(proposal: Dict[str, Any], last_price: float, atr: Optional[float]) -> Dict[str, Any]:
    """Validate/repair model levels. Returns proposal with `guardrail_notes`."""
    notes: List[str] = []
    action = str(proposal.get("action", "HOLD")).upper()
    if action not in ("BUY", "SELL", "HOLD"):
        notes.append(f"unknown action '{action}' -> HOLD")
        action = "HOLD"
    proposal["action"] = action
    entry = clamp(proposal.get("entry_price"), 0, 1e9, last_price)
    if not entry or abs(entry / last_price - 1) > 0.03:
        notes.append(f"entry {proposal.get('entry_price')} too far from live price {last_price}; set to live price")
        entry = last_price
    proposal["entry_price"] = round(entry, 2)
    try:
        conf = float(proposal.get("confidence"))
    except (TypeError, ValueError):
        conf = None
    if conf is None and action in ("BUY", "SELL"):
        # confidence drives Kelly sizing: never invent it
        notes.append("trader gave no usable confidence -> HOLD (no trade without a stated confidence)")
        action = proposal["action"] = "HOLD"
    proposal["confidence"] = round(max(0.05, min(0.95, conf)), 2) if conf is not None else None
    try:
        proposal["suggested_allocation_pct"] = round(max(0.0, min(MAX_ALLOC, float(proposal.get("suggested_allocation_pct")))), 2)
    except (TypeError, ValueError):
        proposal["suggested_allocation_pct"] = None
        notes.append("trader gave no allocation; size left to the risk committee and Kelly engine")
    if action == "HOLD":
        for k in ("stop_loss", "target_1", "target_2"):
            proposal[k] = proposal.get(k) if isinstance(proposal.get(k), (int, float)) else None
        proposal["suggested_allocation_pct"] = 0.0
        proposal["guardrail_notes"] = notes
        return proposal

    sign = 1 if action == "BUY" else -1
    stop, t1, t2 = (clamp(proposal.get(k), 0, 1e9, 0) for k in ("stop_loss", "target_1", "target_2"))
    defaults = _levels_from_atr(action, entry, atr)
    unit = atr if atr and atr > 0 else entry * 0.02
    stop_dist = (entry - stop) * sign
    if not stop or stop_dist <= 0:
        notes.append("stop-loss on the wrong side of entry; replaced with 1.5×ATR stop")
        stop = defaults["stop_loss"]
    elif stop_dist < 0.5 * unit:
        notes.append("stop tighter than 0.5×ATR (noise); widened to 1.5×ATR")
        stop = defaults["stop_loss"]
    elif stop_dist > 4 * unit or stop_dist / entry > 0.12:
        notes.append("stop wider than 4×ATR/12%; tightened to 1.5×ATR")
        stop = defaults["stop_loss"]
    if not t1 or (t1 - entry) * sign <= 0:
        notes.append("target_1 on the wrong side of entry; replaced with 3×ATR target")
        t1 = defaults["target_1"]
    if not t2 or (t2 - t1) * sign < 0:
        t2 = max(t1, defaults["target_2"]) if sign > 0 else min(t1, defaults["target_2"])
    proposal.update(stop_loss=round(stop, 2), target_1=round(t1, 2), target_2=round(t2, 2))
    risk = abs(entry - stop)
    proposal["risk_reward_ratio"] = f"1:{round(abs(t1 - entry) / max(risk, 0.01), 2)}"
    proposal["guardrail_notes"] = notes
    return proposal


class TraderAgent(BaseAgent):
    deep = True
    name = "Lead Trader"
    role = ("Head trader of a swing-trading desk. Weigh the four analyst reports and the bull/bear debate and "
            "decide BUY, SELL (bearish / exit) or HOLD. Levels must respect live price and ATR: stop-loss beyond "
            "normal noise (≈1-2.5×ATR), target_1 at least 1.5× the risk. "
            "Decide on expected value, not on certainty: evidence is always somewhat mixed. Position size is set "
            "by Kelly from your confidence and every trade has a hard stop, so a BUY at 0.50-0.60 confidence with "
            "target_1 >= 1.5× the risk is a small, positive-expectancy bet and is the right call when the trend "
            "and the bull case outweigh the bear case. Say SELL when the bear case clearly wins. Say HOLD only when "
            "neither side has an edge, the reward/risk is below 1.5, or a concrete event (results within days, "
            "fraud flag, broken trend) makes the levels meaningless. "
            "Your confidence must be a calibrated probability, not enthusiasm.")

    async def decide_trade(self, symbol: str, current_price: float, analyst_reports: Dict[str, Any],
                           bull_case: Dict[str, Any], bear_case: Dict[str, Any],
                           atr: Optional[float] = None, market_regime: Optional[str] = None) -> Dict[str, Any]:
        out = await self.think(
            f"Decide the trade for {symbol}. Live price {'$' if str(symbol).upper().endswith('.US') else '₹'}{current_price}. "
            f"ATR(14) {atr}. Market regime: {market_regime}.",
            {"analyst_reports": analyst_reports, "bull_case": bull_case, "bear_case": bear_case,
             "live_price": current_price, "atr_14": atr, "market_regime": market_regime},
            SCHEMA, symbol=symbol, temperature=0.2,
        )
        proposal = apply_guardrails(dict(out), current_price, atr)
        return {
            "agent": self.name, "symbol": symbol,
            "action": proposal["action"],
            "entry_price": proposal["entry_price"],
            "stop_loss": proposal.get("stop_loss"),
            "target_1": proposal.get("target_1"),
            "target_2": proposal.get("target_2"),
            "risk_reward_ratio": proposal.get("risk_reward_ratio"),
            "suggested_allocation_pct": proposal["suggested_allocation_pct"],
            "confidence": proposal["confidence"],
            "time_horizon": out.get("time_horizon"),
            "rationale": out.get("rationale", ""),
            "guardrail_notes": proposal["guardrail_notes"],
        }
