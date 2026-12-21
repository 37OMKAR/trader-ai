"""Multibagger Agency v2: snapshot maths, factor models, forensic scores, abstention, odds rules, full run."""

import pandas as pd
import pytest

from agents.multibagger import factors
from agents.multibagger.agency import CAP_OVER_100X, CAP_OVER_10X, expected_multiple, honest_probabilities
from agents.multibagger.snapshot import InsufficientData, beneish, build_snapshot, piotroski, reverse_dcf

YEARS = pd.to_datetime(["2026-03-31", "2025-03-31", "2024-03-31", "2023-03-31"])
CR = 1e7  # Rs crore


def statements(rev=(1000, 800, 640, 512), ni=(150, 120, 96, 77), cfo=(170, 130, 100, 80), capex=(-40, -35, -30, -25),
               shares=(100e6, 100e6, 100e6, 100e6), equity=(800, 650, 530, 434), assets=(1100, 950, 800, 680),
               ebitda=(230, 184, 147, 118), debt=(50, 60, 70, 80)):
    inc = pd.DataFrame({d: {"Total Revenue": r * CR, "Gross Profit": r * 0.45 * CR, "EBITDA": e * CR,
                            "EBIT": e * 0.85 * CR, "Net Income": n * CR, "Diluted EPS": n * CR / s,
                            "Interest Expense": 5 * CR, "Reconciled Depreciation": e * 0.15 * CR,
                            "Selling General And Administration": r * 0.10 * CR}
                        for d, r, e, n, s in zip(YEARS, rev, ebitda, ni, shares)})
    bal = pd.DataFrame({d: {"Total Assets": a * CR, "Stockholders Equity": q * CR, "Total Debt": db * CR,
                            "Long Term Debt": db * CR, "Cash And Cash Equivalents": 60 * CR,
                            "Accounts Receivable": r * 0.15 * CR, "Current Assets": a * 0.5 * CR,
                            "Current Liabilities": a * 0.25 * CR, "Total Liabilities Net Minority Interest": (a - q) * CR,
                            "Retained Earnings": q * 0.7 * CR, "Net PPE": a * 0.4 * CR, "Ordinary Shares Number": s}
                        for d, a, q, db, r, s in zip(YEARS, assets, equity, debt, rev, shares)})
    cf = pd.DataFrame({d: {"Operating Cash Flow": c * CR, "Capital Expenditure": x * CR, "Free Cash Flow": (c + x) * CR}
                       for d, c, x in zip(YEARS, cfo, capex)})
    return inc, bal, cf


def prices(n=260, start=100.0, end=80.0):
    closes = [start + (end - start) * i / (n - 1) for i in range(n)]
    return closes, [c * 1.01 for c in closes], [c * 0.99 for c in closes], [500_000] * n


def snap(**kw):
    inc, bal, cf = statements(**{k: v for k, v in kw.items() if k != "info"})
    info = kw.get("info", {"marketCap": 2000 * CR, "sector": "Industrials", "longName": "Test Co",
                           "heldPercentInsiders": 0.62, "heldPercentInstitutions": 0.12, "numberOfAnalystOpinions": 2})
    c, h, l, v = prices()
    return build_snapshot("TEST", info, inc, bal, cf, c, h, l, v)


def test_snapshot_maths():
    s = snap()
    assert s["market_cap_cr"] == 2000
    assert s["revenue_cr"] == 1000
    assert s["revenue_cagr_pct"] == 25.0                      # 512 -> 1000 over 3 years
    assert s["fcf_yield_pct"] == round(130 / 2000 * 100, 2)   # (170-40)/2000
    assert s["book_to_market"] == 0.4
    assert s["roa_pct"] == round(150 / 1100 * 100, 1)
    assert s["cfo_to_net_income_all_years"] == round((170 + 130 + 100 + 80) / (150 + 120 + 96 + 77), 2)
    assert s["assets_outgrowing_ebitda"] is False              # assets +15.8% vs EBITDA +25%
    assert s["share_count_change_pct"] == 0.0
    assert s["position_in_12m_range_pct"] < 5                  # price at its 12-month low
    assert s["insider_promoter_holding_pct"] == 62.0
    assert s["piotroski"]["tests_available"] == 9


