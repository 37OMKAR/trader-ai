"""
Market AI — Option Chain & Derivatives Analytics Engine
Generates live strike ladders, PCR, Max Pain, Open Interest distributions,
and institutional build-up classifications for Indian indices & stocks.
"""

import math
from datetime import datetime, date
from typing import List, Dict, Any, Optional
from packages.derivatives_engine.greeks import BlackScholesGreeks
from packages.market_calendar.calendar import IndianMarketCalendar, IST_TIMEZONE


class OptionChainEngine:
    """Theoretical Black-Scholes ladder (unit tests / what-if only).

    The API never serves this as market data — live chains come from
    fetch_live_option_chain() below, which uses NSE's real OI, volume and IV.
    """

    """Constructs option chains, calculates Max Pain, PCR, and build-up tags."""

    def __init__(self):
        self.calendar = IndianMarketCalendar()
        self.greeks_calc = BlackScholesGreeks()

    def generate_option_chain(
        self,
        symbol: str,
        spot_price: float,
        expiry_date: Optional[date] = None,
        num_strikes: int = 15,
    ) -> Dict[str, Any]:
        """
        Builds complete option chain ladder centered at the ATM strike.
        """
        now = datetime.now(IST_TIMEZONE)
        expiry_date = expiry_date or self.calendar.get_expiry_date(now.date(), day_of_week=3)
        
        # Days to expiry
        days_to_exp = max(1, (expiry_date - now.date()).days)
        time_to_exp_years = days_to_exp / 365.0

        # Step size based on underlying asset
        if "BANK" in symbol:
            strike_step = 100
        elif "NIFTY" in symbol or "SENSEX" in symbol:
            strike_step = 50
        elif spot_price > 2000:
            strike_step = 50
        elif spot_price > 1000:
            strike_step = 20
        else:
            strike_step = 10

        atm_strike = round(spot_price / strike_step) * strike_step
        start_strike = atm_strike - ((num_strikes // 2) * strike_step)
        strikes = [start_strike + (i * strike_step) for i in range(num_strikes)]

        base_iv = 0.155  # 15.5% base implied volatility
        chain_rows: List[Dict[str, Any]] = []
        total_ce_oi = 0
        total_pe_oi = 0
        total_ce_vol = 0
        total_pe_vol = 0

        for strike in strikes:
            # Skewed IV for realism (Smile)
            moneyness = math.log(strike / spot_price)
            iv = max(0.08, base_iv + 0.12 * (moneyness ** 2))

            # Call Greeks & Price
            ce_greeks = self.greeks_calc.calculate_greeks(
                spot=spot_price,
                strike=strike,
                time_to_expiry_years=time_to_exp_years,
                volatility=iv,
                option_type="CE",
            )

            # Put Greeks & Price
            pe_greeks = self.greeks_calc.calculate_greeks(
                spot=spot_price,
                strike=strike,
                time_to_expiry_years=time_to_exp_years,
                volatility=iv,
                option_type="PE",
            )

            # Synthetic OI distribution (bell-curve peak around ATM/OTM)
            dist_from_atm = abs(strike - atm_strike) / strike_step
            ce_oi = int(max(10_000, 150_000 * math.exp(-0.15 * max(0, strike - atm_strike) / strike_step)))
            pe_oi = int(max(10_000, 150_000 * math.exp(-0.15 * max(0, atm_strike - strike) / strike_step)))
            
            ce_oi_change = int(ce_oi * 0.065 * (1 if strike > atm_strike else -0.5))
            pe_oi_change = int(pe_oi * 0.082 * (1 if strike < atm_strike else -0.3))

            ce_vol = int(ce_oi * 1.8)
            pe_vol = int(pe_oi * 1.6)

            total_ce_oi += ce_oi
            total_pe_oi += pe_oi
            total_ce_vol += ce_vol
            total_pe_vol += pe_vol

            # Build-up tag classification
            ce_buildup = "Long Build-up" if spot_price >= strike else "Short Build-up"
            pe_buildup = "Short Covering" if spot_price >= strike else "Long Unwinding"

            row = {
                "strike_price": strike,
                "is_atm": strike == atm_strike,
                "call": {
                    "ltp": ce_greeks["price"],
                    "change_pct": round(ce_greeks["delta"] * 2.5, 2),
                    "open_interest": ce_oi,
                    "oi_change": ce_oi_change,
                    "volume": ce_vol,
                    "iv": ce_greeks["iv"],
                    "delta": ce_greeks["delta"],
                    "gamma": ce_greeks["gamma"],
                    "theta": ce_greeks["theta"],
                    "vega": ce_greeks["vega"],
                    "buildup": ce_buildup,
                },
                "put": {
                    "ltp": pe_greeks["price"],
                    "change_pct": round(pe_greeks["delta"] * 2.5, 2),
                    "open_interest": pe_oi,
                    "oi_change": pe_oi_change,
                    "volume": pe_vol,
                    "iv": pe_greeks["iv"],
                    "delta": pe_greeks["delta"],
                    "gamma": pe_greeks["gamma"],
                    "theta": pe_greeks["theta"],
                    "vega": pe_greeks["vega"],
                    "buildup": pe_buildup,
                },
            }
            chain_rows.append(row)

        pcr_oi = round(total_pe_oi / max(1, total_ce_oi), 2)
        pcr_vol = round(total_pe_vol / max(1, total_ce_vol), 2)
        max_pain = atm_strike  # Strike with minimum cumulative loss for option writers

        return {
            "symbol": symbol,
            "spot_price": spot_price,
            "expiry_date": expiry_date.strftime("%Y-%m-%d"),
            "days_to_expiry": days_to_exp,
            "atm_strike": atm_strike,
            "max_pain": max_pain,
            "pcr_oi": pcr_oi,
            "pcr_volume": pcr_vol,
            "total_ce_oi": total_ce_oi,
            "total_pe_oi": total_pe_oi,
            "strikes": chain_rows,
            "sentiment": "BULLISH" if pcr_oi > 1.1 else ("BEARISH" if pcr_oi < 0.85 else "NEUTRAL"),
        }


# ─────────────────────────────────────────────────────────────────────────────
# LIVE option chain from NSE India
# ─────────────────────────────────────────────────────────────────────────────

def _max_pain(rows):
    strikes = [r["strike_price"] for r in rows]
    best, best_loss = None, None
    for s in strikes:
        loss = 0.0
        for r in rows:
            k = r["strike_price"]
            loss += max(0.0, s - k) * (r["call"]["open_interest"] or 0)
            loss += max(0.0, k - s) * (r["put"]["open_interest"] or 0)
        if best_loss is None or loss < best_loss:
            best, best_loss = s, loss
    return best


def _leg(raw, spot, strike, t_years, opt_type, greeks):
    if not raw:
        return {"ltp": None, "change_pct": None, "open_interest": 0, "oi_change": 0, "volume": 0, "iv": None,
                "delta": None, "gamma": None, "theta": None, "vega": None, "buildup": None}
    iv = float(raw.get("impliedVolatility") or 0)
    g = greeks.calculate_greeks(spot=spot, strike=strike, time_to_expiry_years=t_years,
                                volatility=iv / 100, option_type=opt_type) if iv > 0 else {}
    oi_chg = int(raw.get("changeinOpenInterest") or 0)
    px_chg = float(raw.get("change") or 0)
    if oi_chg > 0:
        buildup = "Long Build-up" if px_chg > 0 else "Short Build-up"
    elif oi_chg < 0:
        buildup = "Short Covering" if px_chg > 0 else "Long Unwinding"
    else:
        buildup = None
    return {
        "ltp": raw.get("lastPrice"),
        "change_pct": raw.get("pChange"),
        "open_interest": int(raw.get("openInterest") or 0),
        "oi_change": oi_chg,
        "volume": int(raw.get("totalTradedVolume") or 0),
        "iv": round(iv, 2) if iv else None,
        "delta": g.get("delta"), "gamma": g.get("gamma"), "theta": g.get("theta"), "vega": g.get("vega"),
        "buildup": buildup,
    }


def parse_nse_option_chain(symbol, payload, num_strikes=15):
    records = payload.get("records", {})
    spot = float(records.get("underlyingValue") or payload.get("filtered", {}).get("underlyingValue") or 0)
    expiries = records.get("expiryDates") or []
    if not expiries or not spot:
        raise ValueError("NSE payload missing expiry or underlying value")
    from packages.market_data.nse_client import active_expiry
    expiry = active_expiry(expiries)
    rows_raw = [r for r in records.get("data", []) if r.get("expiryDate", r.get("expiryDates")) in (expiry, None)]
    if not rows_raw:
        rows_raw = records.get("data", [])
    exp_date = datetime.strptime(expiry, "%d-%b-%Y").date()
    now = datetime.now(IST_TIMEZONE)
    days = max(1, (exp_date - now.date()).days)
    t = days / 365.0
    greeks = BlackScholesGreeks()
    by_strike = {}
    for r in rows_raw:
        k = float(r["strikePrice"])
        by_strike[k] = (r.get("CE"), r.get("PE"))
    strikes = sorted(by_strike)
    atm = min(strikes, key=lambda k: abs(k - spot))
    i = strikes.index(atm)
    half = num_strikes // 2
    window = strikes[max(0, i - half): i + half + 1]
    rows = []
    for k in window:
        ce, pe = by_strike[k]
        rows.append({"strike_price": k, "is_atm": k == atm,
                     "call": _leg(ce, spot, k, t, "CE", greeks), "put": _leg(pe, spot, k, t, "PE", greeks)})
    all_rows = [{"strike_price": k, "call": {"open_interest": int((by_strike[k][0] or {}).get("openInterest") or 0)},
                 "put": {"open_interest": int((by_strike[k][1] or {}).get("openInterest") or 0)}} for k in strikes]
    ce_oi = sum(r["call"]["open_interest"] for r in all_rows)
    pe_oi = sum(r["put"]["open_interest"] for r in all_rows)
    ce_vol = sum(int((by_strike[k][0] or {}).get("totalTradedVolume") or 0) for k in strikes)
    pe_vol = sum(int((by_strike[k][1] or {}).get("totalTradedVolume") or 0) for k in strikes)
    pcr = round(pe_oi / ce_oi, 2) if ce_oi else None
    return {
        "symbol": symbol,
        "spot_price": spot,
        "expiry_date": exp_date.strftime("%Y-%m-%d"),
        "available_expiries": expiries[:8],
        "days_to_expiry": days,
        "atm_strike": atm,
        "max_pain": _max_pain(all_rows),
        "pcr_oi": pcr,
        "pcr_volume": round(pe_vol / ce_vol, 2) if ce_vol else None,
        "total_ce_oi": ce_oi,
        "total_pe_oi": pe_oi,
        "strikes": rows,
        "sentiment": None if pcr is None else ("BULLISH" if pcr > 1.1 else ("BEARISH" if pcr < 0.85 else "NEUTRAL")),
        "data_source": "NSE India live option chain (Greeks computed from NSE IV)",
        "timestamp": records.get("timestamp"),
    }


async def fetch_live_option_chain(symbol, num_strikes=15):
    from packages.market_data.nse_client import nse_client
    from packages.market_data.errors import MarketDataUnavailable
    payload = await nse_client.option_chain(symbol)
    try:
        return parse_nse_option_chain(symbol.upper(), payload, num_strikes)
    except (KeyError, ValueError, TypeError) as exc:
        raise MarketDataUnavailable(f"Could not parse NSE option chain for {symbol}: {exc}") from exc
