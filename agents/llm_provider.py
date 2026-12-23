"""
Market AI — LLM layer. LongCat 2.5 is the brain of every agent.

LongCat exposes an OpenAI-compatible Chat Completions API:
    POST {LONGCAT_BASE_URL}/v1/chat/completions   (base: https://api.longcat.chat/openai)

Configuration (.env):
    LONGCAT_API_KEY          required — your key from longcat.chat/platform/api_keys
    LONGCAT_MODEL            default "LongCat-2.5"
    LONGCAT_MODEL_FALLBACKS  default "LongCat-2.5-Preview,LongCat-2.0"
                             tried in order if the server rejects the model name
    LONGCAT_BASE_URL         default "https://api.longcat.chat/openai"
    LONGCAT_MAX_TOKENS       default/minimum 8192 per call (thinking counts against it; doubled if a reply runs out)
    LONGCAT_TIMEOUT          default 600 seconds (minimum 300: thinking replies are slow)
    LONGCAT_MAX_CONCURRENCY  default 8 simultaneous calls (minimum 6)

Optional backup brains (used only if LongCat fails and their key is set):
    OPENROUTER_API_KEY, DEEPSEEK_API_KEY, OPENAI_API_KEY

There is no fake/offline answer generator. If no brain is reachable,
LLMUnavailableError is raised and the API returns HTTP 503 with the reason.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("market_ai.agents.llm")


class LLMUnavailableError(RuntimeError):
    """No configured LLM provider could answer."""


@dataclass
class _Provider:
    name: str
    base_url: str
    api_key: str
    models: List[str]
    extra_headers: Dict[str, str] = field(default_factory=dict)


@dataclass
class LLMUsage:
    calls: int = 0
    failures: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    last_error: Optional[str] = None
    last_model: Optional[str] = None
    last_latency_ms: Optional[int] = None
    per_agent: Dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "calls": self.calls,
            "failures": self.failures,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
            "last_error": self.last_error,
            "last_model": self.last_model,
            "last_latency_ms": self.last_latency_ms,
            "calls_per_agent": dict(self.per_agent),
        }


# Shared across every LLMClient instance so the whole firm is counted together.
USAGE = LLMUsage()
_SEMAPHORE: Optional[asyncio.Semaphore] = None
_RESOLVED_MODEL: Dict[str, str] = {}
_FLASH_REJECTED: Dict[str, bool] = {}


def billed_tokens(usage: Dict[str, Any], model: str) -> int:
    """Tokens as LongCat bills them: cached prompt tokens are free, Flash models count at half."""
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    if not prompt and not completion:
        prompt = int(usage.get("total_tokens") or 0)
    det = usage.get("prompt_tokens_details") or {}
    cached = int(det.get("cached_tokens") or usage.get("prompt_cache_hit_tokens") or usage.get("cache_hit_tokens") or 0)
    billed = max(0, prompt - min(cached, prompt)) + completion
    rate = float(os.getenv("LONGCAT_FLASH_RATE", "0.5")) if "flash" in (model or "").lower() else 1.0
    return int(round(billed * rate))  # provider -> the Flash model was refused (not available on this key)
_THINKING_SWITCH: Dict[str, bool] = {}
BRIEF_NUDGE = ("\n\nIMPORTANT: your previous attempt spent its whole budget thinking and produced no answer. "
               "Think briefly (a few short steps), then write the final answer in the required format right away.")
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _semaphore() -> asyncio.Semaphore:
    global _SEMAPHORE
    if _SEMAPHORE is None:
        _SEMAPHORE = asyncio.Semaphore(max(6, int(os.getenv("LONGCAT_MAX_CONCURRENCY", "8"))))
    return _SEMAPHORE


def _clean(text: str) -> str:
    return _THINK_RE.sub("", text or "").strip()


def extract_json(text: str) -> Any:
    """Pull the first JSON object/array out of a model reply (handles ```json fences)."""
    t = _clean(text)
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.DOTALL)
    if fence:
        t = fence.group(1).strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    starts = [i for i in (t.find("{"), t.find("[")) if i != -1]
    if not starts:
        raise ValueError("no JSON found in model output")
    start = min(starts)
    opener = t[start]
    closer = "}" if opener == "{" else "]"
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return json.loads(t[start : i + 1])
    raise ValueError("unterminated JSON in model output")


def _budget_check() -> None:
    from agents import token_budget
    try:
        token_budget.check()
    except token_budget.BudgetExhausted as exc:
        USAGE.last_error = str(exc)
        raise LLMUnavailableError(str(exc)) from exc


class LLMClient:
    """One client, many agents. LongCat 2.5 first; optional backups after."""

    default_transport: Optional[httpx.AsyncBaseTransport] = None  # tests swap in a fake server here

    def __init__(self, provider: Optional[str] = None, model: Optional[str] = None,
                 transport: Optional[httpx.AsyncBaseTransport] = None):
        self.preferred = (provider or os.getenv("DEFAULT_LLM_PROVIDER", "longcat")).lower()
        self._transport = transport
        self._model = model
        self._sig = None
        self._providers: List[_Provider] = []

    _ENV_KEYS = ("LONGCAT_API_KEY", "LONGCAT_API_KEY_2", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY")

    @property
    def providers(self) -> List[_Provider]:
        """Rebuilt whenever a key changes (e.g. saved from the Settings page), so no restart is needed."""
        sig = tuple(os.getenv(k, "") for k in self._ENV_KEYS)
        if sig != self._sig:
            self._providers, self._sig = self._build_providers(self._model), sig
        return self._providers

    # ── configuration ────────────────────────────────────────────────────
    @staticmethod
    def _split(v: str) -> List[str]:
        return [x.strip() for x in (v or "").split(",") if x.strip()]

    def _build_providers(self, model_override: Optional[str]) -> List[_Provider]:
        providers: List[_Provider] = []
        lc_key = os.getenv("LONGCAT_API_KEY", "").strip()
        if lc_key:
            primary = model_override or os.getenv("LONGCAT_MODEL", "LongCat-2.5")
            models = [primary] + [m for m in self._split(
                os.getenv("LONGCAT_MODEL_FALLBACKS", "LongCat-2.5-Preview,LongCat-2.0")) if m != primary]
            providers.append(_Provider(
                "longcat",
                os.getenv("LONGCAT_BASE_URL", "https://api.longcat.chat/openai").rstrip("/"),
                lc_key,
                models,
            ))
        lc_key2 = os.getenv("LONGCAT_API_KEY_2", "").strip()
        if lc_key2 and lc_key2 != lc_key:  # second LongCat account: takes over on rate limits or errors
            primary = model_override or os.getenv("LONGCAT_MODEL", "LongCat-2.5")
            providers.append(_Provider(
                "longcat-2",
                os.getenv("LONGCAT_BASE_URL", "https://api.longcat.chat/openai").rstrip("/"),
                lc_key2,
                [primary] + [m for m in self._split(
                    os.getenv("LONGCAT_MODEL_FALLBACKS", "LongCat-2.5-Preview,LongCat-2.0")) if m != primary],
            ))
        if os.getenv("OPENROUTER_API_KEY"):
            providers.append(_Provider(
                "openrouter", "https://openrouter.ai/api", os.environ["OPENROUTER_API_KEY"],
                [os.getenv("OPENROUTER_MODEL", "meituan/longcat-flash-chat")],
                {"HTTP-Referer": "https://marketai.local", "X-Title": "Market AI Trader Pro"},
            ))
        if os.getenv("DEEPSEEK_API_KEY"):
            providers.append(_Provider("deepseek", "https://api.deepseek.com", os.environ["DEEPSEEK_API_KEY"],
                                       [os.getenv("DEEPSEEK_MODEL", "deepseek-chat")]))
        if os.getenv("OPENAI_API_KEY"):
            providers.append(_Provider("openai", "https://api.openai.com", os.environ["OPENAI_API_KEY"],
                                       [os.getenv("OPENAI_MODEL", "gpt-4o-mini")]))
        providers.sort(key=lambda p: 0 if p.name == self.preferred else 1 if p.name.startswith(self.preferred) else 2)
        return providers

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def status(self) -> Dict[str, Any]:
        return {
            "brain": "LongCat 2.5" if any(p.name.startswith("longcat") for p in self.providers) else None,
            "configured": self.configured,
            "providers": [
                {"name": p.name, "base_url": p.base_url, "models": p.models,
                 "resolved_model": _RESOLVED_MODEL.get(p.name)}
                for p in self.providers
            ],
            "usage": USAGE.as_dict(),
            "token_budget": __import__("agents.token_budget", fromlist=["status"]).status(),
        }

    # ── public API ───────────────────────────────────────────────────────
    async def generate(self, system_prompt: str, user_prompt: str, temperature: float = 0.4,
                       max_tokens: Optional[int] = None, agent: str = "unknown",
                       messages: Optional[List[Dict[str, str]]] = None, deep: bool = True,
                       images: Optional[List[str]] = None) -> str:
        """Return the model's text answer. Raises LLMUnavailableError if no brain answers.
        The agent's brain tier (agents/brains.py: deep / fast / flash) decides the model and the reasoning mode.
        `images` are base64 PNGs sent to LongCat-2.5's native vision."""
        from agents import brains
        tier = brains.tier_for(agent, deep)
        if images:
            tier = "deep" if tier == "flash" else tier  # vision runs on LongCat-2.5
        deep, flash = tier == "deep", tier == "flash"
        if not self.providers:
            raise LLMUnavailableError(
                "No LLM brain configured. Put LONGCAT_API_KEY=<your key> in the .env file "
                "at the project root and restart the API."
            )
        _budget_check()
        msgs = [{"role": "system", "content": system_prompt}]
        msgs += messages or []
        if images:
            msgs.append({"role": "user", "content": [{"type": "text", "text": user_prompt}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b}"}} for b in images]})
        else:
            msgs.append({"role": "user", "content": user_prompt})
        # LongCat 2.5 thinks before it answers and the thinking counts against max_tokens,
        # so never go below 8192 or the answer gets cut off (finish_reason=length, empty content).
        max_tokens = max(max_tokens or 0, int(os.getenv("LONGCAT_MAX_TOKENS", "8192")), 8192)
        errors: List[str] = []
        for p in self.providers:
            try:
                text = await self._call(p, msgs, temperature, max_tokens, agent, deep, flash)
                if not text:
                    # The reasoning ate the whole budget (finish_reason=length, empty content).
                    # Retry 1: double the room and ask for short thinking.
                    bigger = min(max_tokens * 2, 16384)
                    last = msgs[-1]["content"]
                    nudged = (last + [{"type": "text", "text": BRIEF_NUDGE}]) if isinstance(last, list) else last + BRIEF_NUDGE
                    nudge = msgs[:-1] + [{"role": "user", "content": nudged}]
                    logger.info("%s: empty reply from %s, retrying with max_tokens=%s and a brevity nudge",
                                agent, p.name, bigger)
                    _budget_check()
                    text = await self._call(p, nudge, temperature, bigger, agent, deep, flash)
                if not text and p.name.startswith("longcat"):
                    # Retry 2: answer without the thinking phase.
                    logger.info("%s: still empty, retrying %s with thinking disabled", agent, p.name)
                    _budget_check()
                    text = await self._call(p, nudge, temperature, bigger, agent, deep=False, flash=flash)
                if text:
                    if p is not self.providers[0]:
                        logger.warning("%s: answered by BACKUP provider %s (primary failed: %s)", agent, p.name, errors)
                    return text
                errors.append(f"{p.name}: empty reply (answer did not fit in {max_tokens * 2} tokens)")
            except LLMUnavailableError as exc:
                errors.append(f"{p.name}: {exc}")
                logger.warning("LLM provider %s failed for %s: %s", p.name, agent, exc)
        USAGE.failures += 1
        USAGE.last_error = " | ".join(errors)[-500:]
        raise LLMUnavailableError("All LLM providers failed — " + "; ".join(errors))

    async def generate_json(self, system_prompt: str, user_prompt: str, schema_hint: str,
                            temperature: float = 0.3, max_tokens: Optional[int] = None,
                            agent: str = "unknown", deep: bool = True,
                            images: Optional[List[str]] = None) -> Dict[str, Any]:
        """Ask for a JSON object; validate it parses; one repair retry if it doesn't."""
        sys = (
            f"{system_prompt}\n\nRespond with ONE valid JSON object only — no prose, no markdown fences. "
            f"Schema:\n{schema_hint}"
        )
        raw = await self.generate(sys, user_prompt, temperature, max_tokens, agent, deep=deep, images=images)
        try:
            data = extract_json(raw)
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
        repair = await self.generate(
            "You convert text into strictly valid JSON. Output only the JSON object.",
            f"Schema:\n{schema_hint}\n\nText to convert:\n{raw[:6000]}",
            0.0, max_tokens, agent + ":json-repair", deep=False,
        )
        data = extract_json(repair)
        if not isinstance(data, dict):
            raise LLMUnavailableError(f"{agent}: model did not return a JSON object")
        return data

    # ── transport ────────────────────────────────────────────────────────
    async def _call(self, p: _Provider, messages, temperature, max_tokens, agent, deep: bool = True,
                    flash: bool = False) -> str:
        url = f"{p.base_url}/v1/chat/completions"
        headers = {"Authorization": f"Bearer {p.api_key}", "Content-Type": "application/json", **p.extra_headers}
        # Thinking replies can take several minutes; a short timeout just causes endless retries.
        timeout = max(300.0, float(os.getenv("LONGCAT_TIMEOUT", "600")))
        models = [_RESOLVED_MODEL[p.name]] if p.name in _RESOLVED_MODEL else list(p.models)
        # Routine (non-deep) steps go to the faster LongCat Flash model first; decision-makers stay on 2.5.
        flash_model = os.getenv("LONGCAT_FAST_MODEL", "LongCat-2.6-Flash-Preview").strip()
        use_flash = flash and p.name.startswith("longcat") and bool(flash_model) and not _FLASH_REJECTED.get(p.name)
        if use_flash:
            models = [flash_model] + [m for m in models if m != flash_model]
        last_err = "no attempt"
        async with _semaphore():
            transport = self._transport or LLMClient.default_transport
            async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
                for model in models:
                    payload = {"model": model, "messages": messages,
                               "temperature": temperature, "max_tokens": max_tokens, "stream": False}
                    # Fast mode: ask LongCat to skip its long hidden reasoning for routine agent steps.
                    # If the server doesn't accept the switch we drop it and remember (see 400 handling).
                    fast = (not deep) and p.name.startswith("longcat") and _THINKING_SWITCH.get(p.name, True) \
                        and os.getenv("LONGCAT_FAST_MODE", "on").lower() != "off"
                    if fast:
                        payload["thinking"] = {"type": "disabled"}
                    model_rejected = False
                    model_was_missing = model != models[0] and model != flash_model  # a later model after a "not found"
                    for attempt in range(4):
                        t0 = time.monotonic()
                        try:
                            resp = await client.post(url, headers=headers, json=payload)
                        except httpx.HTTPError as exc:
                            last_err = f"network error ({type(exc).__name__}): {exc}"
                            logger.warning("%s: %s call failed (attempt %s): %s", agent, p.name, attempt + 1, last_err)
                            if isinstance(exc, httpx.TimeoutException) and attempt >= 1:
                                break  # two timeouts in a row: give up instead of waiting forever
                            await asyncio.sleep(min(2 ** attempt, 8))
                            continue
                        if resp.status_code == 200:
                            try:
                                data = resp.json()
                                msg = data["choices"][0]["message"]
                            except (ValueError, KeyError, IndexError) as exc:
                                last_err = f"bad response shape: {exc}"
                                break
                            content = msg.get("content") or ""
                            if isinstance(content, list):  # some servers return content parts
                                content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
                            text = _clean(content)
                            if not text:
                                logger.warning(
                                    "%s: empty content from %s:%s (finish_reason=%s, reasoning_chars=%s, usage=%s)",
                                    agent, p.name, model, data["choices"][0].get("finish_reason"),
                                    len(msg.get("reasoning_content") or ""), data.get("usage"))
                            usage = data.get("usage") or {}
                            if not usage.get("total_tokens") and not usage.get("prompt_tokens"):
                                # never leave spend uncounted: estimate ~3.5 chars per token and say so
                                chars = sum(len(m_.get("content") or "") for m_ in messages) + len(content or "") \
                                    + len(msg.get("reasoning_content") or "")
                                usage = {"prompt_tokens": 0, "completion_tokens": int(chars / 3.5),
                                         "total_tokens": int(chars / 3.5), "estimated": True}
                                logger.warning("%s: %s returned no usage; estimated %s tokens", agent, p.name, usage["total_tokens"])
                            USAGE.calls += 1
                            USAGE.prompt_tokens += int(usage.get("prompt_tokens") or 0)
                            USAGE.completion_tokens += int(usage.get("completion_tokens") or 0)
                            USAGE.last_model = f"{p.name}:{model}"
                            USAGE.last_latency_ms = int((time.monotonic() - t0) * 1000)
                            USAGE.per_agent[agent] = USAGE.per_agent.get(agent, 0) + 1
                            if p.name.startswith("longcat"):
                                from agents import token_budget
                                token_budget.record(agent, billed_tokens(usage, model))
                            logger.info("%s: %s:%s answered in %.1fs (%s tokens, reasoning %s, fast=%s)", agent, p.name, model,
                                        time.monotonic() - t0, usage.get("completion_tokens"),
                                        (usage.get("completion_tokens_details") or {}).get("reasoning_tokens"), fast)
                            if model != p.models[0] and model != flash_model:
                                logger.warning("%s: answered by fallback model %s:%s (primary %s was rejected)",
                                               agent, p.name, model, p.models[0])
                            if (model == p.models[0] or model_was_missing) and model != flash_model:
                                _RESOLVED_MODEL[p.name] = model  # pin only a real "model not found" fallback
                            return text
                        body = resp.text[:300]
                        if resp.status_code in (401, 403):
                            raise LLMUnavailableError(f"{p.name} rejected the API key (HTTP {resp.status_code}): {body}")
                        if resp.status_code == 402:
                            raise LLMUnavailableError(f"{p.name} account has no token quota left (HTTP 402)")
                        if resp.status_code in (429, 500, 502, 503, 504):
                            retry_after = resp.headers.get("retry-after")
                            wait = float(retry_after) if retry_after and retry_after.replace(".", "").isdigit() \
                                else min(2 ** (attempt + 1), 20)
                            wait = min(wait, 30.0)  # never park a concurrency slot for minutes
                            last_err = f"HTTP {resp.status_code}: {body}"
                            await asyncio.sleep(wait)
                            continue
                        if resp.status_code == 400 and fast and "thinking" in body.lower():
                            _THINKING_SWITCH[p.name] = False  # server rejects the switch: never send it again
                            payload.pop("thinking", None)
                            fast = False
                            logger.info("%s does not accept the thinking switch; using default mode", p.name)
                            continue
                        last_err = f"HTTP {resp.status_code} for model {model}: {body}"
                        # Only a 404, or a 400 that names the model, means "wrong model": try the next one.
                        # Anything else (e.g. context too long) is a real error, not a reason to downgrade.
                        bl = body.lower()
                        model_missing = resp.status_code == 404 or (resp.status_code == 400 and any(
                            k in bl for k in ("model_not_found", "does not exist", "invalid model", "unknown model",
                                              "model not found", "unsupported model")))
                        if model_missing or (use_flash and model == flash_model):
                            if model == flash_model:  # Flash refused this call: use LongCat-2.5 for it and remember
                                _FLASH_REJECTED[p.name] = bool(model_missing)
                            model_rejected = True
                            logger.warning("%s: %s rejected model %s; trying the next configured model", agent, p.name, model)
                            break
                        raise LLMUnavailableError(last_err)
                    if not model_rejected:
                        break  # rate-limit / timeouts / server errors: do NOT silently fall back to a weaker model
        raise LLMUnavailableError(last_err)
