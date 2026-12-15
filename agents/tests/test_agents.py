"""
Tests for the LongCat-powered trading firm (offline: fake LongCat + simulated data).
"""

import json

import httpx
import pytest

from agents.llm_provider import LLMClient, LLMUnavailableError, extract_json
from agents.tests import fake_longcat
from packages.market_data import intel
from packages.market_data.errors import MarketDataUnavailable


# ── LLM client ────────────────────────────────────────────────────────────
def test_extract_json_variants():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('<think>hmm</think> Sure: {"b": [1, 2]} done') == {"b": [1, 2]}
    assert extract_json('{"s": "brace } inside"}') == {"s": "brace } inside"}


@pytest.mark.anyio
async def test_no_key_raises(monkeypatch):
    monkeypatch.delenv("LONGCAT_API_KEY", raising=False)
    for k in ("OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(LLMUnavailableError):
        await LLMClient().generate("s", "u")


@pytest.mark.anyio
async def test_longcat_request_shape_and_model_fallback(monkeypatch):
    import agents.llm_provider as lp
    lp._RESOLVED_MODEL.clear()
    monkeypatch.setenv("LONGCAT_MODEL", "LongCat-2.5")
    monkeypatch.setenv("LONGCAT_MODEL_FALLBACKS", "LongCat-2.5-Preview")
    seen = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        seen.append((str(req.url), req.headers["authorization"], body["model"]))
        if body["model"] == "LongCat-2.5":
            return httpx.Response(400, json={"error": {"message": "model not found"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}], "usage": {}})

    client = LLMClient(transport=httpx.MockTransport(handler))
    assert await client.generate("sys", "hi") == "hello"
    assert seen[0][0] == "https://api.longcat.chat/openai/v1/chat/completions"
    assert seen[0][1].startswith("Bearer ")
    assert [s[2] for s in seen] == ["LongCat-2.5", "LongCat-2.5-Preview"]
    assert lp._RESOLVED_MODEL["longcat"] == "LongCat-2.5-Preview"
    lp._RESOLVED_MODEL.clear()


