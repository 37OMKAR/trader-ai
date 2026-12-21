"""
Market AI — market regime from real trend evidence (India or US).

Replaces a one-day %-change rule with the standard trend/risk definitions:
  * benchmark vs its 200-day and 50-day moving averages (primary trend, golden/death cross)
  * drawdown from the 52-week high (-20% = bear-market convention)
  * 20-day return
  * volatility index level (India VIX / CBOE VIX), with market-specific bands
  * breadth across tracked stocks; institutional flows (India only)
'probability' carries the share of bullish evidence (0-1), NOT a forecast probability; 'confidence' is the share
of signals that had data. Drivers list every number used.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.universe import MARKETS
from packages.shared_types.market_types import MarketRegime, MarketRegimeState

VIX_BANDS = {"IN": (13.0, 17.0, 22.0), "US": (15.0, 20.0, 28.0)}  # calm / normal / stressed thresholds


def _sma(xs: List[float], n: int) -> Optional[float]:
    return sum(xs[-n:]) / n if len(xs) >= n else None


def classify(market: str, closes: List[float], vix: Optional[float], adr: Optional[float],
             inst_net_cr: Optional[float] = None) -> MarketRegimeState:
    m = MARKETS[market]
    drivers, risks, sigs = [], [], {}
    px = closes[-1]
    s200, s50 = _sma(closes, 200), _sma(closes, 50)
    hi = max(closes[-252:])
    dd = (px / hi - 1) * 100
    r20 = (px / closes[-21] - 1) * 100 if len(closes) > 21 else None
    if s200:
        sigs["above_200dma"] = 1.0 if px > s200 else -1.0
        (drivers if px > s200 else risks).append(f"{m['benchmark']} {px:,.0f} is {'above' if px > s200 else 'below'} its 200-day average {s200:,.0f}")
    if s50 and s200:
        sigs["golden_cross"] = 1.0 if s50 > s200 else -1.0
        (drivers if s50 > s200 else risks).append(f"50-day average {'above' if s50 > s200 else 'below'} the 200-day ({s50:,.0f} vs {s200:,.0f})")
    sigs["drawdown"] = 0.5 if dd > -5 else 0.0 if dd > -10 else -0.5 if dd > -20 else -1.0
    (drivers if dd > -5 else risks).append(f"{dd:.1f}% from the 52-week high")
    if r20 is not None:
        sigs["return_20d"] = max(-1.0, min(1.0, r20 / 5))
        (drivers if r20 >= 0 else risks).append(f"20-day return {r20:+.1f}%")
    if vix is not None:
        calm, normal, stress = VIX_BANDS[market]
        sigs["volatility"] = 1.0 if vix < calm else 0.3 if vix < normal else -0.5 if vix < stress else -1.0
        (drivers if vix < normal else risks).append(f"{m['vix']} {vix:.1f} ({'calm' if vix < calm else 'normal' if vix < normal else 'stressed' if vix < stress else 'panic'})")
    if adr is not None:
        sigs["breadth"] = 0.5 if adr >= 1.3 else -0.5 if adr <= 0.77 else 0.0
        (drivers if adr >= 1 else risks).append(f"Advance/decline ratio {adr:.2f} across tracked stocks")
    if inst_net_cr is not None:
        sigs["institutional_flows"] = 0.5 if inst_net_cr > 500 else -0.5 if inst_net_cr < -500 else 0.0
        (drivers if inst_net_cr >= 0 else risks).append(f"FII+DII net {inst_net_cr:+,.0f} cr")
    total = 7 if market == "IN" else 6
    bull_share = (sum(sigs.values()) / len(sigs) + 1) / 2 if sigs else 0.5
    calm, normal, stress = VIX_BANDS[market]
    if vix is not None and vix >= stress:
        regime = MarketRegime.HIGH_VOLATILITY
    elif dd <= -20 and s200 and px < s200:
        regime = MarketRegime.BEAR
    elif s200 and s50 and px > s200 and s50 > s200 and dd > -10:
        regime = MarketRegime.BULL
    elif s200 and s50 and (px > s200) != (s50 > s200):
        regime = MarketRegime.TRANSITION
    elif bull_share < 0.35:
        regime = MarketRegime.BEAR
    else:
        regime = MarketRegime.RANGE
    drivers.append(f"Evidence score {bull_share:.2f} (share of bullish signals, not a forecast)")
    return MarketRegimeState(regime=regime, probability=round(bull_share, 2),
                             confidence=round(len(sigs) / total, 2), drivers=drivers, risks=risks,
                             updated_at=datetime.now(IST_TIMEZONE))


async def compute_regime(provider, market: str = "IN") -> MarketRegimeState:
    market = market.upper()
    m = MARKETS[market]
    bars = await provider.get_history(m["benchmark"], "1D", limit=300)
    closes = [b.close for b in bars]
    if len(closes) < 60:
        raise MarketDataUnavailable(f"not enough {m['benchmark']} history for a regime")
    vix = adr = inst = None
    try:
        idx = await provider.get_index_quotes(market)
        v = next((i for i in idx if i.symbol == m["vix"]), None)
        vix = v.current_value if v else None
    except MarketDataUnavailable:
        pass
    try:
        adr = (await provider.get_market_breadth(market)).advance_decline_ratio
    except MarketDataUnavailable:
        pass
    if market == "IN":
        try:
            inst = (await provider.get_fii_dii_activity()).total_institutional_net
        except MarketDataUnavailable:
            pass
    return classify(market, closes, vix, adr, inst)
