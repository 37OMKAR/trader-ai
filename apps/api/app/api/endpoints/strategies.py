"""
Market AI — Strategy DSL & Backtesting REST Endpoints
Allows creating, backtesting, and generating strategies via Natural Language & DSL.
"""

from typing import Dict, Any, List, Optional
from pydantic import BaseModel
from apps.api.app.core.security import require_api_key
from fastapi import Depends, APIRouter, Query, HTTPException, Body
from services.strategy_dsl.schema import StrategyDefinition, RuleGroup, ConditionRule, RiskManagementConfig, PositionSizingConfig
from services.backtest_engine.engine import BacktestEngine
from packages.market_data.factory import get_market_provider

router = APIRouter(prefix="/strategies", tags=["Strategy Lab & Backtester"])

backtest_engine = BacktestEngine()
market_provider = get_market_provider()


class NLStrategyRequest(BaseModel):
    prompt: str


@router.get("/templates")
async def get_strategy_templates():
    """Returns curated institutional quantitative strategy templates."""
    return [
        {
            "strategy_id": "RSI_PULLBACK_EMA50",
            "name": "RSI Trend Pullback (Golden Stack)",
            "description": "Buys oversold RSI (<40) dips while asset is in strong long-term uptrend above 50-DMA.",
            "category": "MOMENTUM_PULLBACK",
            "timeframe": "1D",
            "entry_rules": {
                "logical_operator": "AND",
                "conditions": [
                    {"feature": "rsi_14", "operator": "<", "threshold": 42.0},
                    {"feature": "close", "operator": ">", "threshold": "sma_50"},
                ],
            },
            "risk_management": {"stop_loss_pct": 2.5, "take_profit_pct": 6.0},
        },
        {
            "strategy_id": "VOL_BREAKOUT_NIFTY_ALPHA",
            "name": "Volume Z-Score & Relative Alpha Breakout",
            "description": "Enters on high volume surge (>1.5 z-score) with strong alpha outperformance vs NIFTY 50.",
            "category": "BREAKOUT",
            "timeframe": "1D",
            "entry_rules": {
                "logical_operator": "AND",
                "conditions": [
                    {"feature": "volume_zscore", "operator": ">", "threshold": 1.2},
                    {"feature": "relative_strength_nifty", "operator": ">", "threshold": 55.0},
                    {"feature": "close", "operator": ">", "threshold": "sma_20"},
                ],
            },
            "risk_management": {"stop_loss_pct": 3.0, "take_profit_pct": 8.0},
        },
        {
            "strategy_id": "BOLLINGER_SQUEEZE_EXPANSION",
            "name": "Bollinger Band Squeeze Reversal",
            "description": "Enters on mean-reversion touch of lower Bollinger Band in healthy trending markets.",
            "category": "MEAN_REVERSION",
            "timeframe": "1D",
            "entry_rules": {
                "logical_operator": "AND",
                "conditions": [
                    {"feature": "close", "operator": "<=", "threshold": "bollinger_lower"},
                    {"feature": "rsi_14", "operator": ">=", "threshold": 30.0},
                ],
            },
            "risk_management": {"stop_loss_pct": 2.0, "take_profit_pct": 5.0},
        },
    ]


_DSL_FEATURES = [
    "last_price", "close", "sma_20", "sma_50", "sma_200", "ema_20", "rsi_14", "macd_line", "signal_line",
    "macd_histogram", "atr_14", "bollinger_upper", "bollinger_middle", "bollinger_lower", "bollinger_bandwidth",
    "return_1d_pct", "return_5d_pct", "return_20d_pct", "relative_strength_nifty",
    "current_volume", "avg_volume_20d", "volume_ratio_20d", "volume_zscore",
]

_DSL_SCHEMA = """{
  "strategy_id": "UPPER_SNAKE_CASE slug",
  "name": "short title",
  "description": "one-paragraph thesis",
  "timeframe": "1D",
  "entry_rules": {"logical_operator": "AND|OR", "conditions": [{"feature": "<feature>", "operator": "> | < | >= | <= | CROSSES_ABOVE | CROSSES_BELOW", "threshold": number or "<feature>"}]},
  "exit_rules": {"logical_operator": "AND|OR", "conditions": [...]} or null,
  "risk_management": {"stop_loss_pct": 0.1-20, "take_profit_pct": 0.5-50, "trailing_stop_pct": null or 0.5-10, "max_holding_days": 1-250}
}"""


