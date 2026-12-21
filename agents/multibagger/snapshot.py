"""
Market AI — Multibagger fundamentals snapshot (code, not LLM).

Pulls up to 4 years of real annual statements (income, balance sheet, cash flow) plus 1 year of daily prices
from Yahoo Finance, and computes every metric the agents reason over. The LLM never computes a number.

Design borrowed from the best open-source investor-agent work (virattt/ai-hedge-fund):
  * one shared, point-in-time snapshot that every persona reads
  * derived aggregates computed in code
  * data-layer errors fail loud (InsufficientData), never become a fake neutral view
  * a content hash so an unchanged snapshot never pays for a second LLM call
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
from typing import Any, Dict, List, Optional

from packages.market_data.universe import normalize_symbol, to_yahoo

logger = logging.getLogger("market_ai.multibagger.snapshot")

FINANCIAL_SECTORS = ("Financial Services", "Financial", "Banks", "Insurance")


class InsufficientData(Exception):
    pass


def _f(v) -> Optional[float]:
    try:
        x = float(v)
        return None if (x != x or math.isinf(x)) else x
    except (TypeError, ValueError):
        return None


def _row(df, *names) -> List[Optional[float]]:
    """Values of the first matching line item, newest year first. Empty list if none matches."""
    if df is None or getattr(df, "empty", True):
        return []
    for n in names:
        if n in df.index:
            return [_f(v) for v in df.loc[n].tolist()]
    return []


def _at(vals: List[Optional[float]], i: int) -> Optional[float]:
    return vals[i] if i < len(vals) else None


def _cagr(new: Optional[float], old: Optional[float], years: int) -> Optional[float]:
    if new is None or old is None or years <= 0 or old <= 0 or new <= 0:
        return None
    return round(((new / old) ** (1 / years) - 1) * 100, 1)


def _cagr_series(vals: List[Optional[float]]) -> Optional[float]:
    """CAGR from the oldest available year to the newest (newest first in vals)."""
    idx = [i for i, v in enumerate(vals) if v is not None]
    if not idx or idx[0] != 0 or idx[-1] == 0:
        return None
    k = idx[-1]
    return _cagr(vals[0], vals[k], k)


def _clean_frames(inc, bal, cf):
    """Drop all-empty year columns (yfinance often adds a blank 5th year) and align the balance sheet and
    cash flow to the income statement's fiscal years, newest first."""
    import pandas as pd

    def clean(df):
        if df is None or getattr(df, "empty", True):
            return None
        df = df.dropna(axis=1, how="all")
        return df[sorted(df.columns, reverse=True)] if not df.empty else None
    inc, bal, cf = clean(inc), clean(bal), clean(cf)
    if inc is None:
        return None, None, None
    cols = list(inc.columns)
    align = (lambda df: None if df is None else df.reindex(columns=cols)) if isinstance(inc, pd.DataFrame) else (lambda df: df)
    return inc, align(bal), align(cf)


def _split_factor(after_date, splits: Optional[Dict[Any, float]]) -> float:
    """Product of split/bonus ratios that happened after a statement date (to restate old share counts)."""
    if not splits:
        return 1.0
    import pandas as pd
    d0 = pd.Timestamp(after_date).tz_localize(None) if pd.Timestamp(after_date).tzinfo else pd.Timestamp(after_date)
    f = 1.0
    for d, r in splits.items():
        dt = pd.Timestamp(d).tz_localize(None) if pd.Timestamp(d).tzinfo else pd.Timestamp(d)
        if dt > d0 and r and r > 0:
            f *= float(r)
    return f


def _ratio(a: Optional[float], b: Optional[float], pct: bool = False, nd: int = 3) -> Optional[float]:
    if a is None or b is None or b == 0:
        return None
    r = a / b * (100 if pct else 1)
    return round(r, nd)


def _growth(new: Optional[float], old: Optional[float]) -> Optional[float]:
    if new is None or old is None or old == 0:
        return None
    return (new - old) / abs(old)


# ── forensic / quality scores (standard published formulas) ──────────────────────────────────────

