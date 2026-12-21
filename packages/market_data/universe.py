"""
Market AI — Tradable universe metadata (names, sectors, F&O lot sizes).

This file holds reference metadata only. It contains NO prices: every price,
volume and change shown anywhere in the platform comes from a live provider.
Lot sizes are NSE contract sizes and change from time to time; the live NSE
option-chain response is preferred when it is available.
"""

from typing import Dict, List, Optional

INDIAN_EQUITY_UNIVERSE: List[Dict] = [
    {"symbol": "RELIANCE", "name": "Reliance Industries Ltd", "sector": "Energy", "lot": 250},
    {"symbol": "TCS", "name": "Tata Consultancy Services Ltd", "sector": "IT", "lot": 175},
    {"symbol": "HDFCBANK", "name": "HDFC Bank Ltd", "sector": "Banking", "lot": 550},
    {"symbol": "INFY", "name": "Infosys Ltd", "sector": "IT", "lot": 400},
    {"symbol": "ICICIBANK", "name": "ICICI Bank Ltd", "sector": "Banking", "lot": 700},
    {"symbol": "BHARTIARTL", "name": "Bharti Airtel Ltd", "sector": "Telecom", "lot": 475},
    {"symbol": "ITC", "name": "ITC Ltd", "sector": "FMCG", "lot": 1600},
    {"symbol": "SBIN", "name": "State Bank of India", "sector": "Banking", "lot": 750},
    {"symbol": "LICI", "name": "Life Insurance Corp of India", "sector": "Financials", "lot": 300},
    {"symbol": "HINDUNILVR", "name": "Hindustan Unilever Ltd", "sector": "FMCG", "lot": 300},
    {"symbol": "LT", "name": "Larsen & Toubro Ltd", "sector": "Infrastructure", "lot": 175},
    {"symbol": "BAJFINANCE", "name": "Bajaj Finance Ltd", "sector": "Financials", "lot": 125},
    {"symbol": "MARUTI", "name": "Maruti Suzuki India Ltd", "sector": "Automobile", "lot": 50},
    {"symbol": "SUNPHARMA", "name": "Sun Pharmaceutical Industries", "sector": "Pharma", "lot": 350},
    {"symbol": "KOTAKBANK", "name": "Kotak Mahindra Bank Ltd", "sector": "Banking", "lot": 400},
    {"symbol": "AXISBANK", "name": "Axis Bank Ltd", "sector": "Banking", "lot": 625},
    {"symbol": "TITAN", "name": "Titan Company Ltd", "sector": "Consumer", "lot": 175},
    {"symbol": "NTPC", "name": "NTPC Ltd", "sector": "Energy", "lot": 1500},
    {"symbol": "ONGC", "name": "Oil & Natural Gas Corp Ltd", "sector": "Energy", "lot": 2250},
    {"symbol": "ADANIENT", "name": "Adani Enterprises Ltd", "sector": "Metals & Mining", "lot": 300},
    {"symbol": "ADANIPORTS", "name": "Adani Ports and SEZ Ltd", "sector": "Infrastructure", "lot": 400},
    {"symbol": "TATASTEEL", "name": "Tata Steel Ltd", "sector": "Metals & Mining", "lot": 5500},
    {"symbol": "POWERGRID", "name": "Power Grid Corp of India", "sector": "Energy", "lot": 1800},
    {"symbol": "M&M", "name": "Mahindra & Mahindra Ltd", "sector": "Automobile", "lot": 200},
]

# Display name -> (Yahoo ticker, NSE index name for the NSE API)
INDEX_DEFINITIONS: List[Dict[str, str]] = [
    {"symbol": "NIFTY 50", "name": "NIFTY 50", "yahoo": "^NSEI", "nse": "NIFTY 50"},
    {"symbol": "SENSEX", "name": "BSE SENSEX 30", "yahoo": "^BSESN", "nse": ""},
    {"symbol": "NIFTY BANK", "name": "NIFTY BANK", "yahoo": "^NSEBANK", "nse": "NIFTY BANK"},
    {"symbol": "FINNIFTY", "name": "NIFTY FINANCIAL SERVICES", "yahoo": "NIFTY_FIN_SERVICE.NS", "nse": "NIFTY FINANCIAL SERVICES"},
    {"symbol": "MIDCPNIFTY", "name": "NIFTY MIDCAP SELECT", "yahoo": "NIFTY_MID_SELECT.NS", "nse": "NIFTY MIDCAP SELECT"},
    {"symbol": "INDIA VIX", "name": "INDIA VOLATILITY INDEX", "yahoo": "^INDIAVIX", "nse": "INDIA VIX"},
]

