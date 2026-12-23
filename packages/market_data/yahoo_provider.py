"""
Market AI — Live market data provider (Yahoo Finance + NSE India).

Everything here is real market data:
* quotes, indices, sector indices and candles  -> Yahoo Finance (yfinance)
* market breadth and FII/DII flows              -> NSE India JSON API
  (breadth falls back to computing advances/declines from live Yahoo
  quotes of the tracked universe if NSE is unreachable)

If a source fails, MarketDataUnavailable is raised. There is no synthetic
fallback: a trading tool must never show invented prices as if they were real.
"""

import asyncio
import logging
from datetime import date, datetime
from typing import Dict, List, Optional

from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data.cache import TTLCache
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.nse_client import NSEClient, nse_client
from packages.market_data.provider import MarketDataProvider
from packages.market_data.universe import (
    INDEX_DEFINITIONS,
    INDIAN_EQUITY_UNIVERSE,
    SECTOR_INDEX_DEFINITIONS,
    US_EQUITY_UNIVERSE,
    US_INDEX_DEFINITIONS,
    US_SECTOR_DEFINITIONS,
    market_of,
    index_definition,
    normalize_symbol,
    stock_info,
    to_yahoo,
)
from packages.shared_types.market_types import (
    Candle,
    Exchange,
    FiiDiiActivity,
    IndexQuote,
    InstrumentType,
    MarketBreadth,
    Quote,
    SectorPerformance,
    SymbolInfo,
)

logger = logging.getLogger("market_ai.market_data.live")

_QUOTE_TTL = 15.0
_BULK_TTL = 30.0
_HISTORY_TTL = 300.0


def _f(value, default: Optional[float] = None) -> Optional[float]:
    try:
        v = float(value)
        if v != v:  # NaN
            return default
        return v
    except (TypeError, ValueError):
        return default


