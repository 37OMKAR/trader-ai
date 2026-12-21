import asyncio
import json

import httpx

from agents import llm_provider as L


def _client(handler, monkeypatch, tmp_path=None):
    monkeypatch.setenv("BRAINS_PATH", "/tmp/_no_brains_override.json")
    monkeypatch.setenv("LONGCAT_API_KEY", "k")
    monkeypatch.delenv("LONGCAT_API_KEY_2", raising=False)
    monkeypatch.setattr(L, "_budget_check", lambda: None)
    L._RESOLVED_MODEL.clear()
    L._FLASH_REJECTED.clear()
    return L.LLMClient(transport=httpx.MockTransport(handler))


def _ok(model):
    return httpx.Response(200, json={"choices": [{"message": {"content": f"hi from {model}"}, "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})


def test_fast_steps_use_flash_and_deep_steps_stay_on_25(monkeypatch):
    seen = []

    def h(req):
        m = json.loads(req.content)["model"]
        seen.append(m)
        return _ok(m)
    c = _client(h, monkeypatch)
    assert asyncio.run(c.generate("s", "u", agent="Fundamentals Analyst")) == "hi from LongCat-2.6-Flash-Preview"
    assert asyncio.run(c.generate("s", "u", agent="Lead Trader", deep=False)) == "hi from LongCat-2.5"
    assert L._RESOLVED_MODEL.get("longcat") in (None, "LongCat-2.5")


def test_flash_refused_falls_back_to_25_and_is_remembered(monkeypatch):
    seen = []

    def h(req):
        m = json.loads(req.content)["model"]
        seen.append(m)
        if m.startswith("LongCat-2.6"):
            return httpx.Response(400, json={"error": {"message": "model not found"}})
        return _ok(m)
    c = _client(h, monkeypatch)
    assert asyncio.run(c.generate("s", "u", agent="Technical Analyst")) == "hi from LongCat-2.5"
    assert L._FLASH_REJECTED.get("longcat") is True
    seen.clear()
    asyncio.run(c.generate("s", "u", agent="Technical Analyst"))
    assert seen == ["LongCat-2.5"]


def test_owner_can_move_an_agent_between_brains(tmp_path, monkeypatch):
    from agents import brains
    monkeypatch.setenv("BRAINS_PATH", str(tmp_path / "b.json"))
    assert brains.tier_for("Lead Trader") == "deep"
    assert brains.tier_for("Fundamentals Analyst") == "flash"
    assert brains.tier_for("Ten-Bagger Hunter") == "fast"          # multibagger lens
    assert brains.tier_for("Some New Agent", code_default_deep=False) == "fast"
    brains.set_tier("Lead Trader", "fast")
    assert brains.tier_for("Lead Trader") == "fast"
    brains.set_tier("Lead Trader", "deep")
    assert "Lead Trader" not in (tmp_path / "b.json").read_text()
