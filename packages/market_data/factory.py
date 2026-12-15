"""
Market AI — single place that decides which market data provider runs.

DATA_PROVIDER=live       (default) Yahoo Finance + NSE India, real data only.
DATA_PROVIDER=simulated  Offline simulator, used by the automated test-suite.
                         Every quote it returns is labelled SIMULATED.
"""

import os
from functools import lru_cache

from packages.market_data.provider import MarketDataProvider


@lru_cache(maxsize=1)
def get_market_provider() -> MarketDataProvider:
    mode = os.getenv("DATA_PROVIDER", "live").lower()
    if mode in ("simulated", "development", "dev", "test"):
        from packages.market_data.development_provider import DevelopmentMarketDataProvider

        return DevelopmentMarketDataProvider()
    from packages.market_data.yahoo_provider import YahooFinanceMarketDataProvider

    return YahooFinanceMarketDataProvider()


def is_simulated() -> bool:
    return os.getenv("DATA_PROVIDER", "live").lower() in ("simulated", "development", "dev", "test")
