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
from services.regime_engine.classifier import MarketRegimeClassifier
from services.prediction_engine.models import MLPredictionEngine
from services.prediction_engine.registry import PredictionRegistry
from apps.api.app.core.config import settings

router = APIRouter(prefix="/market", tags=["Market Intelligence"])

# Engine Singletons
calendar = IndianMarketCalendar()
feature_pipeline = FeaturePipeline()
regime_classifier = MarketRegimeClassifier()
prediction_engine = MLPredictionEngine()

market_provider: MarketDataProvider = get_market_provider()


@router.get("/status", response_model=MarketStatusResponse)
async def get_market_status():
    """Returns the current Indian market session status and IST timing."""
    now_ist = calendar.now_ist()
    status, session_name = calendar.get_session_status(now_ist)
    is_open = (status.value == "OPEN" or status.value == "SPECIAL_SESSION")
    is_hol, hol_name = calendar.is_holiday(now_ist.date())
    next_open = calendar.get_next_market_open(now_ist)
    next_close = calendar.get_next_market_close(now_ist)

    return MarketStatusResponse(
        status=status,
        is_open=is_open,
        ist_time=now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        session_name=session_name,
        current_date=now_ist.strftime("%Y-%m-%d"),
        next_open=next_open.strftime("%Y-%m-%d %H:%M:%S IST"),
        next_close=next_close.strftime("%Y-%m-%d %H:%M:%S IST"),
        holiday_name=hol_name,
        trading_day=calendar.is_trading_day(now_ist.date()),
    )


@router.get("/indices", response_model=List[IndexQuote])
async def get_indices():
    """Fetch quotes for key Indian benchmark indices (NIFTY 50, SENSEX, BANK NIFTY, FINNIFTY, INDIA VIX)."""
    return await market_provider.get_index_quotes()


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
async def get_stocks(limit: int = Query(30, ge=5, le=100)):
    """Fetch live quotes for top Indian equities universe."""
    symbols = await market_provider.get_symbols(limit=limit)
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
async def get_market_breadth():
    """Fetch current market advance-decline statistics."""
    return await market_provider.get_market_breadth()


@router.get("/fii-dii", response_model=FiiDiiActivity)
async def get_fii_dii():
    """Fetch institutional investment activity in INR Crores."""
    return await market_provider.get_fii_dii_activity()


@router.get("/sectors", response_model=List[SectorPerformance])
async def get_sectors():
    """Fetch sector performance metrics for NIFTY sectoral indices."""
    return await market_provider.get_sector_performance()


@router.get("/regime", response_model=MarketRegimeState)
async def get_market_regime():
    """
    Returns current Indian Market Regime evaluation computed dynamically
    from NIFTY, BANK NIFTY, India VIX, Market Breadth, and FII/DII liquidity.
    """
    indices = await market_provider.get_index_quotes()
    nifty = next((i for i in indices if i.symbol == "NIFTY 50"), indices[0])
    bank = next((i for i in indices if "BANK" in i.symbol), nifty)
    vix = next((i for i in indices if "VIX" in i.symbol), None)
    breadth = await market_provider.get_market_breadth()
    try:
        fii_dii = await market_provider.get_fii_dii_activity()
    except MarketDataUnavailable as exc:
        logger.info("regime: FII/DII unavailable (%s)", exc)
        fii_dii = None
    usdinr = brent = None
    try:
        macro = await intel.get_macro_snapshot()
        usdinr = (macro.get("usdinr") or {}).get("value")
        brent = (macro.get("brent_crude_usd") or {}).get("value")
    except MarketDataUnavailable as exc:
        logger.info("regime: macro unavailable (%s)", exc)

    return regime_classifier.evaluate_regime(nifty, bank, vix, breadth, fii_dii, usdinr=usdinr, brent_crude=brent)


@router.get("/features/{symbol}")
async def get_stock_features(symbol: str):
    """Computes full point-in-time feature snapshot for a given symbol."""
    quote = await market_provider.get_quote(symbol)
    candles = await market_provider.get_history(symbol, timeframe="1D", limit=40)
    nifty_candles = await market_provider.get_history("NIFTY 50", timeframe="1D", limit=40)
    return feature_pipeline.extract_features(symbol, quote, candles, nifty_candles)


@router.get("/predictions/{symbol}")
async def get_stock_predictions(symbol: str, horizon: str = Query("5D", pattern="^(1D|5D|20D)$")):
    """Generates and logs an immutable ML directional prediction for a stock."""
    quote = await market_provider.get_quote(symbol)
    candles = await market_provider.get_history(symbol, timeframe="1D", limit=40)
    nifty_candles = await market_provider.get_history("NIFTY 50", timeframe="1D", limit=40)
    
    features = feature_pipeline.extract_features(symbol, quote, candles, nifty_candles)
    regime_state = await get_market_regime()
    
    prediction = prediction_engine.predict(
        symbol=symbol,
        features=features,
        horizon=horizon,
        current_regime=regime_state.regime,
    )
    
    # Record to immutable database registry
    try:
        await PredictionRegistry.record_prediction(prediction)
    except Exception as exc:
        logger.warning("prediction registry write failed for %s: %s", symbol, exc)

    return prediction


@router.get("/predictions")
async def get_recent_predictions(limit: int = Query(20, ge=1, le=100)):
    """Retrieves recent predictions from the immutable registry."""
    return await PredictionRegistry.get_recent_predictions(limit=limit)


@router.get("/predictions-batch")
async def get_predictions_batch(
    symbols: str = Query(..., description="Comma-separated list of symbols (e.g. RELIANCE,TCS,HDFCBANK)"),
    horizon: str = Query("5D", pattern="^(1D|5D|20D)$"),
):
    """Generate directional predictions for several symbols in one round-trip.

    Introduced so the AI Predictions UI stops firing N serial requests
    (one per symbol) on every tab-open.
    """
    import asyncio
    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not symbol_list:
        return []
    if len(symbol_list) > 50:
        raise HTTPException(status_code=400, detail="At most 50 symbols per batch call.")
    results = await asyncio.gather(
        *[get_stock_predictions(sym, horizon) for sym in symbol_list],
        return_exceptions=True,
    )
    return [
        r if not isinstance(r, Exception) else {"symbol": sym, "error": str(r)}
        for sym, r in zip(symbol_list, results)
    ]


@router.get("/stocks/{symbol}/details")
async def get_stock_details(symbol: str):
    """
    Returns comprehensive deep-dive stock profile matching Phase 5 requirements:
    Quote, Financial Ratios, Technical Overview, Delivery stats, Features, and AI Prediction.
    """
    symbol_upper = symbol.upper()
    quote = await market_provider.get_quote(symbol_upper)
    candles = await market_provider.get_history(symbol_upper, timeframe="1D", limit=40)
    nifty_candles = await market_provider.get_history("NIFTY 50", timeframe="1D", limit=40)
    
    features = feature_pipeline.extract_features(symbol_upper, quote, candles, nifty_candles)
    regime_state = await get_market_regime()
    prediction = prediction_engine.predict(symbol_upper, features, horizon="5D", current_regime=regime_state.regime)
    
    stock_info = next((s for s in INDIAN_EQUITY_UNIVERSE if s["symbol"] == symbol_upper), None)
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
        "lot_size": stock_info["lot"] if stock_info else None,
        "quote": quote,
        "features": features,
        "prediction": prediction,
        "fundamentals": fundamentals,
        "shareholding_pattern": ownership.get("major_holders"),
        "corporate_actions": ownership.get("corporate_actions", []),
        "upcoming_events": ownership.get("upcoming"),
        "data_provider": market_provider.provider_name,
    }