SECTOR_INDEX_DEFINITIONS: List[Dict[str, str]] = [
    {"sector_name": "NIFTY BANK", "yahoo": "^NSEBANK", "sector": "Banking"},
    {"sector_name": "NIFTY IT", "yahoo": "^CNXIT", "sector": "IT"},
    {"sector_name": "NIFTY AUTO", "yahoo": "^CNXAUTO", "sector": "Automobile"},
    {"sector_name": "NIFTY PHARMA", "yahoo": "^CNXPHARMA", "sector": "Pharma"},
    {"sector_name": "NIFTY FMCG", "yahoo": "^CNXFMCG", "sector": "FMCG"},
    {"sector_name": "NIFTY METAL", "yahoo": "^CNXMETAL", "sector": "Metals & Mining"},
    {"sector_name": "NIFTY ENERGY", "yahoo": "^CNXENERGY", "sector": "Energy"},
    {"sector_name": "NIFTY INFRA", "yahoo": "^CNXINFRA", "sector": "Infrastructure"},
    {"sector_name": "NIFTY REALTY", "yahoo": "^CNXREALTY", "sector": "Realty"},
    {"sector_name": "NIFTY PSU BANK", "yahoo": "^CNXPSUBANK", "sector": "Banking"},
]

# Global macro instruments used by the macro analyst and regime engine.
MACRO_TICKERS: Dict[str, str] = {
    "us_10y_yield": "^TNX",       # CBOE 10Y yield (value is the yield in %)
    "brent_crude_usd": "BZ=F",
    "usdinr": "INR=X",
    "dollar_index": "DX-Y.NYB",
    "gold_usd": "GC=F",
    "sp500": "^GSPC",
    "india_vix": "^INDIAVIX",
    "nifty_50": "^NSEI",
}

