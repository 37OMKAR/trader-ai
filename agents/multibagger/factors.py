"""
Market AI — deterministic multibagger factor models (code, fully transparent).

Every score lists its checks with the actual value, so a person can audit why a stock ranked where it did.

  * Yartseva model   — "The Alchemy of Multibagger Stocks" (Birmingham City Univ., CAFE WP 33, 2025),
                       464 US stocks that rose 10x+ in 2009-2024: FCF yield strongest, then book-to-market,
                       small size, profitability (ROA); assets growing faster than EBITDA hurts; stocks near their
                       12-month high do worse; 3/6-month momentum reverses; past earnings growth not significant.
  * SQGLP            — Motilal Oswal 19th Wealth Creation Study (2014): Size, Quality, Growth, Longevity, Price,
                       from 47 Indian stocks that rose 100x in 1994-2014 (typical start: ~Rs 250 cr market cap).
  * Forensic flags   — Piotroski F-score, Beneish M-score, cash conversion, dilution, leverage, liquidity.
  * Lens checklists  — per-analyst quantitative tests (the approach of virattt/ai-hedge-fund: code scores first,
                       the LLM reasons over the scores).
Thresholds are the published ones where they exist; the rest are stated plainly as house rules.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _check(name: str, value, passed: Optional[bool], points: float = 0.0, max_points: float = 0.0) -> Dict[str, Any]:
    """max_points = 0 means 'not applicable / no data': the check is excluded from the model's denominator."""
    return {"check": name, "value": value, "pass": passed, "points": points, "max": max_points}


MIN_COVERAGE = 0.7  # a model needs data for at least 70% of its points, or it gives no score


def _normalise(checks: List[Dict[str, Any]], full_max: float) -> Tuple[Optional[float], float]:
    """Score = points earned / points available x 100 over checks with data, but ONLY if those checks cover at
    least 70% of the model's full points; otherwise None. Prevents thin-data stocks from ranking on a few checks."""
    avail = sum(c["max"] for c in checks if c["max"] > 0)
    coverage = round(avail / full_max, 2) if full_max else 0.0
    if avail <= 0 or coverage < MIN_COVERAGE:
        return None, coverage
    return round(max(0.0, min(100.0, sum(c["points"] for c in checks) / avail * 100)), 1), coverage


def yartseva_score(s: Dict[str, Any]) -> Dict[str, Any]:
    """Factors and signs from Yartseva (2025). Point bands are HOUSE RULES that follow the paper's signs."""
    c: List[Dict[str, Any]] = []
    fin = s.get("financial_company")
    fy = s.get("fcf_yield_3y_avg_pct") if s.get("fcf_yield_3y_avg_pct") is not None else s.get("fcf_yield_pct")
    if fin or fy is None:
        c.append(_check("FCF yield % (strongest predictor)" + (" — n/a for lenders" if fin else " — no data"), fy, None))
    else:
        c.append(_check("FCF yield % (strongest predictor)", fy, fy > 0,
                        0 if fy <= 0 else 25 if fy >= 8 else 18 if fy >= 5 else 10 if fy >= 2 else 4, 25))
    bm, op = s.get("book_to_market"), s.get("operating_profit_positive")
    if bm is None:
        c.append(_check("Book-to-market — no data", None, None))
    else:
        # the paper attaches the >0.4 benefit to stocks with positive operating profit
        hi_ok = bm >= 0.4 and (op is True or fin)
        pts = 0 if bm <= 0 else (15 if bm >= 0.6 and hi_ok else 11 if hi_ok else 6 if bm >= 0.2 else 2)
        c.append(_check("Book-to-market (>0.4 rewarded only with positive operating profit)", bm, hi_ok, pts, 15))
    m = s.get("market_cap_cr")
    if m is None:
        c.append(_check("Market cap — no data", None, None))
    else:
        c.append(_check("Market cap, Rs cr or INR-equivalent (smaller better; bands are house rules)", m, m < 15_000,
                        15 if m < 2_000 else 12 if m < 5_000 else 8 if m < 15_000 else 4 if m < 50_000 else 0, 15))
    roa = s.get("roa_pct")
    if roa is None:
        c.append(_check("ROA — no data", None, None))
    elif fin:  # bank/NBFC ROA lives around 1-2%
        c.append(_check("ROA % (lender bands)", roa, roa > 0, 10 if roa >= 1.5 else 7 if roa >= 1.0 else 3 if roa > 0 else 0, 10))
    else:
        c.append(_check("ROA %", roa, roa > 0, 10 if roa >= 10 else 7 if roa >= 5 else 3 if roa > 0 else 0, 10))
    inv = s.get("assets_outgrowing_ebitda")
    if inv is None or fin:
        c.append(_check("Assets vs EBITDA growth — no data / n/a", inv, None))
    else:
        c.append(_check("Assets NOT growing faster than EBITDA (else 4-11 pts lower next-year return)", inv, not inv,
                        -8 if inv else 8, 8))
    rng = s.get("position_in_12m_range_pct")
    if rng is None:
        c.append(_check("12-month range position — no data", None, None))
    else:
        c.append(_check("Position in 12-month range % (lower = better entry)", rng, rng <= 50,
                        15 if rng <= 25 else 10 if rng <= 50 else 4 if rng <= 75 else 0, 15))
    r6, r3 = s.get("return_6m_pct"), s.get("return_3m_pct")
    if r6 is not None:
        c.append(_check("Prior 6-month fall of 20%+ (paper: buy after a considerable fall)", r6, r6 <= -20, 5 if r6 <= -20 else 0, 5))
    if r3 is not None:
        c.append(_check("No sharp 3-month run-up (3/6m momentum reverses)", r3, r3 < 30, 0 if r3 >= 30 else 4, 4))
    full = (15 + 15 + 10 + 15 + 5 + 4) + (0 if fin else 25 + 8)
    core_ok = (bm is not None) if fin else (fy is not None)  # the paper's strongest factor must be present
    score, cov = _normalise(c, full)
    if not core_ok:
        score = None
    return {"score": score, "coverage": cov, "checks": c,
            "source": "Yartseva (2025), CAFE Working Paper 33; point bands are house rules following the paper's signs. "
                      "Not modelled: interest-rate regime."}