def piotroski(y: Dict[str, List[Optional[float]]]) -> Dict[str, Any]:
    """Piotroski F-score (2000), 9 binary tests on the last two fiscal years. Tests without data are skipped
    and reported, never assumed to pass."""
    ni, cfo, ta = y["net_income"], y["cfo"], y["total_assets"]
    ltd, ca, cl = y["long_term_debt"], y["current_assets"], y["current_liabilities"]
    sh, gp, rev = y["shares"], y["gross_profit"], y["revenue"]
    tests = {}

    def t(name, cond):
        if cond is not None:
            tests[name] = bool(cond)
    roa0 = _ratio(_at(ni, 0), _at(ta, 1))
    roa1 = _ratio(_at(ni, 1), _at(ta, 2)) if len(ta) > 2 else None  # same beginning-of-year basis or skip
    t("positive_roa", None if roa0 is None else roa0 > 0)
    t("positive_cfo", None if _at(cfo, 0) is None else _at(cfo, 0) > 0)
    t("roa_improving", None if roa0 is None or roa1 is None else roa0 > roa1)
    t("cfo_exceeds_net_income", None if _at(cfo, 0) is None or _at(ni, 0) is None else _at(cfo, 0) > _at(ni, 0))
    lev0, lev1 = _ratio(_at(ltd, 0), _at(ta, 0)), _ratio(_at(ltd, 1), _at(ta, 1))
    t("leverage_falling", None if lev0 is None or lev1 is None else lev0 <= lev1)
    cr0, cr1 = _ratio(_at(ca, 0), _at(cl, 0)), _ratio(_at(ca, 1), _at(cl, 1))
    t("current_ratio_rising", None if cr0 is None or cr1 is None else cr0 > cr1)
    t("no_dilution", None if _at(sh, 0) is None or _at(sh, 1) is None else _at(sh, 0) <= _at(sh, 1) * 1.005)
    gm0, gm1 = _ratio(_at(gp, 0), _at(rev, 0)), _ratio(_at(gp, 1), _at(rev, 1))
    t("gross_margin_rising", None if gm0 is None or gm1 is None else gm0 > gm1)
    at0, at1 = _ratio(_at(rev, 0), _at(ta, 0)), _ratio(_at(rev, 1), _at(ta, 1))
    t("asset_turnover_rising", None if at0 is None or at1 is None else at0 > at1)
    return {"score": sum(tests.values()), "tests_available": len(tests), "tests": tests}


def beneish(y: Dict[str, List[Optional[float]]]) -> Dict[str, Any]:
    """Beneish M-score (1999, 8-variable). Above -1.78 suggests possible earnings manipulation.
    Returns None for the score if any required input is missing (no guessing)."""
    rev, rec, gp, ta = y["revenue"], y["receivables"], y["gross_profit"], y["total_assets"]
    ca, ppe, dep, sga = y["current_assets"], y["net_ppe"], y["depreciation"], y["sga"]
    ni, cfo, tl = y["net_income"], y["cfo"], y["total_liabilities"]
    need = [_at(v, i) for v in (rev, rec, gp, ta, ca, ppe, dep, sga, tl) for i in (0, 1)] + [_at(ni, 0), _at(cfo, 0)]
    if any(x is None for x in need) or any(_at(v, 1) == 0 for v in (rev, ta)):
        return {"m_score": None, "flag": None, "note": "not enough line items for Beneish"}
    try:
        dsri = (rec[0] / rev[0]) / (rec[1] / rev[1])
        gmi = ((rev[1] - (rev[1] - gp[1])) / rev[1]) / ((rev[0] - (rev[0] - gp[0])) / rev[0])
        aqi = (1 - (ca[0] + ppe[0]) / ta[0]) / (1 - (ca[1] + ppe[1]) / ta[1])
        sgi = rev[0] / rev[1]
        depi = (dep[1] / (dep[1] + ppe[1])) / (dep[0] / (dep[0] + ppe[0]))
        sgai = (sga[0] / rev[0]) / (sga[1] / rev[1])
        lvgi = (tl[0] / ta[0]) / (tl[1] / ta[1])
        tata = (ni[0] - cfo[0]) / ta[0]
    except ZeroDivisionError:
        return {"m_score": None, "flag": None, "note": "division by zero in Beneish inputs"}
    m = (-4.84 + 0.92 * dsri + 0.528 * gmi + 0.404 * aqi + 0.892 * sgi + 0.115 * depi
         - 0.172 * sgai + 4.679 * tata - 0.327 * lvgi)
    return {"m_score": round(m, 2), "flag": m > -1.78,
            "components": {k: round(v, 3) for k, v in dict(dsri=dsri, gmi=gmi, aqi=aqi, sgi=sgi, depi=depi,
                                                            sgai=sgai, lvgi=lvgi, tata=tata).items()}}


