"""
Market AI — Hermes Sentinel endpoints (always-on autonomous mode).
"""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from agents.company_brain import get_company_brain
from agents.sentinel import Sentinel
from apps.api.app.api.endpoints.agent_activity import hermes_brain
from apps.api.app.core.event_bus import manager
from apps.api.app.core.security import require_api_key

router = APIRouter(prefix="/sentinel", tags=["Hermes Sentinel"])

sentinel = Sentinel(hermes_brain, get_company_brain(), broadcast=manager.broadcast)


class SentinelConfig(BaseModel):
    enabled: Optional[bool] = None
    watchlist: Optional[List[str]] = None
    interval_minutes: Optional[int] = None
    market_hours_only: Optional[bool] = None
    auto_paper_trade: Optional[bool] = None
    telegram_alerts: Optional[bool] = None
    web_research: Optional[bool] = None
    daily_backtest_audit: Optional[bool] = None
    max_holding_days: Optional[int] = None
    universe_mode: Optional[str] = None
    scan_per_bucket: Optional[int] = None
    day_trading: Optional[bool] = None
    weekend_multibagger: Optional[bool] = None
    parallel_committees: Optional[int] = None
    day_max_entries_per_stock: Optional[int] = None
    day_include_small_caps: Optional[bool] = None
    day_ai_gate: Optional[bool] = None
    daily_multibagger: Optional[bool] = None
    offhours_research: Optional[bool] = None
    offhours_interval_minutes: Optional[int] = None
    day_force_all_desks: Optional[bool] = None


@router.get("/status")
async def status():
    return sentinel.status()


@router.post("/config", dependencies=[Depends(require_api_key)])
async def configure(cfg: SentinelConfig):
    return sentinel.update_config(cfg.model_dump(exclude_none=True))


@router.post("/run-now", dependencies=[Depends(require_api_key)])
async def run_now():
    """Run one full cycle immediately (ignores market hours and the interval)."""
    sentinel.run_now()
    return {"status": "queued", **sentinel.status()}


class AutopilotRequest(BaseModel):
    on: bool = True
    watchlist: Optional[List[str]] = None
    interval_minutes: Optional[int] = None
    universe_mode: Optional[str] = None      # "scan" (whole market, all caps) or "watchlist"
    scan_per_bucket: Optional[int] = None


@router.post("/autopilot", dependencies=[Depends(require_api_key)])
async def autopilot(req: AutopilotRequest):
    """One switch for the fully autonomous paper fund: committee cycles on the watchlist, paper orders on
    approval, automatic stop/target/time exits, daily house view, reflection and independent audit."""
    if not req.on:
        return sentinel.update_config({"enabled": False, "auto_paper_trade": False, "day_trading": False})
    changes = {"enabled": True, "auto_paper_trade": True, "daily_backtest_audit": True, "market_hours_only": True,
               "day_trading": True}
    if req.watchlist:
        changes["watchlist"] = req.watchlist
    for k in ("interval_minutes", "universe_mode", "scan_per_bucket"):
        if getattr(req, k) is not None:
            changes[k] = getattr(req, k)
    try:
        out = sentinel.update_config(changes)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    sentinel.run_now()
    return out


@router.get("/scan")
async def scan_result(market: str = Query("IN"), full: bool = Query(False)):
    """Latest whole-market scan (large / mid / small caps): funnel and the best candidates per bucket."""
    from agents import scanner
    m = market.upper()
    top = 0 if full else 12
    hit = scanner._SCANS.get(m)
    if hit:
        return scanner.summary(hit, top)
    saved = scanner.last_saved(m)
    if saved:
        return scanner.summary(saved, top)
    raise HTTPException(404, f"No {m} scan yet. It runs at the start of each autopilot cycle, or POST /sentinel/scan.")


@router.post("/scan", dependencies=[Depends(require_api_key)])
async def run_scan(market: str = Query("IN"), full: bool = Query(False)):
    """Screen the whole market now (no LLM tokens; ~1-3 min of Yahoo downloads)."""
    from agents import scanner
    try:
        return scanner.summary(await scanner.scan(market.upper(), force=True), 0 if full else 12)
    except scanner.ScanUnavailable as exc:
        raise HTTPException(503, str(exc))


@router.get("/daytrading")
async def daytrading_status():
    """The intraday desk's paper book per market: equity, open positions, trades, daily P&L."""
    from services.daytrading.desk import get_desk
    return get_desk().status()


