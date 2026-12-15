"""
Trader Pro MCP server — plugs the Trader Pro firm into the real Nous Research Hermes Agent.

Hermes Agent (brain = LongCat 2.5) becomes the CEO. Through these tools it can call each
specialist agent as a subagent, run the full 14-agent committee, read live market data,
manage the paper portfolio, alerts and the Sentinel. Hermes' own delegate_task can spawn
parallel subagents that each use these tools.

Requires the Trader Pro API running on http://127.0.0.1:8000 (start_api.bat).
Run by Hermes over stdio (see hermes/config_snippet.yaml).
"""

import asyncio
import json
import os
from typing import Any, Dict, List, Optional

import httpx
from mcp.server.fastmcp import FastMCP

API = os.getenv("TRADER_PRO_API", "http://127.0.0.1:8000/api/v1")
mcp = FastMCP("trader-pro")


async def _get(path: str, timeout: float = 120) -> Any:
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.get(API + path)
        r.raise_for_status()
        return r.json()


async def _post(path: str, body: Optional[Dict[str, Any]] = None, timeout: float = 600) -> Any:
    async with httpx.AsyncClient(timeout=timeout) as c:
        r = await c.post(API + path, json=body or {})
        r.raise_for_status()
        return r.json()


def _j(x: Any, n: int = 12000) -> str:
    t = json.dumps(x, ensure_ascii=False, default=str)
    return t if len(t) <= n else t[:n] + "…(truncated)"


# ── live market data ─────────────────────────────────────────────────────
@mcp.tool()
async def market_overview() -> str:
    """Live Indian market snapshot: NIFTY/SENSEX/BANK NIFTY/VIX, breadth, sectors, FII/DII, regime."""
    idx, breadth, sectors, regime = await asyncio.gather(
        _get("/market/indices"), _get("/market/breadth"), _get("/market/sectors"), _get("/market/regime"))
    try:
        fii = await _get("/market/fii-dii")
    except httpx.HTTPError as exc:
        fii = {"unavailable": str(exc)}
    return _j({"indices": idx, "breadth": breadth, "sectors": sectors, "fii_dii": fii, "regime": regime})


@mcp.tool()
async def quote(symbol: str) -> str:
    """Live quote for an NSE stock (e.g. RELIANCE) or index (NIFTY 50, NIFTY BANK, SENSEX, INDIA VIX)."""
    return _j(await _get(f"/market/quotes/{symbol}"))


@mcp.tool()
async def stock_details(symbol: str) -> str:
    """Live quote + computed features + model prediction + fundamentals + ownership + corporate actions."""
    return _j(await _get(f"/market/stocks/{symbol}/details"))


@mcp.tool()
async def option_chain(symbol: str, strikes: int = 15) -> str:
    """Live NSE option chain (OI, IV, Greeks, PCR, max pain). symbol e.g. NIFTY, BANKNIFTY, RELIANCE."""
    return _j(await _get(f"/derivatives/option-chain/{symbol}?strikes={strikes}"))


# ── specialist subagents (each is a LongCat agent inside Trader Pro) ─────
@mcp.tool()
async def fundamentals_analyst(symbol: str) -> str:
    """Ask the Fundamentals Analyst subagent for a rated view (valuation, quality, growth) on live data."""
    return _j(await _post(f"/hermes/agent/fundamentals/{symbol}"))


@mcp.tool()
async def technical_analyst(symbol: str) -> str:
    """Ask the Technical Analyst subagent (trend, setup, levels from 1y of live candles)."""
    return _j(await _post(f"/hermes/agent/technicals/{symbol}"))


@mcp.tool()
async def sentiment_analyst(symbol: str) -> str:
    """Ask the Sentiment Analyst subagent (news tone, options positioning, crowd behaviour)."""
    return _j(await _post(f"/hermes/agent/sentiment/{symbol}"))


@mcp.tool()
async def macro_analyst(symbol: str) -> str:
    """Ask the News & Macro Analyst subagent (yields, crude, rupee, flows, sector sensitivity)."""
    return _j(await _post(f"/hermes/agent/macro/{symbol}"))