def test_insufficient_data_is_loud():
    inc, bal, cf = statements()
    c, h, l, v = prices(n=50)
    with pytest.raises(InsufficientData):
        build_snapshot("X", {"marketCap": 1e10}, inc, bal, cf, c, h, l, v)


def test_reverse_dcf_round_trip():
    # A business valued exactly at 0% growth: implied growth should come back ~0
    cf, d, tg = 100.0, 0.12, 0.05
    ev_zero = sum(cf / (1 + d) ** t for t in range(1, 11)) + cf * (1 + tg) / (d - tg) / (1 + d) ** 10
    assert abs(reverse_dcf(ev_zero, cf, 0)) < 0.2
    assert reverse_dcf(ev_zero * 3, cf, 0) > 10                # paying 3x needs real growth
    assert reverse_dcf(1000, -5, 0) is None                    # no positive cash flow -> no guess


def test_piotroski_and_beneish_on_clean_company():
    s = snap()
    assert s["piotroski"]["score"] >= 6
    b = s["beneish"]
    assert b["m_score"] is not None and b["flag"] is False


def test_beneish_flags_receivables_balloon():
    inc, bal, cf = statements(cfo=(20, 130, 100, 80))
    bal.loc["Accounts Receivable", YEARS[0]] = 600 * CR        # receivables 4x in a year, cash collapses
    c, h, l, v = prices()
    s = build_snapshot("BAD", {"marketCap": 2000 * CR}, inc, bal, cf, c, h, l, v)
    assert s["beneish"]["flag"] is True
    fz = factors.forensic_flags(s)
    assert fz["severe"] >= 1


def test_forensic_veto_negative_equity():
    s = snap(equity=(-50, 40, 60, 80))
    assert factors.composite(s)["vetoed"] is True


def test_factor_models_reward_cheap_small_cash_rich():
    cheap = factors.composite(snap())
    pricey = factors.composite(snap(info={"marketCap": 60000 * CR, "sector": "Industrials"}))
    assert cheap["score"] > pricey["score"]
    assert cheap["yartseva"]["score"] > pricey["yartseva"]["score"]
    for k in ("moat", "quality", "tenbagger", "india", "valuation", "deep_value", "forensic", "devil"):
        cl = factors.lens_checklist(k, snap())
        assert cl["total"] >= 3 and cl["known"] >= 2


def test_priors_sum_to_100():
    for _, d in factors.PRIORS:
        assert abs(sum(d.values()) - 100) < 0.01


def test_probability_caps():
    p = honest_probabilities({"loss_over_70pct": 10, "loss_0_to_70pct": 10, "gain_1x_to_3x": 10,
                              "gain_3x_to_10x": 10, "gain_10x_to_100x": 30, "gain_over_100x": 30})
    assert abs(sum(p.values()) - 100) < 0.05
    assert p["gain_over_100x"] <= CAP_OVER_100X + 1e-9
    assert p["gain_10x_to_100x"] + p["gain_over_100x"] <= CAP_OVER_10X + 1e-6
    with pytest.raises(ValueError):
        honest_probabilities({})
    assert expected_multiple(p) < 10


@pytest.mark.anyio
async def test_full_run_with_abstention(tmp_path, monkeypatch):
    import agents.multibagger.agency as ag
    from agents.tests import fake_longcat
    monkeypatch.setattr(ag, "DIR", tmp_path)

    async def fake_fetch(sym):
        if sym == "BROKEN":
            raise InsufficientData("BROKEN: no statements")
        return snap()
    monkeypatch.setattr(ag, "fetch_snapshot", fake_fetch)
    events = []

    async def on_event(e):
        events.append(e)
    llm = fake_longcat.fake_llm()
    r = await ag.MultibaggerAgency(llm=llm).run(["TCS", "INFY", "BROKEN"], top_n=1, on_event=on_event)
    assert r["funnel"]["snapshot_failed"] == 1 and "BROKEN" in r["data_failures"]
    pick = r["picks"][0]
    assert len(pick["views"]) == 12
    d = pick["decision"]
    assert d["outcome_probabilities_pct"]["gain_over_100x"] <= CAP_OVER_100X + 1e-9
    assert d["prior_probabilities_pct"] and d["strategist_probabilities_pct"]
    assert d["expected_multiple"] < 9            # recomputed from capped, blended odds
    assert len(ag.load_picks()) == 1
    assert any(e["agent"] == "Devil's Advocate (Wipeout Risk)" for e in events)
    # second run on identical data: every analyst comes from cache (no tokens)
    events.clear()
    await ag.MultibaggerAgency(llm=llm).run(["TCS"], top_n=1, on_event=on_event)
    assert sum("[cached, no tokens]" in e["message"] for e in events) == 12


