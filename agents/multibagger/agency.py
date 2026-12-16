"""
Market AI — Multibagger Discovery Agency.

Hunts for small, fast-growing listed Indian companies that could compound many-fold, and is honest about the odds.

  1. Screener (code, live data): scores every stock in the hunting ground on growth, quality, size and momentum
     from Yahoo fundamentals and 1 year of prices.
  2. The top candidates go to 10 analysts, each applying a different school of investing
     (moat, quality compounder, ten-bagger, India specialist, first principles, disruptive innovation,
     forensic accounting, momentum, sector cycle, devil's advocate).
  3. A Chief Multibagger Strategist weighs the 10 views and gives an outcome probability table
     (lose most → 100x+), an expected multiple, a maximum position size and kill criteria.
  4. Code applies historical base-rate caps to the probabilities (true 100-baggers are extremely rare),
     records every pick, and the Independent Backtest Agency grades the picks as time passes.

Research only. Paper money only. Not investment advice.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from agents.firm_brain import BaseAgent, as_list, clamp
from agents.llm_provider import LLMClient
from agents.multibagger.lenses import LENS_SCHEMA, LENSES, STRATEGIST_SCHEMA
from agents.multibagger.universe import GROWTH_UNIVERSE
from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data import intel
from packages.market_data.factory import get_market_provider

logger = logging.getLogger("market_ai.multibagger")

DIR = Path(os.getenv("MULTIBAGGER_DIR", "artifacts/multibagger"))
# Historical base rates: very few listed stocks ever return 100x; caps keep the odds honest.
CAP_OVER_100X = float(os.getenv("MULTIBAGGER_CAP_100X_PCT", "1"))
CAP_OVER_10X = float(os.getenv("MULTIBAGGER_CAP_10X_PCT", "15"))
BUCKETS = ["loss_over_70pct", "loss_0_to_70pct", "gain_1x_to_3x", "gain_3x_to_10x", "gain_10x_to_100x", "gain_over_100x"]
MIDPOINT = {"loss_over_70pct": 0.15, "loss_0_to_70pct": 0.65, "gain_1x_to_3x": 1.8, "gain_3x_to_10x": 5.0,
            "gain_10x_to_100x": 25.0, "gain_over_100x": 150.0}
EST_TOKENS_PER_CANDIDATE = 120_000


class LensAgent(BaseAgent):
    deep = False

    def __init__(self, llm: LLMClient, lens: Dict[str, str]):
        super().__init__(llm)
        self.lens = lens
        self.name = lens["name"]
        self.role = (lens["role"] + "\nYou are hunting for potential multibaggers (stocks that could rise many-fold "
                     "over 5-10 years), but you must be realistic: most such bets fail. Use only the DATA given. "
                     "If a figure is missing, say it is missing.")


class Strategist(BaseAgent):
    name = "Chief Multibagger Strategist"
    deep = True
    role = ("You lead the multibagger desk. Weigh 10 analysts with different philosophies and decide. Give an honest "
            "probability table of 5-10 year outcomes. Historically, fewer than 1 in 100 listed stocks ever return "
            "100x and most fast-rising small caps fall back hard, so probabilities above a few percent for 10x+ need "
            "exceptional evidence. Size positions like venture bets: small, inside a basket.")


def _num(x) -> Optional[float]:
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


async def screen_one(symbol: str, provider) -> Optional[Dict[str, Any]]:
    try:
        f = await intel.get_fundamentals(symbol)
        bars = await provider.get_history(symbol, "1D", limit=260)
    except Exception as exc:  # noqa: BLE001
        logger.info("screen %s skipped: %s", symbol, str(exc)[:120])
        return None
    if not bars or len(bars) < 60:
        return None
    last = bars[-1].close
    r1y = (last / bars[0].close - 1) * 100
    r6m = (last / bars[-min(126, len(bars))].close - 1) * 100
    hi52 = max(b.high for b in bars)
    off_high = (1 - last / hi52) * 100
    rg, eg = _num(f.get("revenue_growth_pct")), _num(f.get("earnings_growth_pct"))
    roe, de, mcap = _num(f.get("roe_pct")), _num(f.get("debt_to_equity")), _num(f.get("market_cap_cr"))
    score = 0.0
    score += _clip(rg or 0, 0, 80) / 80 * 30
    score += _clip(eg or 0, 0, 150) / 150 * 20
    score += _clip(roe or 0, 0, 35) / 35 * 15
    score -= 10 if (de or 0) > 1.5 else 0
    score += 15 if mcap and mcap < 5_000 else 10 if mcap and mcap < 20_000 else 5 if mcap and mcap < 50_000 else 0
    score += _clip(r1y, -50, 200) / 200 * 15
    score += 5 if off_high < 15 else 0
    return {
        "symbol": symbol, "company_name": f.get("company_name"), "sector": f.get("sector"), "industry": f.get("industry"),
        "price": round(last, 2), "market_cap_cr": mcap, "revenue_growth_pct": rg, "earnings_growth_pct": eg,
        "roe_pct": roe, "debt_to_equity": de, "pe_ratio": _num(f.get("pe_ratio")),
        "return_1y_pct": round(r1y, 1), "return_6m_pct": round(r6m, 1), "pct_below_52w_high": round(off_high, 1),
        "screen_score": round(score, 1), "fundamentals": f,
    }


def honest_probabilities(p: Dict[str, Any]) -> Dict[str, float]:
    """Normalise to 100% and cap the 10x+ tails at historical base rates; excess goes to the loss buckets."""
    vals = {k: max(0.0, float(_num(p.get(k)) or 0)) for k in BUCKETS}
    tot = sum(vals.values()) or 1.0
    vals = {k: v * 100 / tot for k, v in vals.items()}
    excess = 0.0
    if vals["gain_over_100x"] > CAP_OVER_100X:
        excess += vals["gain_over_100x"] - CAP_OVER_100X
        vals["gain_over_100x"] = CAP_OVER_100X
    over10 = vals["gain_10x_to_100x"] + vals["gain_over_100x"]
    if over10 > CAP_OVER_10X:
        cut = over10 - CAP_OVER_10X
        vals["gain_10x_to_100x"] = max(0.0, vals["gain_10x_to_100x"] - cut)
        excess += cut
    vals["loss_over_70pct"] += excess * 0.5
    vals["loss_0_to_70pct"] += excess * 0.5
    return {k: round(v, 1) for k, v in vals.items()}


class MultibaggerAgency:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm or LLMClient()
        self.lenses = [LensAgent(self.llm, lz) for lz in LENSES]
        self.strategist = Strategist(self.llm)
        self.provider = get_market_provider()

    async def screen(self, symbols: List[str]) -> List[Dict[str, Any]]:
        sem = asyncio.Semaphore(6)

        async def one(s):
            async with sem:
                return await screen_one(s, self.provider)
        rows = [r for r in await asyncio.gather(*(one(s) for s in symbols)) if r]
        return sorted(rows, key=lambda r: -r["screen_score"])

    async def analyse(self, cand: Dict[str, Any], emit) -> Dict[str, Any]:
        sym = cand["symbol"]
        data = {k: v for k, v in cand.items() if k != "fundamentals"}
        data["fundamentals"] = {k: v for k, v in cand["fundamentals"].items() if k not in ("data_source",)}
        try:
            data["news"] = [n.get("title") for n in (await intel.get_news(sym, limit=6))]
        except Exception:  # noqa: BLE001
            data["news"] = []

        async def run_lens(agent: LensAgent):
            await emit(sym, agent.name, "thinking…", "thinking")
            try:
                out = await agent.think(f"Could {sym} ({cand.get('company_name')}) become a multibagger over 5-10 years? "
                                        f"Apply your lens.", data, LENS_SCHEMA, symbol=sym, use_memory=False)
            except Exception as exc:  # noqa: BLE001
                out = {"verdict": "MAYBE", "multibagger_score": None, "thesis": f"(analysis failed: {exc})"}
            view = {"agent": agent.name, "lens": agent.lens["key"], "inspired_by": agent.lens["inspired_by"],
                    "verdict": str(out.get("verdict", "MAYBE")).upper(),
                    "score": clamp(out.get("multibagger_score"), 0, 100, 50) if out.get("multibagger_score") is not None else None,
                    "thesis": out.get("thesis", ""), "why_it_could_multiply": as_list(out.get("why_it_could_multiply")),
                    "what_must_go_right": as_list(out.get("what_must_go_right")), "risks": as_list(out.get("risks")),
                    "kill_signals": as_list(out.get("kill_signals"))}
            await emit(sym, agent.name, f"{view['verdict']} ({view['score']}/100) — {view['thesis']}")
            return view

        views = await asyncio.gather(*(run_lens(a) for a in self.lenses))
        await emit(sym, self.strategist.name, "weighing the 10 views…", "thinking")
        s = await self.strategist.think(
            f"Decide on {sym} as a potential multibagger.",
            {"stock": data, "analyst_views": [{k: v[k] for k in ("agent", "verdict", "score", "thesis", "risks")} for v in views]},
            STRATEGIST_SCHEMA, symbol=sym, use_memory=False, temperature=0.2)
        probs = honest_probabilities(s.get("outcome_probabilities_pct") or {})
        exp_mult = round(sum(probs[k] / 100 * MIDPOINT[k] for k in BUCKETS), 2)
        verdict = str(s.get("verdict", "WATCHLIST")).upper()
        if verdict not in ("STARTER_POSITION", "WATCHLIST", "AVOID"):
            verdict = "WATCHLIST"
        scores = [v["score"] for v in views if v["score"] is not None]
        decision = {
            "verdict": verdict, "conviction": clamp(s.get("conviction"), 0, 1, 0.3),
            "horizon_years": clamp(s.get("horizon_years"), 3, 10, 5),
            "outcome_probabilities_pct": probs, "expected_multiple": exp_mult,
            "llm_expected_multiple": s.get("expected_multiple"),
            "max_position_pct_of_risk_capital": clamp(s.get("max_position_pct_of_risk_capital"), 0, 5, 1),
            "thesis": s.get("thesis", ""), "agreement": s.get("agreement", ""), "disagreement": s.get("disagreement", ""),
            "milestones_to_watch": as_list(s.get("milestones_to_watch")), "kill_criteria": as_list(s.get("kill_criteria")),
            "honest_note": s.get("honest_note", ""),
            "panel_avg_score": round(sum(scores) / len(scores), 1) if scores else None,
            "panel_votes": {v: sum(1 for x in views if x["verdict"] == v) for v in ("STRONG_YES", "YES", "MAYBE", "NO", "STRONG_NO")},
        }
        await emit(sym, self.strategist.name,
                   f"{verdict} · expected {exp_mult}x · P(10x+) {round(probs['gain_10x_to_100x'] + probs['gain_over_100x'], 1)}% · "
                   f"P(lose >70%) {probs['loss_over_70pct']}% — {decision['honest_note']}")
        return {"symbol": sym, "candidate": data, "views": views, "decision": decision}

    async def run(self, symbols: Optional[List[str]] = None, top_n: int = 3,
                  on_event: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None) -> Dict[str, Any]:
        run_id = f"MB-{uuid.uuid4().hex[:8].upper()}"
        started = datetime.now(IST_TIMEZONE)

        async def emit(sym, agent, message, kind="result"):
            if on_event:
                await on_event({"time": datetime.now(IST_TIMEZONE).isoformat(), "symbol": sym, "agent": agent,
                                "message": str(message)[:600], "kind": kind})

        universe = [s.strip().upper() for s in (symbols or GROWTH_UNIVERSE) if s.strip()]
        await emit(None, "Screener", f"Scanning {len(universe)} stocks on live growth, quality, size and momentum…", "thinking")
        ranked = await self.screen(universe)
        await emit(None, "Screener", f"{len(ranked)} stocks had data. Top: " +
                   ", ".join(f"{r['symbol']} ({r['screen_score']})" for r in ranked[:8]))
        top_n = max(1, min(int(top_n), 5))
        results = []
        for cand in ranked[:top_n]:
            results.append(await self.analyse(cand, emit))
        report = {"run_id": run_id, "started_at": started.isoformat(),
                  "finished_at": datetime.now(IST_TIMEZONE).isoformat(),
                  "data": self.provider.provider_name, "universe_size": len(universe),
                  "screen": [{k: v for k, v in r.items() if k != "fundamentals"} for r in ranked[:30]],
                  "picks": results,
                  "disclaimer": "Research on paper only. Multibagger bets usually fail; most capital in such baskets "
                                "is lost or stagnates, and a few winners must pay for the rest. Not investment advice."}
        self._save(report)
        return report

    @staticmethod
    def _save(report: Dict[str, Any]) -> None:
        (DIR / "runs").mkdir(parents=True, exist_ok=True)
        (DIR / "runs" / f"{report['run_id']}.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        (DIR / "latest.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        p = DIR / "picks.json"
        picks = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        for r in report["picks"]:
            d = r["decision"]
            picks.append({"run_id": report["run_id"], "symbol": r["symbol"], "picked_at": report["finished_at"],
                          "price_at_pick": r["candidate"]["price"], "verdict": d["verdict"],
                          "expected_multiple": d["expected_multiple"], "conviction": d["conviction"],
                          "p_10x_plus": round(d["outcome_probabilities_pct"]["gain_10x_to_100x"]
                                              + d["outcome_probabilities_pct"]["gain_over_100x"], 1),
                          "views": {v["agent"]: v["verdict"] for v in r["views"]}})
        p.write_text(json.dumps(picks, indent=1), encoding="utf-8")


def load_picks() -> List[Dict[str, Any]]:
    p = DIR / "picks.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def latest_run() -> Optional[Dict[str, Any]]:
    p = DIR / "latest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