def sqglp_score(s: Dict[str, Any]) -> Dict[str, Any]:
    """Motilal Oswal SQGLP. Growth is capped at 10 of 90 points because Yartseva found past growth
    not predictive; thresholds are house rules."""
    c = []
    m, ac, inst = s.get("market_cap_cr"), s.get("analyst_count"), s.get("institutional_holding_pct")
    parts, mx = 0.0, 0.0
    if m is not None:
        parts += 10 if m < 5_000 else 6 if m < 20_000 else 2 if m < 50_000 else 0
        mx += 10
    if ac is not None:
        parts += 5 if ac <= 5 else 0
        mx += 5
    if inst is not None:
        parts += 5 if inst < 25 else 0
        mx += 5
    c.append(_check("S: small and little-known (cap, analysts, institutions)",
                    {"cap_cr": m, "revenue_cr": s.get("revenue_cr"), "analysts": ac, "inst_pct": inst},
                    (parts >= mx / 2) if mx else None, parts, mx))
    roes = s.get("roe_pct_by_year") or []
    roe_avg = _avg(roes)
    q, qm = 0.0, 0.0
    if roe_avg is not None:
        q += 8 if roe_avg >= 20 else 5 if roe_avg >= 15 else 0
        qm += 8
    if s.get("roce_pct") is not None:
        q += 6 if s["roce_pct"] >= 20 else 3 if s["roce_pct"] >= 15 else 0
        qm += 6
    cc = s.get("cfo_to_net_income_all_years")
    if cc is not None:
        q += 6 if cc >= 0.8 else 2 if cc >= 0.5 else 0
        qm += 6
    mg = (s.get("ebitda_margin_pct_by_year") or [None])[0]
    if mg is not None:
        q += 5 if mg >= 15 else 0
        qm += 5
    c.append(_check("Q: ROE, ROCE, cash conversion, EBITDA margin (house rule >= 15%)",
                    {"roe_avg": round(roe_avg, 1) if roe_avg is not None else None, "roce": s.get("roce_pct"),
                     "cfo_to_ni": cc, "ebitda_margin": mg}, (q >= qm / 2) if qm else None, q, qm))
    rc, nc = s.get("revenue_cagr_pct"), s.get("net_income_cagr_pct")
    g, gm = 0.0, 0.0
    if rc is not None:
        g += 5 if rc >= 20 else 3 if rc >= 12 else 0
        gm += 5
    if nc is not None:
        g += 5 if nc >= 20 else 3 if nc >= 12 else 0
        gm += 5
    c.append(_check("G: revenue and profit CAGR (down-weighted: past growth not predictive per Yartseva)",
                    {"revenue_cagr": rc, "profit_cagr": nc}, (g >= gm / 2) if gm else None, g, gm))
    margins = s.get("ebitda_margin_pct_by_year") or []
    lg, lm = 0.0, 0.0
    if roes:
        lg += 10 if min(roes) >= 15 else 5 if min(roes) >= 10 else 0
        lm += 10
    if len(margins) >= 2:
        spread = max(margins) - min(margins)
        lg += 10 if spread <= 4 else 5 if spread <= 8 else 0
        lm += 10
    c.append(_check("L: consistency of ROE and margins across years",
                    {"min_roe": min(roes) if roes else None,
                     "margin_range": round(max(margins) - min(margins), 1) if len(margins) >= 2 else None},
                    (lg >= lm / 2) if lm else None, lg, lm))
    pe, ig = s.get("pe"), s.get("implied_growth_reverse_dcf_pct")
    peg = round(pe / nc, 2) if (pe and nc and nc > 0) else None
    pp, pm = 0.0, 0.0
    if peg is not None:
        pp += 10 if peg <= 1 else 6 if peg <= 1.5 else 2 if peg <= 2.5 else 0
        pm += 10
    if ig is not None and rc is not None:
        pp += 10 if ig <= rc * 0.7 else 5 if ig <= rc else 0
        pm += 10
    c.append(_check("P: PEG and growth the price already implies (reverse DCF)",
                    {"pe": pe, "peg": peg, "implied_growth_pct": ig}, (pp >= pm / 2) if pm else None, pp, pm))
    score, cov = _normalise(c, 20 + 25 + 10 + 20 + 20)
    return {"score": score, "coverage": cov, "checks": c,
            "source": "Motilal Oswal 19th Annual Wealth Creation Study (2014): 100x via SQGLP; thresholds are house rules"}


