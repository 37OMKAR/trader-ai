"""Fallback hunting ground for the Multibagger Agency (used only if the official index lists can't be
downloaded): liquid NSE stocks in growth themes — mostly mid/small caps, with a few larger leaders.
Edit freely or pass your own symbols to the scan. Symbols Yahoo can't find are skipped."""

GROWTH_UNIVERSE = [
    # electronics manufacturing / EMS / defence electronics
    "DIXON", "KAYNES", "SYRMA", "AMBER", "CYIENTDLM", "AVALON", "PGEL", "DATAPATTNS", "ZENTEC", "NETWEB",
    # defence, shipbuilding, rail capex
    "BEL", "HAL", "BDL", "MAZDOCK", "COCHINSHIP", "GRSE", "SOLARINDS", "TITAGARH", "JWL", "RVNL", "IRCON", "RAILTEL",
    # power, renewables, cables, electrical equipment
    "CGPOWER", "PREMIERENE", "WAAREEENER", "SUZLON", "INOXWIND", "KPIGREEN", "IREDA", "KEI", "POLYCAB", "RRKABEL",
    "FINCABLES", "APLAPOLLO", "ASTRAL", "GRAVITA", "LLOYDSME",
    # capital-market infrastructure and fintech
    "BSE", "CDSL", "MCX", "ANGELONE", "CAMS", "KFINTECH", "IEX", "POLICYBZR", "PAYTM",
    # IT services and software products
    "KPITTECH", "PERSISTENT", "COFORGE", "TATAELXSI", "TANLA", "HAPPSTMNDS", "LATENTVIEW", "NEWGEN", "INTELLECT",
    "MASTEK", "AFFLE", "NAZARA", "TEJASNET", "HFCL",
    # consumption, retail, brands
    "TRENT", "VBL", "JUBLFOOD", "NYKAA", "RADICO", "CAMPUS", "METROBRAND", "KALYANKJIL", "SENCO", "ETHOSLTD",
    "GODFRYPHLP",
    # healthcare and pharma services
    "LAURUSLABS", "SYNGENE", "MEDANTA", "KIMS", "RAINBOW", "POLYMED",
    # specialty chemicals and auto components
    "DEEPAKNTR", "NAVINFLUOR", "CLEAN", "PIIND", "SONACOMS", "UNOMINDA", "ENDURANCE",
    # niche lenders
    "HOMEFIRST", "AAVAS", "APTUS", "CHOLAFIN",
]


# ── live universe: official NSE index constituent lists ─────────────────────────────────────────
import csv
import io
import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, List, Tuple

logger = logging.getLogger("market_ai.multibagger.universe")

INDEX_LISTS = [  # smallest first: SQGLP and Yartseva both favour small size
    ("NIFTY MICROCAP 250", "https://www.niftyindices.com/IndexConstituent/ind_niftymicrocap250_list.csv"),
    ("NIFTY SMALLCAP 250", "https://www.niftyindices.com/IndexConstituent/ind_niftysmallcap250list.csv"),
    ("NIFTY MIDCAP 150", "https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv"),
]
CACHE = Path(os.getenv("MULTIBAGGER_DIR", "artifacts/multibagger")) / "universe_cache.json"


