"""A fake LongCat /v1/chat/completions server (httpx MockTransport) for offline tests."""

import json
import re

import httpx

CALLS = []


def _answer(system: str, user: str) -> dict:
    price_m = re.search(r"(?:price|Price) ₹(\d+(?:\.\d+)?)", user)
    p = float(price_m.group(1)) if price_m else 1000.0
    s = system
    if "Fundamentals Analyst" in s:
        return {"rating": "BUY", "confidence": 0.6, "valuation": "FAIR", "quality": "HIGH",
                "summary": "ROE and margins healthy.", "strengths": ["ROE"], "concerns": ["valuation"], "missing_data": []}
    if "Technical Analyst" in s:
        return {"trend": "BULLISH", "setup": "PULLBACK_IN_UPTREND", "confidence": 0.6,
                "support_levels": [p * 0.97, p * 0.94], "resistance_levels": [p * 1.04, p * 1.08],
                "summary": "Above 50-DMA.", "signals": ["RSI 55"]}
    if "Sentiment Analyst" in s:
        return {"sentiment_score": 62, "sentiment_classification": "BULLISH", "confidence": 0.5,
                "summary": "Mildly positive news.", "headline_reads": [], "contrarian_risk": "none"}
    if "News & Macro" in s:
        return {"macro_bias": "NEUTRAL", "confidence": 0.5, "summary": "Mixed macro.",
                "tailwinds": ["flows"], "headwinds": ["crude"], "sector_sensitivity": "low"}
    if "Bullish Researcher" in s:
        return {"thesis": "Bull thesis.", "conviction": "MODERATE", "catalysts": ["a", "b", "c"], "upside_target": p * 1.1}
    if "Bearish Researcher" in s:
        return {"thesis": "Bear thesis.", "conviction": "MODERATE", "risk_triggers": ["x", "y", "z"], "downside_level": p * 0.9}
    if "Lead Trader" in s:
        lp = re.search(r"Live price ₹(\d+(?:\.\d+)?)", user)
        lp = float(lp.group(1)) if lp else p
        return {"action": "BUY", "entry_price": lp, "stop_loss": round(lp * 0.97, 2), "target_1": round(lp * 1.06, 2),
                "target_2": round(lp * 1.1, 2), "suggested_allocation_pct": 10, "confidence": 0.58,
                "time_horizon": "2-4 weeks", "rationale": "Bull case stronger."}
    if "Aggressive Risk" in s:
        return {"recommended_allocation_pct": 14, "stop_loss_view": "keep", "argument": "Size up.", "conditions": []}
    if "Conservative Risk" in s:
        return {"recommended_allocation_pct": 5, "stop_loss_view": "tighten", "argument": "Size down.", "conditions": []}
    if "Neutral Risk Arbiter" in s:
        return {"approved_allocation_pct": 8, "consensus_summary": "8% compromise.", "conditions": []}
    if "Risk Manager" in s:
        return {"verdict": "Within limits.", "mandatory_conditions": ["honour stop"], "key_risk": "gap down"}
    if "Portfolio Manager" in s:
        return {"decision": "APPROVE", "memo": "Approved.", "conditions": [], "review_trigger": "results"}
    if "Post-Trade Reflector" in s:
        return {"call_correct": True, "lesson": "Lesson learned.", "tags": ["ok"]}
    if "Company Brain" in s:
        if "TASK:\nSet the firm" in user:
            return {"stance": "NEUTRAL", "summary": "Range-bound.", "favoured_sectors": ["IT"], "avoid_sectors": [],
                    "key_risks": ["crude"], "playbook": ["buy dips"]}
        return {"answer": "Here is the answer.", "key_points": ["k"], "data_used": ["market"], "suggested_followups": ["a", "b", "c"]}
    if "Market Tutor" in s:
        return {"answer": "A bull call spread is...", "key_takeaways": ["limited risk"], "suggested_followups": ["a", "b", "c"]}
    if "Corporate Research" in s:
        return {"executive_findings": ["f1"], "management_and_guidance": [], "identified_risk_factors": ["r1"],
                "research_grade": "HOLD", "synthesis": "Note."}
    if "Chief Multibagger Strategist" in s:
        return {"verdict": "STARTER_POSITION", "conviction": 0.4, "horizon_years": 7,
                "outcome_probabilities_pct": {"loss_over_70pct": 20, "loss_0_to_70pct": 20, "gain_1x_to_3x": 25,
                                              "gain_3x_to_10x": 15, "gain_10x_to_100x": 15, "gain_over_100x": 5},
                "expected_multiple": 9, "max_position_pct_of_risk_capital": 2, "thesis": "Long runway.",
                "agreement": "Growth is real.", "disagreement": "Valuation.", "milestones_to_watch": ["margins"],
                "kill_criteria": ["promoter pledging rises"], "honest_note": "Most such bets fail."}
    if "compound many-fold" in s:
        return {"verdict": "YES", "multibagger_score": 64, "thesis": "Strong growth runway.",
                "why_it_could_multiply": ["capacity expansion"], "what_must_go_right": ["execution"],
                "risks": ["valuation"], "kill_signals": ["margin collapse"], "figures_cited": ["FCF yield 6.5%"]}
    if "Strategy" in s or "quant strategy engineer" in s:
        return {"strategy_id": "RSI_DIP", "name": "RSI dip", "description": "Buy RSI dips", "timeframe": "1D",
                "entry_rules": {"logical_operator": "AND", "conditions": [{"feature": "rsi_14", "operator": "<", "threshold": 35}]},
                "exit_rules": None, "risk_management": {"stop_loss_pct": 3, "take_profit_pct": 6}}
    return None  # free text


def handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    CALLS.append(body)
    system = body["messages"][0]["content"]
    user = body["messages"][-1]["content"]
    if "You are a SUBAGENT" in system:
        content = json.dumps({"thought": "done", "final": "Subagent summary: TCS looks fine."})
    elif "You are Hermes, the chief agent" in system:
        if "TOOL RESULT for delegate_task" in user:
            content = json.dumps({"thought": "enough", "final": "Final answer from Hermes."})
        elif "TOOL RESULT for quote" in user:
            content = json.dumps({"thought": "parallel research", "tool": "delegate_task",
                                  "args": {"tasks": [{"goal": "check TCS news", "context": ""}, {"goal": "check TCS technicals"}]}})
        else:
            content = json.dumps({"thought": "get price", "tool": "quote", "args": {"symbol": "TCS"}})
    elif "Hermes (Chief Supervisor)" in system:
        content = "[EXECUTIVE SUMMARY] ok [FINAL VERDICT] ok"
    else:
        ans = _answer(system, user)
        content = "```json\n" + json.dumps(ans) + "\n```" if ans is not None else "plain text"
    return httpx.Response(200, json={
        "choices": [{"message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50},
    })


def fake_llm():
    from agents.llm_provider import LLMClient
    return LLMClient(transport=httpx.MockTransport(handler))