def forensic_flags(s: Dict[str, Any]) -> Dict[str, Any]:
    flags: List[Tuple[str, str]] = []  # (severity, text)
    if s.get("negative_equity"):
        flags.append(("veto", "Negative shareholders' equity"))
    b = (s.get("beneish") or {})
    if b.get("flag"):
        flags.append(("severe", f"Beneish M-score {b.get('m_score')} > -1.78: possible earnings manipulation"))
    cc = s.get("cfo_to_net_income_all_years")
    if cc is not None and cc < 0.5:
        flags.append(("severe", f"Profits not turning into cash: operating cash flow is {cc}x net income over the years"))
    elif cc is not None and cc < 0.8:
        flags.append(("watch", f"Weak cash conversion ({cc}x)"))
    pz = s.get("piotroski") or {}
    if pz.get("tests_available", 0) >= 6 and pz.get("score", 9) <= 3:
        flags.append(("severe", f"Piotroski F-score {pz['score']}/{pz['tests_available']}: weak and deteriorating fundamentals"))
    dil = s.get("share_count_change_pct")
    if dil is not None and dil > 15:
        flags.append(("severe", f"Share count up {dil}% (split/bonus-adjusted) over the statement period: dilution"))
    elif dil is not None and dil > 5:
        flags.append(("watch", f"Share count up {dil}% (split/bonus-adjusted)"))
    de = s.get("debt_to_equity")
    us = s.get("currency") == "USD"
    if de is None and not s.get("financial_company"):
        flags.append(("watch", "Debt not reported in the statements: leverage unknown"))
    if de is not None and not s.get("financial_company") and de > 1.5:
        flags.append(("severe", f"High leverage: debt/equity {de}"))
    ic = s.get("interest_cover")
    if ic is not None and not s.get("financial_company") and ic < 2:
        flags.append(("watch", f"Low interest cover {ic}x"))
    liq = s.get("avg_daily_traded_value_cr")
    shown = s.get("avg_daily_traded_value_display") or f"Rs {liq} cr"
    veto_at, watch_at = (2.0, 8.0) if us else (0.2, 1.0)   # US: ~$0.25M / ~$1M a day
    if liq is not None and liq < veto_at:
        flags.append(("veto", f"Illiquid: average daily traded value {shown}"))
    elif liq is not None and liq < watch_at:
        flags.append(("watch", f"Thin liquidity: {shown}/day"))
    if s.get("assets_outgrowing_ebitda"):
        flags.append(("watch", "Assets growing faster than EBITDA (capital-hungry growth)"))
    sev = sum(1 for f in flags if f[0] == "severe")
    return {"flags": [{"severity": a, "text": t} for a, t in flags], "severe": sev,
            "veto": any(f[0] == "veto" for f in flags), "penalty": 8 * sev}