@pytest.mark.anyio
async def test_failed_analysts_abstain_and_block_starter(tmp_path, monkeypatch):
    import agents.multibagger.agency as ag
    from agents.tests import fake_longcat
    monkeypatch.setattr(ag, "DIR", tmp_path)

    async def fake_fetch(sym):
        return snap()
    monkeypatch.setattr(ag, "fetch_snapshot", fake_fetch)
    calls = {"n": 0}

    async def flaky(self, *a, **k):
        calls["n"] += 1
        raise RuntimeError("LongCat down")
    monkeypatch.setattr(ag.LensAgent, "think", flaky)
    r = await ag.MultibaggerAgency(llm=fake_longcat.fake_llm()).run(["TCS"], top_n=1)
    d = r["picks"][0]["decision"]
    assert d["analysts_abstained"] == 12 and d["analysts_voting"] == 0
    assert d["verdict"] != "STARTER_POSITION"
    assert any("quorum" in o for o in d["overrides"])
    assert all(v.get("abstained") for v in r["picks"][0]["views"])


# ── regression tests for the independent audit's findings ──────────────────────────────────────

def test_blank_fifth_year_column_keeps_cagr():           # audit C1
    import numpy as np
    inc, bal, cf = statements()
    extra = pd.Timestamp("2022-03-31")
    for df in (inc, bal, cf):
        df[extra] = np.nan
    c, h, l, v = prices()
    s = build_snapshot("T", {"marketCap": 2000 * CR}, inc, bal, cf, c, h, l, v)
    assert s["revenue_cagr_pct"] == 25.0 and s["years_of_statements"] == 4
    assert s["share_count_change_pct"] == 0.0


def test_bonus_issue_is_not_dilution():                   # audit C2
    inc, bal, cf = statements(shares=(200e6, 100e6, 100e6, 100e6))
    c, h, l, v = prices()
    s = build_snapshot("T", {"marketCap": 2000 * CR}, inc, bal, cf, c, h, l, v,
                       splits={pd.Timestamp("2025-09-01"): 2.0})   # 1:1 bonus after FY25
    assert s["share_count_change_pct"] == 0.0
    assert s["piotroski"]["tests"]["no_dilution"] is True
    assert not any("dilution" in f["text"] for f in factors.forensic_flags(s)["flags"] if f["severity"] == "severe")


def test_missing_debt_is_unknown_not_zero():             # audit M1 / critic 4
    inc, bal, cf = statements()
    bal = bal.drop(index=["Total Debt"])
    c, h, l, v = prices()
    s = build_snapshot("T", {"marketCap": 2000 * CR}, inc, bal, cf, c, h, l, v)
    assert s["debt_to_equity"] is None and s["ev_to_ebitda"] is None and s["implied_growth_reverse_dcf_pct"] is None
    assert any("leverage unknown" in f["text"] for f in factors.forensic_flags(s)["flags"])
    assert factors.lens_checklist("moat", s)["checks"][1]["pass"] is None


def test_cash_burner_gets_no_reverse_dcf():              # audit M2
    s = snap(cfo=(10, 10, 10, 10), capex=(-80, -80, -80, -80))
    assert s["implied_growth_reverse_dcf_pct"] is None
    assert "not positive" in s["reverse_dcf_basis"]


def test_roce_uses_capital_employed():                    # audit M1
    s = snap()
    assert s["roce_pct"] == round(230 * 0.85 / (1100 - 1100 * 0.25) * 100, 1)


