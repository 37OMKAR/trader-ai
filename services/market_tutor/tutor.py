"""
Market AI — Dalal Street Market Tutor (LongCat 2.5).
"""

from typing import Any, Dict, List, Optional

from agents.firm_brain import BaseAgent, as_list
from agents.llm_provider import LLMClient

SCHEMA = """{
  "answer": "structured explanation in markdown, with a worked example in ₹ where useful",
  "key_takeaways": ["..."],
  "suggested_followups": ["three natural next questions"]
}"""


class MarketTutor(BaseAgent):
    name = "Market Tutor"
    role = ("Veteran Indian-markets educator. Explain NSE/BSE mechanics, F&O, option Greeks, India VIX, STT and "
            "charges, SEBI rules, risk management and systematic trading clearly. Use formulas and small worked "
            "examples. If a rule or number may have changed recently, say the learner should verify it on NSE/SEBI.")

    def __init__(self, llm: Optional[LLMClient] = None):
        super().__init__(llm or LLMClient())

    async def answer_question(self, question: str, chat_history: Optional[List[Dict[str, str]]] = None) -> Dict[str, Any]:
        out = await self.think(f"Learner's question: {question}", {"chat_history": (chat_history or [])[-8:]},
                               SCHEMA, use_memory=False, temperature=0.5, max_tokens=6000)
        return {
            "question": question,
            "response": out.get("answer", ""),
            "key_takeaways": as_list(out.get("key_takeaways")),
            "suggested_followups": as_list(out.get("suggested_followups"), 3),
        }
