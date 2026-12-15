"""Market AI — data-layer errors.

Raised instead of inventing numbers. The API turns these into HTTP 503 so the
UI shows "data unavailable" rather than a made-up value.
"""


class MarketDataUnavailable(RuntimeError):
    """A live data source could not supply the requested data."""