def altman_z(y: Dict[str, List[Optional[float]]], market_cap: Optional[float]) -> Optional[float]:
    """Altman Z (original manufacturing form). Informational only: Yartseva (2025) found it non-significant."""
    ta, ca, cl = _at(y["total_assets"], 0), _at(y["current_assets"], 0), _at(y["current_liabilities"], 0)
    re_, ebit, tl, rev = _at(y["retained_earnings"], 0), _at(y["ebit"], 0), _at(y["total_liabilities"], 0), _at(y["revenue"], 0)
    if None in (ta, ca, cl, re_, ebit, tl, rev, market_cap) or not ta or not tl:
        return None
    return round(1.2 * (ca - cl) / ta + 1.4 * re_ / ta + 3.3 * ebit / ta + 0.6 * market_cap / tl + 1.0 * rev / ta, 2)


def reverse_dcf(market_cap: Optional[float], cash_flow: Optional[float], net_debt: Optional[float],
                discount: float = 0.12, terminal_growth: float = 0.05, years: int = 10) -> Optional[float]:
    """Annual growth in cash flow over the next `years` that today's enterprise value implies
    (Damodaran / Mauboussin 'expectations investing'). Bisection; None if cash flow isn't positive."""
    if not market_cap or not cash_flow or cash_flow <= 0:
        return None
    ev = market_cap + (net_debt or 0)
    if ev <= 0:
        return None

    def value(g):
        v, cf = 0.0, cash_flow
        for t in range(1, years + 1):
            cf *= 1 + g
            v += cf / (1 + discount) ** t
        tv = cf * (1 + terminal_growth) / (discount - terminal_growth)
        return v + tv / (1 + discount) ** years
    lo, hi = -0.5, 1.5
    if value(hi) < ev:
        return round(hi * 100, 1)  # needs >150%/yr: report the bound
    if value(lo) > ev:
        return round(lo * 100, 1)
    for _ in range(80):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value(mid) < ev else (lo, mid)
    return round((lo + hi) / 2 * 100, 1)


def _share_change(vals: List[Optional[float]]) -> Optional[float]:
    idx = [i for i, v in enumerate(vals) if v]
    if not idx or idx[0] != 0 or idx[-1] == 0:
        return None
    return round((vals[0] / vals[idx[-1]] - 1) * 100, 1)


# ── snapshot ─────────────────────────────────────────────────────────────────────────────────────

CAPITAL_MARKET_INDUSTRIES = ("capital markets", "financial data", "stock exchange", "asset management")


def _money(v: Optional[float], ccy: str) -> Optional[str]:
    if v is None:
        return None
    if ccy == "INR":
        return f"₹{v / 1e7:,.0f} cr"
    return f"${v / 1e9:,.2f}B" if v >= 1e9 else f"${v / 1e6:,.0f}M"


