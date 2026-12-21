"""
Market AI — Market Intelligence & Prediction REST Endpoints
Deterministic calculations from Calendar, Market Data, Feature Engine, Regime Classifier, and ML Models.
"""

import logging
from datetime import datetime, date
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, Query, HTTPException

logger = logging.getLogger("market_ai.market")

from packages.shared_types.market_types import (
    Quote,
    IndexQuote,
    Candle,
    MarketBreadth,
    FiiDiiActivity,
    SectorPerformance,
    SymbolInfo,
    MarketStatusResponse,
    MarketRegimeState,
    MarketRegime,
)
from packages.market_calendar.calendar import IndianMarketCalendar, IST_TIMEZONE
from packages.market_data.provider import MarketDataProvider
from packages.market_data.factory import get_market_provider
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.universe import INDIAN_EQUITY_UNIVERSE
from packages.market_data import intel
from services.feature_engine.pipeline import FeaturePipeline
from apps.api.app.core.config import settings

router = APIRouter(prefix="/market", tags=["Market Intelligence"])

# Engine Singletons
calendar = IndianMarketCalendar()
feature_pipeline = FeaturePipeline()

market_provider: MarketDataProvider = get_market_provider()


def _mkt(market: str) -> str:
    m = (market or "IN").upper()
    if m not in ("IN", "US"):
        raise HTTPException(status_code=400, detail="market must be IN or US")
    return m


@router.get("/status", response_model=MarketStatusResponse)
async def get_market_status(market: str = Query("IN")):
    """Session status for India (IST) or the US (New York time)."""
    from packages.market_calendar.us_calendar import calendar_for
    cal = calendar_for(_mkt(market))
    tzname = "ET" if _mkt(market) == "US" else "IST"
    now_ist = cal.now_ist()
    calendar_ = cal
    status, session_name = calendar_.get_session_status(now_ist)
    is_open = (status.value == "OPEN" or status.value == "SPECIAL_SESSION")
    is_hol, hol_name = calendar_.is_holiday(now_ist.date())
    next_open = calendar_.get_next_market_open(now_ist)
    next_close = calendar_.get_next_market_close(now_ist)

    return MarketStatusResponse(
        status=status,
        is_open=is_open,
        ist_time=now_ist.strftime("%Y-%m-%d %H:%M:%S " + tzname),
        session_name=session_name,
        current_date=now_ist.strftime("%Y-%m-%d"),
        next_open=next_open.strftime("%Y-%m-%d %H:%M:%S " + tzname),
        next_close=next_close.strftime("%Y-%m-%d %H:%M:%S " + tzname),
        holiday_name=hol_name,
        trading_day=calendar_.is_trading_day(now_ist.date()),
    )


@router.get("/indices", response_model=List[IndexQuote])
async def get_indices(market: str = Query("IN")):
    """Benchmark indices: India (NIFTY 50, SENSEX, BANK NIFTY, ...) or US (S&P 500, NASDAQ 100, Dow, Russell, VIX)."""
    return await market_provider.get_index_quotes(_mkt(market))


@router.get("/indices/{symbol}/history", response_model=List[Candle])
async def get_index_history(
    symbol: str,
    timeframe: str = Query("1D", description="Timeframe: 1m, 5m, 15m, 1h, 1D"),
    limit: int = Query(100, ge=10, le=500, description="Number of candles"),
):
    """Fetch historical candlestick series for an index or stock."""
    return await market_provider.get_history(symbol=symbol, timeframe=timeframe, limit=limit)


@router.get("/quotes/{symbol}", response_model=Quote)
async def get_quote(symbol: str):
    """Fetch live/latest quote for any Indian stock or index."""
    return await market_provider.get_quote(symbol)


@router.get("/stocks", response_model=List[Quote])
async def get_stocks(limit: int = Query(30, ge=5, le=100), market: str = Query("IN")):
    """Live quotes for the tracked large caps of the chosen market."""
    symbols = await market_provider.get_symbols(limit=limit, market=_mkt(market))
    if hasattr(market_provider, "get_quotes_bulk"):
        bulk = await market_provider.get_quotes_bulk([s.symbol for s in symbols])
        return [bulk[s.symbol] for s in symbols if s.symbol in bulk]
    quotes = []
    for s in symbols:
        try:
            quotes.append(await market_provider.get_quote(s.symbol))
        except MarketDataUnavailable as exc:
            logger.warning("skipping %s: %s", s.symbol, exc)
    if not quotes:
        raise MarketDataUnavailable("no stock quotes available")
    return quotes


@router.get("/breadth", response_model=MarketBreadth)
async def get_market_breadth(market: str = Query("IN")):
    """Advance-decline statistics."""
    return await market_provider.get_market_breadth(_mkt(market))


@router.get("/fii-dii", response_model=FiiDiiActivity)
async def get_fii_dii():
    """Fetch institutional investment activity in INR Crores."""
    return await market_provider.get_fii_dii_activity()


@router.get("/sectors", response_model=List[SectorPerformance])
async def get_sectors(market: str = Query("IN")):
    """Sector performance: NIFTY sectoral indices (India) or Select Sector SPDR ETFs (US)."""
    return await market_provider.get_sector_performance(_mkt(market))


@router.get("/regime", response_model=MarketRegimeState)
async def get_market_regime(market: str = Query("IN")):
    """Regime from real trend evidence: 50/200-day averages, drawdown, 20-day return, VIX, breadth, flows (India)."""
    from services.regime_engine.trend_regime import compute_regime
    return await compute_regime(market_provider, _mkt(market))


