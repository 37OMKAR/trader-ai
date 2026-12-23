"""
Trader Pro — Upstox market data (read-only). Official exchange data for NSE, BSE and MCX.

Used first whenever a token is set (UPSTOX_ANALYTICS_TOKEN, the 1-year read-only token, or a daily
UPSTOX_ACCESS_TOKEN); Yahoo stays as the fallback. Never places orders: Trader Pro paper-trades internally.

  ltp(symbols)            live last price + previous close, up to 500 instruments per call
  intraday(sym, minutes)  today's candles up to the last minute
  history(sym, minutes, from, to)  candles from January 2022 (split into 1-month calls)
  frame(sym, minutes, days)        history + today as a pandas frame (Open/High/Low/Close/Volume), like yfinance

Symbols: NSE stocks by trading symbol (RELIANCE), indices as ^NSEI / ^NSEBANK / NIFTY-FUT (priced from the index),
commodities as MCX:CRUDEOIL, MCX:GOLDM ... (the nearest futures contract is chosen automatically).
Rate limits (Upstox): 50/second, 500/minute, 2,000 per 30 minutes; this client stays well under them.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import httpx

logger = logging.getLogger("market_ai.market_data.upstox")

API = "https://api.upstox.com"
INSTRUMENTS = "https://assets.upstox.com/market-quote/instruments/exchange/{ex}.json.gz"
CACHE = Path("artifacts/cache")
INDEX_KEYS = {"^NSEI": "NSE_INDEX|Nifty 50", "NIFTY-FUT": "NSE_INDEX|Nifty 50", "^NSEBANK": "NSE_INDEX|Nifty Bank",
              "^INDIAVIX": "NSE_INDEX|India VIX"}
COMMODITIES = {"CRUDEOIL": "Crude oil", "CRUDEOILM": "Crude oil mini", "NATURALGAS": "Natural gas", "GOLD": "Gold",
               "GOLDM": "Gold mini", "SILVER": "Silver", "SILVERM": "Silver mini", "COPPER": "Copper", "ZINC": "Zinc",
               "ALUMINIUM": "Aluminium", "LEAD": "Lead", "NICKEL": "Nickel"}
LAST_ERROR: Dict[str, Optional[str]] = {"error": None}


def token() -> Optional[str]:
    t = (os.getenv("UPSTOX_ANALYTICS_TOKEN") or os.getenv("UPSTOX_ACCESS_TOKEN") or "").strip()
    return t or None


def configured() -> bool:
    return bool(token())


# ── rate limiting (thread-safe: calls come from the event loop and from lab threads) ─────────────────
class _Limiter:
    def __init__(self, per_sec: int = 8, per_min: int = 400, per_30min: int = 1800):
        self.lock = threading.Lock()
        self.win = {1: (per_sec, deque()), 60: (per_min, deque()), 1800: (per_30min, deque())}

    def wait(self) -> float:
        """Seconds to wait before the next call is allowed (0 = go now; the call is then counted)."""
        with self.lock:
            now = time.time()
            delay = 0.0
            for span, (cap, q) in self.win.items():
                while q and now - q[0] > span:
                    q.popleft()
                if len(q) >= cap:
                    delay = max(delay, span - (now - q[0]) + 0.01)
            if delay == 0:
                for _, q in self.win.values():
                    q.append(now)
            return delay


LIMIT = _Limiter()


def _headers() -> Dict[str, str]:
    return {"Accept": "application/json", "Authorization": f"Bearer {token()}"}


def _get_sync(url: str, params: Optional[Dict[str, Any]] = None, timeout: float = 20.0) -> Dict[str, Any]:
    while (d := LIMIT.wait()) > 0:
        time.sleep(min(d, 30))
    r = httpx.get(url, params=params, headers=_headers(), timeout=timeout)
    if r.status_code != 200:
        LAST_ERROR["error"] = f"HTTP {r.status_code}: {r.text[:200]}"
        raise RuntimeError(f"Upstox {r.status_code}: {r.text[:200]}")
    LAST_ERROR["error"] = None
    return r.json()


async def _get(url: str, params: Optional[Dict[str, Any]] = None, timeout: float = 20.0) -> Dict[str, Any]:
    while (d := LIMIT.wait()) > 0:
        await asyncio.sleep(min(d, 30))
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.get(url, params=params, headers=_headers())
    if r.status_code != 200:
        LAST_ERROR["error"] = f"HTTP {r.status_code}: {r.text[:200]}"
        raise RuntimeError(f"Upstox {r.status_code}: {r.text[:200]}")
    LAST_ERROR["error"] = None
    return r.json()


# ── instrument master (public file, refreshed daily) ─────────────────────────────────────────────────
_MASTER: Dict[str, Any] = {"day": None, "eq": {}, "mcx": {}, "fut": {}, "idx": {}}


def _load_exchange(ex: str) -> List[Dict[str, Any]]:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f"upstox_v2_{ex}.json"
    if p.exists() and datetime.fromtimestamp(p.stat().st_mtime).date() == date.today():
        return json.loads(p.read_text(encoding="utf-8"))
    r = httpx.get(INSTRUMENTS.format(ex=ex), timeout=60, follow_redirects=True,
                  headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TraderPro/1.0", "Accept": "*/*"})
    r.raise_for_status()
    rows = json.loads(gzip.decompress(r.content))
    keep = [{k: x.get(k) for k in ("instrument_key", "trading_symbol", "segment", "instrument_type", "expiry", "lot_size",
                                    "name", "underlying_symbol", "tick_size")} for x in rows
            if (x.get("segment") in ("NSE_EQ", "MCX_FO") and x.get("instrument_type") in ("EQ", "FUT", "FUTCOM", None))
            or (x.get("segment") == "NSE_FO" and str(x.get("instrument_type", "")).startswith("FUT"))
            or x.get("segment") == "NSE_INDEX"]
    p.write_text(json.dumps(keep), encoding="utf-8")
    return keep


def master() -> Dict[str, Any]:
    today = date.today().isoformat()
    if _MASTER["day"] == today:
        return _MASTER
    eq, mcx, fut, idx = {}, {}, {}, {}
    for ex in ("NSE", "MCX"):
        try:
            rows = _load_exchange(ex)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Upstox instrument list %s unavailable: %s", ex, str(exc)[:160])
            continue
        for x in rows:
            if x["segment"] == "NSE_EQ" and x.get("instrument_type") in ("EQ", None):
                eq[str(x["trading_symbol"]).upper()] = x["instrument_key"]
            elif x["segment"] == "NSE_INDEX":
                idx[str(x.get("name") or x.get("trading_symbol") or "")] = x["instrument_key"]
            elif x["segment"] in ("MCX_FO", "NSE_FO") and str(x.get("instrument_type", "")).startswith("FUT"):
                und = str(x.get("underlying_symbol") or x.get("name") or "").upper()
                book = mcx if x["segment"] == "MCX_FO" else fut
                exp = x.get("expiry") or 0
                if isinstance(exp, str):
                    try:
                        exp = datetime.fromisoformat(exp[:10]).timestamp() * 1000
                    except ValueError:
                        exp = 0
                book.setdefault(und, []).append({**x, "expiry_ms": float(exp)})
    now_ms = time.time() * 1000
    for book in (mcx, fut):
        for und in book:
            book[und] = sorted((c for c in book[und] if c["expiry_ms"] >= now_ms - 86_400_000), key=lambda c: c["expiry_ms"])
    _MASTER.update(day=today, eq=eq, mcx=mcx, fut=fut, idx=idx)
    return _MASTER


def key_for(sym: str) -> Optional[str]:
    s = sym.upper().replace(".NS", "")
    if s in INDEX_KEYS:
        return INDEX_KEYS[s]
    m = master()
    if s.startswith("MCX:"):
        cs = m["mcx"].get(s[4:])
        return cs[0]["instrument_key"] if cs else None
    if s.endswith(".US"):
        return None
    return m["eq"].get(s)


def contract(sym: str) -> Optional[Dict[str, Any]]:
    """The futures contract behind an MCX symbol (lot size, expiry, trading symbol)."""
    cs = master()["mcx"].get(sym.upper().replace("MCX:", ""))
    return cs[0] if cs else None


# ── quotes ────────────────────────────────────────────────────────────────────────────────────────────
async def ltp(symbols: List[str]) -> Dict[str, Dict[str, float]]:
    """{symbol: {last_price, prev_close, volume}} for every symbol Upstox knows; up to 500 per call."""
    keys = {}
    for s in symbols:
        k = await asyncio.to_thread(key_for, s)
        if k:
            keys[k] = s
    out: Dict[str, Dict[str, float]] = {}
    ks = list(keys)
    for i in range(0, len(ks), 500):
        batch = ks[i:i + 500]
        js = await _get(f"{API}/v3/market-quote/ltp", {"instrument_key": ",".join(batch)})
        for row in (js.get("data") or {}).values():
            sym = keys.get(row.get("instrument_token"))
            if sym and row.get("last_price"):
                out[sym] = {"last_price": float(row["last_price"]), "prev_close": float(row.get("cp") or row["last_price"]),
                            "volume": float(row.get("volume") or 0)}
    return out


def _candles(js: Dict[str, Any]) -> List[list]:
    c = ((js.get("data") or {}).get("candles") or [])
    return sorted(c, key=lambda r: r[0])  # Upstox sends newest first


def intraday_sync(sym: str, minutes: int = 1) -> List[list]:
    k = key_for(sym)
    if not k:
        return []
    return _candles(_get_sync(f"{API}/v3/historical-candle/intraday/{quote(k, safe='')}/minutes/{minutes}"))


def history_sync(sym: str, minutes: int, start: date, end: date) -> List[list]:
    """Minute candles from `start` to `end` (inclusive), fetched one month at a time (the API limit for 1-15 min)."""
    k = key_for(sym)
    if not k:
        return []
    out: List[list] = []
    to = end
    while to >= start:
        frm = max(start, to - timedelta(days=28))
        try:
            out += _candles(_get_sync(f"{API}/v3/historical-candle/{quote(k, safe='')}/minutes/{minutes}/{to}/{frm}"))
        except RuntimeError as exc:
            logger.info("Upstox history %s %s..%s: %s", sym, frm, to, str(exc)[:120])
        to = frm - timedelta(days=1)
    return sorted({r[0]: r for r in out}.values(), key=lambda r: r[0])


def to_frame(rows: List[list]):
    import pandas as pd
    if not rows:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    df = pd.DataFrame([r[1:6] for r in rows], index=pd.DatetimeIndex([pd.Timestamp(r[0]) for r in rows]),
                      columns=["Open", "High", "Low", "Close", "Volume"])
    return df.astype(float)


def frame(sym: str, minutes: int, days: int):
    """History for the last `days` calendar days plus today's candles so far."""
    end = date.today() - timedelta(days=1)
    rows = history_sync(sym, minutes, end - timedelta(days=days), end) if days > 0 else []
    try:
        rows += intraday_sync(sym, minutes)
    except RuntimeError as exc:
        logger.info("Upstox intraday %s: %s", sym, str(exc)[:120])
    rows = sorted({r[0]: r for r in rows}.values(), key=lambda r: r[0])
    return to_frame(rows)


