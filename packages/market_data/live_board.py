"""
Trader Pro — live market boards built on Upstox data (read-only, research only).

  market()       indices + sector indices + India VIX, breadth, sector heatmap, top movers, volume shockers,
                 global cues
  futures()      every NSE F&O stock's near-month future: price, basis over spot, OI, change in OI, build-up
  commodities()  MCX futures: gold, silver, crude oil, natural gas, base metals

Each board is cached for a few seconds so many open browser tabs cost one Upstox call.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from packages.market_data import upstox

logger = logging.getLogger("market_ai.live_board")

INDICES = ["Nifty 50", "Nifty Bank", "India VIX", "Nifty Midcap 100", "Nifty Smallcap 100", "Nifty Fin Service"]
SECTOR_INDICES = ["Nifty IT", "Nifty Auto", "Nifty Pharma", "Nifty FMCG", "Nifty Metal", "Nifty Realty", "Nifty Energy",
                  "Nifty PSU Bank", "Nifty Media", "Nifty Private Bank", "Nifty Healthcare Index", "Nifty Consumer Durables",
                  "Nifty Oil and Gas", "Nifty Infrastructure"]
GLOBAL = {"^DJI": "Dow Jones", "^IXIC": "Nasdaq", "^GSPC": "S&P 500", "^N225": "Nikkei 225", "^HSI": "Hang Seng",
          "^FTSE": "FTSE 100", "GC=F": "Gold (COMEX)", "CL=F": "Crude oil (WTI)", "DX-Y.NYB": "US dollar index",
          "USDINR=X": "USD/INR"}
_CACHE: Dict[str, tuple] = {}


def _cached(key: str, ttl: float):
    hit = _CACHE.get(key)
    return hit[1] if hit and time.time() - hit[0] < ttl else None


def _pct(r: Dict[str, Any]) -> Optional[float]:
    """Change today from a full quote: previous close if given, else last price minus the net change."""
    last = r.get("last_price")
    prev = r.get("prev_close_price") or ((last - r["net_change"]) if (last and r.get("net_change") is not None) else None)
    return _chg(last, prev)


def _chg(last: Optional[float], prev: Optional[float]) -> Optional[float]:
    return round((last / prev - 1) * 100, 2) if last and prev else None


async def _global() -> List[Dict[str, Any]]:
    hit = _cached("global", 300)
    if hit is not None:
        return hit

    def load():
        import yfinance as yf
        df = yf.download(list(GLOBAL), period="5d", interval="1d", group_by="ticker", progress=False, threads=True)
        out = []
        for t, name in GLOBAL.items():
            try:
                c = df[t]["Close"].dropna()
                if len(c) >= 2:
                    out.append({"symbol": t, "name": name, "last": round(float(c.iloc[-1]), 2),
                                "change_pct": round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 2)})
            except Exception:  # noqa: BLE001
                continue
        return out
    try:
        out = await asyncio.to_thread(load)
    except Exception as exc:  # noqa: BLE001
        logger.info("global cues failed: %s", str(exc)[:120])
        out = []
    _CACHE["global"] = (time.time(), out)
    return out


async def market() -> Dict[str, Any]:
    hit = _cached("market", 5)
    if hit is not None:
        return hit
    from agents import scanner
    names = INDICES + SECTOR_INDICES
    idx_keys = {upstox.index_key(n): n for n in names}
    scan = await scanner.scan("IN")
    rows = {r["symbol"]: r for r in scan.get("rows", [])}
    stock_keys = {}
    for sym in rows:
        k = await asyncio.to_thread(upstox.key_for, sym)
        if k:
            stock_keys[k] = sym
    q = await upstox.full_quotes([k for k in idx_keys if k] + list(stock_keys))
    indices, sectors = [], []
    for k, n in idx_keys.items():
        r = q.get(k)
        if not r:
            continue
        item = {"name": n, "last": r.get("last_price"), "change_pct": _pct(r)}
        (indices if n in INDICES else sectors).append(item)
    stocks = []
    for k, sym in stock_keys.items():
        r = q.get(k)
        if not r or not r.get("last_price"):
            continue
        row = rows[sym]
        prev = r.get("prev_close_price") or (r["last_price"] - (r.get("net_change") or 0))
        avg_vol = (row["adtv"] / row["price"]) if row.get("price") else None
        stocks.append({"symbol": sym, "name": row.get("name"), "bucket": row.get("bucket"), "industry": row.get("industry") or "Other",
                       "last": r["last_price"], "change_pct": _chg(r["last_price"], prev),
                       "volume": r.get("volume") or 0, "vol_x": round((r.get("volume") or 0) / avg_vol, 2) if avg_vol else None,
                       "vwap": r.get("average_price"), "year_high": r.get("year_high"), "year_low": r.get("year_low"),
                       "upper_circuit": r.get("upper_circuit_limit"), "lower_circuit": r.get("lower_circuit_limit")})
    valid = [s for s in stocks if s["change_pct"] is not None]
    up = sum(1 for s in valid if s["change_pct"] > 0)
    down = sum(1 for s in valid if s["change_pct"] < 0)
    by_ind: Dict[str, List[float]] = {}
    for s in valid:
        by_ind.setdefault(s["industry"], []).append(s["change_pct"])
    heat = sorted(({"industry": k, "stocks": len(v), "avg_change_pct": round(sum(v) / len(v), 2),
                    "up": sum(1 for x in v if x > 0)} for k, v in by_ind.items()), key=lambda x: -x["avg_change_pct"])
    out = {
        "at": datetime.now().isoformat(), "source": "Upstox (live)",
        "indices": indices, "sectors": sorted(sectors, key=lambda x: -(x["change_pct"] or 0)),
        "breadth": {"stocks": len(valid), "advancing": up, "declining": down, "unchanged": len(valid) - up - down,
                    "ad_ratio": round(up / down, 2) if down else None,
                    "above_vwap": sum(1 for s in valid if s["vwap"] and s["last"] > s["vwap"]),
                    "near_52w_high": sum(1 for s in valid if s["year_high"] and s["last"] >= 0.98 * s["year_high"]),
                    "near_52w_low": sum(1 for s in valid if s["year_low"] and s["last"] <= 1.02 * s["year_low"]),
                    "at_upper_circuit": sum(1 for s in valid if s["upper_circuit"] and s["last"] >= s["upper_circuit"]),
                    "at_lower_circuit": sum(1 for s in valid if s["lower_circuit"] and s["last"] <= s["lower_circuit"])},
        "heatmap": heat,
        "gainers": sorted(valid, key=lambda s: -s["change_pct"])[:12],
        "losers": sorted(valid, key=lambda s: s["change_pct"])[:12],
        "volume_shockers": sorted((s for s in valid if (s["vol_x"] or 0) >= 2), key=lambda s: -(s["vol_x"] or 0))[:15],
        "global": await _global(),
    }
    _CACHE["market"] = (time.time(), out)
    return out


def _buildup(price_chg: float, oi_chg: float) -> Optional[str]:
    if oi_chg > 0:
        return "Long build-up" if price_chg > 0 else "Short build-up"
    if oi_chg < 0:
        return "Short covering" if price_chg > 0 else "Long unwinding"
    return None


async def futures() -> Dict[str, Any]:
    hit = _cached("futures", 10)
    if hit is not None:
        return hit
    fut = await asyncio.to_thread(upstox.near_futures)
    spot_keys = {}
    for und in fut:
        k = upstox.underlying_key(und) if und in upstox.UNDERLYING_KEYS else await asyncio.to_thread(upstox.key_for, und)
        if k:
            spot_keys[und] = k
    q = await upstox.full_quotes([c["instrument_key"] for c in fut.values()] + list(spot_keys.values()))
    rows = []
    for und, c in fut.items():
        f = q.get(c["instrument_key"])
        if not f or not f.get("last_price"):
            continue
        sp = q.get(spot_keys.get(und, ""), {})
        prev = f.get("prev_close_price") or (f["last_price"] - (f.get("net_change") or 0))
        oi, poi = f.get("oi") or 0, f.get("previous_oi") or 0
        pchg = _chg(f["last_price"], prev) or 0.0
        oichg = round((oi / poi - 1) * 100, 2) if poi else 0.0
        spot = sp.get("last_price")
        rows.append({"underlying": und, "contract": c.get("trading_symbol"), "expiry_ms": c.get("expiry_ms"),
                     "lot_size": c.get("lot_size"), "last": f["last_price"], "change_pct": pchg, "spot": spot,
                     "basis_pct": round((f["last_price"] / spot - 1) * 100, 3) if spot else None,
                     "oi": oi, "oi_change_pct": oichg, "volume": f.get("volume"), "buildup": _buildup(pchg, oi - poi)})
    groups = {}
    for r in rows:
        if r["buildup"]:
            groups.setdefault(r["buildup"], []).append(r)
    for k in groups:
        groups[k].sort(key=lambda r: -abs(r["oi_change_pct"]))
    out = {"at": datetime.now().isoformat(), "source": "Upstox (live)", "count": len(rows),
           "rows": sorted(rows, key=lambda r: -abs(r["oi_change_pct"])),
           "summary": {k: len(v) for k, v in groups.items()}, "top": {k: v[:8] for k, v in groups.items()}}
    _CACHE["futures"] = (time.time(), out)
    return out


async def commodities() -> Dict[str, Any]:
    hit = _cached("commodities", 5)
    if hit is not None:
        return hit
    cons = {}
    for sym in upstox.COMMODITIES:
        c = await asyncio.to_thread(upstox.contract, sym)
        if c:
            cons[sym] = c
    q = await upstox.full_quotes([c["instrument_key"] for c in cons.values()])
    rows = []
    for sym, c in cons.items():
        r = q.get(c["instrument_key"])
        if not r or not r.get("last_price"):
            continue
        prev = r.get("prev_close_price") or (r["last_price"] - (r.get("net_change") or 0))
        o = r.get("ohlc") or {}
        oi, poi = r.get("oi") or 0, r.get("previous_oi") or 0
        pchg = _chg(r["last_price"], prev) or 0.0
        rows.append({"symbol": sym, "name": upstox.COMMODITIES[sym], "contract": c.get("trading_symbol"),
                     "expiry_ms": c.get("expiry_ms"), "lot_size": c.get("lot_size"), "last": r["last_price"],
                     "change_pct": pchg, "open": o.get("open"), "high": o.get("high"), "low": o.get("low"),
                     "volume": r.get("volume"), "oi": oi, "oi_change_pct": round((oi / poi - 1) * 100, 2) if poi else None,
                     "buildup": _buildup(pchg, oi - poi)})
    out = {"at": datetime.now().isoformat(), "source": "Upstox (MCX live)", "rows": rows,
           "note": "MCX trades 9:00 am to 11:30 pm (11:55 pm in US summer time) on weekdays."}
    _CACHE["commodities"] = (time.time(), out)
    return out