def composite(s: Dict[str, Any]) -> Dict[str, Any]:
    """Weighted over the models that had data: Yartseva 45, SQGLP 40, Piotroski 15 (only with >= 6 of 9 tests).
    Piotroski also feeds a forensic flag at <= 3: disclosed double use."""
    y, q, fz = yartseva_score(s), sqglp_score(s), forensic_flags(s)
    pz = s.get("piotroski") or {}
    pio = (pz["score"] / pz["tests_available"] * 100) if pz.get("tests_available", 0) >= 6 else None
    parts = [(0.45, y["score"]), (0.40, q["score"]), (0.15, pio)]
    known = [(w, v) for w, v in parts if v is not None]
    if not known:
        score, insufficient = None, True
    else:
        wsum = sum(w for w, _ in known)
        score = round(max(0.0, min(100.0, sum(w * v for w, v in known) / wsum - fz["penalty"])), 1)
        insufficient = wsum < 0.6  # less than 60% of the model weight had data
    return {"score": score, "yartseva": y, "sqglp": q, "forensic": fz,
            "piotroski_pct": round(pio, 1) if pio is not None else None,
            "weights_with_data": round(sum(w for w, _ in known), 2),
            "insufficient": insufficient, "vetoed": fz["veto"]}


# Prior outcome odds by composite tier (5-10 year horizon). These are HOUSE PRIORS, not measured
# frequencies: they encode that most small-cap bets disappoint and 10x+ is rare. The Backtest Agency
# tracks every pick so these can be recalibrated with real outcomes.
PRIORS = [
    (75, {"loss_over_70pct": 12, "loss_0_to_70pct": 18, "gain_1x_to_3x": 37.7, "gain_3x_to_10x": 25.0, "gain_10x_to_100x": 7.0, "gain_over_100x": 0.3}),
    (60, {"loss_over_70pct": 15, "loss_0_to_70pct": 22, "gain_1x_to_3x": 37.0, "gain_3x_to_10x": 20.5, "gain_10x_to_100x": 5.3, "gain_over_100x": 0.2}),
    (45, {"loss_over_70pct": 20, "loss_0_to_70pct": 26, "gain_1x_to_3x": 35.0, "gain_3x_to_10x": 15.0, "gain_10x_to_100x": 3.9, "gain_over_100x": 0.1}),
    (0, {"loss_over_70pct": 28, "loss_0_to_70pct": 32, "gain_1x_to_3x": 29.0, "gain_3x_to_10x": 9.0, "gain_10x_to_100x": 1.95, "gain_over_100x": 0.05}),
]


def prior_for(score: float) -> Dict[str, float]:
    for floor, dist in PRIORS:
        if score >= floor:
            return dict(dist)
    return dict(PRIORS[-1][1])


