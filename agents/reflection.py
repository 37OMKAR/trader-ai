"""
Market AI — Post-trade Reflector (LongCat 2.5) — how the firm learns.

`review_due_decisions()` takes committee decisions that are a few days old,
measures what actually happened with live prices (raw return and alpha vs
NIFTY 50 since the decision), asks LongCat for a short lesson, and stores it in
the firm memory. Every agent reads those lessons before it thinks next time.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from agents.firm_brain import BaseAgent, FirmMemory, get_firm_memory
from agents.llm_provider import LLMClient
from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.factory import get_market_provider

logger = logging.getLogger("market_ai.agents.reflection")

SCHEMA = """{
  "call_correct": true | false,
  "lesson": "2-3 sentences: what held, what failed, one concrete rule for next time",
  "tags": ["short labels, e.g. 'macro-ignored', 'stop-too-tight'"]
}"""


class Reflector(BaseAgent):
    name = "Post-Trade Reflector"
    role = ("Trading performance auditor. Judge a past decision against what actually happened (raw return and "
            "alpha vs NIFTY 50). Be blunt and specific. One reusable lesson only.")

    def __init__(self, llm: LLMClient, memory: Optional[FirmMemory] = None):
        super().__init__(llm, memory)

    async def reflect_on_trade(self, symbol: str, initial_thesis: str, raw_return_pct: float,
                               alpha_vs_nifty_pct: float, exit_reason: str = "REVIEW",
                               action: str = "BUY", decision_id: Optional[str] = None) -> Dict[str, Any]:
        out = await self.think(
            f"Review the outcome of the firm's {action} call on {symbol}.",
            {"thesis": initial_thesis, "action": action, "exit_reason": exit_reason,
             "raw_return_pct": raw_return_pct, "alpha_vs_nifty_pct": alpha_vs_nifty_pct},
            SCHEMA, symbol=symbol, use_memory=False,
        )
        return await self.memory.add_lesson({
            "symbol": symbol.upper(), "trade_action": action, "decision_id": decision_id,
            "raw_return_pct": raw_return_pct, "alpha_vs_nifty_pct": alpha_vs_nifty_pct,
            "exit_reason": exit_reason, "call_correct": bool(out.get("call_correct")),
            "lesson": str(out.get("lesson", "")).strip(), "tags": out.get("tags", []),
        })

    async def review_due_decisions(self, min_age_days: float = 3.0, max_reviews: int = 10) -> List[Dict[str, Any]]:
        provider = get_market_provider()
        due = self.memory.unreviewed_decisions(min_age_days)[:max_reviews]
        if not due:
            return []
        nifty_now = (await provider.get_quote("NIFTY 50")).last_price
        out = []
        for d in due:
            try:
                q = await provider.get_quote(d["symbol"])
                entry = float(d["entry_price"])
                sign = 1 if d["action"] == "BUY" else -1
                raw = round(sign * (q.last_price / entry - 1) * 100, 2)
                nifty_then = d.get("nifty_at_decision")
                bench = round((nifty_now / float(nifty_then) - 1) * 100, 2) if nifty_then else 0.0
                alpha = round(raw - sign * bench, 2)
                stop, t1 = d.get("stop_loss"), d.get("target_1")
                if stop and ((sign > 0 and q.last_price <= stop) or (sign < 0 and q.last_price >= stop)):
                    reason = "STOP_LEVEL_BREACHED"
                elif t1 and ((sign > 0 and q.last_price >= t1) or (sign < 0 and q.last_price <= t1)):
                    reason = "TARGET_1_REACHED"
                else:
                    reason = "OPEN_REVIEW"
                lesson = await self.reflect_on_trade(d["symbol"], d.get("thesis", ""), raw, alpha, reason,
                                                     d["action"], d["decision_id"])
                await self.memory.mark_reviewed(d["decision_id"], {
                    "reviewed_at": datetime.now(IST_TIMEZONE).isoformat(), "price_at_review": q.last_price,
                    "raw_return_pct": raw, "alpha_vs_nifty_pct": alpha, "outcome": reason,
                    "lesson_id": lesson["lesson_id"],
                })
                out.append(lesson)
            except Exception as exc:  # noqa: BLE001 — one bad review must not stop the rest
                logger.warning("review of %s failed: %s", d.get("decision_id"), exc)
        return out

    @staticmethod
    def get_recent_reflections(symbol: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        return get_firm_memory().lessons(symbol, limit)
