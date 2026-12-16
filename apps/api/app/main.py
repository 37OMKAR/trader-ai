"""
Market AI — FastAPI Application Entry Point
Production-ready backend with REST APIs, WebSockets, background tick simulation, and DB init.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apps.api.app.core.config import settings
from apps.api.app.core.event_bus import manager
from apps.api.app.db.session import init_db
from apps.api.app.api.endpoints.market import router as market_router
from apps.api.app.api.endpoints.derivatives import router as derivatives_router
from apps.api.app.api.endpoints.strategies import router as strategies_router
from apps.api.app.api.endpoints.paper_trading import router as paper_router
from apps.api.app.api.endpoints.tournaments import router as tournament_router
from apps.api.app.api.endpoints.evolution import router as evolution_router
from apps.api.app.api.endpoints.research import router as research_router
from apps.api.app.api.endpoints.agent_activity import router as agent_activity_router
from apps.api.app.api.endpoints.alerts import router as alerts_router
from apps.api.app.api.endpoints.portfolio_risk import router as portfolio_risk_router
from apps.api.app.api.endpoints.tutor import router as tutor_router
from apps.api.app.api.endpoints.voice import router as voice_router
from apps.api.app.api.endpoints.skills import router as skills_router
from apps.api.app.api.endpoints.telegram import router as telegram_router
from apps.api.app.api.endpoints.brain import router as brain_router
from apps.api.app.api.endpoints.sentinel import router as sentinel_router, sentinel
from apps.api.app.api.endpoints.hermes import router as hermes_router
from apps.api.app.api.endpoints.backtest_agency import router as backtest_agency_router
from apps.api.app.api.endpoints.multibagger import router as multibagger_router
from agents.llm_provider import LLMUnavailableError
from packages.market_data.errors import MarketDataUnavailable
from packages.market_data.factory import get_market_provider
from packages.market_calendar.calendar import IST_TIMEZONE

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("market_ai.api")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# Live market data (Yahoo Finance + NSE). DATA_PROVIDER=simulated only for tests.
market_provider = get_market_provider()


async def alert_watcher():
    """Every 60s: check every alert rule against live prices; send Telegram if configured."""
    from apps.api.app.api.endpoints.alerts import engine as alert_engine
    from agents.indicators import rsi_wilder
    from services.notification_connectors.telegram_connector import TelegramConnector
    tg = TelegramConnector()
    while True:
        try:
            for sym in alert_engine.watched_symbols():
                try:
                    q = await market_provider.get_quote(sym)
                except MarketDataUnavailable as exc:
                    logger.debug("alert check skipped for %s: %s", sym, exc)
                    continue
                rsi = None
                if alert_engine.needs_rsi(sym):
                    candles = await market_provider.get_history(sym, "1D", limit=60)
                    rsi = rsi_wilder([c.close for c in candles], 14)
                dd = round((q.high - q.last_price) / q.high * 100, 2) if q.high else None
                for alert in alert_engine.evaluate_tick(sym, q.last_price, rsi=rsi, drawdown_pct=dd):
                    logger.info("ALERT %s %s: %s", alert.symbol, alert.rule_type, alert.message)
                    await manager.broadcast({"event_type": "ALERT", **alert.model_dump()})
                    await tg.send_message(f"🔔 {alert.symbol}: {alert.message} (value {alert.triggered_value})")
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            break
        except Exception as e:  # keep the watcher alive
            logger.error(f"alert watcher error: {e}")
            await asyncio.sleep(60)


async def background_market_ticker():
    """Background task to broadcast real-time ticks to connected browser terminals."""
    symbols = ["NIFTY 50", "NIFTY BANK", "SENSEX", "INDIA VIX", "RELIANCE", "TCS", "HDFCBANK", "INFY"]
    while True:
        try:
            if manager.active_connections:
                for sym in symbols:
                    try:
                        quote = await market_provider.get_quote(sym)
                    except MarketDataUnavailable as exc:
                        logger.debug("tick skipped for %s: %s", sym, exc)
                        continue
                    msg = {
                        "event_type": "TICK",
                        "symbol": quote.symbol,
                        "price": quote.last_price,
                        "change": quote.change,
                        "percent_change": quote.percent_change,
                        "volume": quote.volume,
                        "timestamp": datetime.now(IST_TIMEZONE).isoformat(),
                    }
                    await manager.broadcast(msg)
            await asyncio.sleep(15.0)  # live quotes are cached for 15s; no point polling faster
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Error in ticker broadcast: {e}")
            await asyncio.sleep(2.0)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: initialize database tables
    logger.info("Initializing Market AI database...")
    await init_db()
    logger.info("Database initialized successfully.")
    
    # Start background ticker task
    ticker_task = asyncio.create_task(background_market_ticker())
    alert_task = asyncio.create_task(alert_watcher())
    sentinel.start_background()
    logger.info("Hermes Sentinel loaded (enabled=%s).", sentinel.config["enabled"])
    logger.info("Background live ticker task started.")
    
    yield
    
    # Shutdown
    ticker_task.cancel()
    alert_task.cancel()
    await sentinel.stop_background()
    try:
        await ticker_task
    except asyncio.CancelledError:
        pass
    logger.info("Market AI API shutdown complete.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

# Set up CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(MarketDataUnavailable)
async def _market_data_unavailable(_: Request, exc: MarketDataUnavailable):
    return JSONResponse(status_code=503, content={"detail": f"Live market data unavailable: {exc}", "kind": "market_data"})


@app.exception_handler(LLMUnavailableError)
async def _llm_unavailable(_: Request, exc: LLMUnavailableError):
    return JSONResponse(status_code=503, content={"detail": f"LongCat brain unavailable: {exc}", "kind": "llm"})


# Include Routers
app.include_router(market_router, prefix=settings.API_V1_STR)
app.include_router(derivatives_router, prefix=settings.API_V1_STR)
app.include_router(strategies_router, prefix=settings.API_V1_STR)
app.include_router(paper_router, prefix=settings.API_V1_STR)
app.include_router(tournament_router, prefix=settings.API_V1_STR)
app.include_router(evolution_router, prefix=settings.API_V1_STR)
app.include_router(research_router, prefix=settings.API_V1_STR)
app.include_router(agent_activity_router, prefix=settings.API_V1_STR)
app.include_router(alerts_router, prefix=settings.API_V1_STR)
app.include_router(portfolio_risk_router, prefix=settings.API_V1_STR)
app.include_router(tutor_router, prefix=settings.API_V1_STR)
app.include_router(voice_router, prefix=settings.API_V1_STR)
app.include_router(skills_router, prefix=settings.API_V1_STR)
app.include_router(telegram_router, prefix=settings.API_V1_STR)
app.include_router(brain_router, prefix=settings.API_V1_STR)
app.include_router(sentinel_router, prefix=settings.API_V1_STR)
app.include_router(hermes_router, prefix=settings.API_V1_STR)
app.include_router(backtest_agency_router, prefix=settings.API_V1_STR)
app.include_router(multibagger_router, prefix=settings.API_V1_STR)


@app.get("/")
async def root():
    return {
        "platform": "Market AI — Indian Market Intelligence Platform",
        "status": "ONLINE",
        "timestamp": datetime.now(IST_TIMEZONE).isoformat(),
        "docs_url": "/docs",
        "data_provider": market_provider.provider_name,
        "brain": "LongCat 2.5",
    }


@app.get("/healthz")
async def healthz():
    from agents.llm_provider import LLMClient
    return {"api": "ok", "data_provider": market_provider.provider_name, "llm": LLMClient().status()}


@app.websocket("/api/v1/ws/ticker")
async def websocket_ticker_endpoint(websocket: WebSocket):
    """Real-time streaming WebSocket endpoint for browser terminals."""
    await manager.connect(websocket)
    try:
        # Send initial welcome message
        await websocket.send_json({
            "event_type": "CONNECTED",
            "message": "Connected to Market AI Live Indian Market Feed",
            "timestamp": datetime.now(IST_TIMEZONE).isoformat(),
        })
        while True:
            # Keep connection alive; accept any client commands/subscriptions
            data = await websocket.receive_text()
            # Echo heartbeat if received
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WebSocket client error: {e}")
        manager.disconnect(websocket)