def test_currency_mismatch_is_loud():                     # audit m8
    inc, bal, cf = statements()
    c, h, l, v = prices()
    with pytest.raises(InsufficientData):
        build_snapshot("T", {"marketCap": 1e10, "financialCurrency": "USD", "currency": "INR"}, inc, bal, cf, c, h, l, v)


def test_nan_prices_never_leak():                         # critic 3
    inc, bal, cf = statements()
    c, h, l, v = prices()
    c[-1] = float("nan")
    with pytest.raises(InsufficientData):
        build_snapshot("T", {"marketCap": 2000 * CR}, inc, bal, cf, c, h, l, v)


def test_unknown_analyst_count_earns_nothing():           # audit m1 / critic 12
    s = snap(info={"marketCap": 2000 * CR, "sector": "Industrials"})
    S = factors.sqglp_score(s)["checks"][0]
    assert S["max"] == 10 and S["points"] == 10          # only market cap counted, no free points


def test_bank_roa_bands():                                # audit M9
    s = snap(info={"marketCap": 2000 * CR, "sector": "Financial Services", "industry": "Banks - Regional"})
    assert s["financial_company"] is True and s["fcf_yield_pct"] is None
    roa = [c for c in factors.yartseva_score(s)["checks"] if c["check"].startswith("ROA")][0]
    assert "lender" in roa["check"]
    exch = snap(info={"marketCap": 2000 * CR, "sector": "Financial Services", "industry": "Financial Data & Stock Exchanges"})
    assert exch["financial_company"] is False and exch["fcf_yield_pct"] is not None


def test_strict_odds_parsing():                           # audit M4
    assert honest_probabilities({"loss_over_70pct": "20%", "loss_0_to_70pct": "20%", "gain_1x_to_3x": "40%",
                                 "gain_3x_to_10x": "15%", "gain_10x_to_100x": "4%", "gain_over_100x": "1%"})
    with pytest.raises(ValueError):
        honest_probabilities({"loss_over_70pct": "30%", "gain_1x_to_3x": "70%", "gain_over_100x": 5})
    with pytest.raises(ValueError):
        honest_probabilities({k: 50 for k in ("loss_over_70pct", "loss_0_to_70pct", "gain_1x_to_3x",
                                              "gain_3x_to_10x", "gain_10x_to_100x", "gain_over_100x")})


def test_expected_multiples_are_sane():                   # audit M3 / critic 1
    from agents.multibagger.agency import expected_multiple as em
    vals = [em(d) for _, d in factors.PRIORS]
    assert 1.3 < vals[-1] < 2.0 and vals[0] < 4.0


@pytest.mark.anyio
async def test_malformed_analyst_output_abstains(tmp_path, monkeypatch):   # audit M5 / critic 11
    import agents.multibagger.agency as ag
    from agents.tests import fake_longcat
    monkeypatch.setattr(ag, "DIR", tmp_path)

    async def fake_fetch(sym):
        return snap()
    monkeypatch.setattr(ag, "fetch_snapshot", fake_fetch)

    async def junk(self, *a, **k):
        return {"verdict": "BULLISH!!", "thesis": "x"}
    monkeypatch.setattr(ag.LensAgent, "think", junk)
    r = await ag.MultibaggerAgency(llm=fake_longcat.fake_llm()).run(["T"], top_n=1)
    d = r["picks"][0]["decision"]
    assert d["analysts_voting"] == 0 and all("malformed" in v["abstain_reason"] for v in r["picks"][0]["views"])
    assert d["verdict"] != "STARTER_POSITION" and d["max_position_pct_of_risk_capital"] == 0.0