def build_snapshot(symbol: str, info: Dict[str, Any], inc, bal, cf, closes: List[float],
                   highs: List[float], lows: List[float], volumes: List[float],
                   splits: Optional[Dict[Any, float]] = None, fx_to_inr: Optional[float] = None) -> Dict[str, Any]:
    """Size fields ending in _cr are in INR crore. For US (USD) stocks they are converted at the live USD/INR
    rate (fx_to_inr) so one set of size bands applies to both markets; display fields show the local currency."""
    """Pure function: statements + prices in, metrics out. Raises InsufficientData if the core is missing."""
    fin_ccy, px_ccy = info.get("financialCurrency"), info.get("currency")
    if fin_ccy and px_ccy and fin_ccy != px_ccy:
        raise InsufficientData(f"{symbol}: statements in {fin_ccy} but price in {px_ccy}; ratios would be wrong")
    inc, bal, cf = _clean_frames(inc, bal, cf)
    if inc is None:
        raise InsufficientData(f"{symbol}: no income statement")
    y = {
        "revenue": _row(inc, "Total Revenue", "Operating Revenue"),
        "gross_profit": _row(inc, "Gross Profit"),
        "ebitda": _row(inc, "EBITDA", "Normalized EBITDA"),
        "ebit": _row(inc, "EBIT", "Operating Income"),
        "net_income": _row(inc, "Net Income", "Net Income Common Stockholders"),
        "eps": _row(inc, "Diluted EPS", "Basic EPS"),
        "interest": _row(inc, "Interest Expense"),
        "depreciation": _row(inc, "Reconciled Depreciation", "Depreciation And Amortization In Income Statement"),
        "sga": _row(inc, "Selling General And Administration", "Selling And Marketing Expense"),
        "total_assets": _row(bal, "Total Assets"),
        "equity": _row(bal, "Stockholders Equity", "Common Stock Equity"),
        "total_debt": _row(bal, "Total Debt"),
        "long_term_debt": _row(bal, "Long Term Debt", "Long Term Debt And Capital Lease Obligation"),
        "cash": _row(bal, "Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"),
        "receivables": _row(bal, "Accounts Receivable", "Receivables"),
        "current_assets": _row(bal, "Current Assets"),
        "current_liabilities": _row(bal, "Current Liabilities"),
        "total_liabilities": _row(bal, "Total Liabilities Net Minority Interest"),
        "retained_earnings": _row(bal, "Retained Earnings"),
        "net_ppe": _row(bal, "Net PPE"),
        "shares": _row(bal, "Ordinary Shares Number", "Share Issued"),
        "cfo": _row(cf, "Operating Cash Flow"),
        "capex": _row(cf, "Capital Expenditure"),
        "fcf": _row(cf, "Free Cash Flow"),
    }
    if y["shares"]:  # restate older share counts for later bonus issues / splits (common in India)
        cols = list(bal.columns) if bal is not None else []
        y["shares"] = [None if v is None or i >= len(cols) else v * _split_factor(cols[i], splits)
                       for i, v in enumerate(y["shares"])]
    if not y["fcf"] and y["cfo"] and y["capex"]:
        y["fcf"] = [None if a is None or b is None else a + b for a, b in zip(y["cfo"], y["capex"])]
    years = len([v for v in y["revenue"] if v is not None])
    if not y["revenue"] or _at(y["revenue"], 0) is None or years < 2:
        raise InsufficientData(f"{symbol}: fewer than 2 years of revenue in the statements")
    if _at(y["total_assets"], 0) is None:
        raise InsufficientData(f"{symbol}: no balance sheet (total assets) in the statements")
    if _at(y["cfo"], 0) is None:
        raise InsufficientData(f"{symbol}: no cash-flow statement (operating cash flow)")
    if len(closes) < 120:
        raise InsufficientData(f"{symbol}: fewer than 120 days of prices")

    ccy = (info.get("financialCurrency") or info.get("currency") or ("USD" if symbol.upper().endswith(".US") else "INR")).upper()
    fx = 1.0 if ccy == "INR" else fx_to_inr
    if ccy not in ("INR", "USD"):
        raise InsufficientData(f"{symbol}: unsupported currency {ccy}")
    if ccy == "USD" and not fx:
        raise InsufficientData(f"{symbol}: no USD/INR rate to compare size with Indian bands")
    price = closes[-1]
    shares_now = _f(info.get("sharesOutstanding")) or _at(y["shares"], 0)
    mcap = _f(info.get("marketCap")) or (price * shares_now if shares_now else None)
    sector = info.get("sector")
    industry = (info.get("industry") or "").lower()
    financial = bool(sector and any(s.lower() in sector.lower() for s in FINANCIAL_SECTORS)) \
        and not any(k in industry for k in CAPITAL_MARKET_INDUSTRIES)
    rev0, ni0, eq0, ta0 = _at(y["revenue"], 0), _at(y["net_income"], 0), _at(y["equity"], 0), _at(y["total_assets"], 0)
    debt0, cash0 = _at(y["total_debt"], 0), _at(y["cash"], 0)  # None = unknown, never assumed zero
    net_debt = (debt0 - (cash0 or 0.0)) if debt0 is not None else None
    ebit0, ebitda0 = _at(y["ebit"], 0), _at(y["ebitda"], 0)
    fcf_vals = [v for v in y["fcf"] if v is not None]
    pairs = [(c, n_) for c, n_ in zip(y["cfo"], y["net_income"]) if c is not None and n_ is not None]
    cfo_sum = sum(c for c, _ in pairs) if pairs else None
    ni_sum = sum(n_ for _, n_ in pairs) if pairs else None
    cl0 = _at(y["current_liabilities"], 0)
    cap_employed = (ta0 - cl0) if (ta0 is not None and cl0 is not None) else None  # standard ROCE base
    roe_series = [_ratio(_at(y["net_income"], i), _at(y["equity"], i), pct=True, nd=1) for i in range(years)]
    roe_series = [r for r in roe_series if r is not None]
    margins = [_ratio(_at(y["ebitda"], i), _at(y["revenue"], i), pct=True, nd=1) for i in range(years)]
    margins = [m for m in margins if m is not None]
    asset_g = _growth(ta0, _at(y["total_assets"], 1))
    ebitda_g = _growth(ebitda0, _at(y["ebitda"], 1))
    hi12, lo12 = max(highs[-252:]), min(lows[-252:])
    rng = (price - lo12) / (hi12 - lo12) * 100 if hi12 > lo12 else None
    tv = [c * v for c, v in zip(closes[-60:], volumes[-60:]) if v]
    adtv_cr = round(sum(tv) / len(tv) * (fx or 1.0) / 1e7, 2) if tv else None
    fcf_for_dcf = (sum(fcf_vals[:3]) / len(fcf_vals[:3])) if fcf_vals else None

    snap = {
        "symbol": normalize_symbol(symbol),
        "company_name": info.get("longName") or info.get("shortName") or symbol,
        "sector": sector, "industry": info.get("industry"), "financial_company": financial,
        "business_summary": (info.get("longBusinessSummary") or "")[:600] or None,
        "years_of_statements": years,
        "fiscal_years": [str(c)[:10] for c in list(getattr(inc, "columns", []))[:years]],
        "price": round(price, 2),
        "currency": ccy, "fx_to_inr": fx if ccy != "INR" else None,
        "market_cap_cr": round(mcap * fx / 1e7, 0) if mcap else None,
        "revenue_cr": round(rev0 * fx / 1e7, 1) if rev0 else None,
        "market_cap_display": _money(mcap, ccy), "revenue_display": _money(rev0, ccy),
        # Value (Yartseva: FCF yield is the strongest multibagger predictor; B/M second)
        "fcf_yield_pct": _ratio(_at(y["fcf"], 0), mcap, pct=True, nd=2) if not financial else None,
        "fcf_yield_3y_avg_pct": _ratio(fcf_for_dcf, mcap, pct=True, nd=2) if (fcf_vals and not financial) else None,
        "book_to_market": _ratio(eq0, mcap, nd=3),
        "pe": _ratio(mcap, ni0, nd=1) if ni0 and ni0 > 0 else None,
        "ev_to_ebitda": _ratio(mcap + net_debt, ebitda0, nd=1) if (ebitda0 and ebitda0 > 0 and mcap and net_debt is not None) else None,
        # Enterprise-value reverse DCF on free cash flow only; a cash-burning company gets no 'fair price' signal.
        "implied_growth_reverse_dcf_pct": reverse_dcf(mcap, fcf_for_dcf, net_debt)
        if (not financial and fcf_for_dcf and fcf_for_dcf > 0 and net_debt is not None) else None,
        "reverse_dcf_basis": ("3y avg FCF, EV basis" if (fcf_for_dcf and fcf_for_dcf > 0) else "not computed: FCF not positive")
        if not financial else "not computed for lenders",
        # Quality / profitability
        "roe_pct_by_year": roe_series,
        "roa_pct": _ratio(ni0, ta0, pct=True, nd=1),
        "roce_pct": _ratio(ebit0, cap_employed, pct=True, nd=1) if (cap_employed and cap_employed > 0 and not financial) else None,
        "operating_profit_positive": (ebit0 > 0) if ebit0 is not None else None,
        "ebitda_margin_pct_by_year": margins,
        "debt_to_equity": _ratio(debt0, eq0, nd=2) if (eq0 and eq0 > 0 and debt0 is not None) else None,
        "negative_equity": bool(eq0 is not None and eq0 <= 0),
        "interest_cover": _ratio(ebit0, abs(_at(y["interest"], 0) or 0) or None, nd=1),
        # Growth (Yartseva: past growth is NOT a significant predictor; kept for SQGLP context)
        "revenue_cagr_pct": _cagr_series(y["revenue"]),
        "net_income_cagr_pct": _cagr_series(y["net_income"]),
        "eps_cagr_pct": _cagr_series(y["eps"]),
        "revenue_growth_last_year_pct": round(_growth(rev0, _at(y["revenue"], 1)) * 100, 1) if _growth(rev0, _at(y["revenue"], 1)) is not None else None,
        # Investment pattern (Yartseva: asset growth > EBITDA growth -> 4-11 pts lower next-year return)
        "asset_growth_pct": round(asset_g * 100, 1) if asset_g is not None else None,
        "ebitda_growth_pct": round(ebitda_g * 100, 1) if ebitda_g is not None else None,
        "assets_outgrowing_ebitda": (asset_g > ebitda_g) if (asset_g is not None and ebitda_g is not None) else None,
        # Earnings quality
        "cfo_to_net_income_all_years": _ratio(cfo_sum, ni_sum, nd=2) if ni_sum and ni_sum > 0 else None,
        "share_count_change_pct": _share_change(y["shares"]),
        "cash_conversion_years": len(pairs),
        "piotroski": piotroski(y),
        "beneish": beneish(y) if not financial else {"m_score": None, "flag": None, "note": "not meaningful for financials"},
        "altman_z": altman_z(y, mcap) if not financial else None,
        # Ownership ("unknown-ness" and skin in the game, SQGLP / Mayer)
        "insider_promoter_holding_pct": round(_f(info.get("heldPercentInsiders")) * 100, 1) if _f(info.get("heldPercentInsiders")) is not None else None,
        "institutional_holding_pct": round(_f(info.get("heldPercentInstitutions")) * 100, 1) if _f(info.get("heldPercentInstitutions")) is not None else None,
        "analyst_count": info.get("numberOfAnalystOpinions"),
        # Price behaviour (Yartseva: buy low in the 12-month range; 3/6-month momentum reverses)
        "position_in_12m_range_pct": round(rng, 1) if rng is not None else None,
        "return_3m_pct": round((price / closes[-min(63, len(closes))] - 1) * 100, 1),
        "return_6m_pct": round((price / closes[-min(126, len(closes))] - 1) * 100, 1),
        "return_12m_pct": round((price / closes[-min(252, len(closes))] - 1) * 100, 1),
        "avg_daily_traded_value_cr": adtv_cr,
        "avg_daily_traded_value_display": _money(sum(tv) / len(tv), ccy) if tv else None,
        "data_source": "Yahoo Finance annual statements + daily prices",
    }
    for k, v in snap.items():
        if isinstance(v, float) and (v != v or math.isinf(v)):
            raise InsufficientData(f"{symbol}: non-finite value in {k}")
    snap["content_hash"] = hashlib.sha256(json.dumps({k: v for k, v in snap.items() if k not in (
        "price", "position_in_12m_range_pct", "return_3m_pct", "return_6m_pct", "return_12m_pct",
        "avg_daily_traded_value_cr", "market_cap_cr", "avg_daily_traded_value_display", "market_cap_display",
        "fx_to_inr")}, sort_keys=True, default=str).encode()).hexdigest()[:20]
    return snap


