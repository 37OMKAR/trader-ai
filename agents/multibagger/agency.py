"""
Market AI — Multibagger Discovery Agency (v2).

A research desk for long-horizon, high-growth bets on Indian listed companies, built on what the evidence says
actually predicts 10x-100x outcomes, and honest about the odds.

Pipeline (all numbers from live data, computed in code):
  1. Universe   — official NIFTY Midcap 150 + Smallcap 250 + Microcap 250 constituents (niftyindices.com),
                  or your own list. Liquidity filter from 3 months of real trading value.
  2. Snapshot   — up to 4 years of annual statements + 1 year of prices per stock (snapshot.py).
  3. Factors    — Yartseva (2025) multibagger factors, Motilal Oswal SQGLP (2014), Piotroski, Beneish,
                  cash conversion, dilution, leverage; vetoes for negative equity and illiquidity (factors.py).
  4. Panel      — 12 analysts, each with its own quantitative checklist, reason over the same snapshot.
                  A failed or data-starved analyst ABSTAINS and is excluded (never counted as a vote).
                  Identical inputs are cached, so re-running the same day costs no tokens.
  5. Strategist — weighs the panel, gives outcome odds; code blends them 50/50 with a house prior set by the
                  factor score, caps the tails at base rates, and enforces hard rules (forensic flags, quorum).
  6. Every pick is stored and graded later by the Independent Backtest Agency.
Research only, paper money only, not investment advice.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

from agents.firm_brain import BaseAgent, as_list, clamp
from agents.llm_provider import LLMClient
from agents.multibagger import factors
from agents.multibagger.lenses import LENS_SCHEMA, LENSES, STRATEGIST_SCHEMA
from agents.multibagger.snapshot import InsufficientData, fetch_snapshot
from agents.multibagger.universe import fetch_universe
from packages.market_calendar.calendar import IST_TIMEZONE
from packages.market_data import intel
from packages.market_data.universe import normalize_symbol, to_yahoo

logger = logging.getLogger("market_ai.multibagger")

DIR = Path(os.getenv("MULTIBAGGER_DIR", "artifacts/multibagger"))
CAP_OVER_100X = float(os.getenv("MULTIBAGGER_CAP_100X_PCT", "1"))
CAP_OVER_10X = float(os.getenv("MULTIBAGGER_CAP_10X_PCT", "15"))
MIN_ADTV_CR = float(os.getenv("MULTIBAGGER_MIN_ADTV_CR", "1"))      # India: Rs 1 cr/day
MIN_ADTV_US_M = float(os.getenv("MULTIBAGGER_MIN_ADTV_US_M", "1"))  # US: $1M/day
MAX_FUNDAMENTAL_SCAN = int(os.getenv("MULTIBAGGER_MAX_SCAN", "700"))  # covers all 651 index stocks
QUORUM = int(os.getenv("MULTIBAGGER_QUORUM", "8"))
PROMPT_VERSION = "mb-v3"
if CAP_OVER_100X > CAP_OVER_10X:
    raise ValueError("MULTIBAGGER_CAP_100X_PCT must not exceed MULTIBAGGER_CAP_10X_PCT")
BUCKETS = ["loss_over_70pct", "loss_0_to_70pct", "gain_1x_to_3x", "gain_3x_to_10x", "gain_10x_to_100x", "gain_over_100x"]
# Representative multiple per bucket (10-baggers cluster near 10-20x, so 15x, not the 55x midpoint).
MIDPOINT = {"loss_over_70pct": 0.15, "loss_0_to_70pct": 0.65, "gain_1x_to_3x": 1.8, "gain_3x_to_10x": 5.0,
            "gain_10x_to_100x": 15.0, "gain_over_100x": 120.0}
EST_TOKENS_PER_CANDIDATE = 150_000  # 12 analysts + strategist, LongCat 2.5 (fast mode for analysts)
_SNAPSHOT_SKIP = ("business_summary", "content_hash", "fiscal_years")


class LensAgent(BaseAgent):
    deep = False

    def __init__(self, llm: LLMClient, lens: Dict[str, str]):
        super().__init__(llm)
        self.lens = lens
        self.name = lens["name"]
        self.role = (lens["role"] + "\nYou apply this school's PUBLISHED principles; you do not speak for any real person. "
                     "You are judging whether this company could compound many-fold over 5-10 years, knowing that most "
                     "such bets fail. Reason ONLY from the DATA. Every claim must cite a figure from the DATA in "
                     "figures_cited. If the data is too thin for your lens, set abstain=true.")


class Strategist(BaseAgent):
    name = "Chief Multibagger Strategist"
    deep = True
    role = ("You lead the multibagger desk. Weigh 12 analysts with different philosophies plus the code-computed "
            "factor models and decide. Fewer than 1 in 100 listed stocks ever return 100x, and most fast-rising small "
            "caps fall back hard: odds above a few percent for 10x+ need exceptional evidence. Evidence from research: "
            "free cash flow yield, book-to-market, small size and profitability predict 10x outcomes; buying near a "
            "12-month high and capital-hungry growth (assets outgrowing EBITDA) hurt; past earnings growth alone does "
            "not predict. Size positions like venture bets: small, inside a basket.")


def _pct(v) -> float:
    if isinstance(v, str):
        v = v.strip().rstrip("%").strip()
    x = float(v)
    if x != x or x < 0:
        raise ValueError(f"bad probability {v!r}")
    return x


def honest_probabilities(p: Dict[str, Any]) -> Dict[str, float]:
    """Strict: all 6 buckets must be present and numeric ('30%' accepted) and sum to 90-110 before normalising.
    Then cap the 10x+ tails at base rates; the excess goes to the two loss buckets. Raises ValueError otherwise."""
    if not isinstance(p, dict) or any(k not in p for k in BUCKETS):
        raise ValueError(f"odds must give all of {BUCKETS}")
    vals = {k: _pct(p[k]) for k in BUCKETS}
    tot = sum(vals.values())
    if not 90 <= tot <= 110:
        raise ValueError(f"odds sum to {tot:.1f}, not ~100")
    vals = {k: v * 100 / tot for k, v in vals.items()}
    excess = 0.0
    if vals["gain_over_100x"] > CAP_OVER_100X:
        excess += vals["gain_over_100x"] - CAP_OVER_100X
        vals["gain_over_100x"] = CAP_OVER_100X
    over10 = vals["gain_10x_to_100x"] + vals["gain_over_100x"]
    if over10 > CAP_OVER_10X:
        cut = min(over10 - CAP_OVER_10X, vals["gain_10x_to_100x"])
        vals["gain_10x_to_100x"] -= cut
        excess += cut
    vals["loss_over_70pct"] += excess / 2
    vals["loss_0_to_70pct"] += excess / 2
    return {k: round(v, 2) for k, v in vals.items()}


def expected_multiple(p: Dict[str, float]) -> float:
    return round(sum(p[k] / 100 * MIDPOINT[k] for k in BUCKETS), 2)


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path, default, strict: bool = False):
    """Read JSON. A corrupt file is moved aside. strict=True (track records): refuse to continue while any
    moved-aside copy exists, so history is never silently restarted. strict=False (caches): use the default."""
    corrupt = sorted(path.parent.glob(path.name + ".corrupt-*")) if path.parent.exists() else []
    if strict and corrupt:
        raise RuntimeError(f"{path.name} was unreadable and moved to {corrupt[-1].name}; restore or delete it first")
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return default
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        bad = path.with_suffix(path.suffix + f".corrupt-{datetime.now(IST_TIMEZONE):%Y%m%d%H%M%S%f}")
        try:
            path.replace(bad)
            logger.error("corrupt %s moved to %s", path, bad)
        except FileNotFoundError:
            pass  # another reader moved it first
        if strict:
            raise RuntimeError(f"{path.name} was unreadable; moved to {bad.name}. Restore or delete it.")
        return default


import threading  # noqa: E402

_CACHE_LOCK = threading.Lock()  # works across event loops and worker threads


def _cache_path() -> Path:
    return DIR / "llm_cache.json"


def _cache_get_sync(key: str) -> Optional[Dict[str, Any]]:
    with _CACHE_LOCK:
        return _read_json(_cache_path(), {}).get(key)


async def _cache_get(key: str) -> Optional[Dict[str, Any]]:
    return await asyncio.to_thread(_cache_get_sync, key)


def _cache_put_sync(key: str, value: Dict[str, Any]) -> None:
    with _CACHE_LOCK:
        d = _read_json(_cache_path(), {})
        d[key] = value
        if len(d) > 3000:
            d = dict(list(d.items())[-3000:])
        _atomic_write(_cache_path(), json.dumps(d))


async def _cache_put(key: str, value: Dict[str, Any]) -> None:
    await asyncio.to_thread(_cache_put_sync, key, value)


async def liquidity_filter(symbols: List[str], divisor: float = 1e7) -> Dict[str, Optional[float]]:
    """Average daily traded value (last ~60 sessions) in local currency / divisor (1e7 = Rs crore, 1e6 = $ million),
    from one bulk Yahoo download per 100 stocks."""
    import yfinance as yf
    out: Dict[str, Optional[float]] = {}

    def batch(chunk):
        return yf.download([to_yahoo(s) for s in chunk], period="3mo", interval="1d", group_by="ticker",
                           auto_adjust=True, progress=False, threads=True)
    for i in range(0, len(symbols), 100):
        chunk = symbols[i:i + 100]
        try:
            df = await asyncio.to_thread(batch, chunk)
        except Exception as exc:  # noqa: BLE001
            logger.warning("bulk liquidity download failed: %s", str(exc)[:120])
            continue
        for s in chunk:
            try:
                import pandas as pd
                sub = df[to_yahoo(s)] if isinstance(df.columns, pd.MultiIndex) else df
                tv = (sub["Close"] * sub["Volume"]).dropna().tail(60)
                out[s] = round(float(tv.mean()) / divisor, 2) if len(tv) >= 20 else None
            except Exception:  # noqa: BLE001
                out[s] = None
    return out


class MultibaggerAgency:
    def __init__(self, llm: Optional[LLMClient] = None):
        self.llm = llm or LLMClient()
        self.lenses = [LensAgent(self.llm, lz) for lz in LENSES]
        self.strategist = Strategist(self.llm)

    # ── stage 2: snapshots (cached per day) ──────────────────────────────────
    async def snapshots(self, symbols: List[str]) -> Dict[str, Any]:
        day = datetime.now(IST_TIMEZONE).date().isoformat()
        cdir = DIR / "snapshots" / f"{day}-{PROMPT_VERSION}"  # markets share it: US symbols end in .US  # code changes never reuse old snapshots
        cdir.mkdir(parents=True, exist_ok=True)
        sem = asyncio.Semaphore(8)
        ok, failed = {}, {}

        async def one(sym):
            f = cdir / f"{sym}.json"
            if f.exists():
                cached = _read_json(f, None)
                if cached is not None:
                    ok[sym] = cached
                    return
            async with sem:
                try:
                    snap = await fetch_snapshot(sym)
                except InsufficientData as exc:
                    failed[sym] = str(exc)
                    return
                except Exception as exc:  # noqa: BLE001 — report, don't hide
                    failed[sym] = f"{type(exc).__name__}: {str(exc)[:120]}"
                    return
            await asyncio.to_thread(_atomic_write, f, json.dumps(snap, default=str, allow_nan=False))
            ok[sym] = snap
        await asyncio.gather(*(one(s) for s in symbols))
        return {"ok": ok, "failed": failed}

    # ── stage 4: one analyst ─────────────────────────────────────────────────
    async def run_lens(self, agent: LensAgent, snap: Dict[str, Any], comp: Dict[str, Any], news: List[str], emit) -> Dict[str, Any]:
        sym = snap["symbol"]
        checklist = factors.lens_checklist(agent.lens["key"], snap)
        data = {"company": {k: v for k, v in snap.items() if k not in _SNAPSHOT_SKIP},
                "business": snap.get("business_summary"), "your_checklist": checklist,
                "factor_models": {"composite": comp["score"], "yartseva": comp["yartseva"]["score"],
                                  "sqglp": comp["sqglp"]["score"], "forensic_flags": comp["forensic"]["flags"]},
                "recent_headlines": news}
        key = hashlib.sha256(f"{PROMPT_VERSION}|{agent.lens['key']}|{snap['content_hash']}|{json.dumps(checklist, default=str)}|"
                             f"{json.dumps(news)}".encode()).hexdigest()[:24]
        cached = await _cache_get(key)
        base = {"agent": agent.name, "lens": agent.lens["key"], "inspired_by": agent.lens["inspired_by"],
                "checklist": checklist}
        if cached:
            await emit(sym, agent.name, f"{cached['verdict']} ({cached['score']}/100) [cached, no tokens] — {cached['thesis']}")
            return {**base, **cached, "cached": True}
        await emit(sym, agent.name, f"thinking… checklist {checklist['passed']}/{checklist['known']} passed", "thinking")
        try:
            out = await agent.think(
                f"Could {sym} ({snap.get('company_name')}) compound many-fold over 5-10 years? Apply your lens to the "
                f"DATA and your checklist.", data, LENS_SCHEMA, symbol=sym, use_memory=False,
                data_limit=30000, strict_data=True)
        except Exception as exc:  # noqa: BLE001 — abstain, never fake a vote
            view = {"abstained": True, "abstain_reason": f"LLM failed: {str(exc)[:160]}", "verdict": None, "score": None,
                    "thesis": ""}
            await emit(sym, agent.name, f"ABSTAINED — {view['abstain_reason']}", "error")
            return {**base, **view}
        if str(out.get("abstain")).lower() in ("true", "1", "yes") or not out.get("verdict"):
            view = {"abstained": True, "abstain_reason": out.get("thesis") or "analyst said the data is too thin",
                    "verdict": None, "score": None, "thesis": out.get("thesis", "")}
        else:
            verdict = str(out.get("verdict")).upper().replace(" ", "_")
            try:
                score = float(out.get("multibagger_score"))
                if not 0 <= score <= 100:
                    raise ValueError
            except (TypeError, ValueError):
                score = None
            if verdict not in ("STRONG_YES", "YES", "MAYBE", "NO", "STRONG_NO") or score is None:
                view = {"abstained": True, "verdict": None, "score": None, "thesis": out.get("thesis", ""),
                        "abstain_reason": f"malformed output (verdict={out.get('verdict')!r}, score={out.get('multibagger_score')!r})"}
            else:
                view = {"abstained": False, "verdict": verdict, "score": round(score),
                        "thesis": out.get("thesis", ""), "why_it_could_multiply": as_list(out.get("why_it_could_multiply")),
                        "what_must_go_right": as_list(out.get("what_must_go_right")), "risks": as_list(out.get("risks")),
                        "kill_signals": as_list(out.get("kill_signals")), "figures_cited": as_list(out.get("figures_cited"), 12)}
        if not view["abstained"]:
            await _cache_put(key, view)
        await emit(sym, agent.name, ("ABSTAINED — " + view["abstain_reason"]) if view["abstained"]
                   else f"{view['verdict']} ({view['score']}/100) — {view['thesis']}")
        return {**base, **view}

    # ── stage 4-5: one candidate ─────────────────────────────────────────────
    async def analyse(self, snap: Dict[str, Any], comp: Dict[str, Any], emit) -> Dict[str, Any]:
        sym = snap["symbol"]
        try:
            news = [n.get("title") for n in (await intel.get_news(sym, limit=6)) if n.get("title")]
        except Exception:  # noqa: BLE001
            news = []
        views = await asyncio.gather(*(self.run_lens(a, snap, comp, news, emit) for a in self.lenses))
        voting = [v for v in views if not v.get("abstained")]
        prior = factors.prior_for(comp["score"])
        await emit(sym, self.strategist.name, f"weighing {len(voting)} analysts (+{len(views) - len(voting)} abstained)…", "thinking")
        llm_probs, s, strat_error = None, {}, None
        slim_views = [{"agent": v["agent"], "verdict": v["verdict"], "score": v["score"],
                       "thesis": (v.get("thesis") or "")[:300], "risks": (v.get("risks") or [])[:3],
                       "evidence": (v.get("figures_cited") or [])[:4]} for v in voting]
        slim_factors = {"composite": comp["score"], "yartseva": comp["yartseva"]["score"], "sqglp": comp["sqglp"]["score"],
                        "piotroski_pct": comp["piotroski_pct"],
                        "yartseva_checks": [f"{c['check']}: {c['value']}" for c in comp["yartseva"]["checks"] if c["max"]],
                        "forensic_flags": [f["text"] for f in comp["forensic"]["flags"]]}
        try:
            s = await self.strategist.think(
                f"Decide on {sym} as a potential multibagger. All {len(voting)} voting analysts are listed in full.",
                {"company": {k: v for k, v in snap.items() if k not in _SNAPSHOT_SKIP and k not in ("piotroski", "beneish")},
                 "factor_models": slim_factors, "house_prior_odds_pct": prior, "analyst_views": slim_views},
                STRATEGIST_SCHEMA, symbol=sym, use_memory=False, temperature=0.2, data_limit=40000, strict_data=True)
            llm_probs = honest_probabilities(s.get("outcome_probabilities_pct") or {})
            verdict = str(s.get("verdict", "")).upper()
            if verdict not in ("STARTER_POSITION", "WATCHLIST", "AVOID"):
                raise ValueError(f"invalid verdict {s.get('verdict')!r}")
        except Exception as exc:  # noqa: BLE001 — no odds, no position: never invent them
            strat_error = f"{type(exc).__name__}: {str(exc)[:200]}"
            await emit(sym, self.strategist.name, f"strategist output unusable ({strat_error})", "error")
        overrides = []
        if strat_error:
            verdict, blended = "WATCHLIST", None
            overrides.append("No strategist decision: WATCHLIST, no odds and no position size")
        else:
            blended = honest_probabilities({k: 0.5 * prior[k] + 0.5 * llm_probs[k] for k in BUCKETS})
        if comp["forensic"]["severe"] >= 2 and verdict == "STARTER_POSITION":
            verdict = "WATCHLIST"
            overrides.append("Downgraded to WATCHLIST: 2+ severe forensic flags")
        if len(voting) < QUORUM and verdict == "STARTER_POSITION":
            verdict = "WATCHLIST"
            overrides.append(f"Downgraded to WATCHLIST: only {len(voting)} of {len(views)} analysts gave a valid view (quorum {QUORUM})")
        if comp.get("insufficient") and verdict == "STARTER_POSITION":
            verdict = "WATCHLIST"
            overrides.append("Downgraded to WATCHLIST: factor models had too little data")

        def num(key, lo, hi):
            try:
                x = float(s.get(key))
                return max(lo, min(hi, x))
            except (TypeError, ValueError):
                return None
        max_pos = None if strat_error else num("max_position_pct_of_risk_capital", 0, 5)
        if verdict != "STARTER_POSITION":
            max_pos = 0.0
        elif comp["forensic"]["severe"] >= 1 and max_pos is not None:
            max_pos = min(max_pos, 1.0)
        scores = [v["score"] for v in voting]
        decision = {
            "verdict": verdict, "overrides": overrides,
            "conviction": None if strat_error else num("conviction", 0, 1),
            "horizon_years": None if strat_error else num("horizon_years", 3, 10),
            "outcome_probabilities_pct": blended,
            "expected_multiple": expected_multiple(blended) if blended else None,
            "expected_multiple_note": "probability-weighted, bucket values 0.15/0.65/1.8/5/15/120x; house prior is "
                                      "uncalibrated until the Backtest Agency has graded mature picks",
            "prior_probabilities_pct": prior, "prior_expected_multiple": expected_multiple(prior),
            "strategist_probabilities_pct": llm_probs, "strategist_stated_multiple": s.get("expected_multiple"),
            "max_position_pct_of_risk_capital": max_pos,
            "thesis": s.get("thesis", ""), "agreement": s.get("agreement", ""), "disagreement": s.get("disagreement", ""),
            "milestones_to_watch": as_list(s.get("milestones_to_watch")), "kill_criteria": as_list(s.get("kill_criteria")),
            "honest_note": s.get("honest_note", ""), "strategist_error": strat_error,
            "panel_avg_score": round(sum(scores) / len(scores), 1) if scores else None,
            "panel_votes": {v: sum(1 for x in voting if x["verdict"] == v) for v in ("STRONG_YES", "YES", "MAYBE", "NO", "STRONG_NO")},
            "analysts_voting": len(voting), "analysts_abstained": len(views) - len(voting),
        }
        if blended:
            p = blended
            await emit(sym, self.strategist.name,
                       f"{verdict} · expected {decision['expected_multiple']}x · P(10x+) {round(p['gain_10x_to_100x'] + p['gain_over_100x'], 1)}% · "
                       f"P(lose >70%) {p['loss_over_70pct']}%" + (f" · {'; '.join(overrides)}" if overrides else ""))
        else:
            await emit(sym, self.strategist.name, f"{verdict} · {'; '.join(overrides)}", "error")
        return {"symbol": sym, "snapshot": snap, "factors": comp, "views": views, "decision": decision}

    # ── full run ─────────────────────────────────────────────────────────────
    async def run(self, symbols: Optional[List[str]] = None, top_n: int = 3,
                  on_event: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
                  market: str = "IN") -> Dict[str, Any]:
        market = (market or "IN").upper()
        run_id = f"MB-{uuid.uuid4().hex[:8].upper()}"
        started = datetime.now(IST_TIMEZONE)

        async def emit(sym, agent, message, kind="result"):
            if on_event:
                await on_event({"time": datetime.now(IST_TIMEZONE).isoformat(), "symbol": sym, "agent": agent,
                                "message": str(message)[:700], "kind": kind})

        funnel: Dict[str, Any] = {}
        if symbols:
            from packages.market_data.universe import us_symbol
            universe = [us_symbol(s) if market == "US" else normalize_symbol(s) for s in symbols if s.strip()]
            source, meta = "your list", {}
            to_scan = universe
            funnel["universe"] = len(universe)
        else:
            stocks, source = await fetch_universe(market)
            meta = {s["symbol"]: s for s in stocks}
            universe = [s["symbol"] for s in stocks]
            funnel["universe"] = len(universe)
            await emit(None, "Screener", f"Universe: {len(universe)} stocks from {source}. Checking liquidity…", "thinking")
            liq = await liquidity_filter(universe, divisor=1e6 if market == "US" else 1e7)
            if not any(v is not None for v in liq.values()):
                raise RuntimeError("Liquidity check got no price data from Yahoo for any stock; scan aborted")
            floor = MIN_ADTV_US_M if market == "US" else MIN_ADTV_CR
            liquid = [s for s in universe if (liq.get(s) or 0) >= floor]
            funnel["no_price_data"] = sum(1 for s in universe if liq.get(s) is None)
            funnel["illiquid"] = len(universe) - len(liquid) - funnel["no_price_data"]
            funnel["liquid"] = len(liquid)
            if len(liquid) > MAX_FUNDAMENTAL_SCAN:  # keep the most tradable, and say so
                liquid = sorted(liquid, key=lambda x: -(liq.get(x) or 0))[:MAX_FUNDAMENTAL_SCAN]
            funnel["truncated"] = funnel["liquid"] - len(liquid)
            to_scan = liquid
        await emit(None, "Screener", f"Reading 4 years of statements for {len(to_scan)} stocks…", "thinking")
        snaps = await self.snapshots(to_scan)
        funnel["snapshot_ok"], funnel["snapshot_failed"] = len(snaps["ok"]), len(snaps["failed"])
        ranked = []
        for sym, snap in snaps["ok"].items():
            comp = factors.composite(snap)
            ranked.append((comp, snap))
        funnel["vetoed"] = sum(1 for c, _ in ranked if c["vetoed"])
        funnel["insufficient_data"] = sum(1 for c, _ in ranked if not c["vetoed"] and (c["insufficient"] or c["score"] is None))
        ranked = sorted([r for r in ranked if not r[0]["vetoed"] and not r[0]["insufficient"] and r[0]["score"] is not None],
                        key=lambda r: -r[0]["score"])
        funnel["ranked"] = len(ranked)
        await emit(None, "Screener", "Top by factor score: " + ", ".join(f"{s['symbol']} {c['score']}" for c, s in ranked[:10]))
        top_n = max(1, min(int(top_n), 5))
        results = []
        for comp, snap in ranked[:top_n]:
            results.append(await self.analyse(snap, comp, emit))
        report = {
            "run_id": run_id, "version": PROMPT_VERSION, "market": market, "started_at": started.isoformat(),
            "finished_at": datetime.now(IST_TIMEZONE).isoformat(), "universe_source": source, "funnel": funnel,
            "screen": [{"symbol": s["symbol"], "company_name": s.get("company_name"), "index": (meta.get(s["symbol"]) or {}).get("index"),
                        "sector": s.get("sector"), "score": c["score"], "yartseva": c["yartseva"]["score"],
                        "sqglp": c["sqglp"]["score"], "piotroski": (s.get("piotroski") or {}).get("score"),
                        "fcf_yield_pct": s.get("fcf_yield_3y_avg_pct"), "book_to_market": s.get("book_to_market"),
                        "market_cap_cr": s.get("market_cap_cr"), "market_cap_display": s.get("market_cap_display"),
                        "roce_pct": s.get("roce_pct"),
                        "revenue_cagr_pct": s.get("revenue_cagr_pct"), "range_pos_pct": s.get("position_in_12m_range_pct"),
                        "implied_growth_pct": s.get("implied_growth_reverse_dcf_pct"),
                        "flags": [f["text"] for f in c["forensic"]["flags"] if f["severity"] != "watch"]}
                       for c, s in ranked[:50]],
            "data_failures": dict(list(snaps["failed"].items())[:100]),
            "picks": results,
            "method": {
                "factors": "Yartseva (2025) factors 45% + Motilal Oswal SQGLP (2014) 40% + Piotroski 15% (only checks with data count; models without data are re-weighted), minus 8 pts per severe forensic flag; vetoes: negative equity, illiquid. Point bands are house rules that follow the papers' signs.",
                "odds": f"strategist odds blended 50/50 with a house prior set by factor score; 100x+ capped at {CAP_OVER_100X}%, 10x+ at {CAP_OVER_10X}%",
                "rules": f"STARTER_POSITION needs >= {QUORUM} valid analyst views, < 2 severe forensic flags, enough factor data and a valid strategist decision; malformed or failed outputs abstain",
                "liquidity_min_per_day": f"${MIN_ADTV_US_M}M" if market == "US" else f"Rs {MIN_ADTV_CR} cr",
                "size_note": "US sizes are converted to INR at the live USD/INR rate so one set of size bands applies",
            },
            "disclaimer": "Research on paper only. Multibagger bets usually fail; most capital in such baskets is lost or "
                          "stagnates, and a few winners must pay for the rest. The house prior is a judgement, recalibrated "
                          "as the Backtest Agency grades real picks. Not investment advice.",
        }
        self._save(report)
        return report

    @staticmethod
    def _save(report: Dict[str, Any]) -> None:
        text = json.dumps(report, indent=1, default=str)
        _atomic_write(DIR / "runs" / f"{report['run_id']}.json", text)
        _atomic_write(DIR / "latest.json", text)
        p = DIR / "picks.json"
        picks = _read_json(p, [], strict=True)
        for r in report["picks"]:
            d = r["decision"]
            pr = d["outcome_probabilities_pct"]
            picks.append({"run_id": report["run_id"], "market": report.get("market", "IN"), "symbol": r["symbol"],
                          "picked_at": report["finished_at"],
                          "price_at_pick": r["snapshot"]["price"], "verdict": d["verdict"],
                          "expected_multiple": d["expected_multiple"], "conviction": d["conviction"],
                          "factor_score": r["factors"]["score"],
                          "p_10x_plus": round(pr["gain_10x_to_100x"] + pr["gain_over_100x"], 2) if pr else None,
                          "views": {v["agent"]: v["verdict"] for v in r["views"] if not v.get("abstained")}})
        _atomic_write(p, json.dumps(picks, indent=1))


def load_picks() -> List[Dict[str, Any]]:
    return _read_json(DIR / "picks.json", [], strict=True)


def latest_run() -> Optional[Dict[str, Any]]:
    return _read_json(DIR / "latest.json", None)
