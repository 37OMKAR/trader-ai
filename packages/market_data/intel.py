"""
Market AI — Company & macro intelligence from live sources.

* Fundamentals (valuation, profitability, leverage, growth) -> yfinance Ticker.info
* Company news headlines                                   -> yfinance Ticker.news
* Global/India macro instruments                           -> yfinance quotes
* Shareholding and corporate actions                       -> yfinance holders/actions

All values are passed through as reported by the source, with the source named.
Missing fields stay None. Nothing is estimated or jittered.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from packages.market_data.cache import TTLCache
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.universe import MACRO_TICKERS, normalize_symbol, stock_info, to_yahoo

logger = logging.getLogger("market_ai.market_data.intel")
_cache = TTLCache()


def _f(v) -> Optional[float]:
    try:
        x = float(v)
        return None if x != x else x
    except (TypeError, ValueError):
        return None


def _pct(v) -> Optional[float]:
    x = _f(v)
    return round(x * 100, 2) if x is not None else None


async def get_fundamentals(symbol: str) -> Dict[str, Any]:
    ticker = to_yahoo(symbol)
    sym = normalize_symbol(symbol)

    async def _load():
        import yfinance as yf

        def _fetch():
            return yf.Ticker(ticker).info or {}

        try:
            info = await asyncio.to_thread(_fetch)
        except Exception as exc:
            raise MarketDataUnavailable(f"Yahoo fundamentals failed for {sym}: {exc}") from exc
        if not info or (info.get("regularMarketPrice") is None and info.get("trailingPE") is None
                        and info.get("marketCap") is None):
            raise MarketDataUnavailable(f"Yahoo has no fundamentals for {sym}")
        de = _f(info.get("debtToEquity"))
        meta = stock_info(sym) or {}
        return {
            "symbol": sym,
            "company_name": info.get("longName") or info.get("shortName") or meta.get("name") or sym,
            "sector": info.get("sector") or meta.get("sector"),
            "industry": info.get("industry"),
            "market_cap_cr": round(_f(info.get("marketCap")) / 1e7, 0) if _f(info.get("marketCap")) else None,
            "pe_ratio": round(_f(info.get("trailingPE")), 2) if _f(info.get("trailingPE")) else None,
            "forward_pe": round(_f(info.get("forwardPE")), 2) if _f(info.get("forwardPE")) else None,
            "pb_ratio": round(_f(info.get("priceToBook")), 2) if _f(info.get("priceToBook")) else None,
            "roe_pct": _pct(info.get("returnOnEquity")),
            "roa_pct": _pct(info.get("returnOnAssets")),
            "operating_margin_pct": _pct(info.get("operatingMargins")),
            "profit_margin_pct": _pct(info.get("profitMargins")),
            # Yahoo reports debtToEquity in percent (e.g. 45.2 means 0.452x)
            "debt_to_equity": round(de / 100, 2) if de is not None else None,
            "revenue_growth_pct": _pct(info.get("revenueGrowth")),
            "earnings_growth_pct": _pct(info.get("earningsGrowth")),
            "dividend_yield_pct": round(_f(info.get("dividendYield")), 2) if _f(info.get("dividendYield")) else None,
            "beta": round(_f(info.get("beta")), 2) if _f(info.get("beta")) else None,
            "eps_ttm": _f(info.get("trailingEps")),
            "book_value": _f(info.get("bookValue")),
            "analyst_target_mean": _f(info.get("targetMeanPrice")),
            "analyst_recommendation": info.get("recommendationKey"),
            "analyst_count": info.get("numberOfAnalystOpinions"),
            "business_summary": (info.get("longBusinessSummary") or "")[:700] or None,
            "data_source": "Yahoo Finance (company filings via Yahoo)",
        }

    return await _cache.get_or_load(f"fund:{ticker}", 1800.0, _load)


async def get_news(symbol: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Latest headlines for a stock or index. Returns [] if the source has none."""
    ticker = to_yahoo(symbol)

    async def _load():
        import yfinance as yf

        def _fetch():
            return yf.Ticker(ticker).news or []

        try:
            raw = await asyncio.to_thread(_fetch)
        except Exception as exc:
            logger.warning("Yahoo news failed for %s: %s", symbol, exc)
            return []
        items = []
        for n in raw:
            c = n.get("content", n)  # newer yfinance nests under "content"
            title = c.get("title")
            if not title:
                continue
            provider = c.get("provider") or {}
            url = (c.get("canonicalUrl") or {}).get("url") or c.get("link") or ""
            published = c.get("pubDate") or c.get("displayTime")
            if not published and c.get("providerPublishTime"):
                published = datetime.fromtimestamp(c["providerPublishTime"], tz=timezone.utc).isoformat()
            items.append({
                "title": title,
                "summary": (c.get("summary") or c.get("description") or "")[:400],
                "publisher": provider.get("displayName") if isinstance(provider, dict) else c.get("publisher"),
                "url": url,
                "published_at": published,
            })
        return items

    items = await _cache.get_or_load(f"news:{ticker}", 600.0, _load)
    return items[:limit]


