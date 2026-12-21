"""
Market AI — US (NYSE / Nasdaq) trading calendar, America/New_York.
Regular session 09:30-16:00 ET. Full-day NYSE holidays 2025-2027 (early 13:00 closes are not modelled).
Same interface as IndianMarketCalendar so callers can switch by market.
"""

from datetime import date, datetime, time, timedelta
from typing import Dict, Optional, Tuple

import pytz

from packages.shared_types.market_types import MarketSessionStatus

US_TIMEZONE = pytz.timezone("America/New_York")
PRE_MARKET_START = time(4, 0)
MARKET_OPEN = time(9, 30)
MARKET_CLOSE = time(16, 0)
AFTER_HOURS_END = time(20, 0)

NYSE_HOLIDAYS: Dict[date, str] = {
    date(2025, 1, 1): "New Year's Day", date(2025, 1, 9): "National Day of Mourning (President Carter)",
    date(2025, 1, 20): "Martin Luther King Jr. Day", date(2025, 2, 17): "Washington's Birthday",
    date(2025, 4, 18): "Good Friday", date(2025, 5, 26): "Memorial Day", date(2025, 6, 19): "Juneteenth",
    date(2025, 7, 4): "Independence Day", date(2025, 9, 1): "Labor Day", date(2025, 11, 27): "Thanksgiving Day",
    date(2025, 12, 25): "Christmas Day",
    date(2026, 1, 1): "New Year's Day", date(2026, 1, 19): "Martin Luther King Jr. Day",
    date(2026, 2, 16): "Washington's Birthday", date(2026, 4, 3): "Good Friday", date(2026, 5, 25): "Memorial Day",
    date(2026, 6, 19): "Juneteenth", date(2026, 7, 3): "Independence Day (observed)", date(2026, 9, 7): "Labor Day",
    date(2026, 11, 26): "Thanksgiving Day", date(2026, 12, 25): "Christmas Day",
    date(2027, 1, 1): "New Year's Day", date(2027, 1, 18): "Martin Luther King Jr. Day",
    date(2027, 2, 15): "Washington's Birthday", date(2027, 3, 26): "Good Friday", date(2027, 5, 31): "Memorial Day",
    date(2027, 6, 18): "Juneteenth (observed)", date(2027, 7, 5): "Independence Day (observed)",
    date(2027, 9, 6): "Labor Day", date(2027, 11, 25): "Thanksgiving Day", date(2027, 12, 24): "Christmas Day (observed)",
}


class USMarketCalendar:
    def __init__(self, tz=US_TIMEZONE):
        self.tz = tz

    def now_ist(self) -> datetime:  # name kept for interface compatibility: returns New York time
        return datetime.now(self.tz)

    now = now_ist

    def is_holiday(self, d: date) -> Tuple[bool, Optional[str]]:
        return (True, NYSE_HOLIDAYS[d]) if d in NYSE_HOLIDAYS else (False, None)

    def is_weekend(self, d: date) -> bool:
        return d.weekday() >= 5

    def is_trading_day(self, d: date) -> bool:
        return not self.is_weekend(d) and d not in NYSE_HOLIDAYS

    def _local(self, dt: Optional[datetime]) -> datetime:
        if dt is None:
            return self.now_ist()
        return self.tz.localize(dt) if dt.tzinfo is None else dt.astimezone(self.tz)

    def get_session_status(self, dt: Optional[datetime] = None) -> Tuple[MarketSessionStatus, str]:
        dt = self._local(dt)
        d, t = dt.date(), dt.time()
        if self.is_weekend(d):
            return MarketSessionStatus.WEEKEND, "Market Closed (Weekend)"
        hol, name = self.is_holiday(d)
        if hol:
            return MarketSessionStatus.HOLIDAY, f"Market Closed (Holiday: {name})"
        if PRE_MARKET_START <= t < MARKET_OPEN:
            return MarketSessionStatus.PRE_OPEN, "Pre-Market"
        if MARKET_OPEN <= t <= MARKET_CLOSE:
            return MarketSessionStatus.OPEN, "Regular Market Hours"
        if MARKET_CLOSE < t <= AFTER_HOURS_END:
            return MarketSessionStatus.POST_CLOSE, "After-Hours"
        return MarketSessionStatus.CLOSED, "Market Closed"

    def get_next_market_open(self, dt: Optional[datetime] = None) -> datetime:
        dt = self._local(dt)
        d = dt.date()
        if self.is_trading_day(d) and dt.time() < MARKET_OPEN:
            return self.tz.localize(datetime.combine(d, MARKET_OPEN))
        d += timedelta(days=1)
        while not self.is_trading_day(d):
            d += timedelta(days=1)
        return self.tz.localize(datetime.combine(d, MARKET_OPEN))

    def get_next_market_close(self, dt: Optional[datetime] = None) -> datetime:
        dt = self._local(dt)
        d = dt.date()
        if self.is_trading_day(d) and dt.time() < MARKET_CLOSE:
            return self.tz.localize(datetime.combine(d, MARKET_CLOSE))
        return self.tz.localize(datetime.combine(self.get_next_market_open(dt).date(), MARKET_CLOSE))


def calendar_for(market: str):
    from packages.market_calendar.calendar import IndianMarketCalendar
    return USMarketCalendar() if (market or "IN").upper() == "US" else IndianMarketCalendar()