_FX: Dict[str, Any] = {}


async def usd_inr() -> Optional[float]:
    """Live USD/INR (cached 1 hour)."""
    import time as _t
    if _FX.get("at") and _t.time() - _FX["at"] < 3600:
        return _FX["v"]
    import yfinance as yf

    def _get():
        return yf.Ticker("INR=X").fast_info.last_price
    try:
        v = float(await asyncio.to_thread(_get))
        if 50 < v < 200:
            _FX.update(v=v, at=_t.time())
            return v
    except Exception:  # noqa: BLE001
        pass
    return None


async def fetch_snapshot(symbol: str) -> Dict[str, Any]:
    """Live: one Yahoo call for info + statements + 1y daily prices. Raises InsufficientData."""
    import yfinance as yf
    tk = to_yahoo(symbol)

    def _load():
        t = yf.Ticker(tk)
        hist = t.history(period="1y", interval="1d", auto_adjust=True)
        try:
            sp = {d: float(r) for d, r in t.splits.items()} if t.splits is not None else {}
        except Exception:  # noqa: BLE001
            sp = {}
        return t.info or {}, t.income_stmt, t.balance_sheet, t.cashflow, hist, sp

    try:
        info, inc, bal, cf, hist, splits = await asyncio.to_thread(_load)
    except Exception as exc:  # noqa: BLE001
        raise InsufficientData(f"{symbol}: Yahoo request failed ({str(exc)[:120]})") from exc
    if hist is None or hist.empty:
        raise InsufficientData(f"{symbol}: no price history on Yahoo")
    hist = hist.dropna(subset=["Close", "High", "Low"])  # today's partial bar is often NaN
    fx = await usd_inr() if symbol.upper().endswith(".US") else None
    return build_snapshot(symbol, info, inc, bal, cf, hist["Close"].tolist(), hist["High"].tolist(),
                          hist["Low"].tolist(), hist["Volume"].tolist(), splits=splits, fx_to_inr=fx)
