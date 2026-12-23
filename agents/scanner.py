"""
Trader Pro — whole-market scanner for the autopilot.

The 14-agent committee costs about 33k LongCat tokens and two minutes per stock, so it cannot review 2,000
stocks a day. The scanner does the breadth cheaply and the committee does the depth:

  1. Universe (official lists, cached 7 days):
       India: NIFTY 100 (large) + NIFTY Midcap 150 (mid) + NIFTY Smallcap 250 (small)   ~500 stocks
       US:    S&P 500 (large) + S&P MidCap 400 (mid) + S&P SmallCap 600 (small)          ~1,500 stocks
  2. One year of daily prices for every stock (Yahoo, batched downloads).
  3. Liquidity filter: 20-day average traded value >= ₹5 crore (India) / $10 million (US), price above
     ₹20 / $5, and at least 200 sessions of history.
  4. Long-only ranking inside each size bucket (paper accounts do not short), on published, well-tested
     price factors, each turned into a percentile rank within the bucket:
       40%  12-1 month momentum (Jegadeesh & Titman 1993; the most replicated equity anomaly)
       25%  3-month return relative to the benchmark (NIFTY 50 / S&P 500)
       20%  closeness to the 52-week high (George & Hwang 2004)
       15%  5-day vs 50-day traded volume (fresh participation)
     A stock must also trade above its 50-day average (trend filter) to be a candidate.
  5. The best candidates in each bucket, skipping stocks the fund already holds or the committee reviewed
     in the last 24 hours, go to the committee. The committee decides; the scanner only proposes.

Nothing here is a forecast: a high score means "worth an expensive look", not "will go up".
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.universe import to_yahoo, us_symbol

logger = logging.getLogger("market_ai.scanner")

DIR = Path(os.getenv("SCANNER_DIR", "artifacts/scanner"))
IN_LISTS = [
    ("large", "NIFTY 100", "https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv"),
    ("mid", "NIFTY MIDCAP 150", "https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv"),
    ("small", "NIFTY SMALLCAP 250", "https://www.niftyindices.com/IndexConstituent/ind_niftysmallcap250list.csv"),
]
US_LISTS = [
    ("large", "S&P 500", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"),
    ("mid", "S&P MIDCAP 400", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies"),
    ("small", "S&P SMALLCAP 600", "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies"),
]
BENCH = {"IN": "^NSEI", "US": "^GSPC"}
MIN_ADTV = {"IN": 5e7, "US": 1e7}          # ₹5 crore / $10 million a day
SP500_BACKUP = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
MIN_PRICE = {"IN": 20.0, "US": 5.0}
SCAN_TTL = 25 * 60                         # a scan is reused for 25 minutes
WEIGHTS = {"mom_12_1": 0.40, "rel_3m": 0.25, "near_high": 0.20, "vol_surge": 0.15}
_SCANS: Dict[str, Dict[str, Any]] = {}
_LOCK = asyncio.Lock()


class ScanUnavailable(RuntimeError):
    pass


# ── universe ───────────────────────────────────────────────────────────────────────────────────────────
async def universe(market: str) -> Tuple[List[Dict[str, str]], str]:
    """[{symbol, name, bucket, index}] from the official lists. Cached 7 days; only complete downloads are cached."""
    path = DIR / f"universe_v2_{market}.json"
    if path.exists() and time.time() - path.stat().st_mtime < 7 * 86400:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d["stocks"], d["source"] + " (cached)"
    import httpx
    stocks: Dict[str, Dict[str, str]] = {}
    got: List[str] = []
    row = re.compile(r"<tr>\s*<td[^>]*>\s*(?:<a[^>]*>)?([A-Z][A-Z.\-]{0,6})(?:</a>)?\s*</td>\s*<td[^>]*>\s*(?:<a[^>]*>)?([^<]{2,80})", re.S)
    lists = US_LISTS if market == "US" else IN_LISTS
    # Wikimedia refuses generic agents: identify the app and a contact, as its user-agent policy asks
    headers = {"User-Agent": "TraderPro/1.0 (https://github.com/37OMKAR/trader-ai; 37omkar@users.noreply.github.com) httpx",
               "Accept": "text/csv,text/html,*/*"}
    async with httpx.AsyncClient(timeout=30, headers=headers, follow_redirects=True) as c:
        for bucket, name, url in lists:
            try:
                r = await c.get(url)
                r.raise_for_status()
                n = 0
                if market == "US":
                    for tick, comp in row.findall(r.text):
                        sym = us_symbol(tick)
                        if sym not in stocks:
                            stocks[sym] = {"symbol": sym, "name": comp.strip(), "bucket": bucket, "index": name}
                            n += 1
                else:
                    for rec in csv.DictReader(io.StringIO(r.text)):
                        sym = (rec.get("Symbol") or "").strip().upper()
                        if sym and sym not in stocks:
                            stocks[sym] = {"symbol": sym, "name": (rec.get("Company Name") or "").strip(),
                                           "bucket": bucket, "index": name, "industry": (rec.get("Industry") or "").strip()}
                            n += 1
                if n < 50:
                    raise ValueError(f"only {n} rows parsed")
                got.append(f"{name} ({n})")
            except Exception as exc:  # noqa: BLE001
                logger.warning("scanner list %s failed: %s", name, str(exc)[:160])
                if market == "US" and bucket == "large":  # backup: the S&P 500 list kept on GitHub (datasets project)
                    try:
                        r = await c.get(SP500_BACKUP)
                        r.raise_for_status()
                        n = 0
                        for rec in csv.DictReader(io.StringIO(r.text)):
                            sym = us_symbol((rec.get("Symbol") or "").strip().upper())
                            if sym and sym not in stocks:
                                stocks[sym] = {"symbol": sym, "name": (rec.get("Security") or "").strip(), "bucket": bucket,
                                               "index": name, "industry": (rec.get("GICS Sector") or "").strip()}
                                n += 1
                        if n >= 400:
                            got.append(f"{name} ({n}, GitHub backup)")
                    except Exception as exc2:  # noqa: BLE001
                        logger.warning("S&P 500 backup list failed: %s", str(exc2)[:160])
    if len(got) < len(lists):
        if path.exists():  # an older complete list beats a partial one
            d = json.loads(path.read_text(encoding="utf-8"))
            return d["stocks"], d["source"] + " (stale cache: download failed)"
        if not stocks:
            raise ScanUnavailable(f"could not download any {market} index list")
    src = ("niftyindices.com" if market == "IN" else "Wikipedia S&P tables") + ": " + ", ".join(got)
    if len(got) == len(lists):
        DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"stocks": list(stocks.values()), "source": src}), encoding="utf-8")
    else:
        src += " (PARTIAL)"
    return list(stocks.values()), src


# ── prices ─────────────────────────────────────────────────────────────────────────────────────────────
def _download(tickers: List[str]) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """{yahoo_ticker: (close, volume)} for ~1 year, in batches of 150 (Yahoo throttles bigger requests)."""
    import yfinance as yf
    out: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
    for i in range(0, len(tickers), 150):
        batch = tickers[i:i + 150]
        try:
            df = yf.download(batch, period="13mo", interval="1d", group_by="ticker", auto_adjust=True,
                             threads=True, progress=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("scanner download batch %d failed: %s", i, str(exc)[:160])
            continue
        for t in batch:
            try:
                sub = df[t] if len(batch) > 1 else df
                sub = sub.dropna(subset=["Close"])
                if len(sub):
                    out[t] = (sub["Close"].to_numpy(float), sub["Volume"].fillna(0).to_numpy(float))
            except Exception:  # noqa: BLE001 — ticker missing from the response
                continue
    return out


def _pct_rank(x: np.ndarray) -> np.ndarray:
    """Percentile rank 0..1 (NaN -> 0.5, i.e. neutral)."""
    r = np.full(len(x), 0.5)
    ok = ~np.isnan(x)
    if ok.sum() > 1:
        order = x[ok].argsort().argsort()
        r[ok] = order / (ok.sum() - 1)
    return r


def score_universe(stocks: List[Dict[str, str]], px: Dict[str, Tuple[np.ndarray, np.ndarray]],
                   bench: Optional[np.ndarray], market: str) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Pure function (unit-tested): factors, liquidity filter and bucket-wise composite score."""
    rows: List[Dict[str, Any]] = []
    funnel = {"universe": len(stocks), "no_data": 0, "illiquid_or_short": 0, "below_trend": 0, "candidates": 0}
    b3 = (bench[-1] / bench[-64] - 1) if bench is not None and len(bench) >= 64 else np.nan
    for s in stocks:
        d = px.get(to_yahoo(s["symbol"]))
        if d is None:
            funnel["no_data"] += 1
            continue
        c, v = d
        if len(c) < 200 or c[-1] < MIN_PRICE[market] or float(np.mean(c[-20:] * v[-20:])) < MIN_ADTV[market]:
            funnel["illiquid_or_short"] += 1
            continue
        sma50 = float(np.mean(c[-50:]))
        row = {
            "symbol": s["symbol"], "name": s.get("name", ""), "bucket": s["bucket"], "index": s["index"],
            "industry": s.get("industry", ""),
            "price": round(float(c[-1]), 2),
            "adtv": round(float(np.mean(c[-20:] * v[-20:])), 0),
            "mom_12_1": float(c[-22] / c[-min(len(c), 252)] - 1),
            "rel_3m": float(c[-1] / c[-64] - 1 - b3) if not np.isnan(b3) else float(c[-1] / c[-64] - 1),
            "near_high": float(c[-1] / np.max(c[-252:])),
            "vol_surge": float(np.mean(v[-5:]) / max(np.mean(v[-50:]), 1.0)),
            "ret_1d": float(c[-1] / c[-2] - 1),
            "above_sma50": bool(c[-1] > sma50),
        }
        rows.append(row)
    for bucket in ("large", "mid", "small"):
        grp = [r for r in rows if r["bucket"] == bucket]
        if not grp:
            continue
        comp = np.zeros(len(grp))
        for f, w in WEIGHTS.items():
            comp += w * _pct_rank(np.array([r[f] for r in grp], float))
        for r, sc in zip(grp, comp):
            r["score"] = round(float(sc) * 100, 1)
    for r in rows:
        if not r["above_sma50"]:
            funnel["below_trend"] += 1
    funnel["candidates"] = sum(1 for r in rows if r["above_sma50"])
    rows.sort(key=lambda r: -r.get("score", 0))
    return rows, funnel