US_INDEX_PAGES = [  # Wikipedia keeps the current S&P constituent tables
    ("S&P SMALLCAP 600", "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies"),
    ("S&P MIDCAP 400", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies"),
]
US_STARTER = ["CELH", "AXON", "DUOL", "APP", "ELF", "CRWD", "ONON", "HIMS", "TOST", "CAVA", "IOT", "PLTR", "SOFI",
              "RKLB", "ASTS", "IONQ", "OKLO", "SMCI", "VRT", "ANET", "DECK", "WING", "TMDX", "GCT", "POWL", "CRDO"]
US_CACHE = Path(os.getenv("MULTIBAGGER_DIR", "artifacts/multibagger")) / "universe_us_cache.json"


async def fetch_us_universe() -> Tuple[List[Dict[str, str]], str]:
    """S&P SmallCap 600 + MidCap 400 constituents (Wikipedia tables). Cached 7 days; complete downloads only."""
    import re
    if US_CACHE.exists() and time.time() - US_CACHE.stat().st_mtime < 7 * 86400:
        d = json.loads(US_CACHE.read_text(encoding="utf-8"))
        return d["stocks"], d["source"] + " (cached)"
    import httpx
    from packages.market_data.universe import us_symbol
    stocks: Dict[str, Dict[str, str]] = {}
    got = []
    row = re.compile(r"<tr>\s*<td[^>]*>\s*(?:<a[^>]*>)?([A-Z][A-Z.\-]{0,6})(?:</a>)?\s*</td>\s*<td[^>]*>\s*(?:<a[^>]*>)?([^<]{2,80})", re.S)
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0 (research; trader-pro)"},
                                 follow_redirects=True) as c:
        for name, url in US_INDEX_PAGES:
            try:
                r = await c.get(url)
                r.raise_for_status()
                found = 0
                for tick, comp in row.findall(r.text):
                    sym = us_symbol(tick)
                    if sym not in stocks:
                        stocks[sym] = {"symbol": sym, "name": comp.strip(), "industry": "", "index": name}
                        found += 1
                if found < 50:
                    raise ValueError(f"only {found} rows parsed")
                got.append(f"{name} ({found})")
            except Exception as exc:  # noqa: BLE001
                logger.warning("US index list %s failed: %s", name, str(exc)[:120])
    if len(stocks) >= 300:
        src = "Wikipedia S&P constituent tables: " + ", ".join(got)
        if len(got) == len(US_INDEX_PAGES):
            US_CACHE.parent.mkdir(parents=True, exist_ok=True)
            US_CACHE.write_text(json.dumps({"stocks": list(stocks.values()), "source": src}), encoding="utf-8")
        else:
            src += " — PARTIAL"
        return list(stocks.values()), src
    return ([{"symbol": us_symbol(t), "name": "", "industry": "", "index": "US starter list"} for t in US_STARTER],
            "built-in US starter list (could not download the S&P 600/400 constituent tables)")


async def fetch_universe(market: str = "IN") -> Tuple[List[Dict[str, str]], str]:
    """Returns ([{symbol, name, industry, index}], source). Cached 7 days. Falls back to the starter list."""
    if (market or "IN").upper() == "US":
        return await fetch_us_universe()
    if CACHE.exists() and time.time() - CACHE.stat().st_mtime < 7 * 86400:
        d = json.loads(CACHE.read_text(encoding="utf-8"))
        return d["stocks"], d["source"] + " (cached)"
    import httpx
    stocks: Dict[str, Dict[str, str]] = {}
    got = []
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv,*/*"},
                                 follow_redirects=True) as c:
        for name, url in INDEX_LISTS:
            try:
                r = await c.get(url)
                r.raise_for_status()
                rows = list(csv.DictReader(io.StringIO(r.text)))
                for row in rows:
                    sym = (row.get("Symbol") or "").strip().upper()
                    if sym and sym not in stocks:
                        stocks[sym] = {"symbol": sym, "name": (row.get("Company Name") or "").strip(),
                                       "industry": (row.get("Industry") or "").strip(), "index": name}
                got.append(f"{name} ({len(rows)})")
            except Exception as exc:  # noqa: BLE001
                logger.warning("index list %s failed: %s", name, str(exc)[:120])
    if len(stocks) >= 100:
        src = "niftyindices.com official constituents: " + ", ".join(got)
        if len(got) == len(INDEX_LISTS):  # cache only a complete download
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps({"stocks": list(stocks.values()), "source": src}), encoding="utf-8")
        else:
            src += f" — PARTIAL: {len(INDEX_LISTS) - len(got)} index list(s) failed to download"
        return list(stocks.values()), src
    return ([{"symbol": s, "name": "", "industry": "", "index": "starter list"} for s in GROWTH_UNIVERSE],
            "built-in starter list (could not download NSE index lists)")