@pytest.mark.anyio
async def test_strategist_failure_gives_no_odds(tmp_path, monkeypatch):   # audit M6 / critic 1
    import agents.multibagger.agency as ag
    from agents.tests import fake_longcat
    monkeypatch.setattr(ag, "DIR", tmp_path)

    async def fake_fetch(sym):
        return snap()
    monkeypatch.setattr(ag, "fetch_snapshot", fake_fetch)

    async def bad(self, *a, **k):
        return {"verdict": "STARTER_POSITION", "outcome_probabilities_pct": {"gain_over_100x": 90}}
    monkeypatch.setattr(ag.Strategist, "think", bad)
    r = await ag.MultibaggerAgency(llm=fake_longcat.fake_llm()).run(["T"], top_n=1)
    d = r["picks"][0]["decision"]
    assert d["verdict"] == "WATCHLIST" and d["outcome_probabilities_pct"] is None and d["expected_multiple"] is None
    assert d["max_position_pct_of_risk_capital"] == 0.0 and d["conviction"] is None
    assert d["strategist_error"]


@pytest.mark.anyio
async def test_strategist_sees_all_twelve_analysts(tmp_path, monkeypatch):   # critic 2
    import agents.multibagger.agency as ag
    from agents.tests import fake_longcat
    monkeypatch.setattr(ag, "DIR", tmp_path)

    async def fake_fetch(sym):
        return snap()
    monkeypatch.setattr(ag, "fetch_snapshot", fake_fetch)
    seen = {}
    real = ag.Strategist.think

    async def spy(self, task, data, *a, **k):
        seen["n"] = len(data["analyst_views"])
        seen["strict"] = k.get("strict_data")
        return await real(self, task, data, *a, **k)
    monkeypatch.setattr(ag.Strategist, "think", spy)
    await ag.MultibaggerAgency(llm=fake_longcat.fake_llm()).run(["T"], top_n=1)
    assert seen == {"n": 12, "strict": True}


def test_thin_data_never_outranks_full_data():            # audit N1
    full = factors.composite(snap())
    inc, bal, cf = statements()
    c, h, l, v = prices()
    with pytest.raises(InsufficientData):                # income statement only -> rejected
        build_snapshot("T", {"marketCap": 2000 * CR}, inc, None, None, c, h, l, v)
    thin = dict(snap())                                  # strip most balance-sheet/cash metrics
    for k in ("fcf_yield_pct", "fcf_yield_3y_avg_pct", "book_to_market", "roa_pct", "assets_outgrowing_ebitda",
              "roce_pct", "cfo_to_net_income_all_years", "implied_growth_reverse_dcf_pct"):
        thin[k] = None
    t = factors.composite(thin)
    assert t["yartseva"]["score"] is None                # missing FCF yield: no Yartseva score
    assert t["insufficient"] or (t["score"] or 0) <= full["score"]


def test_us_snapshot_converts_size_and_flags_liquidity():
    inc, bal, cf = statements()
    c, h, l, v = prices()
    s = build_snapshot("TEST.US", {"marketCap": 500e6 * 1e7 / 1e7, "financialCurrency": "USD", "currency": "USD"},
                       inc, bal, cf, c, h, l, v, fx_to_inr=85.0)
    assert s["currency"] == "USD" and s["market_cap_display"].startswith("$")
    assert s["market_cap_cr"] == round(500e6 * 85 / 1e7, 0)        # compared with Indian bands in INR
    with pytest.raises(InsufficientData):                          # no FX -> refuse, never guess
        build_snapshot("TEST.US", {"marketCap": 5e8, "financialCurrency": "USD", "currency": "USD"},
                       inc, bal, cf, c, h, l, v)


@pytest.mark.anyio
async def test_us_universe_parser(monkeypatch, tmp_path):
    import httpx
    import agents.multibagger.universe as uni
    monkeypatch.setattr(uni, "US_CACHE", tmp_path / "u.json")
    tick = lambda i: "".join(chr(65 + (i // 26 ** k) % 26) for k in range(3))  # noqa: E731  AAA, BAA, ...
    rows = "".join(f'<tr>\n<td><a href="x">{tick(i)}</a></td>\n<td><a href="y">Company {i}</a></td></tr>' for i in range(400))
    html = f"<table>{rows}</table>"

    class C:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url):
            return httpx.Response(200, text=html, request=httpx.Request("GET", url))
    monkeypatch.setattr(httpx, "AsyncClient", C)
    stocks, src = await uni.fetch_us_universe()
    assert len(stocks) >= 300 and stocks[0]["symbol"] == "AAA.US" and "Wikipedia" in src