async def scan(market: str, force: bool = False) -> Dict[str, Any]:
    """Full scan of one market (cached 25 min). Raises ScanUnavailable if prices could not be fetched."""
    hit = _SCANS.get(market)
    if hit and not force and time.time() - hit["at"] < SCAN_TTL:
        return hit
    async with _LOCK:
        hit = _SCANS.get(market)
        if hit and not force and time.time() - hit["at"] < SCAN_TTL:
            return hit
        t0 = time.time()
        stocks, source = await universe(market)
        tickers = [to_yahoo(s["symbol"]) for s in stocks] + [BENCH[market]]
        px = await asyncio.to_thread(_download, tickers)
        if len(px) < max(30, len(stocks) // 4):
            raise ScanUnavailable(f"Yahoo returned prices for only {len(px)} of {len(stocks)} {market} stocks")
        bench = px.get(BENCH[market], (None, None))[0]
        rows, funnel = score_universe(stocks, px, bench, market)
        res = {"market": market, "at": time.time(), "scanned_at": datetime.now(IST_TIMEZONE).isoformat(),
               "seconds": round(time.time() - t0, 1), "source": source, "funnel": funnel,
               "weights": WEIGHTS, "rows": rows}
        _SCANS[market] = res
        try:
            DIR.mkdir(parents=True, exist_ok=True)
            tmp = DIR / f"scan_{market}.json.tmp"
            tmp.write_text(json.dumps({k: v for k, v in res.items() if k != "at"}), encoding="utf-8")
            tmp.replace(DIR / f"scan_{market}.json")
        except OSError:
            pass
        return res


def pick(res: Dict[str, Any], per_bucket: int, exclude: set) -> List[Dict[str, Any]]:
    """Top candidates per size bucket that are in an uptrend and not excluded (held or recently reviewed)."""
    out: List[Dict[str, Any]] = []
    for bucket in ("large", "mid", "small"):
        n = 0
        for r in res["rows"]:
            if r["bucket"] == bucket and r["above_sma50"] and r["symbol"] not in exclude:
                out.append(r)
                n += 1
                if n >= per_bucket:
                    break
    return out


def summary(res: Dict[str, Any], top: int = 12) -> Dict[str, Any]:
    """Compact view for the UI: funnel plus the best names in each bucket (top=0: every liquid stock)."""
    best = {b: [r for r in res["rows"] if r["bucket"] == b and (top == 0 or r["above_sma50"])][: (top or None)]
            for b in ("large", "mid", "small")}
    return {k: res[k] for k in ("market", "scanned_at", "seconds", "source", "funnel", "weights")} | {"top": best}


def last_saved(market: str) -> Optional[Dict[str, Any]]:
    p = DIR / f"scan_{market}.json"
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    return None