@router.post("/daytrading/reset", dependencies=[Depends(require_api_key)])
async def daytrading_reset(market: str = Query("IN")):
    from services.daytrading.desk import get_desk
    m = market.upper()
    if m not in ("IN", "US"):
        raise HTTPException(400, "market must be IN or US")
    get_desk().reset(m)
    return get_desk().status()[m]


@router.get("/floor")
async def trading_floor(limit: int = Query(1200, ge=50, le=2000)):
    """Everything the team said this session (newest last), every committee decision, and one order tape
    across the swing fund (both markets) and the intraday desk."""
    from services.daytrading.desk import get_desk
    from services.paper_trading.registry import get_account
    tape = []
    for market, user in (("IN", "public"), ("US", "public_us")):
        try:
            for o in get_account(user).trade_history[-100:]:
                tape.append({"time": o.get("timestamp"), "book": "Swing fund", "market": market, "symbol": o.get("symbol"),
                             "side": o.get("action"), "quantity": o.get("quantity"), "price": o.get("price"),
                             "pnl": o.get("realized_pnl"), "note": o.get("reason") or o.get("source")})
        except RuntimeError:
            pass
    for market, d in get_desk().status().items():
        for t in d["recent_trades"]:
            tape.append({"time": t["entry_time"], "book": "Day desk", "market": market, "symbol": t["symbol"],
                         "side": "BUY" if t["side"] == "LONG" else "SHORT", "quantity": t["quantity"], "price": t["entry_price"],
                         "pnl": None, "note": t.get("why")})
            if t.get("exit_price") is not None:
                tape.append({"time": t["exit_time"], "book": "Day desk", "market": market, "symbol": t["symbol"],
                             "side": "SELL" if t["side"] == "LONG" else "COVER", "quantity": t["quantity"], "price": t["exit_price"],
                             "pnl": t.get("pnl"), "note": (t.get("exit_reason") or "").replace("_", " ").lower()})
    tape.sort(key=lambda x: x["time"] or "", reverse=True)
    st = sentinel.status()
    return {"activity": st["activity"], "multibagger_running": st.get("multibagger_running"), "config": st["config"], "log": sentinel.state["log"][-limit:],
            "runs": sentinel.state["runs"][-40:], "tape": tape[:200]}


@router.get("/case/{decision_id}")
async def committee_case(decision_id: str):
    """Everything the committee said and decided for one decision: data, analysts, debate, trader, risk, PM."""
    import json as _json
    from agents.sentinel import CASES_DIR
    if not decision_id.replace("-", "").isalnum():
        raise HTTPException(400, "bad decision id")
    p = CASES_DIR / f"{decision_id}.json"
    if p.exists():
        return _json.loads(p.read_text(encoding="utf-8"))
    from agents.firm_brain import get_firm_memory
    d = next((x for x in get_firm_memory().all_decisions() if x.get("decision_id") == decision_id), None)
    if not d:
        raise HTTPException(404, "No record of that decision.")
    return {"decision_id": decision_id, "symbol": d.get("symbol"), "summary_only": True, "record": d,
            "note": "Made before full committee records were kept: only the recorded thesis is available."}


@router.get("/journal")
async def journal(market: str = Query("IN")):
    """Every trade with the reason it was taken, plus where today's P&L came from."""
    from datetime import datetime as _dt
    from agents.firm_brain import get_firm_memory
    from packages.market_calendar.calendar import IST_TIMEZONE
    from services.daytrading.desk import get_desk
    from services.paper_trading.registry import get_account
    m = market.upper()
    today = _dt.now(IST_TIMEZONE).date().isoformat()
    desk = get_desk().status()[m]
    day_trades = [t for t in desk["recent_trades"]]
    closed = [t for t in day_trades if t.get("exit_price") is not None]
    by_reason: dict = {}
    for t in closed:
        k = t.get("exit_reason") or "?"
        by_reason.setdefault(k, {"trades": 0, "pnl": 0.0, "fees": 0.0})
        by_reason[k]["trades"] += 1
        by_reason[k]["pnl"] = round(by_reason[k]["pnl"] + (t.get("pnl") or 0), 2)
        by_reason[k]["fees"] = round(by_reason[k]["fees"] + (t.get("fees") or 0), 2)
    acc = get_account("public_us" if m == "US" else "public")
    decisions = {d.get("decision_id"): d for d in get_firm_memory().all_decisions()}
    swing = []
    for r in reversed(sentinel.state["runs"]):
        if r.get("paper") and r.get("symbol", "").endswith(".US") == (m == "US"):
            d = decisions.get(r["decision_id"], {})
            swing.append({**r, "thesis": d.get("thesis") or r.get("memo")})
    summ = acc.get_portfolio_summary(current_quotes={})
    return {
        "market": m, "date": today,
        "day_desk": {"realized_total": desk["total_realized"], "closed": len(closed), "win_rate_pct": desk["win_rate_pct"],
                     "gross_before_fees": round(sum((t.get("pnl") or 0) + (t.get("fees") or 0) for t in closed), 2),
                     "fees": round(sum(t.get("fees") or 0 for t in closed), 2), "by_exit": by_reason,
                     "trades": list(reversed(day_trades))},
        "swing_fund": {"realized": summ.get("realized_pnl"), "fees": summ.get("total_fees_paid"),
                       "orders": list(reversed(acc.trade_history[-60:])), "decisions": swing[:40]},
    }


