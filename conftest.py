"""
Test-suite setup. Tests run fully offline:
* DATA_PROVIDER=simulated  -> the labelled offline simulator instead of Yahoo/NSE
* a fake LongCat server     -> agents get realistic JSON without network or tokens
The real app never uses either: it runs on live data and the real LongCat API.
"""

import os
import sys
import tempfile

# Run tests in a scratch folder so reports, audio, DB files never land in the repo.
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.chdir(tempfile.mkdtemp(prefix="trader_pro_test_"))

os.environ["DATA_PROVIDER"] = "simulated"
os.environ["FIRM_BRAIN_PATH"] = os.path.join(tempfile.mkdtemp(prefix="firm_brain_"), "firm_brain.json")
os.environ.setdefault("LONGCAT_API_KEY", "test-key-not-real")
os.environ["TAVILY_API_KEY"] = ""
os.environ["TINYFISH_API_KEY"] = ""

import httpx  # noqa: E402
import pytest  # noqa: E402


def _nse_chain_payload():
    """Shape of NSE's /api/option-chain-indices response (values illustrative, for parser tests)."""
    from datetime import date, timedelta
    expiry = (date.today() + timedelta(days=7)).strftime("%d-%b-%Y")
    data = []
    for k in range(24000, 25050, 50):
        data.append({
            "strikePrice": k, "expiryDate": expiry,
            "CE": {"openInterest": 1000 + (k - 24000), "changeinOpenInterest": 50, "totalTradedVolume": 500,
                   "impliedVolatility": 14.5, "lastPrice": max(1.0, 24500 - k + 120), "change": 5, "pChange": 2.1},
            "PE": {"openInterest": 2000 - (k - 24000) // 2, "changeinOpenInterest": -20, "totalTradedVolume": 400,
                   "impliedVolatility": 15.2, "lastPrice": max(1.0, k - 24500 + 110), "change": -3, "pChange": -1.4},
        })
    return {"records": {"expiryDates": [expiry], "data": data, "underlyingValue": 24512.3, "timestamp": "test"}}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    from agents.llm_provider import LLMClient
    from agents.tests import fake_longcat
    from packages.market_data import intel
    from packages.market_data.errors import MarketDataUnavailable
    from packages.market_data.nse_client import nse_client

    monkeypatch.setattr(LLMClient, "default_transport", httpx.MockTransport(fake_longcat.handler))

    async def fundamentals(symbol):
        return {"symbol": symbol, "company_name": symbol, "pe_ratio": 24.1, "pb_ratio": 3.2, "roe_pct": 17.0,
                "debt_to_equity": 0.4, "revenue_growth_pct": 9.0, "earnings_growth_pct": 11.0,
                "data_source": "test fixture"}

    async def news(symbol, limit=8):
        return [{"title": f"{symbol} posts results", "summary": "", "publisher": "Test", "url": "", "published_at": None}]

    async def macro():
        return {"us_10y_yield": {"value": 4.2}, "brent_crude_usd": {"value": 75.0}, "usdinr": {"value": 88.0},
                "data_source": "test fixture"}

    async def ownership(symbol):
        return {"major_holders": None, "corporate_actions": [], "upcoming": None}

    async def chain(symbol):
        return _nse_chain_payload()

    async def no_fii():
        raise MarketDataUnavailable("offline test")

    monkeypatch.setattr(intel, "get_fundamentals", fundamentals)
    monkeypatch.setattr(intel, "get_news", news)
    monkeypatch.setattr(intel, "get_macro_snapshot", macro)
    monkeypatch.setattr(intel, "get_ownership_and_actions", ownership)
    monkeypatch.setattr(nse_client, "option_chain", chain)
    monkeypatch.setattr(nse_client, "fii_dii", no_fii)
