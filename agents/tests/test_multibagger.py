"""Multibagger Agency: screen -> 10 lenses -> strategist, honest probability caps, picks recorded and graded."""

import pytest

from agents.multibagger.agency import CAP_OVER_100X, CAP_OVER_10X, honest_probabilities


def test_probability_caps():
    p = honest_probabilities({"loss_over_70pct": 10, "loss_0_to_70pct": 10, "gain_1x_to_3x": 10,
                              "gain_3x_to_10x": 10, "gain_10x_to_100x": 30, "gain_over_100x": 30})
    assert abs(sum(p.values()) - 100) < 0.5
    assert p["gain_over_100x"] <= CAP_OVER_100X
    assert p["gain_10x_to_100x"] + p["gain_over_100x"] <= CAP_OVER_10X + 0.1


@pytest.mark.anyio
async def test_full_scan(tmp_path, monkeypatch):
    import agents.multibagger.agency as ag
    from agents.tests import fake_longcat
    monkeypatch.setattr(ag, "DIR", tmp_path)
    events = []

    async def on_event(e):
        events.append(e)
    r = await ag.MultibaggerAgency(llm=fake_longcat.fake_llm()).run(["TCS", "INFY", "RELIANCE"], top_n=2, on_event=on_event)
    assert len(r["picks"]) == 2
    pick = r["picks"][0]
    assert len(pick["views"]) == 10
    d = pick["decision"]
    assert d["verdict"] == "STARTER_POSITION"
    assert d["outcome_probabilities_pct"]["gain_over_100x"] <= CAP_OVER_100X
    assert d["expected_multiple"] < 9  # code recomputes from capped odds, not the LLM's number
    assert len(ag.load_picks()) == 2
    assert any(e["agent"] == "Devil's Advocate (Wipeout Risk)" for e in events)