async def get_macro_snapshot() -> Dict[str, Any]:
    """Live global/India macro instruments. Missing instruments are reported as None."""

    async def _load():
        import yfinance as yf

        tickers = list(MACRO_TICKERS.values())

        def _fetch():
            return yf.download(tickers=tickers, period="1mo", interval="1d", group_by="ticker",
                               auto_adjust=False, threads=True, progress=False)

        try:
            df = await asyncio.to_thread(_fetch)
        except Exception as exc:
            raise MarketDataUnavailable(f"Yahoo macro download failed: {exc}") from exc
        if df is None or df.empty:
            raise MarketDataUnavailable("Yahoo returned no macro data")
        snap: Dict[str, Any] = {}
        for name, t in MACRO_TICKERS.items():
            try:
                closes = df[t]["Close"].dropna()
            except KeyError:
                closes = None
            if closes is None or closes.empty:
                snap[name] = None
                continue
            last = float(closes.iloc[-1])
            prev = float(closes.iloc[-2]) if len(closes) > 1 else last
            first = float(closes.iloc[0])
            snap[name] = {
                "value": round(last, 3),
                "day_change_pct": round((last - prev) / prev * 100, 2) if prev else None,
                "month_change_pct": round((last - first) / first * 100, 2) if first else None,
            }
        if all(v is None for v in snap.values()):
            raise MarketDataUnavailable("No macro instruments returned data")
        snap["as_of"] = datetime.now(timezone.utc).isoformat()
        snap["data_source"] = "Yahoo Finance"
        return snap

    return await _cache.get_or_load("macro", 600.0, _load)


async def get_ownership_and_actions(symbol: str) -> Dict[str, Any]:
    ticker = to_yahoo(symbol)

    async def _load():
        import yfinance as yf

        def _fetch():
            t = yf.Ticker(ticker)
            out: Dict[str, Any] = {"major_holders": None, "corporate_actions": [], "upcoming": None}
            try:
                mh = t.major_holders
                if mh is not None and not mh.empty:
                    col = mh.columns[0]
                    out["major_holders"] = {str(k): _f(v) for k, v in mh[col].items()}
            except Exception:
                pass
            try:
                acts = t.actions
                if acts is not None and not acts.empty:
                    for idx, row in acts.tail(6).iloc[::-1].iterrows():
                        if _f(row.get("Dividends")):
                            out["corporate_actions"].append({"type": "Dividend", "amount": f"₹ {row['Dividends']:.2f} per share", "ex_date": idx.strftime("%Y-%m-%d")})
                        if _f(row.get("Stock Splits")):
                            out["corporate_actions"].append({"type": "Split", "ratio": float(row["Stock Splits"]), "ex_date": idx.strftime("%Y-%m-%d")})
            except Exception:
                pass
            try:
                cal = t.calendar
                if isinstance(cal, dict) and cal:
                    out["upcoming"] = {k: str(v) for k, v in cal.items()}
            except Exception:
                pass
            return out

        return await asyncio.to_thread(_fetch)

    return await _cache.get_or_load(f"own:{ticker}", 3600.0, _load)