# ── United States ────────────────────────────────────────────────────────────────────────────────
# US stocks are written with a ".US" suffix inside the platform (e.g. "AAPL.US") so they can never collide with
# an NSE symbol; to_yahoo() strips it. Indices use plain display names.
US_EQUITY_UNIVERSE: List[Dict] = [
    {"symbol": "AAPL.US", "name": "Apple Inc.", "sector": "Technology"},
    {"symbol": "MSFT.US", "name": "Microsoft Corp.", "sector": "Technology"},
    {"symbol": "NVDA.US", "name": "NVIDIA Corp.", "sector": "Technology"},
    {"symbol": "AVGO.US", "name": "Broadcom Inc.", "sector": "Technology"},
    {"symbol": "ORCL.US", "name": "Oracle Corp.", "sector": "Technology"},
    {"symbol": "AMD.US", "name": "Advanced Micro Devices", "sector": "Technology"},
    {"symbol": "GOOGL.US", "name": "Alphabet Inc. (A)", "sector": "Communication"},
    {"symbol": "META.US", "name": "Meta Platforms", "sector": "Communication"},
    {"symbol": "NFLX.US", "name": "Netflix Inc.", "sector": "Communication"},
    {"symbol": "AMZN.US", "name": "Amazon.com Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "TSLA.US", "name": "Tesla Inc.", "sector": "Consumer Discretionary"},
    {"symbol": "HD.US", "name": "Home Depot", "sector": "Consumer Discretionary"},
    {"symbol": "COST.US", "name": "Costco Wholesale", "sector": "Consumer Staples"},
    {"symbol": "WMT.US", "name": "Walmart Inc.", "sector": "Consumer Staples"},
    {"symbol": "PG.US", "name": "Procter & Gamble", "sector": "Consumer Staples"},
    {"symbol": "JPM.US", "name": "JPMorgan Chase", "sector": "Financials"},
    {"symbol": "V.US", "name": "Visa Inc.", "sector": "Financials"},
    {"symbol": "MA.US", "name": "Mastercard", "sector": "Financials"},
    {"symbol": "BAC.US", "name": "Bank of America", "sector": "Financials"},
    {"symbol": "BRK-B.US", "name": "Berkshire Hathaway (B)", "sector": "Financials"},
    {"symbol": "LLY.US", "name": "Eli Lilly", "sector": "Health Care"},
    {"symbol": "UNH.US", "name": "UnitedHealth Group", "sector": "Health Care"},
    {"symbol": "JNJ.US", "name": "Johnson & Johnson", "sector": "Health Care"},
    {"symbol": "XOM.US", "name": "Exxon Mobil", "sector": "Energy"},
    {"symbol": "CVX.US", "name": "Chevron Corp.", "sector": "Energy"},
    {"symbol": "CAT.US", "name": "Caterpillar Inc.", "sector": "Industrials"},
    {"symbol": "GE.US", "name": "GE Aerospace", "sector": "Industrials"},
    {"symbol": "LIN.US", "name": "Linde plc", "sector": "Materials"},
    {"symbol": "NEE.US", "name": "NextEra Energy", "sector": "Utilities"},
    {"symbol": "PLD.US", "name": "Prologis", "sector": "Real Estate"},
]

US_INDEX_DEFINITIONS: List[Dict[str, str]] = [
    {"symbol": "S&P 500", "name": "S&P 500", "yahoo": "^GSPC"},
    {"symbol": "NASDAQ 100", "name": "NASDAQ 100", "yahoo": "^NDX"},
    {"symbol": "DOW JONES", "name": "Dow Jones Industrial Average", "yahoo": "^DJI"},
    {"symbol": "RUSSELL 2000", "name": "Russell 2000 (small caps)", "yahoo": "^RUT"},
    {"symbol": "CBOE VIX", "name": "CBOE Volatility Index", "yahoo": "^VIX"},
]

# Sector performance via the Select Sector SPDR ETFs (the standard US sector proxies).
US_SECTOR_DEFINITIONS: List[Dict[str, str]] = [
    {"sector_name": "Technology (XLK)", "yahoo": "XLK", "sector": "Technology"},
    {"sector_name": "Communication (XLC)", "yahoo": "XLC", "sector": "Communication"},
    {"sector_name": "Consumer Discr. (XLY)", "yahoo": "XLY", "sector": "Consumer Discretionary"},
    {"sector_name": "Consumer Staples (XLP)", "yahoo": "XLP", "sector": "Consumer Staples"},
    {"sector_name": "Financials (XLF)", "yahoo": "XLF", "sector": "Financials"},
    {"sector_name": "Health Care (XLV)", "yahoo": "XLV", "sector": "Health Care"},
    {"sector_name": "Energy (XLE)", "yahoo": "XLE", "sector": "Energy"},
    {"sector_name": "Industrials (XLI)", "yahoo": "XLI", "sector": "Industrials"},
    {"sector_name": "Materials (XLB)", "yahoo": "XLB", "sector": "Materials"},
    {"sector_name": "Utilities (XLU)", "yahoo": "XLU", "sector": "Utilities"},
    {"sector_name": "Real Estate (XLRE)", "yahoo": "XLRE", "sector": "Real Estate"},
]

MARKETS = {
    "IN": {"name": "India (NSE/BSE)", "currency": "INR", "symbol": "₹", "benchmark": "NIFTY 50", "vix": "INDIA VIX",
           "tz": "Asia/Kolkata"},
    "US": {"name": "United States (NYSE/Nasdaq)", "currency": "USD", "symbol": "$", "benchmark": "S&P 500",
           "vix": "CBOE VIX", "tz": "America/New_York"},
}


def market_of(symbol: str) -> str:
    s = (symbol or "").upper().strip()
    if s.endswith(".US") or any(d["symbol"] == s for d in US_INDEX_DEFINITIONS):
        return "US"
    return "IN"


def us_symbol(ticker: str) -> str:
    """'aapl' -> 'AAPL.US' (Yahoo uses '-' for share classes, e.g. BRK-B)."""
    t = (ticker or "").upper().strip().replace(".", "-")
    return t if t.endswith(".US") else f"{t}.US"


_ALIASES = {
    "NIFTY": "NIFTY 50",
    "NIFTY50": "NIFTY 50",
    "BANKNIFTY": "NIFTY BANK",
    "NIFTYBANK": "NIFTY BANK",
    "VIX": "INDIA VIX",
    "INDIAVIX": "INDIA VIX",
    "NSEI": "NIFTY 50",
    "NSEBANK": "NIFTY BANK",
    "BSESN": "SENSEX",
}


def normalize_symbol(symbol: str) -> str:
    s = (symbol or "").upper().strip()
    if s.endswith(".US"):
        return s
    s = s.replace(".NS", "").replace(".BO", "")
    if s.startswith("^"):
        s = s[1:]
    return _ALIASES.get(s, s)


def index_definition(symbol: str) -> Optional[Dict[str, str]]:
    s = normalize_symbol(symbol)
    return next((d for d in INDEX_DEFINITIONS + US_INDEX_DEFINITIONS if d["symbol"] == s), None)


def stock_info(symbol: str) -> Optional[Dict]:
    s = normalize_symbol(symbol)
    return next((d for d in INDIAN_EQUITY_UNIVERSE + US_EQUITY_UNIVERSE if d["symbol"] == s), None)


def to_yahoo(symbol: str) -> str:
    raw = (symbol or "").upper().strip()
    if raw.startswith("^") or raw.endswith("=X") or raw.endswith("=F") or raw.endswith(".NS") or raw.endswith(".BO"):
        return raw
    if raw.endswith(".US"):
        return raw[:-3]
    idx = index_definition(raw)
    if idx:
        return idx["yahoo"]
    return f"{normalize_symbol(raw)}.NS"