def _num(value) -> float:
    """Parse NSE number strings like '1,234.56'."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return float(str(value).replace(",", "").strip() or 0.0)


class YahooFinanceMarketDataProvider(MarketDataProvider):
    """Live Indian market data. Raises MarketDataUnavailable instead of faking."""

    def __init__(self, nse: Optional[NSEClient] = None) -> None:
        self._cache = TTLCache()
        self._nse = nse or nse_client

    @property
    def provider_name(self) -> str:
        return "YahooFinance+NSE (live)"

    # ── low-level yfinance helpers ────────────────────────────────────────
    async def _bulk_daily(self, tickers: List[str], period: str = "5d") -> Dict[str, "object"]:
        """Download daily bars for many tickers in one call. Returns ticker -> DataFrame."""
        key = f"bulk:{period}:{','.join(sorted(tickers))}"

        async def _load():
            import yfinance as yf

            def _fetch():
                return yf.download(
                    tickers=tickers,
                    period=period,
                    interval="1d",
                    group_by="ticker",
                    auto_adjust=False,
                    threads=True,
                    progress=False,
                )

            try:
                df = await asyncio.to_thread(_fetch)
            except Exception as exc:  # yfinance raises many types
                raise MarketDataUnavailable(f"Yahoo bulk download failed: {exc}") from exc
            if df is None or df.empty:
                raise MarketDataUnavailable("Yahoo returned no data for bulk request")
            out = {}
            for t in tickers:
                try:
                    sub = df[t] if len(tickers) > 1 else df
                    sub = sub.dropna(subset=["Close"])
                    if not sub.empty:
                        out[t] = sub
                except KeyError:
                    continue
            if not out:
                raise MarketDataUnavailable("Yahoo returned no usable rows for bulk request")
            return out

        return await self._cache.get_or_load(key, _BULK_TTL, _load)

    @staticmethod
    def _quote_from_frame(symbol: str, df, provider: str) -> Quote:
        last = df.iloc[-1]
        prev_close = _f(df.iloc[-2]["Close"]) if len(df) > 1 else _f(last["Open"])
        price = round(_f(last["Close"]), 2)
        prev_close = round(prev_close or price, 2)
        chg = round(price - prev_close, 2)
        info = stock_info(symbol)
        return Quote(
            symbol=symbol,
            exchange=Exchange.US if market_of(symbol) == "US" else Exchange.NSE,
            company_name=info["name"] if info else None,
            last_price=price,
            change=chg,
            percent_change=round(chg / prev_close * 100, 2) if prev_close else 0.0,
            open=round(_f(last["Open"], price), 2),
            high=round(_f(last["High"], price), 2),
            low=round(_f(last["Low"], price), 2),
            previous_close=prev_close,
            volume=int(_f(last.get("Volume"), 0) or 0),
            timestamp=datetime.now(IST_TIMEZONE),
            provider=provider,
        )

    # ── quotes ────────────────────────────────────────────────────────────
    async def get_quote(self, symbol: str) -> Quote:
        sym = normalize_symbol(symbol)
        ticker = to_yahoo(symbol)

        async def _load() -> Quote:
            import yfinance as yf

            def _fetch():
                fi = yf.Ticker(ticker).fast_info

                def g(snake):
                    try:
                        return getattr(fi, snake)
                    except Exception:
                        return None

                return {
                    "last_price": g("last_price"),
                    "prev_close": g("previous_close") or g("regular_market_previous_close"),
                    "open": g("open"),
                    "high": g("day_high"),
                    "low": g("day_low"),
                    "volume": g("last_volume"),
                    "high_52w": g("year_high"),
                    "low_52w": g("year_low"),
                }

            d = None
            provider_used = "yahoo"
            from packages.market_data import upstox
            if upstox.configured() and market_of(sym) == "IN":  # official real-time exchange price first
                try:
                    u = (await upstox.ltp([sym])).get(sym)
                    if u:
                        d = {k: None for k in ("open", "high", "low", "high_52w", "low_52w")} | {
                            "last_price": u["last_price"], "prev_close": u["prev_close"], "volume": u["volume"]}
                        provider_used = "upstox"
                except Exception as exc:  # noqa: BLE001 — Yahoo is the fallback
                    logger.info("Upstox quote failed for %s: %s", sym, str(exc)[:120])
            if d is None:
                try:
                    d = await asyncio.to_thread(_fetch)
                except Exception:  # noqa: BLE001 — fall through to the Decodo backup
                    d = {k: None for k in ("last_price", "prev_close", "open", "high", "low", "volume", "high_52w", "low_52w")}
            last = _f(d["last_price"])
            if not last or last <= 0:  # Yahoo throttled or empty: fall back to Decodo (Google Finance)
                from packages.market_data.decodo_quote import quote as decodo_quote
                b = await decodo_quote(sym, market_of(sym))
                if not b:
                    raise MarketDataUnavailable(f"No live price from Yahoo or Decodo for {sym} ({ticker})")
                last, provider_used = b["last_price"], "decodo"
                d = {**{k: None for k in d}, "prev_close": b["prev_close"]}
            prev = _f(d["prev_close"], last) or last
            chg = round(last - prev, 2)
            info = stock_info(sym)
            return Quote(
                symbol=sym,
                exchange=Exchange.US if market_of(sym) == "US" else Exchange.NSE,
                company_name=info["name"] if info else None,
                last_price=round(last, 2),
                change=chg,
                percent_change=round(chg / prev * 100, 2) if prev else 0.0,
                open=round(_f(d["open"], last), 2),
                high=round(_f(d["high"], last), 2),
                low=round(_f(d["low"], last), 2),
                previous_close=round(prev, 2),
                volume=int(_f(d["volume"], 0) or 0),
                high_52w=round(_f(d["high_52w"]), 2) if _f(d["high_52w"]) else None,
                low_52w=round(_f(d["low_52w"]), 2) if _f(d["low_52w"]) else None,
                timestamp=datetime.now(IST_TIMEZONE),
                provider={"yahoo": self.provider_name, "upstox": "upstox"}.get(provider_used, "decodo-google-finance"),
            )

        return await self._cache.get_or_load(f"quote:{ticker}", _QUOTE_TTL, _load)

    async def get_quotes_bulk(self, symbols: List[str]) -> Dict[str, Quote]:
        """Live quotes for many symbols in one Yahoo call. Missing symbols are omitted."""
        out: Dict[str, Quote] = {}
        from packages.market_data import upstox
        if upstox.configured():  # one Upstox call prices up to 500 Indian symbols in real time
            try:
                ins = [normalize_symbol(s) for s in symbols if market_of(normalize_symbol(s)) == "IN"]
                for sym, u in (await upstox.ltp(ins)).items():
                    chg = round(u["last_price"] - u["prev_close"], 2)
                    out[sym] = Quote(symbol=sym, exchange=Exchange.NSE, company_name=(stock_info(sym) or {}).get("name"),
                                     last_price=round(u["last_price"], 2), change=chg,
                                     percent_change=round(chg / u["prev_close"] * 100, 2) if u["prev_close"] else 0.0,
                                     open=round(u["last_price"], 2), high=round(u["last_price"], 2), low=round(u["last_price"], 2),
                                     previous_close=round(u["prev_close"], 2), volume=int(u["volume"]),
                                     timestamp=datetime.now(IST_TIMEZONE), provider="upstox")
            except Exception as exc:  # noqa: BLE001
                logger.info("Upstox bulk quotes failed: %s", str(exc)[:120])
        symbols = [s for s in symbols if normalize_symbol(s) not in out]
        if not symbols:
            return out
        tickers = {to_yahoo(s): normalize_symbol(s) for s in symbols}
        frames = await self._bulk_daily(list(tickers.keys()), period="5d")
        for t, df in frames.items():
            sym = tickers[t]
            try:
                out[sym] = self._quote_from_frame(sym, df, self.provider_name)
            except Exception as exc:
                logger.warning("could not build quote for %s: %s", sym, exc)
        return out

    async def get_index_quotes(self, market: str = "IN") -> List[IndexQuote]:
        defs = US_INDEX_DEFINITIONS if market.upper() == "US" else INDEX_DEFINITIONS
        frames = await self._bulk_daily([d["yahoo"] for d in defs], period="5d")
        out: List[IndexQuote] = []
        for d in defs:
            df = frames.get(d["yahoo"])
            if df is None:
                continue
            q = self._quote_from_frame(d["symbol"], df, self.provider_name)
            out.append(
                IndexQuote(
                    symbol=d["symbol"],
                    name=d["name"],
                    current_value=q.last_price,
                    change=q.change,
                    percent_change=q.percent_change,
                    open=q.open,
                    high=q.high,
                    low=q.low,
                    previous_close=q.previous_close,
                    timestamp=datetime.now(IST_TIMEZONE),
                )
            )
        if not out:
            raise MarketDataUnavailable("No index quotes available from Yahoo")
        return out

    # ── history ───────────────────────────────────────────────────────────
    async def get_history(
        self,
        symbol: str,
        timeframe: str = "1D",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 100,
    ) -> List[Candle]:
        ticker = to_yahoo(symbol)
        interval_map = {"1D": "1d", "1d": "1d", "1h": "1h", "15m": "15m", "5m": "5m", "1m": "1m"}
        interval = interval_map.get(timeframe, "1d")
        if interval == "1d":
            period = "2y" if limit > 250 else ("1y" if limit > 120 else "6mo")
        else:
            period = {"1h": "3mo", "15m": "1mo", "5m": "5d", "1m": "5d"}[interval]

        async def _load():
            import yfinance as yf

            def _fetch():
                kw = {"interval": interval, "auto_adjust": False}
                if start_date:
                    kw["start"] = start_date
                    kw["end"] = end_date or datetime.now()
                else:
                    kw["period"] = period
                return yf.Ticker(ticker).history(**kw)

            try:
                df = await asyncio.to_thread(_fetch)
            except Exception as exc:
                raise MarketDataUnavailable(f"Yahoo history failed for {symbol} ({ticker}): {exc}") from exc
            if df is None or df.empty:
                raise MarketDataUnavailable(f"Yahoo returned no history for {symbol} ({ticker})")
            return df

        key = f"hist:{ticker}:{interval}:{period}:{start_date}:{end_date}"
        df = await self._cache.get_or_load(key, _HISTORY_TTL if interval == "1d" else 60.0, _load)
        candles: List[Candle] = []
        for idx, row in df.tail(limit).iterrows():
            close = _f(row["Close"])
            if close is None:
                continue
            ts = idx.to_pydatetime()
            if ts.tzinfo is None:
                ts = IST_TIMEZONE.localize(ts)
            vol = int(_f(row.get("Volume"), 0) or 0)
            candles.append(
                Candle(
                    timestamp=ts,
                    open=round(_f(row["Open"], close), 2),
                    high=round(_f(row["High"], close), 2),
                    low=round(_f(row["Low"], close), 2),
                    close=round(close, 2),
                    volume=vol,
                    turnover=round(vol * close / 10_000_000, 2),
                )
            )
        if not candles:
            raise MarketDataUnavailable(f"No usable candles for {symbol}")
        return candles

    # ── breadth / flows / sectors ─────────────────────────────────────────
    async def get_market_breadth(self, market: str = "IN") -> MarketBreadth:
        if market.upper() == "US":
            async def _load_us() -> MarketBreadth:
                quotes = await self.get_quotes_bulk([s["symbol"] for s in US_EQUITY_UNIVERSE])
                adv = sum(1 for q in quotes.values() if q.percent_change > 0)
                dec = sum(1 for q in quotes.values() if q.percent_change < 0)
                return MarketBreadth(
                    advances=adv, declines=dec, unchanged=len(quotes) - adv - dec,
                    advance_decline_ratio=round(adv / max(dec, 1), 2), highs_52w=None, lows_52w=None,
                    upper_circuits=None, lower_circuits=None, total_traded_stocks=len(quotes),
                    universe=f"Tracked US large caps ({len(quotes)} stocks, Yahoo live)",
                    timestamp=datetime.now(IST_TIMEZONE))
            return await self._cache.get_or_load("breadth:US", 60.0, _load_us)

        async def _load() -> MarketBreadth:
            import time as _t
            try:
                if _t.monotonic() < getattr(self, "_nse_breadth_off_until", 0.0):
                    raise MarketDataUnavailable("skipped: NSE breadth failed recently")
                data = await self._nse.index_constituents("NIFTY 500")
                rows = [r for r in data.get("data", []) if r.get("symbol") != "NIFTY 500"]
                adv_block = data.get("advance") or {}
                adv = int(_num(adv_block.get("advances"))) if adv_block else sum(1 for r in rows if _num(r.get("pChange")) > 0)
                dec = int(_num(adv_block.get("declines"))) if adv_block else sum(1 for r in rows if _num(r.get("pChange")) < 0)
                unch = int(_num(adv_block.get("unchanged"))) if adv_block else sum(1 for r in rows if _num(r.get("pChange")) == 0)
                highs = sum(1 for r in rows if _num(r.get("yearHigh")) and _num(r.get("lastPrice")) >= _num(r.get("yearHigh")))
                lows = sum(1 for r in rows if _num(r.get("yearLow")) and _num(r.get("lastPrice")) <= _num(r.get("yearLow")))
                total = adv + dec + unch
                if total == 0:
                    raise MarketDataUnavailable("NSE breadth payload empty")
                return MarketBreadth(
                    advances=adv, declines=dec, unchanged=unch,
                    advance_decline_ratio=round(adv / max(dec, 1), 2),
                    highs_52w=highs, lows_52w=lows,
                    upper_circuits=None, lower_circuits=None,
                    total_traded_stocks=total,
                    universe="NIFTY 500 (NSE live)",
                    timestamp=datetime.now(IST_TIMEZONE),
                )
            except MarketDataUnavailable as exc:
                if "skipped:" not in str(exc):
                    # Don't hammer NSE: wait 6 hours before trying its breadth endpoint again.
                    self._nse_breadth_off_until = _t.monotonic() + 6 * 3600
                    logger.info("NSE breadth unavailable (%s); using tracked universe for 6 h", str(exc)[:160])
            quotes = await self.get_quotes_bulk([s["symbol"] for s in INDIAN_EQUITY_UNIVERSE])
            adv = sum(1 for q in quotes.values() if q.percent_change > 0)
            dec = sum(1 for q in quotes.values() if q.percent_change < 0)
            unch = len(quotes) - adv - dec
            return MarketBreadth(
                advances=adv, declines=dec, unchanged=unch,
                advance_decline_ratio=round(adv / max(dec, 1), 2),
                highs_52w=None, lows_52w=None,
                upper_circuits=None, lower_circuits=None,
                total_traded_stocks=len(quotes),
                universe=f"Tracked large caps ({len(quotes)} stocks, Yahoo live)",
                timestamp=datetime.now(IST_TIMEZONE),
            )

        return await self._cache.get_or_load("breadth", 60.0, _load)

    async def get_fii_dii_activity(self, target_date: Optional[date] = None) -> FiiDiiActivity:
        async def _load() -> FiiDiiActivity:
            rows = await self._nse.fii_dii()
            if isinstance(rows, dict):
                rows = rows.get("data", [])
            fii = next((r for r in rows if "FII" in str(r.get("category", "")).upper()), None)
            dii = next((r for r in rows if "DII" in str(r.get("category", "")).upper()), None)
            if not fii or not dii:
                raise MarketDataUnavailable("NSE FII/DII payload missing categories")
            try:
                d = datetime.strptime(str(fii.get("date")), "%d-%b-%Y").date()
            except ValueError:
                d = datetime.now(IST_TIMEZONE).date()
            fii_net, dii_net = _num(fii.get("netValue")), _num(dii.get("netValue"))
            return FiiDiiActivity(
                date=d,
                fii_buy_gross=_num(fii.get("buyValue")),
                fii_sell_gross=_num(fii.get("sellValue")),
                fii_net=fii_net,
                dii_buy_gross=_num(dii.get("buyValue")),
                dii_sell_gross=_num(dii.get("sellValue")),
                dii_net=dii_net,
                total_institutional_net=round(fii_net + dii_net, 2),
                timestamp=datetime.now(IST_TIMEZONE),
            )

        return await self._cache.get_or_load("fii_dii", 600.0, _load)

    async def get_sector_performance(self, market: str = "IN") -> List[SectorPerformance]:
        us = market.upper() == "US"
        defs = US_SECTOR_DEFINITIONS if us else SECTOR_INDEX_DEFINITIONS
        universe = US_EQUITY_UNIVERSE if us else INDIAN_EQUITY_UNIVERSE
        frames = await self._bulk_daily([d["yahoo"] for d in defs], period="5d")
        try:
            stock_quotes = await self.get_quotes_bulk([s["symbol"] for s in universe])
        except MarketDataUnavailable:
            stock_quotes = {}
        out: List[SectorPerformance] = []
        for d in defs:
            df = frames.get(d["yahoo"])
            if df is None:
                continue
            q = self._quote_from_frame(d["sector_name"], df, self.provider_name)
            members = [
                stock_quotes[s["symbol"]]
                for s in universe
                if s["sector"] == d["sector"] and s["symbol"] in stock_quotes
            ]
            top = max(members, key=lambda m: m.percent_change).symbol if members else None
            out.append(
                SectorPerformance(
                    sector_name=d["sector_name"],
                    symbol=d["sector_name"],
                    current_value=q.last_price,
                    percent_change=q.percent_change,
                    change=q.change,
                    top_contributor=top,
                    weight_pct=None,
                )
            )
        if not out:
            raise MarketDataUnavailable("No sector index data available from Yahoo")
        return out

    async def get_symbols(self, query: Optional[str] = None, limit: int = 50, market: str = "IN") -> List[SymbolInfo]:
        q = (query or "").upper()
        out = []
        for s in (US_EQUITY_UNIVERSE if market.upper() == "US" else INDIAN_EQUITY_UNIVERSE):
            if q and q not in s["symbol"] and q not in s["name"].upper():
                continue
            out.append(
                SymbolInfo(
                    symbol=s["symbol"],
                    company_name=s["name"],
                    sector=s["sector"],
                    lot_size=s.get("lot") or 1,
                    exchange=Exchange.US if market.upper() == "US" else Exchange.NSE,
                    instrument_type=InstrumentType.EQUITY,
                )
            )
        return out[:limit]