def lens_checklist(key: str, s: Dict[str, Any]) -> Dict[str, Any]:
    """Quantitative tests for each analyst lens. Unknown data -> pass=None (not counted)."""
    roes = s.get("roe_pct_by_year") or []
    margins = s.get("ebitda_margin_pct_by_year") or []
    g = lambda k: s.get(k)  # noqa: E731
    pe, nc = g("pe"), g("net_income_cagr_pct")
    peg = round(pe / nc, 2) if (pe and nc and nc > 0) else None
    T = {
        "moat": [("ROE >= 15% every year", roes, bool(roes) and min(roes) >= 15 if roes else None),
                 ("Debt/equity < 0.5", g("debt_to_equity"), None if g("debt_to_equity") is None else g("debt_to_equity") < 0.5),
                 ("EBITDA margin >= 15% and stable (range <= 5 pts)", margins, (min(margins) >= 15 and max(margins) - min(margins) <= 5) if len(margins) >= 2 else None),
                 ("Cash conversion >= 0.9", g("cfo_to_net_income_all_years"), None if g("cfo_to_net_income_all_years") is None else g("cfo_to_net_income_all_years") >= 0.9),
                 ("No dilution", g("share_count_change_pct"), None if g("share_count_change_pct") is None else g("share_count_change_pct") <= 2),
                 ("Price implies growth <= past revenue growth", g("implied_growth_reverse_dcf_pct"), None if g("implied_growth_reverse_dcf_pct") is None or g("revenue_cagr_pct") is None else g("implied_growth_reverse_dcf_pct") <= g("revenue_cagr_pct"))],
        "quality": [("ROCE >= 20%", g("roce_pct"), None if g("roce_pct") is None else g("roce_pct") >= 20),
                    ("Margins not falling", margins, (margins[0] >= margins[-1]) if len(margins) >= 2 else None),
                    ("Revenue CAGR >= 12%", g("revenue_cagr_pct"), None if g("revenue_cagr_pct") is None else g("revenue_cagr_pct") >= 12),
                    ("Piotroski >= 6", (g("piotroski") or {}).get("score"), None if not (g("piotroski") or {}).get("tests_available") else g("piotroski")["score"] >= 6),
                    ("No meaningful dilution", g("share_count_change_pct"), None if g("share_count_change_pct") is None else g("share_count_change_pct") <= 5)],
        "tenbagger": [("PEG <= 1", peg, None if peg is None else peg <= 1),
                      ("Fast grower: profit CAGR 20-50%", nc, None if nc is None else 20 <= nc <= 50),
                      ("Debt/equity < 0.35", g("debt_to_equity"), None if g("debt_to_equity") is None else g("debt_to_equity") < 0.35),
                      ("Under-owned by institutions (< 40%)", g("institutional_holding_pct"), None if g("institutional_holding_pct") is None else g("institutional_holding_pct") < 40),
                      ("Small: market cap < Rs 20,000 cr", g("market_cap_cr"), None if g("market_cap_cr") is None else g("market_cap_cr") < 20_000)],
        "india": [(("Insider (founder) holding >= 15%" if g("currency") == "USD" else "Promoter/insider holding >= 50%"),
                   g("insider_promoter_holding_pct"), None if g("insider_promoter_holding_pct") is None else
                   g("insider_promoter_holding_pct") >= (15 if g("currency") == "USD" else 50)),
                  ("Market cap < Rs 15,000 cr", g("market_cap_cr"), None if g("market_cap_cr") is None else g("market_cap_cr") < 15_000),
                  ("Revenue CAGR >= 15%", g("revenue_cagr_pct"), None if g("revenue_cagr_pct") is None else g("revenue_cagr_pct") >= 15),
                  ("Average ROE >= 18%", round(_avg(roes), 1) if roes else None, None if not roes else _avg(roes) >= 18),
                  ("Few analysts (<= 5)", g("analyst_count"), None if g("analyst_count") is None else g("analyst_count") <= 5)],
        "first_principles": [("Revenue CAGR >= 25%", g("revenue_cagr_pct"), None if g("revenue_cagr_pct") is None else g("revenue_cagr_pct") >= 25),
                             ("Margins expanding with scale", margins, (margins[0] > margins[-1]) if len(margins) >= 2 else None),
                             ("Self-funding (positive FCF)", g("fcf_yield_pct"), None if g("fcf_yield_pct") is None else g("fcf_yield_pct") > 0),
                             ("Small vs opportunity: revenue < Rs 2,000 cr", g("revenue_cr"), None if g("revenue_cr") is None else g("revenue_cr") < 2_000)],
        "innovation": [("Last-year revenue growth >= 25%", g("revenue_growth_last_year_pct"), None if g("revenue_growth_last_year_pct") is None else g("revenue_growth_last_year_pct") >= 25),
                       ("Revenue CAGR >= 20%", g("revenue_cagr_pct"), None if g("revenue_cagr_pct") is None else g("revenue_cagr_pct") >= 20),
                       ("EBITDA margin rising", margins, (margins[0] > margins[-1]) if len(margins) >= 2 else None)],
        "valuation": [("FCF yield >= 4%", g("fcf_yield_3y_avg_pct"), None if g("fcf_yield_3y_avg_pct") is None else g("fcf_yield_3y_avg_pct") >= 4),
                      ("Implied growth (reverse DCF) <= 70% of past revenue CAGR", g("implied_growth_reverse_dcf_pct"), None if g("implied_growth_reverse_dcf_pct") is None or g("revenue_cagr_pct") is None else g("implied_growth_reverse_dcf_pct") <= 0.7 * g("revenue_cagr_pct")),
                      ("EV/EBITDA <= 15", g("ev_to_ebitda"), None if g("ev_to_ebitda") is None else g("ev_to_ebitda") <= 15),
                      ("P/E <= 30", pe, None if pe is None else pe <= 30)],
        "deep_value": [("Book-to-market >= 0.5", g("book_to_market"), None if g("book_to_market") is None else g("book_to_market") >= 0.5),
                       ("P/E <= 15", pe, None if pe is None else pe <= 15),
                       ("FCF yield >= 6%", g("fcf_yield_pct"), None if g("fcf_yield_pct") is None else g("fcf_yield_pct") >= 6),
                       ("Low in 12-month range (<= 35%)", g("position_in_12m_range_pct"), None if g("position_in_12m_range_pct") is None else g("position_in_12m_range_pct") <= 35)],
        "forensic": [("Beneish M-score <= -1.78", (g("beneish") or {}).get("m_score"), None if (g("beneish") or {}).get("flag") is None else not g("beneish")["flag"]),
                     ("Cash conversion >= 0.8", g("cfo_to_net_income_all_years"), None if g("cfo_to_net_income_all_years") is None else g("cfo_to_net_income_all_years") >= 0.8),
                     ("Piotroski >= 5", (g("piotroski") or {}).get("score"), None if not (g("piotroski") or {}).get("tests_available") else g("piotroski")["score"] >= 5),
                     ("Dilution <= 5%", g("share_count_change_pct"), None if g("share_count_change_pct") is None else g("share_count_change_pct") <= 5),
                     ("Altman Z >= 1.8 (informational)", g("altman_z"), None if g("altman_z") is None else g("altman_z") >= 1.8)],
        "momentum": [("12-month return > 0", g("return_12m_pct"), None if g("return_12m_pct") is None else g("return_12m_pct") > 0),
                     ("Near highs (>= 70% of 12m range)", g("position_in_12m_range_pct"), None if g("position_in_12m_range_pct") is None else g("position_in_12m_range_pct") >= 70),
                     ("Last-year revenue growth >= 20%", g("revenue_growth_last_year_pct"), None if g("revenue_growth_last_year_pct") is None else g("revenue_growth_last_year_pct") >= 20)],
        "cycle": [("Latest margin not far above its own average (no cyclical peak)", margins, (margins[0] <= _avg(margins) + 5) if len(margins) >= 2 else None),
                  ("Interest cover >= 4", g("interest_cover"), None if g("interest_cover") is None else g("interest_cover") >= 4),
                  ("EBITDA growing", g("ebitda_growth_pct"), None if g("ebitda_growth_pct") is None else g("ebitda_growth_pct") > 0)],
        "devil": [("Liquid (>= Rs 1 cr/day, or ~$1M/day for US)", g("avg_daily_traded_value_display"), None if g("avg_daily_traded_value_cr") is None else g("avg_daily_traded_value_cr") >= (8 if g("currency") == "USD" else 1)),
                  ("Not priced for perfection (implied growth < 25%)", g("implied_growth_reverse_dcf_pct"), None if g("implied_growth_reverse_dcf_pct") is None else g("implied_growth_reverse_dcf_pct") < 25),
                  ("Self-funding growth (FCF > 0)", g("fcf_yield_pct"), None if g("fcf_yield_pct") is None else g("fcf_yield_pct") > 0),
                  ("Not after a sharp run (6m < +40%)", g("return_6m_pct"), None if g("return_6m_pct") is None else g("return_6m_pct") < 40)],
    }
    rows = [{"check": n, "value": v, "pass": p} for n, v, p in T.get(key, [])]
    known = [r for r in rows if r["pass"] is not None]
    return {"passed": sum(1 for r in known if r["pass"]), "known": len(known), "total": len(rows),
            "score": round(sum(1 for r in known if r["pass"]) / len(known) * 100) if known else None, "checks": rows}