def status() -> Dict[str, Any]:
    m = _MASTER
    return {"configured": configured(), "token_kind": "analytics (1 year, read-only)" if os.getenv("UPSTOX_ANALYTICS_TOKEN")
            else "daily access token" if os.getenv("UPSTOX_ACCESS_TOKEN") else None,
            "instruments_loaded": {"nse_equity": len(m["eq"]), "mcx_underlyings": len(m["mcx"]), "nse_futures_underlyings": len(m["fut"]),
                                   "nse_indices": len(m["idx"])} if m["day"] else None,
            "last_error": LAST_ERROR["error"]}


# ── full quotes, futures and options ────────────────────────────────────────────────────────────────
async def full_quotes(keys: List[str]) -> Dict[str, Dict[str, Any]]:
    """Full V3 quotes by instrument key (up to 500 per call): {instrument_key: quote}."""
    out: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(keys), 500):
        js = await _get(f"{API}/v3/market-quote/quotes", {"instrument_key": ",".join(keys[i:i + 500])})
        for row in (js.get("data") or {}).values():
            if row.get("instrument_token"):
                out[row["instrument_token"]] = row
    return out


def index_key(name: str) -> Optional[str]:
    return master()["idx"].get(name) or (f"NSE_INDEX|{name}" if name else None)