@pytest.mark.anyio
async def test_rate_limit_retry(monkeypatch):
    import agents.llm_provider as lp
    lp._RESOLVED_MODEL.clear()
    n = {"i": 0}

    def handler(req):
        n["i"] += 1
        if n["i"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    assert await LLMClient(transport=httpx.MockTransport(handler)).generate("s", "u") == "ok"
    assert n["i"] == 2


@pytest.mark.anyio
async def test_bad_key_is_reported():
    client = LLMClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": "bad key"})))
    with pytest.raises(LLMUnavailableError, match="rejected the API key"):
        await client.generate("s", "u")


# ── guardrails ────────────────────────────────────────────────────────────
def test_trader_guardrails_fix_impossible_levels():
    from agents.execution.trader_agent import apply_guardrails
    p = apply_guardrails({"action": "BUY", "entry_price": 100, "stop_loss": 105, "target_1": 90,
                          "target_2": 80, "suggested_allocation_pct": 50, "confidence": 2}, 100.0, 2.0)
    assert p["stop_loss"] == 97.0 and p["target_1"] == 106.0
    assert p["suggested_allocation_pct"] <= 15 and p["confidence"] <= 0.95
    assert p["guardrail_notes"]


def test_risk_limits_reject_bad_rr():
    from agents.execution.risk_manager import RiskManagementAgent
    rm = RiskManagementAgent(fake_longcat.fake_llm())
    res = rm.check({"action": "BUY", "entry_price": 100, "stop_loss": 95, "target_1": 101,
                    "suggested_allocation_pct": 10}, 1_000_000)
    assert res["approved"] is False and res["risk_checks"]["risk_reward_acceptable"] is False


def test_half_kelly():
    from agents.risk_mgmt.neutral_debator import half_kelly
    k = half_kelly(100, 97, 106, 0.55, 14)
    assert 0 < k["kelly_allocation_pct"] <= 15


# ── full firm ─────────────────────────────────────────────────────────────
@pytest.mark.anyio
async def test_full_firm_pipeline_records_memory():
    from agents.hermes_brain import HermesSupervisorBrain
    from agents.firm_brain import FirmMemory
    import tempfile, os

    mem = FirmMemory(os.path.join(tempfile.mkdtemp(), "m.json"))
    fake_longcat.CALLS.clear()
    hermes = HermesSupervisorBrain(llm=fake_longcat.fake_llm(), memory=mem)
    r = await hermes.execute_supervisory_workflow("INFY", conduct_web_research=False)

    assert r["data_mode"] == "SIMULATED_TEST_DATA"
    assert r["analyst_reports"]["fundamentals"]["rating"] == "BUY"
    assert r["analyst_reports"]["technicals"]["indicators"]["rsi_14"] is not None
    assert r["debate"]["bull_case"]["catalysts"] == ["a", "b", "c"]
    t = r["trade_proposal"]
    assert t["action"] == "BUY" and t["stop_loss"] < t["entry_price"] < t["target_1"]
    assert r["risk_evaluation"]["approved"] is True
    assert r["portfolio_decision"]["decision"] == "APPROVE"
    assert r["portfolio_decision"]["trade_executed"] is False  # analysis never trades by itself
    assert r["brain"]["llm_calls_this_run"] >= 12
    assert all(c["model"].startswith("LongCat") for c in fake_longcat.CALLS)
    assert mem.decisions("INFY")[0]["decision_id"] == r["decision_id"]
    assert len(hermes.roster) == 14


@pytest.mark.anyio
async def test_paper_execution_and_reflection(monkeypatch):
    from agents.hermes_brain import HermesSupervisorBrain
    from agents.firm_brain import FirmMemory
    from services.paper_trading.registry import reset_account
    import tempfile, os

    mem = FirmMemory(os.path.join(tempfile.mkdtemp(), "m.json"))
    reset_account("tester", 1_000_000)
    hermes = HermesSupervisorBrain(llm=fake_longcat.fake_llm(), memory=mem)
    r = await hermes.execute_supervisory_workflow("TCS", conduct_web_research=False, execute_paper=True, paper_user="tester")
    assert r["portfolio_decision"]["paper_execution"]["status"] == "FILLED"

    lessons = await hermes.reflector.review_due_decisions(min_age_days=0)
    assert lessons and lessons[0]["lesson"] == "Lesson learned."
    assert mem.decisions("TCS")[0]["reviewed"] is True


@pytest.mark.anyio
async def test_company_brain_house_view_and_ask():
    from agents.company_brain import CompanyBrain
    from agents.firm_brain import FirmMemory
    import tempfile, os

    brain = CompanyBrain(fake_longcat.fake_llm(), FirmMemory(os.path.join(tempfile.mkdtemp(), "m.json")))
    hv = await brain.house_view()
    assert hv["stance"] == "NEUTRAL"
    ans = await brain.ask("How is the market?")
    assert ans["response"] == "Here is the answer." and len(ans["suggested_followups"]) == 3
    assert brain.memory.stats()["chats"] == 1


@pytest.mark.anyio
async def test_fast_mode_switch_dropped_if_rejected():
    import agents.llm_provider as lp
    lp._RESOLVED_MODEL.clear(); lp._THINKING_SWITCH.clear()
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append("thinking" in body)
        if "thinking" in body:
            return httpx.Response(400, json={"error": "unknown parameter thinking"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    c = LLMClient(transport=httpx.MockTransport(handler))
    assert await c.generate("s", "u", deep=False) == "ok"
    assert seen == [True, False]
    assert await c.generate("s", "u", deep=False) == "ok"
    assert seen[-1] is False  # remembered
    lp._THINKING_SWITCH.clear(); lp._RESOLVED_MODEL.clear()


def test_parse_longcat_native_tool_call():
    from agents.hermes_agent import parse_native_tool_call
    a = parse_native_tool_call("ok<longcat_tool_call>quote\n<longcat_arg_key>symbol</longcat_arg_key>\n<longcat_arg_value>ICICIBANK\n</longcat_arg_value>\n</longcat_tool_call>")
    assert a["tool"] == "quote" and a["args"] == {"symbol": "ICICIBANK"}
