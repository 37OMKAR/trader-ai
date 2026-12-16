"""API tests for the LongCat-powered endpoints (offline: fake LongCat + simulated data)."""

import pytest
from starlette.testclient import TestClient

from apps.api.app.main import app


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_brain_status(client):
    r = client.get("/api/v1/brain/status")
    assert r.status_code == 200
    body = r.json()
    assert body["brain"] == "LongCat 2.5"
    assert body["providers"][0]["name"] == "longcat"
    assert "memory" in body


def test_brain_ask_and_house_view(client):
    hv = client.post("/api/v1/brain/house-view")
    assert hv.status_code == 200 and hv.json()["stance"] == "NEUTRAL"
    r = client.post("/api/v1/brain/ask", json={"question": "What should I watch this week?", "symbol": "TCS"})
    assert r.status_code == 200
    assert r.json()["response"]
    mem = client.get("/api/v1/brain/memory").json()
    assert mem["house_view"]["stance"] == "NEUTRAL"


def test_agent_hub_full_run(client):
    r = client.get("/api/v1/agent-hub/deliberations/RELIANCE?research=false")
    assert r.status_code == 200
    d = r.json()
    assert d["supervisor"].startswith("Hermes")
    assert d["trade_proposal"]["action"] in ("BUY", "SELL", "HOLD")
    assert d["hermes_executive_briefing"]
    assert client.get("/api/v1/agent-hub/roster").json()["brain"] == "LongCat 2.5"


def test_tutor_uses_llm(client):
    r = client.post("/api/v1/tutor/ask", json={"question": "What is a bull call spread?"})
    assert r.status_code == 200
    assert "bull call spread" in r.json()["response"].lower()


def test_research_endpoint(client):
    r = client.get("/api/v1/research/deep-dive/INFY")
    assert r.status_code == 200
    assert r.json()["research_grade"] == "HOLD"


def test_nl_strategy_generator(client):
    r = client.post("/api/v1/strategies/generate-from-prompt", json={"prompt": "buy when RSI is oversold"})
    assert r.status_code == 200
    assert r.json()["entry_rules"]["conditions"][0]["feature"] == "rsi_14"


def test_llm_outage_returns_503(client, monkeypatch):
    import httpx
    from agents.llm_provider import LLMClient
    monkeypatch.setattr(LLMClient, "default_transport", httpx.MockTransport(lambda r: httpx.Response(401, json={})))
    r = client.post("/api/v1/brain/ask", json={"question": "x"})
    assert r.status_code == 503
    assert "LongCat brain unavailable" in r.json()["detail"]


def test_agent_hub_background_run_streams_discussion(client):
    import time
    r = client.post("/api/v1/agent-hub/runs/TCS?research=false")
    run_id = r.json()["run_id"]
    for _ in range(100):
        s = client.get(f"/api/v1/agent-hub/runs/{run_id}").json()
        if s["status"] != "RUNNING":
            break
        time.sleep(0.05)
    assert s["status"] == "DONE", s
    agents = {e["agent"] for e in s["events"]}
    assert {"Fundamentals Analyst", "Bullish Researcher", "Bearish Researcher", "Lead Trader", "Portfolio Manager"} <= agents
    assert s["result"]["trade_proposal"]["action"] in ("BUY", "SELL", "HOLD")


def test_sentinel_cycle(client):
    import time
    s = client.post("/api/v1/sentinel/config", json={"watchlist": ["TCS"], "market_hours_only": False}).json()
    assert s["config"]["watchlist"] == ["TCS"]
    client.post("/api/v1/sentinel/run-now")
    for _ in range(200):
        st = client.get("/api/v1/sentinel/status").json()
        if st["runs"] and st["activity"] == "idle":
            break
        time.sleep(0.05)
    assert st["runs"][0]["symbol"] == "TCS"
    assert any(e["agent"] == "Lead Trader" for e in st["log"])


def test_hermes_agent_loop_with_subagents(client):
    import time
    run_id = client.post("/api/v1/hermes/chat", json={"message": "How is TCS doing?"}).json()["run_id"]
    for _ in range(200):
        r = client.get(f"/api/v1/hermes/runs/{run_id}").json()
        if r["status"] != "RUNNING":
            break
        time.sleep(0.05)
    assert r["status"] == "DONE", r
    assert r["answer"] == "Final answer from Hermes."
    agents = {e["agent"] for e in r["events"]}
    assert {"Hermes", "Subagent 1", "Subagent 2"} <= agents
    assert client.post("/api/v1/hermes/agent/technicals/TCS").json()["trend"] == "BULLISH"


def test_autopilot_switch(client):
    r = client.post("/api/v1/sentinel/autopilot", json={"on": True, "watchlist": ["TCS", "INFY"]})
    assert r.status_code == 200
    cfg = r.json()["config"]
    assert cfg["enabled"] and cfg["auto_paper_trade"] and cfg["watchlist"] == ["TCS", "INFY"]
    r = client.post("/api/v1/sentinel/autopilot", json={"on": False})
    assert not r.json()["config"]["auto_paper_trade"]


def test_backtest_agency_endpoints(client):
    import time
    assert client.post("/api/v1/backtest-agency/run").status_code == 200
    for _ in range(50):
        if not client.get("/api/v1/backtest-agency/status").json()["running"]:
            break
        time.sleep(0.2)
    r = client.get("/api/v1/backtest-agency/latest")
    assert r.status_code == 200, client.get("/api/v1/backtest-agency/status").json()
    assert "paper_fund" in r.json()
    name = client.get("/api/v1/backtest-agency/reports").json()[0]
    assert client.get(f"/api/v1/backtest-agency/reports/{name}").text.startswith("# Independent Backtest Report")


def test_api_scan(client, monkeypatch):
    import time
    import agents.multibagger.agency as ag
    from agents.tests.test_multibagger import snap

    async def fake_fetch(sym):
        return snap()
    monkeypatch.setattr(ag, "fetch_snapshot", fake_fetch)
    r = client.post("/api/v1/multibagger/scan", json={"symbols": ["TCS", "INFY"], "top_n": 1})
    assert r.status_code == 200, r.text
    rid = r.json()["run_id"]
    for _ in range(100):
        st = client.get(f"/api/v1/multibagger/runs/{rid}").json()
        if st["status"] != "RUNNING":
            break
        time.sleep(0.1)
    assert st["status"] == "DONE", st
    latest = client.get("/api/v1/multibagger/latest").json()
    assert len(latest["picks"]) == 1 and len(latest["picks"][0]["views"]) == 12
    assert len(client.get("/api/v1/multibagger/universe").json()["lenses"]) == 12