def near_futures() -> Dict[str, Dict[str, Any]]:
    """{underlying: nearest-expiry futures contract} for every NSE F&O underlying."""
    return {u: cs[0] for u, cs in master()["fut"].items() if cs}


UNDERLYING_KEYS = {"NIFTY": "NSE_INDEX|Nifty 50", "BANKNIFTY": "NSE_INDEX|Nifty Bank", "FINNIFTY": "NSE_INDEX|Nifty Fin Service",
                   "MIDCPNIFTY": "NSE_INDEX|NIFTY MID SELECT"}


def underlying_key(symbol: str) -> Optional[str]:
    s = symbol.upper()
    return UNDERLYING_KEYS.get(s) or key_for(s)


async def option_expiries(symbol: str) -> List[str]:
    k = underlying_key(symbol)
    if not k:
        return []
    js = await _get(f"{API}/v2/option/contract", {"instrument_key": k})
    return sorted({c["expiry"] for c in (js.get("data") or []) if c.get("expiry")})


async def option_chain(symbol: str, expiry: str) -> List[Dict[str, Any]]:
    k = underlying_key(symbol)
    if not k:
        return []
    js = await _get(f"{API}/v2/option/chain", {"instrument_key": k, "expiry_date": expiry})
    return js.get("data") or []