@router.post("/generate-from-prompt", dependencies=[Depends(require_api_key)])
async def generate_strategy_from_prompt(req: NLStrategyRequest):
    """LongCat 2.5 translates a plain-English idea into the strict, sandboxed Strategy DSL."""
    from agents.llm_provider import LLMClient

    out = await LLMClient().generate_json(
        "You are a quant strategy engineer. Translate trading ideas into the firm's declarative Strategy DSL. "
        f"Only these feature names exist: {', '.join(_DSL_FEATURES)}. Use no other feature names.",
        f"Idea: {req.prompt}",
        _DSL_SCHEMA, temperature=0.2, agent="Strategy Engineer",
    )
    def _clean_group(g):
        if not isinstance(g, dict):
            return None
        conds = [c for c in g.get("conditions", []) if isinstance(c, dict) and c.get("feature") in _DSL_FEATURES
                 and (not isinstance(c.get("threshold"), str) or c["threshold"] in _DSL_FEATURES)]
        return {"logical_operator": g.get("logical_operator", "AND"), "conditions": conds} if conds else None

    entry = _clean_group(out.get("entry_rules"))
    if not entry:
        raise HTTPException(status_code=422, detail="LongCat could not map this idea to available features; rephrase it.")
    try:
        return StrategyDefinition(
            strategy_id=str(out.get("strategy_id") or "NL_STRATEGY")[:60],
            name=str(out.get("name") or "AI Generated Strategy")[:120],
            description=str(out.get("description") or req.prompt),
            timeframe="1D",
            entry_rules=entry,
            exit_rules=_clean_group(out.get("exit_rules")),
            risk_management=RiskManagementConfig(**{k: v for k, v in (out.get("risk_management") or {}).items()
                                                    if k in RiskManagementConfig.model_fields and v is not None}),
        )
    except Exception as exc:  # pydantic validation
        raise HTTPException(status_code=422, detail=f"Generated strategy failed validation: {exc}")


@router.post("/backtest")
async def execute_backtest(
    body: Dict[str, Any] = Body(...),
    symbol: str = Query("RELIANCE", description="Asset to test on"),
    initial_capital: float = Query(1_000_000.0, description="Initial capital (query — legacy clients)"),
):
    """Executes a backtest on historical data with the given strategy DSL.

    Accepts either shape:

    - **Modern (web client):** `{"strategy": {...}, "symbol": "RELIANCE", "capital": 1000000}`
    - **Legacy:** full `StrategyDefinition` JSON in the body + `?symbol=...&initial_capital=...`
      query parameters.

    Missing strategy fields are filled with sensible defaults so the Strategy Lab UI
    does not need to pass the entire schema just to kick off a test.
    """
    if isinstance(body, dict) and "strategy" in body and isinstance(body["strategy"], dict):
        raw = dict(body["strategy"])
        sym = (body.get("symbol") or symbol or "RELIANCE").upper()
        capital = float(body.get("capital", body.get("initial_capital", initial_capital)))
    else:
        raw = dict(body or {})
        sym = symbol.upper()
        capital = float(initial_capital)

    raw.setdefault("strategy_id", "ADHOC_WEB_BACKTEST")
    raw.setdefault("name", "Ad-hoc web backtest")
    raw.setdefault("description", "Backtest requested from the web dashboard")
    raw.setdefault("timeframe", "1D")
    if "entry_rules" not in raw:
        raw["entry_rules"] = {
            "logical_operator": "AND",
            "conditions": [{"feature": "close", "operator": ">", "threshold": "sma_20"}],
        }
    raw.setdefault("risk_management", {"stop_loss_pct": 2.5, "take_profit_pct": 6.0})
    try:
        strategy = StrategyDefinition(**raw)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid strategy: {exc}")

    candles = await market_provider.get_history(sym, timeframe=strategy.timeframe, limit=250)
    return backtest_engine.run_backtest(
        strategy=strategy,
        candles=candles,
        initial_capital=capital,
    )
