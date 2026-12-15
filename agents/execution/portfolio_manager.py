"""
Market AI — Portfolio Manager / CIO (LongCat 2.5).
Gives the final go / no-go. Can only approve what the risk limits approved.
If asked, books the approved trade into the PAPER account at the live price.
"""

from datetime import datetime
from typing import Any, Dict, Optional

from agents.firm_brain import BaseAgent, as_list
from packages.market_calendar.calendar import IST_TIMEZONE

SCHEMA = """{
  "decision": "APPROVE | REJECT | DEFER",
  "memo": "3-5 sentences: the final call and why, referencing the debate and risk committee",
  "conditions": ["..."],
  "review_trigger": "what new information should make the firm revisit this decision"
}"""


class PortfolioManagerAgent(BaseAgent):
    deep = True
    name = "Portfolio Manager"
    role = ("Chief Investment Officer. Make the final call on the trade. You may reject or defer an approved trade "
            "if the debate or memory gives a good reason. You may NOT approve a trade the risk limits rejected.")

    async def authorize_trade(self, symbol: str, trader_proposal: Dict[str, Any], risk_evaluation: Dict[str, Any],
                              current_portfolio: Dict[str, Any], risk_committee: Optional[Dict[str, Any]] = None,
                              debate: Optional[Dict[str, Any]] = None, execute_paper: bool = False,
                              paper_user: str = "public") -> Dict[str, Any]:
        out = await self.think(
            f"Final decision on {symbol}.",
            {"trade": trader_proposal, "risk": risk_evaluation, "risk_committee": risk_committee,
             "debate": debate, "portfolio": current_portfolio},
            SCHEMA, symbol=symbol, temperature=0.2,
        )
        decision = str(out.get("decision", "DEFER")).upper()
        if not risk_evaluation.get("approved"):
            decision = "REJECT" if trader_proposal.get("action") in ("BUY", "SELL") else "NO_TRADE"
        result: Dict[str, Any] = {
            "agent": self.name,
            "decision": decision,
            "status": {"APPROVE": "APPROVED", "REJECT": "REJECTED", "DEFER": "DEFERRED"}.get(decision, decision),
            "trade_executed": False,
            "executive_memo": out.get("memo", ""),
            "conditions": as_list(out.get("conditions")),
            "review_trigger": out.get("review_trigger"),
        }
        if decision == "APPROVE":
            qty = int(risk_evaluation.get("max_approved_shares", 0))
            result["order_details"] = {
                "symbol": symbol, "action": trader_proposal["action"], "quantity": qty,
                "entry_price": trader_proposal["entry_price"], "stop_loss": trader_proposal["stop_loss"],
                "target_1": trader_proposal["target_1"], "target_2": trader_proposal["target_2"],
                "total_value_inr": round(qty * trader_proposal["entry_price"], 2),
            }
            if execute_paper:
                result["paper_execution"] = await self._execute_paper(symbol, trader_proposal, qty, paper_user)
                result["trade_executed"] = result["paper_execution"].get("status") == "FILLED"
        return result

    async def _execute_paper(self, symbol: str, trade: Dict[str, Any], qty: int, user: str) -> Dict[str, Any]:
        from packages.market_data.factory import get_market_provider
        from services.paper_trading.registry import get_account

        account = get_account(user)
        action = trade["action"]
        if action == "SELL":
            held = account.positions.get(symbol, {}).get("quantity", 0)
            if held <= 0:
                return {"status": "SKIPPED", "reason": "Bearish call recorded. Paper account is long-only and holds no position to sell."}
            qty = min(qty, held) or held
        try:
            quote = await get_market_provider().get_quote(symbol)
        except Exception as exc:  # noqa: BLE001
            return {"status": "SKIPPED", "reason": f"live price unavailable: {exc}"}
        res = account.place_order(symbol=symbol, action=action, quantity=qty, market_price=quote.last_price,
                                  stop_loss=trade.get("stop_loss"), target=trade.get("target_1"),
                                  source="committee", reason=f"Committee approved {action} (confidence {trade.get('confidence')})")
        res["executed_at"] = datetime.now(IST_TIMEZONE).isoformat()
        res["account_id"] = account.account_id
        return res
