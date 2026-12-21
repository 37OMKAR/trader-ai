"""
Market AI — The Company Brain.

Every agent in the firm thinks with LongCat 2.5 through this module. It gives
the whole firm one shared mind:

1. FIRM CHARTER   — one set of house rules injected into every agent's prompt
                    (Indian markets focus, never invent numbers, risk discipline).
2. FIRM MEMORY    — a persistent store (artifacts/memory/firm_brain.json) of
                    every committee decision, every post-trade lesson and the
                    current house view. Agents read it before they think.
3. BaseAgent      — the common "think" method every agent uses: charter + role
                    + live data + memory -> LongCat -> validated JSON.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.llm_provider import LLMClient
from packages.market_calendar.calendar import IST_TIMEZONE

FIRM_NAME = os.getenv("FIRM_NAME", "Trader Pro Capital")

FIRM_CHARTER = f"""You are part of {FIRM_NAME}, an AI research and paper-trading firm covering Indian markets (NSE/BSE, NIFTY, SENSEX, F&O) and US markets (NYSE/Nasdaq, S&P 500, Nasdaq 100).
House rules every agent follows:
1. Use ONLY the numbers given to you in DATA. Never invent prices, ratios, flows, dates, news or statistics. If something is missing, say it is missing and lower your confidence.
2. Prices are in the stock's own currency: Indian Rupees (₹) for NSE/BSE, US Dollars ($) for US stocks (symbols ending ".US"); the DATA states which. Indian flows are in ₹ crore. Compare a stock with ITS market's benchmark (NIFTY 50 or S&P 500).
3. Be specific and decisive, but honest about uncertainty. Prefer "insufficient evidence" over a confident guess.
4. Capital preservation comes first: every trade idea needs a stop-loss and a reason it could fail.
5. Learn from the firm's memory: if a past lesson applies, say how it changes your view.
6. All trading is paper trading (simulated money). Nothing here is investment advice."""


def _now() -> str:
    return datetime.now(IST_TIMEZONE).isoformat()


class FirmMemory:
    """Durable JSON memory shared by every agent and every API worker in this process."""

    MAX_DECISIONS = 500
    MAX_LESSONS = 300
    MAX_CHATS = 200

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = Path(path or os.getenv("FIRM_BRAIN_PATH", "artifacts/memory/firm_brain.json"))
        self._lock = asyncio.Lock()
        self._data = self._load()

    def _load(self) -> Dict[str, Any]:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                for k in ("decisions", "lessons", "chats"):
                    data.setdefault(k, [])
                data.setdefault("house_view", None)
                return data
            except (ValueError, OSError):
                backup = self.path.with_suffix(".corrupt.json")
                self.path.replace(backup)
        return {"decisions": [], "lessons": [], "chats": [], "house_view": None}

    def _save_sync(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    async def _save(self) -> None:
        await asyncio.to_thread(self._save_sync)

    # ── decisions ────────────────────────────────────────────────────────
    async def record_decision(self, decision: Dict[str, Any]) -> Dict[str, Any]:
        async with self._lock:
            entry = {"decision_id": f"DEC-{uuid.uuid4().hex[:10].upper()}", "recorded_at": _now(),
                     "reviewed": False, **decision}
            self._data["decisions"].append(entry)
            self._data["decisions"] = self._data["decisions"][-self.MAX_DECISIONS:]
            await self._save()
            # Permanent append-only archive: the working memory keeps the latest 500, the auditor reads them all.
            line = json.dumps(entry, default=str, ensure_ascii=False) + "\n"
            await asyncio.to_thread(self._append_archive, line)
            return entry

    def _archive_path(self) -> Path:
        return self.path.with_name("decisions_archive.jsonl")

    def _append_archive(self, line: str) -> None:
        with open(self._archive_path(), "a", encoding="utf-8") as f:
            f.write(line)

    def backfill_archive(self) -> int:
        """One-time: copy decisions already in working memory into the archive (they predate it)."""
        p = self._archive_path()
        have = set()
        if p.exists():
            with open(p, encoding="utf-8") as f:
                for line in f:
                    try:
                        have.add(json.loads(line)["decision_id"])
                    except Exception:  # noqa: BLE001
                        pass
        missing = [d for d in self._data["decisions"] if d.get("decision_id") not in have]
        if missing:
            with open(p, "a", encoding="utf-8") as f:
                for d in missing:
                    f.write(json.dumps(d, default=str, ensure_ascii=False) + "\n")
        return len(missing)

    def all_decisions(self) -> List[Dict[str, Any]]:
        """Every decision ever recorded (archive), with the newest in-memory state (e.g. reviews) taking priority."""
        merged: Dict[str, Dict[str, Any]] = {}
        p = self._archive_path()
        if p.exists():
            with open(p, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    try:
                        d = json.loads(line)
                        merged[d["decision_id"]] = d
                    except Exception:  # noqa: BLE001 — a torn last line from a crash: skip it, say so
                        logging.getLogger("market_ai.agents").warning("decision archive line %d unreadable", n)
        for d in self._data["decisions"]:
            merged[d["decision_id"]] = d
        return sorted(merged.values(), key=lambda d: d.get("recorded_at") or "")

    async def mark_reviewed(self, decision_id: str, review: Dict[str, Any]) -> None:
        async with self._lock:
            for d in self._data["decisions"]:
                if d.get("decision_id") == decision_id:
                    d["reviewed"] = True
                    d["review"] = review
            await self._save()

    def decisions(self, symbol: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        items = self._data["decisions"]
        if symbol:
            items = [d for d in items if d.get("symbol") == symbol.upper()]
        return items[-limit:][::-1]

    def unreviewed_decisions(self, min_age_days: float = 3.0) -> List[Dict[str, Any]]:
        out = []
        now = datetime.now(IST_TIMEZONE)
        for d in self._data["decisions"]:
            if d.get("reviewed") or d.get("action") not in ("BUY", "SELL"):
                continue
            try:
                age = (now - datetime.fromisoformat(d["recorded_at"])).total_seconds() / 86400
            except (KeyError, ValueError):
                continue
            if age >= min_age_days:
                out.append(d)
        return out

    # ── lessons ──────────────────────────────────────────────────────────
    async def add_lesson(self, lesson: Dict[str, Any]) -> Dict[str, Any]:
        async with self._lock:
            entry = {"lesson_id": f"LES-{uuid.uuid4().hex[:8].upper()}", "timestamp": _now(), **lesson}
            self._data["lessons"].append(entry)
            self._data["lessons"] = self._data["lessons"][-self.MAX_LESSONS:]
            await self._save()
            return entry

    def lessons(self, symbol: Optional[str] = None, limit: int = 5) -> List[Dict[str, Any]]:
        items = self._data["lessons"]
        if symbol:
            sym = symbol.upper()
            own = [l for l in items if l.get("symbol") == sym]
            firmwide = [l for l in items if l.get("symbol") != sym]
            return (own[-limit:] + firmwide[-max(0, limit - len(own[-limit:])):])[::-1][:limit]
        return items[-limit:][::-1]

    # ── house view & chats ───────────────────────────────────────────────
    async def set_house_view(self, view: Dict[str, Any]) -> None:
        async with self._lock:
            self._data["house_view"] = {**view, "updated_at": _now()}
            await self._save()

    @property
    def house_view(self) -> Optional[Dict[str, Any]]:
        return self._data.get("house_view")

    async def add_chat(self, question: str, answer: str) -> None:
        async with self._lock:
            self._data["chats"].append({"at": _now(), "q": question, "a": answer})
            self._data["chats"] = self._data["chats"][-self.MAX_CHATS:]
            await self._save()

    def stats(self) -> Dict[str, Any]:
        return {
            "path": str(self.path),
            "decisions": len(self._data["decisions"]),
            "unreviewed_decisions": sum(1 for d in self._data["decisions"] if not d.get("reviewed")),
            "lessons": len(self._data["lessons"]),
            "chats": len(self._data["chats"]),
            "house_view_updated_at": (self.house_view or {}).get("updated_at"),
        }

    def context_block(self, symbol: Optional[str] = None) -> str:
        """Compact memory text injected into agent prompts."""
        parts = []
        hv = self.house_view
        if hv:
            parts.append(f"Firm house view ({hv.get('updated_at', '')[:16]}): {hv.get('stance')} — {hv.get('summary')}")
        ls = self.lessons(symbol, limit=4)
        if ls:
            parts.append("Lessons from past trades:\n" + "\n".join(
                f"- [{l.get('symbol')}] {l.get('lesson')}" for l in ls))
        ds = self.decisions(symbol, limit=3) if symbol else []
        if ds:
            parts.append("Recent committee decisions on this symbol:\n" + "\n".join(
                f"- {d.get('recorded_at', '')[:10]}: {d.get('action')} @ {'$' if str(d.get('symbol', '')).endswith('.US') else '₹'}{d.get('entry_price')} "
                f"(confidence {d.get('confidence')}) {('→ ' + str(d['review'].get('alpha_vs_nifty_pct')) + '% alpha') if d.get('review') else ''}"
                for d in ds))
        return "\n\n".join(parts) if parts else "No firm memory yet — this is a fresh start."


_MEMORY: Optional[FirmMemory] = None


def get_firm_memory() -> FirmMemory:
    global _MEMORY
    if _MEMORY is None:
        _MEMORY = FirmMemory()
        try:
            n = _MEMORY.backfill_archive()
            if n:
                logging.getLogger("market_ai.agents").info("archived %d older decisions", n)
        except OSError as exc:
            logging.getLogger("market_ai.agents").error("decision archive backfill failed: %s", exc)
    return _MEMORY


class DataTooLarge(ValueError):
    pass


def _compact(data: Any, limit: int = 24000, strict: bool = False, who: str = "") -> str:
    text = json.dumps(data, default=str, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= limit:
        return text
    if strict:
        raise DataTooLarge(f"{who}: prompt data is {len(text)} chars, over the {limit}-char limit (refusing to truncate)")
    logging.getLogger("market_ai.agents").warning("%s: prompt data truncated from %d to %d chars", who, len(text), limit)
    return text[:limit] + "…(truncated)"


class BaseAgent:
    """Every agent in the firm. Thinks with LongCat 2.5 under the firm charter."""

    name: str = "Agent"
    role: str = "You are an analyst."
    # Deep (slow) reasoning only for agents that make the final calls; analysts/debaters use fast mode.
    deep: bool = False

    def __init__(self, llm: LLMClient, memory: Optional[FirmMemory] = None) -> None:
        self.llm = llm
        self.memory = memory or get_firm_memory()

    def _system(self) -> str:
        return f"{FIRM_CHARTER}\n\nYOUR ROLE — {self.name}:\n{self.role}"

    async def think(self, task: str, data: Dict[str, Any], schema: str, symbol: Optional[str] = None,
                    temperature: float = 0.3, use_memory: bool = True, max_tokens: Optional[int] = None,
                    data_limit: int = 24000, strict_data: bool = False) -> Dict[str, Any]:
        memory_text = self.memory.context_block(symbol) if use_memory else ""
        user = f"TASK:\n{task}\n\nDATA (JSON):\n{_compact(data, data_limit, strict_data, self.name)}"
        if memory_text:
            user += f"\n\nFIRM MEMORY:\n{memory_text}"
        return await self.llm.generate_json(self._system(), user, schema, temperature=temperature,
                                            max_tokens=max_tokens, agent=self.name, deep=self.deep)

    async def write(self, task: str, data: Dict[str, Any], symbol: Optional[str] = None,
                    temperature: float = 0.4, max_tokens: Optional[int] = None) -> str:
        user = f"TASK:\n{task}\n\nDATA (JSON):\n{_compact(data, who=self.name)}\n\nFIRM MEMORY:\n{self.memory.context_block(symbol)}"
        return await self.llm.generate(self._system(), user, temperature=temperature,
                                       max_tokens=max_tokens, agent=self.name, deep=self.deep)


def clamp(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:
        return default
    return max(lo, min(hi, x))


def as_list(v: Any, n: int = 5) -> List[str]:
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()][:n]
    if isinstance(v, str) and v.strip():
        return [v.strip()]
    return []