@router.get("/reports")
async def reports(limit: int = Query(30, ge=1, le=200)):
    """Hermes's reports to the owner, newest first."""
    import json as _json
    from agents.sentinel import REPORTS_DIR
    if not REPORTS_DIR.exists():
        return []
    files = sorted(REPORTS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    out = []
    for f in files:
        try:
            r = _json.loads(f.read_text(encoding="utf-8"))
            out.append({k: r.get(k) for k in ("id", "market", "kind", "created_at", "text", "risk_view", "audit_view",
                                               "scorecards", "audit_metrics", "postmortems", "markdown_file")})
        except (OSError, ValueError):
            continue
    return out


@router.post("/reports", dependencies=[Depends(require_api_key)])
async def report_now(market: str = Query("IN")):
    """Ask Hermes for a report right now."""
    m = market.upper()
    if m not in ("IN", "US"):
        raise HTTPException(400, "market must be IN or US")
    r = await sentinel.report(m, "now")
    return {k: r.get(k) for k in ("id", "market", "kind", "created_at", "text", "risk_view", "audit_view", "scorecards")}


@router.get("/reports/{report_id}/markdown")
async def report_markdown(report_id: str):
    """The full board pack as a Markdown file (for review, sharing and training)."""
    from fastapi.responses import PlainTextResponse
    from agents.sentinel import REPORTS_DIR
    if not all(ch.isalnum() or ch in "-_" for ch in report_id):
        raise HTTPException(400, "bad report id")
    p = REPORTS_DIR / "md" / f"{report_id}.md"
    if not p.exists():
        raise HTTPException(404, "No Markdown file for that report (only board packs have one).")
    return PlainTextResponse(p.read_text(encoding="utf-8"), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="{report_id}.md"'})


GOLIVE = {"min_trades": 500, "min_win_rate_pct": 55.0, "min_profit_factor": 1.0, "max_drawdown_pct": 5.0,
          "token_cost_inr_per_million": 600 / 53}


def _desk_stats(trades: list, capital: float) -> dict:
    """trades: [{'time': iso, 'pnl': float}] closed trades, oldest first."""
    n = len(trades)
    wins = [t["pnl"] for t in trades if t["pnl"] > 0]
    losses = [-t["pnl"] for t in trades if t["pnl"] <= 0]
    net = round(sum(t["pnl"] for t in trades), 2)
    eq, peak, dd = 0.0, 0.0, 0.0
    for t in trades:
        eq += t["pnl"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    weeks: dict = {}
    for t in trades:
        from datetime import date as _d
        y, w, _ = _d.fromisoformat(str(t["time"])[:10]).isocalendar()
        k = f"{y}-W{w:02d}"
        wk = weeks.setdefault(k, {"week": k, "trades": 0, "wins": 0, "net": 0.0})
        wk["trades"] += 1
        wk["wins"] += 1 if t["pnl"] > 0 else 0
        wk["net"] = round(wk["net"] + t["pnl"], 2)
    for wk in weeks.values():
        wk["win_rate_pct"] = round(100 * wk["wins"] / wk["trades"], 1) if wk["trades"] else None
    pf = round(sum(wins) / sum(losses), 2) if losses and sum(losses) > 0 else (None if not wins else 99.0)
    wr = round(100 * len(wins) / n, 1) if n else None
    checks = {
        "trades": {"value": n, "target": f">= {GOLIVE['min_trades']}", "pass": n >= GOLIVE["min_trades"]},
        "win_rate": {"value": wr, "target": f">= {GOLIVE['min_win_rate_pct']}%", "pass": wr is not None and wr >= GOLIVE["min_win_rate_pct"]},
        "net_after_costs": {"value": net, "target": "> 0", "pass": net > 0},
        "profit_factor": {"value": pf, "target": "> 1.0", "pass": pf is not None and pf > GOLIVE["min_profit_factor"]},
        "max_drawdown_pct": {"value": round(100 * dd / capital, 2) if capital else None,
                             "target": f"< {GOLIVE['max_drawdown_pct']}%", "pass": capital > 0 and 100 * dd / capital < GOLIVE["max_drawdown_pct"]},
    }
    return {"trades": n, "win_rate_pct": wr, "net_after_costs": net, "profit_factor": pf,
            "avg_win": round(sum(wins) / len(wins), 2) if wins else None,
            "avg_loss": round(-sum(losses) / len(losses), 2) if losses else None,
            "checks": checks, "verdict": "PASS" if all(c["pass"] for c in checks.values()) else "NOT YET",
            "weeks": sorted(weeks.values(), key=lambda w: w["week"])}


@router.get("/golive")
async def golive():
    """Go-live scorecard per desk and market: 500+ trades, 55%+ win rate, positive after costs, PF > 1, DD < 5%."""
    from agents import token_budget
    from services.daytrading.desk import get_desk
    from services.paper_trading.registry import get_account
    out = {"targets": GOLIVE, "desks": []}
    desk = get_desk()
    for m, b in desk.book.items():  # the full book (up to 1,000 trades), not the 40 shown on screen
        closed = [{"time": t.get("exit_time") or t["entry_time"], "pnl": t["pnl"]}
                  for t in b["trades"] if t.get("exit_price") is not None and t.get("pnl") is not None]
        out["desks"].append({"desk": "Day desk", "market": m, **_desk_stats(closed, b["capital"])})
    for m, user in (("IN", "public"), ("US", "public_us")):
        try:
            acc = get_account(user)
        except RuntimeError:
            continue
        closed = [{"time": o.get("timestamp"), "pnl": float(o["realized_pnl"])} for o in acc.trade_history
                  if o.get("action") == "SELL" and o.get("realized_pnl") is not None]
        out["desks"].append({"desk": "Swing fund", "market": m, **_desk_stats(closed, float(acc.initial_capital)),
                             "open_positions": len(acc.positions)})
    led = token_budget.status()
    out["token_cost"] = {"tokens_billed_all_time": led.get("billed_all_time"),
                         "inr_all_time": round((led.get("billed_all_time") or 0) / 1e6 * GOLIVE["token_cost_inr_per_million"], 2),
                         "note": "₹600 for 53M tokens"}
    return out


@router.get("/transcripts")
async def transcripts():
    """Markdown records: the daily floor transcripts and every committee's discussion."""
    from agents.sentinel import CASES_DIR, TRANSCRIPTS_DIR
    days = sorted((p.name for p in TRANSCRIPTS_DIR.glob("*-floor.md")), reverse=True) if TRANSCRIPTS_DIR.exists() else []
    cases = sorted((f"{p.parent.name}/{p.name}" for p in (CASES_DIR / "md").glob("*/*.md")), reverse=True) if (CASES_DIR / "md").exists() else []
    return {"floor_days": days, "committees": cases[:500],
            "folders": {"floor": str(TRANSCRIPTS_DIR.resolve()), "committees": str((CASES_DIR / "md").resolve())}}


@router.get("/transcripts/file")
async def transcript_file(path: str = Query(...)):
    from fastapi.responses import PlainTextResponse
    from agents.sentinel import CASES_DIR, TRANSCRIPTS_DIR
    parts = path.split("/")
    if not all(p and all(ch.isalnum() or ch in "-_.&" for ch in p) and ".." not in p for p in parts) or len(parts) > 2:
        raise HTTPException(400, "bad path")
    f = (TRANSCRIPTS_DIR / parts[0]) if len(parts) == 1 else (CASES_DIR / "md" / parts[0] / parts[1])
    if not f.exists() or f.suffix != ".md":
        raise HTTPException(404, "not found")
    return PlainTextResponse(f.read_text(encoding="utf-8"), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="{parts[-1]}"'})


@router.get("/company")
async def company():
    """The company map: every agent, its department, live status (working / standby / stopped) and recent hand-offs."""
    return sentinel.company()


@router.post("/morning", dependencies=[Depends(require_api_key)])
async def morning_now(market: str = Query("IN")):
    """Run Hermes's morning session again now (roll call, yesterday, brainstorm, plan)."""
    m = market.upper()
    if m not in ("IN", "US"):
        raise HTTPException(400, "market must be IN or US")
    sentinel.run_morning_now(m)
    return {"started": True, "market": m}


@router.get("/daytrading/diagnose")
async def daytrading_diagnose(market: str = Query("IN")):
    """Runs the day desk's entry rules on the current bars and shows why each signal would or wouldn't trade."""
    from services.daytrading.desk import get_desk
    return await get_desk().diagnose(market.upper())


@router.get("/daytrading/lab")
async def daytrading_lab(market: str = Query("IN"), stocks: bool = False):
    """The Strategy Lab's latest test of every day-desk setup (and which desks it switched on)."""
    from services.daytrading import lab as L
    rep = L.load(market.upper()) or {}
    if not stocks:
        rep = {k: v for k, v in rep.items() if k != "stocks"}
    return {"running": bool(sentinel.state.get("lab_running")), **rep}


@router.post("/daytrading/lab", dependencies=[Depends(require_api_key)])
async def daytrading_lab_run(market: str = Query("IN")):
    """Run the Strategy Lab again now."""
    return {"started": sentinel.run_lab_now(market.upper())}


@router.get("/scalping")
async def scalping():
    """The scalping desks: their own book, units, trades and latest 1-minute test."""
    from services.daytrading.scalp import get_scalp_desk, load_lab
    lab = load_lab() or {}
    return {"running_test": bool(sentinel.state.get("scalp_lab_running")), **get_scalp_desk().status(),
            "lab": {k: v for k, v in lab.items() if k != "symbols"}}


@router.post("/scalping/lab", dependencies=[Depends(require_api_key)])
async def scalping_lab_run():
    """Run the scalping desks' 1-minute test again now."""
    return {"started": sentinel.run_scalp_lab_now()}


@router.get("/daytrading/walkforward")
async def walkforward(market: str = Query("IN")):
    from services.daytrading import lab as L
    return {"running": bool(sentinel.state.get("wf_running")), **(L.load_wf(market.upper()) or {})}


@router.post("/daytrading/walkforward", dependencies=[Depends(require_api_key)])
async def walkforward_run(market: str = Query("IN")):
    return {"started": sentinel.run_walk_forward_now(market.upper())}


@router.get("/upstox")
async def upstox_status(test: bool = False):
    """Is Upstox connected? With test=true, prices RELIANCE, the Nifty 50 and crude oil futures live."""
    from packages.market_data import upstox
    out = upstox.status()
    if test and upstox.configured():
        try:
            out["test"] = await upstox.ltp(["RELIANCE", "^NSEI", "MCX:CRUDEOIL", "MCX:GOLDM"])
        except Exception as exc:  # noqa: BLE001
            out["test_error"] = str(exc)[:300]
    return out


@router.get("/commodities/lab")
async def commodities_lab():
    from services.daytrading import lab as L
    rep = L.load("MCX") or {}
    return {"running": bool(sentinel.state.get("commodity_lab_running")), **{k: v for k, v in rep.items() if k != "stocks"}}


@router.post("/commodities/lab", dependencies=[Depends(require_api_key)])
async def commodities_lab_run():
    from packages.market_data import upstox
    if not upstox.configured():
        raise HTTPException(400, "Add the Upstox token in Settings → Connections first: MCX data comes from Upstox.")
    return {"started": sentinel.run_commodity_lab_now()}


@router.get("/commodities/desk")
async def commodities_desk() -> dict:
    """The MCX commodities desk: paper book, open trades, P&L per team, session."""
    from services.daytrading.commodity import get_commodity_desk
    return get_commodity_desk().status()


@router.get("/shift")
async def shift() -> dict:
    """Which markets are open now, and so which teams are on shift."""
    from datetime import datetime
    from packages.market_calendar.calendar import IST_TIMEZONE
    return sentinel.shift(datetime.now(IST_TIMEZONE))