@mcp.tool()
async def run_committee(symbol: str, wait_minutes: int = 15) -> str:
    """Run the FULL 14-agent investment committee (4 analysts -> bull/bear debate -> lead trader ->
    3-way risk committee -> risk limits -> portfolio manager -> briefing). Takes 3-8 minutes.
    Returns the decision, levels, the debate and the memo. The decision is saved in firm memory."""
    run_id = (await _post(f"/agent-hub/runs/{symbol}?research=false"))["run_id"]
    since, talk = 0, []
    for _ in range(max(1, wait_minutes) * 12):
        await asyncio.sleep(5)
        st = await _get(f"/agent-hub/runs/{run_id}?since={since}")
        since = st["next_since"]
        talk += [f"{e['agent']}: {e['message'][:400]}" for e in st["events"] if e.get("kind") != "thinking"]
        if st["status"] == "DONE":
            r = st["result"]
            t, pm = r["trade_proposal"], r["portfolio_decision"]
            return _j({"decision_id": r["decision_id"], "action": t["action"], "entry": t["entry_price"],
                       "stop": t.get("stop_loss"), "target_1": t.get("target_1"), "confidence": t.get("confidence"),
                       "risk": r["risk_evaluation"].get("summary"), "pm_decision": pm.get("decision"),
                       "discussion": talk, "briefing": r["hermes_executive_briefing"]})
        if st["status"] == "FAILED":
            return _j({"error": st.get("error"), "discussion": talk})
    return _j({"status": "still running", "run_id": run_id, "discussion_so_far": talk,
               "hint": "call committee_status(run_id) later"})


@mcp.tool()
async def committee_status(run_id: str) -> str:
    """Check a committee run started earlier (returns discussion and result when done)."""
    st = await _get(f"/agent-hub/runs/{run_id}")
    return _j({"status": st["status"], "error": st.get("error"),
               "discussion": [f"{e['agent']}: {e['message'][:400]}" for e in st["events"] if e.get("kind") != "thinking"],
               "result": st.get("result") and {k: st["result"][k] for k in ("trade_proposal", "portfolio_decision", "hermes_executive_briefing")}})


# ── firm memory, paper portfolio, alerts, sentinel ───────────────────────
@mcp.tool()
async def firm_memory(symbol: str = "") -> str:
    """The firm's house view, past committee decisions and post-trade lessons (optionally for one symbol)."""
    return _j(await _get(f"/brain/memory{'?symbol=' + symbol if symbol else ''}"))


@mcp.tool()
async def refresh_house_view() -> str:
    """Have the Company Brain read the live market and set the firm's house view (all agents follow it)."""
    return _j(await _post("/brain/house-view"))


@mcp.tool()
async def review_past_decisions(min_age_days: float = 3) -> str:
    """Grade past committee decisions against live prices and store lessons (the learning loop)."""
    return _j(await _post(f"/brain/reflect?min_age_days={min_age_days}"))


@mcp.tool()
async def paper_portfolio() -> str:
    """Paper (simulated money) account: cash, positions, live P&L."""
    return _j(await _get("/paper/account/summary"))


@mcp.tool()
async def paper_order(symbol: str, action: str, quantity: int, stop_loss: float = 0, target: float = 0) -> str:
    """Place a PAPER order (simulated money only) at the live price. action: BUY or SELL."""
    body = {"symbol": symbol, "action": action.upper(), "quantity": quantity,
            "stop_loss": stop_loss or None, "target": target or None}
    return _j(await _post("/paper/orders/place", body))


@mcp.tool()
async def set_price_alert(symbol: str, rule_type: str, threshold: float, message: str) -> str:
    """Create an alert. rule_type: PRICE_ABOVE | PRICE_BELOW | RSI_OVERSOLD | RSI_OVERBOUGHT | DRAWDOWN_BREACH."""
    import uuid
    return _j(await _post("/alerts/rules", {"rule_id": f"HERMES_{uuid.uuid4().hex[:6].upper()}", "symbol": symbol,
                                            "rule_type": rule_type, "threshold": threshold, "message": message}))


@mcp.tool()
async def backtest_report(run_new: bool = False) -> str:
    """Independent Backtest Agency: grades every firm call against real prices after it (no look-ahead,
    costs included) and scores each agent's hit rate. run_new=True starts a fresh audit first (~1 min)."""
    if run_new:
        await _post("/backtest-agency/run")
        for _ in range(60):
            await asyncio.sleep(5)
            if not (await _get("/backtest-agency/status"))["running"]:
                break
    r = await _get("/backtest-agency/latest")
    return _j({k: r[k] for k in ("generated_at", "counts", "metrics", "agent_scorecard", "ml_predictions", "auditor_opinion")})


@mcp.tool()
async def sentinel_status() -> str:
    """Status of Hermes Sentinel (always-on committee runs on the watchlist during market hours)."""
    return _j(await _get("/sentinel/status"), 8000)


@mcp.tool()
async def sentinel_configure(enabled: Optional[bool] = None, watchlist: Optional[List[str]] = None,
                             interval_minutes: Optional[int] = None, auto_paper_trade: Optional[bool] = None) -> str:
    """Turn Sentinel on/off, set its watchlist, interval, and whether it books approved trades in the paper account."""
    body = {k: v for k, v in {"enabled": enabled, "watchlist": watchlist, "interval_minutes": interval_minutes,
                              "auto_paper_trade": auto_paper_trade}.items() if v is not None}
    return _j(await _post("/sentinel/config", body), 4000)


if __name__ == "__main__":
    mcp.run()  # stdio