@router.get("/features/{symbol}")
async def get_stock_features(symbol: str):
    """Computes full point-in-time feature snapshot for a given symbol."""
    from packages.market_data.universe import MARKETS, market_of
    quote = await market_provider.get_quote(symbol)
    candles = await market_provider.get_history(symbol, timeframe="1D", limit=60)
    bench = await market_provider.get_history(MARKETS[market_of(symbol)]["benchmark"], timeframe="1D", limit=60)
    return feature_pipeline.extract_features(symbol, quote, candles, bench)


def _log_prediction(p: dict) -> None:
    """Append-only log the Backtest Agency grades later (excess return vs the benchmark)."""
    import json
    from pathlib import Path
    path = Path("artifacts/predictions/log.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {k: p[k] for k in ("symbol", "as_of", "price", "horizon", "probability_outperform", "direction")}
    rec.update({"market": p["model_card"]["market"], "test_auc": p["model_card"]["test_auc"],
                "logged_at": datetime.now(IST_TIMEZONE).isoformat()})
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


async def _signal(symbol: str, horizon: str) -> dict:
    from packages.market_data.universe import market_of, normalize_symbol
    from services.prediction_engine import learned
    sym = normalize_symbol(symbol)
    model = await learned.get_model(market_provider, market_of(sym), horizon)
    out = learned.score(model, sym)
    try:
        _log_prediction(out)
    except OSError as exc:
        logger.warning("prediction log write failed: %s", exc)
    return out


@router.get("/predictions/{symbol}")
async def get_stock_predictions(symbol: str, horizon: str = Query("5D", pattern="^(1D|5D|20D)$")):
    """Probability the stock beats its benchmark over the horizon, from a walk-forward-tested logistic model.
    The model card (test accuracy, AUC, base rate) comes with every answer."""
    return await _signal(symbol, horizon)


@router.get("/model-card")
async def get_model_card(market: str = Query("IN"), horizon: str = Query("5D", pattern="^(1D|5D|20D)$")):
    """How the signal model was trained and how it scored on data it never saw."""
    from services.prediction_engine import learned
    m = await learned.get_model(market_provider, _mkt(market), horizon)
    return {**m["card"], "stocks_failed_detail": m["failed"]}


@router.get("/predictions")
async def get_recent_predictions(limit: int = Query(20, ge=1, le=200)):
    """Most recent signals from the append-only log (the Backtest Agency grades these)."""
    import json
    from pathlib import Path
    path = Path("artifacts/predictions/log.jsonl")
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(x) for x in reversed(lines) if x.strip()]


@router.get("/predictions-batch")
async def get_predictions_batch(
    symbols: str = Query(..., description="Comma-separated symbols"),
    horizon: str = Query("5D", pattern="^(1D|5D|20D)$"),
):
    """Signals for several symbols in one round-trip (one shared model per market and horizon)."""
    import asyncio
    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not symbol_list:
        return []
    if len(symbol_list) > 50:
        raise HTTPException(status_code=400, detail="At most 50 symbols per batch call.")
    results = await asyncio.gather(*[_signal(sym, horizon) for sym in symbol_list], return_exceptions=True)
    return [r if not isinstance(r, Exception) else {"symbol": sym, "error": str(r)} for sym, r in zip(symbol_list, results)]


@router.get("/stocks/{symbol}/details")
async def get_stock_details(symbol: str):
    """
    Returns comprehensive deep-dive stock profile matching Phase 5 requirements:
    Quote, Financial Ratios, Technical Overview, Delivery stats, Features, and AI Prediction.
    """
    from packages.market_data.universe import MARKETS, market_of, normalize_symbol, stock_info as _info
    symbol_upper = normalize_symbol(symbol)
    mkt = market_of(symbol_upper)
    quote = await market_provider.get_quote(symbol_upper)
    candles = await market_provider.get_history(symbol_upper, timeframe="1D", limit=60)
    bench_candles = await market_provider.get_history(MARKETS[mkt]["benchmark"], timeframe="1D", limit=60)
    features = feature_pipeline.extract_features(symbol_upper, quote, candles, bench_candles)
    try:
        prediction = await _signal(symbol_upper, "5D")
    except MarketDataUnavailable as exc:
        prediction = {"unavailable": str(exc)}
    stock_info = _info(symbol_upper)
    try:
        fundamentals = await intel.get_fundamentals(symbol_upper)
    except MarketDataUnavailable as exc:
        fundamentals = {"unavailable": str(exc)}
    try:
        ownership = await intel.get_ownership_and_actions(symbol_upper)
    except Exception as exc:  # noqa: BLE001
        ownership = {"unavailable": str(exc)}

    return {
        "symbol": symbol_upper,
        "name": (stock_info or {}).get("name") or fundamentals.get("company_name") or symbol_upper,
        "sector": (stock_info or {}).get("sector") or fundamentals.get("sector"),
        "lot_size": (stock_info or {}).get("lot"),
        "market": mkt, "currency": MARKETS[mkt]["currency"],
        "quote": quote,
        "features": features,
        "prediction": prediction,
        "fundamentals": fundamentals,
        "shareholding_pattern": ownership.get("major_holders"),
        "corporate_actions": ownership.get("corporate_actions", []),
        "upcoming_events": ownership.get("upcoming"),
        "data_provider": market_provider.provider_name,
    }
