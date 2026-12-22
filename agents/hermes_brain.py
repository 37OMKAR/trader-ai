"""
Market AI — Hermes, the supervisor of the AI trading firm (every agent on LongCat 2.5).

Pipeline for one symbol:
  0. Data room     — live quote, 1y candles, fundamentals, news, macro, flows, breadth
  1. Analysts      — fundamentals, technicals, sentiment, news/macro      (parallel)
  2. Research      — bull vs bear debate (optional rebuttal round)
  3. Lead trader   — action + levels, then deterministic guardrails
  4. Risk committee— aggressive vs conservative, neutral arbiter with half-Kelly
  5. Risk limits   — hard checks in code, CRO explanation
  6. PM / CIO      — final call, optional paper execution at live price
  7. Hermes memo   — executive briefing
  8. Firm memory   — decision stored so the Reflector can grade it later
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, Optional

from agents import data_room as dr
from agents.analysts import (
    FundamentalsAnalystAgent,
    NewsMacroAnalystAgent,
    SentimentAnalystAgent,
    TechnicalAnalystAgent,
)
from agents.execution import PortfolioManagerAgent, RiskManagementAgent, TraderAgent
from agents.firm_brain import BaseAgent, FirmMemory, get_firm_memory
from agents.llm_provider import USAGE, LLMClient
from packages.market_data.universe import market_of
from agents.reflection import Reflector
from agents.reporting import write_report_tree
from agents.researchers import BearishResearcherAgent, BullishResearcherAgent
from agents.risk_mgmt import AggressiveRiskDebator, ConservativeRiskDebator, NeutralRiskArbiter
from agents.web_research import web_search
from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.factory import get_market_provider

logger = logging.getLogger("market_ai.hermes")


class _HermesWriter(BaseAgent):
    name = "Hermes (Chief Supervisor)"
    role = ("Chief Investment Supervisor. Write the executive briefing for the investment committee: what each "
            "team concluded, where they disagreed, the final decision and the safeguards. Plain, direct English.")


async def _all(*aws):
    """Like asyncio.gather, but if one agent fails the others are cancelled (no tokens spent on a dead run)."""
    tasks = [asyncio.ensure_future(a) for a in aws]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


class HermesSupervisorBrain:
    """Chief executive of the firm. Every agent shares one LongCat client and one memory."""

    def __init__(self, llm: Optional[LLMClient] = None, memory: Optional[FirmMemory] = None):
        self.llm = llm or LLMClient()
        self.memory = memory or get_firm_memory()
        m = self.memory
        self.fundamentals_agent = FundamentalsAnalystAgent(self.llm, m)
        self.technical_agent = TechnicalAnalystAgent(self.llm, m)
        self.sentiment_agent = SentimentAnalystAgent(self.llm, m)
        self.macro_agent = NewsMacroAnalystAgent(self.llm, m)
        self.bullish_researcher = BullishResearcherAgent(self.llm, m)
        self.bearish_researcher = BearishResearcherAgent(self.llm, m)
        self.trader = TraderAgent(self.llm, m)
        self.risk_manager = RiskManagementAgent(self.llm, m)
        self.aggressive_debator = AggressiveRiskDebator(self.llm, m)
        self.conservative_debator = ConservativeRiskDebator(self.llm, m)
        self.neutral_arbiter = NeutralRiskArbiter(self.llm, m)
        self.portfolio_manager = PortfolioManagerAgent(self.llm, m)
        self.reflector = Reflector(self.llm, m)
        self.writer = _HermesWriter(self.llm, m)
        self.debate_rounds = max(1, int(os.getenv("HERMES_DEBATE_ROUNDS", "1")))

    @property
    def roster(self):
        return [a.name for a in (
            self.fundamentals_agent, self.technical_agent, self.sentiment_agent, self.macro_agent,
            self.bullish_researcher, self.bearish_researcher, self.trader, self.aggressive_debator,
            self.conservative_debator, self.neutral_arbiter, self.risk_manager, self.portfolio_manager,
            self.reflector, self.writer)]

    async def _market_regime(self, market: str = "IN") -> Optional[Dict[str, Any]]:
        try:
            from services.regime_engine.trend_regime import compute_regime
            state = await compute_regime(get_market_provider(), market)
            return state.model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            logger.info("regime unavailable: %s", exc)
            return None

    async def execute_supervisory_workflow(
        self,
        symbol: str = "RELIANCE",
        portfolio_value: float = 1_000_000.0,
        conduct_web_research: bool = True,
        execute_paper: bool = False,
        paper_user: str = "public",
        on_event: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
    ) -> Dict[str, Any]:
        started = datetime.now(IST_TIMEZONE)
        if market_of(symbol) == "US" and paper_user == "public":
            paper_user = "public_us"  # separate USD paper account (never mix currencies)

        async def emit(stage: str, agent: str, message: str, data: Any = None, kind: str = "message") -> None:
            if on_event:
                try:
                    await on_event({"time": datetime.now(IST_TIMEZONE).isoformat(), "stage": stage, "agent": agent,
                                    "kind": kind, "message": message, "data": data})
                except Exception:  # noqa: BLE001 — a UI listener must never break the run
                    logger.debug("event listener failed", exc_info=True)

        async def run(stage: str, agent: str, coro, summarize):
            await emit(stage, agent, "thinking…", kind="thinking")
            result = await coro
            await emit(stage, agent, summarize(result), data=result)
            return result

        await emit("0. Data room", "Hermes", f"Collecting live data for {symbol.upper()} (price, 1y candles, fundamentals, news, macro, flows)…", kind="thinking")
        calls0, tok0 = USAGE.calls, USAGE.prompt_tokens + USAGE.completion_tokens
        room, regime = await _all(dr.build(symbol), self._market_regime(market_of(symbol)))
        sym = room["symbol"]
        quote = room["quote"]
        price = float(quote["last_price"])
        await emit("0. Data room", "Hermes",
                   f"{room['company_name']} live at {room.get('currency_symbol', '₹')}{price} ({quote.get('percent_change')}%). Market regime: "
                   f"{(regime or {}).get('regime', 'unknown')}. {len(room['news']) if isinstance(room.get('news'), list) else 0} headlines. "
                   f"Handing over to the analyst team.", data={"quote": quote, "regime": regime})

        web_intel = []
        if conduct_web_research:
            from agents.web_research import market_mood
            us = market_of(symbol) == "US"
            name = room["company_name"]
            news_hits, view_hits, mood = await _all(
                web_search(f"{name} {sym} {'stock' if us else 'share NSE'} news", limit=6, news=True),
                web_search(f"{name} {'stock' if us else 'share price'} target analyst view buy sell", limit=4),
                market_mood(market_of(symbol)),
            )
            web_intel = (news_hits or []) + (view_hits or [])
            if isinstance(room.get("news"), list):
                room["news"] = room["news"] + [
                    {"title": w["title"], "summary": w.get("snippet"), "publisher": w.get("source"), "url": w.get("url")}
                    for w in web_intel
                ]
            room["market_mood"] = mood
            await emit("0. Data room", "Web Researcher",
                       f"Decodo: {len(news_hits or [])} fresh news hits and {len(view_hits or [])} analyst views on {name}; "
                       f"{len(mood)} market-sentiment headlines for {'Wall Street' if us else 'Dalal Street'} today."
                       if (web_intel or mood) else "Decodo returned nothing this time; using Yahoo news only.")

        # 1. Analysts (parallel)
        st1 = "1. Analysts"
        fund, tech, sent, macro = await _all(
            run(st1, self.fundamentals_agent.name, self.fundamentals_agent.analyze(sym, room),
                lambda r: f"{r.get('rating')} — {r.get('summary')}"),
            run(st1, self.technical_agent.name, self.technical_agent.analyze(sym, room),
                lambda r: f"{r.get('trend')} — {r.get('summary')}"),
            run(st1, self.sentiment_agent.name, self.sentiment_agent.analyze(sym, room),
                lambda r: f"{r.get('sentiment_classification')} ({r.get('sentiment_score')}/100) — {r.get('summary')}"),
            run(st1, self.macro_agent.name, self.macro_agent.analyze(sym, room),
                lambda r: f"{r.get('macro_bias')} — {r.get('summary')}"),
        )
        reports = {"fundamentals": fund, "technicals": tech, "sentiment": sent, "macro": macro}
        from agents import brains
        if brains.chart_reader_on():
            from agents.analysts.chart_reader import ChartReader
            try:
                reports["chart"] = await run(st1, "Chart Reader", ChartReader(self.llm).analyze(sym, room),
                                             lambda r: f"{r.get('bias')} — {r.get('pattern', '')}. {r.get('summary')}")
            except Exception as exc:  # noqa: BLE001 — a vision failure must not stop the committee
                await emit(st1, "Chart Reader", f"could not read the chart: {exc}"[:200], kind="error")
        regime_name = (regime or {}).get("regime")

        # 2. Debate
        st2 = "2. Bull vs Bear debate"
        bull_say = lambda r: f"[{r.get('conviction')}] {r.get('thesis')}" + (f" Rebuttal: {r['rebuttal']}" if r.get("rebuttal") else "")
        bull, bear = await _all(
            run(st2, self.bullish_researcher.name, self.bullish_researcher.argue(sym, reports, last_price=price), bull_say),
            run(st2, self.bearish_researcher.name, self.bearish_researcher.argue(sym, reports, last_price=price), bull_say),
        )
        for _ in range(self.debate_rounds - 1):
            bull, bear = await _all(
                run(st2, self.bullish_researcher.name, self.bullish_researcher.argue(sym, reports, opponent=bear, last_price=price), bull_say),
                run(st2, self.bearish_researcher.name, self.bearish_researcher.argue(sym, reports, opponent=bull, last_price=price), bull_say),
            )

        # 3. Trader
        atr = (room.get("technicals") or {}).get("atr_14")
        trade = await run("3. Lead trader", self.trader.name,
                          self.trader.decide_trade(sym, price, reports, bull, bear, atr=atr, market_regime=regime_name),
                          lambda t: f"{t['action']} @ {room.get('currency_symbol', '₹')}{t['entry_price']} | stop {t.get('stop_loss')} | target {t.get('target_1')} | "
                                    f"confidence {t.get('confidence')} — {t.get('rationale')}")

        # 4. Risk committee
        vix = room["market"].get("india_vix")
        if trade["action"] in ("BUY", "SELL"):
            ctx = {"technicals": tech.get("indicators"), "macro": macro.get("summary"), "sentiment": sent.get("summary")}
            st4 = "4. Risk committee"
            say = lambda r: f"Size {r.get('recommended_allocation_pct')}% — {r.get('argument')}"
            agg, cons = await _all(
                run(st4, self.aggressive_debator.name, self.aggressive_debator.argue(sym, trade, regime_name, ctx), say),
                run(st4, self.conservative_debator.name, self.conservative_debator.argue(sym, trade, regime_name, ctx), say),
            )
            arbitration = await run(st4, self.neutral_arbiter.name,
                                    self.neutral_arbiter.arbitrate(sym, trade, agg, cons, india_vix=vix, win_prob=trade.get("confidence")),
                                    lambda r: f"Approved size {r.get('approved_allocation_pct')}% (half-Kelly engine "
                                              f"{(r.get('kelly_engine') or {}).get('kelly_allocation_pct')}%) — {r.get('consensus_summary')}")
            ta = trade.get("suggested_allocation_pct")
            # if the trader gave no size, the risk committee's size stands (as the guardrail note says)
            alloc = arbitration["approved_allocation_pct"] if ta is None else min(ta, arbitration["approved_allocation_pct"])
        else:
            agg = cons = {"argument": "No trade proposed (HOLD)."}
            arbitration = await self.neutral_arbiter.arbitrate(sym, trade, agg, cons, india_vix=vix)
            alloc = 0.0

        # 5. Hard risk limits
        risk_eval = await run("5. Risk limits", self.risk_manager.name,
                              self.risk_manager.evaluate_risk(sym, trade, portfolio_value, allocation_pct=alloc),
                              lambda r: f"{r.get('status')} — {r.get('summary')} {r.get('llm_assessment') or ''}")

        # 6. PM
        portfolio_state = {"cash": portfolio_value, "total_value": portfolio_value, "positions": []}
        if execute_paper:
            from services.paper_trading.registry import get_account
            acc = get_account(paper_user)
            portfolio_state = {"cash": acc.cash_balance, "total_value": acc.cash_balance,
                               "positions": list(acc.positions.values())}
        pm = await run("6. Portfolio manager", self.portfolio_manager.name, self.portfolio_manager.authorize_trade(
            sym, trade, risk_eval, portfolio_state,
            risk_committee={"aggressive": agg, "conservative": cons, "arbiter": arbitration},
            debate={"bull": bull.get("thesis"), "bear": bear.get("thesis")},
            execute_paper=execute_paper, paper_user=paper_user,
        ), lambda r: f"{r.get('decision')} — {r.get('executive_memo')}")

        # 7. Hermes memo
        await emit("7. Hermes briefing", self.writer.name, "thinking…", kind="thinking")
        memo = await self.writer.write(
            f"Write the executive briefing for {sym} with the sections [EXECUTIVE SUMMARY], [CORE CONVICTION], "
            f"[KEY DISAGREEMENTS], [RISK SAFEGUARDS], [FINAL VERDICT]. Under 350 words.",
            {"quote": quote, "regime": regime, "analysts": {k: v.get("summary") for k, v in reports.items()},
             "bull": bull, "bear": bear, "trade": trade, "risk_committee": arbitration,
             "risk": {k: risk_eval.get(k) for k in ("status", "summary", "mandatory_conditions")},
             "portfolio_manager": {k: pm.get(k) for k in ("decision", "executive_memo", "conditions")}},
            symbol=sym, max_tokens=3000,
        )

        await emit("7. Hermes briefing", self.writer.name, memo)

        # 8. Memory
        nifty_now = None
        for i in room["market"].get("indices") or []:
            if isinstance(i, dict) and i.get("symbol") == room.get("benchmark", "NIFTY 50"):
                nifty_now = i.get("current_value")
        decision_entry = await self.memory.record_decision({
            "symbol": sym, "action": trade["action"], "entry_price": trade["entry_price"],
            "stop_loss": trade.get("stop_loss"), "target_1": trade.get("target_1"),
            "confidence": trade.get("confidence"), "pm_decision": pm["decision"],
            "thesis": trade.get("rationale"), "nifty_at_decision": nifty_now, "benchmark_at_decision": nifty_now,
            "market": room.get("market_code", "IN"), "currency": room.get("currency", "INR"),
            "regime": regime_name, "data_mode": room["data_mode"], "target_2": trade.get("target_2"),
            # Each agent's directional view, so the independent Backtest Agency can score every agent.
            "views": {
                "Fundamentals Analyst": fund.get("rating"),
                "Technical Analyst": tech.get("trend"),
                "Sentiment Analyst": sent.get("sentiment_classification"),
                "News & Macro Analyst": macro.get("macro_bias"),
                "Bullish Researcher": bull.get("conviction"),
                "Bearish Researcher": bear.get("conviction"),
                "Lead Trader": trade["action"],
                "Neutral Risk Arbiter": arbitration.get("approved_allocation_pct"),
                "Portfolio Manager": pm.get("decision"),
            },
        })

        state = {
            "supervisor": "Hermes — powered by LongCat 2.5",
            "decision_id": decision_entry["decision_id"],
            "symbol": sym,
            "company_name": room["company_name"],
            "timestamp": datetime.now(IST_TIMEZONE).isoformat(),
            "data_mode": room["data_mode"],
            "data_provider": room["provider"],
            "quote": quote,
            "market_regime": regime,
            "past_reflections": self.memory.lessons(sym, 3),
            "web_research": web_intel,
            "news": room.get("news") if isinstance(room.get("news"), list) else [],
            "analyst_reports": reports,
            "debate": {"bull_case": bull, "bear_case": bear, "rounds": self.debate_rounds},
            "trade_proposal": trade,
            "risk_committee": {"aggressive": agg, "conservative": cons, "neutral_arbitration": arbitration},
            "risk_evaluation": risk_eval,
            "portfolio_decision": pm,
            "hermes_executive_briefing": memo,
            "brain": {
                "model": USAGE.last_model,
                "llm_calls_this_run": USAGE.calls - calls0,
                "tokens_this_run": USAGE.prompt_tokens + USAGE.completion_tokens - tok0,
                "seconds": round((datetime.now(IST_TIMEZONE) - started).total_seconds(), 1),
                "agents": self.roster,
            },
        }
        from agents import token_budget
        token_budget.record_committee(state["brain"]["tokens_this_run"])
        try:
            state["dossier_file_path"] = str(write_report_tree(state, sym))
        except OSError as exc:
            logger.warning("dossier write failed: %s", exc)
        return state
