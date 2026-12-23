"""
Market AI — Option Chain & Derivatives Analytics Engine
Generates live strike ladders, PCR, Max Pain, Open Interest distributions,
and institutional build-up classifications for Indian indices & stocks.
"""

import logging
import math
from datetime import datetime, date
from typing import List, Dict, Any, Optional
from packages.derivatives_engine.greeks import BlackScholesGreeks
from packages.market_calendar.calendar import IndianMarketCalendar, IST_TIMEZONE


logger = logging.getLogger("market_ai.option_chain")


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


def _upstox_leg(side, close_ok=True):
    md = (side or {}).get("market_data") or {}
    gk = (side or {}).get("option_greeks") or {}
    ltp, close = md.get("ltp"), md.get("close_price")
    oi, prev = int(md.get("oi") or 0), int(md.get("prev_oi") or 0)
    oi_chg = oi - prev if prev else 0
    px_chg = (ltp - close) if (ltp is not None and close) else 0
    buildup = None
    if oi_chg > 0:
        buildup = "Long Build-up" if px_chg > 0 else "Short Build-up"
    elif oi_chg < 0:
        buildup = "Short Covering" if px_chg > 0 else "Long Unwinding"
    return {"ltp": ltp, "change_pct": round((ltp / close - 1) * 100, 1) if (ltp is not None and close) else None,
            "open_interest": oi, "oi_change": oi_chg, "volume": int(md.get("volume") or 0),
            "iv": round(float(gk["iv"]), 2) if gk.get("iv") else None, "delta": gk.get("delta"), "gamma": gk.get("gamma"),
            "theta": gk.get("theta"), "vega": gk.get("vega"), "pop": gk.get("pop"), "buildup": buildup,
            "bid": md.get("bid_price"), "ask": md.get("ask_price")}


async def fetch_upstox_option_chain(symbol, num_strikes=15, expiry=None):
    """Option chain from Upstox (official, with Upstox's Greeks): OI, change in OI, IV, delta... per strike."""
    from packages.market_data import upstox
    expiries = await upstox.option_expiries(symbol)
    today = datetime.now(IST_TIMEZONE).date().isoformat()
    expiries = [e for e in expiries if e >= today]
    if not expiries:
        raise ValueError(f"no live option expiries for {symbol} on Upstox")
    exp = expiry if expiry in expiries else expiries[0]
    data = await upstox.option_chain(symbol, exp)
    if not data:
        raise ValueError(f"empty Upstox option chain for {symbol} {exp}")
    spot = float(data[0].get("underlying_spot_price") or 0)
    by_strike = {float(r["strike_price"]): r for r in data}
    strikes = sorted(by_strike)
    atm = min(strikes, key=lambda k: abs(k - spot))
    i = strikes.index(atm)
    half = num_strikes // 2
    all_rows = [{"strike_price": k, "is_atm": k == atm, "call": _upstox_leg(by_strike[k].get("call_options")),
                 "put": _upstox_leg(by_strike[k].get("put_options"))} for k in strikes]
    rows = all_rows[max(0, i - half): i + half + 1]
    ce_oi = sum(r["call"]["open_interest"] for r in all_rows)
    pe_oi = sum(r["put"]["open_interest"] for r in all_rows)
    ce_vol = sum(r["call"]["volume"] for r in all_rows)
    pe_vol = sum(r["put"]["volume"] for r in all_rows)
    pcr = round(pe_oi / ce_oi, 2) if ce_oi else None
    days = max(1, (datetime.strptime(exp, "%Y-%m-%d").date() - datetime.now(IST_TIMEZONE).date()).days)
    # where the market is most crowded: the strikes with the largest call OI (resistance) and put OI (support)
    top_ce = sorted(all_rows, key=lambda r: -r["call"]["open_interest"])[:3]
    top_pe = sorted(all_rows, key=lambda r: -r["put"]["open_interest"])[:3]
    return {
        "symbol": symbol.upper(), "spot_price": spot, "expiry_date": exp, "available_expiries": expiries[:8],
        "days_to_expiry": days, "atm_strike": atm, "max_pain": _max_pain(all_rows), "pcr_oi": pcr,
        "pcr_volume": round(pe_vol / ce_vol, 2) if ce_vol else None, "total_ce_oi": ce_oi, "total_pe_oi": pe_oi,
        "resistance_strikes": [r["strike_price"] for r in top_ce], "support_strikes": [r["strike_price"] for r in top_pe],
        "atm_iv": rows[half]["call"]["iv"] if len(rows) > half else None,
        "strikes": rows,
        "sentiment": None if pcr is None else ("BULLISH" if pcr > 1.1 else ("BEARISH" if pcr < 0.85 else "NEUTRAL")),
        "data_source": "Upstox live option chain (OI, change in OI, IV and Greeks from Upstox)",
        "timestamp": datetime.now(IST_TIMEZONE).isoformat(),
    }


async def fetch_live_option_chain(symbol, num_strikes=15, expiry=None):
    from packages.market_data import upstox
    if upstox.configured():
        try:
            return await fetch_upstox_option_chain(symbol, num_strikes, expiry)
        except Exception as exc:  # noqa: BLE001 — fall back to NSE
            logger.info("Upstox option chain failed for %s: %s", symbol, str(exc)[:160])
    from packages.market_data.nse_client import nse_client
    from packages.market_data.errors import MarketDataUnavailable
    payload = await nse_client.option_chain(symbol)
    try:
        return parse_nse_option_chain(symbol.upper(), payload, num_strikes)
    except (KeyError, ValueError, TypeError) as exc:
        raise MarketDataUnavailable(f"Could not parse NSE option chain for {symbol}: {exc}") from exc
