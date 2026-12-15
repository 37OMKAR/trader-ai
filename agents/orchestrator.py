"""
Market AI — Trading-firm orchestrator (kept for the CLI and older imports).
Delegates to Hermes so there is exactly one pipeline, all on LongCat 2.5.
"""

from typing import Any, Dict, Optional

from agents.hermes_brain import HermesSupervisorBrain
from agents.llm_provider import LLMClient


class TradingFirmOrchestrator:
    def __init__(self, provider_name: Optional[str] = None):
        self.llm = LLMClient(provider=provider_name)
        self.hermes = HermesSupervisorBrain(llm=self.llm)

    async def run_analysis_pipeline(self, symbol: str, portfolio_state: Optional[Dict[str, Any]] = None,
                                    conduct_web_research: bool = False) -> Dict[str, Any]:
        value = (portfolio_state or {}).get("total_value", 1_000_000.0)
        return await self.hermes.execute_supervisory_workflow(symbol, portfolio_value=value,
                                                              conduct_web_research=conduct_web_research)
