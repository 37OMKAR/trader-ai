"""
Trader Pro — connection keys from the Settings page.

The owner pastes a key into the portal; the API writes it to the project's .env file (on this PC only) and
applies it to the running process at once, so no restart is needed. Keys are never sent back: the page
only sees whether each one is set (and the last 4 characters). Only requests from this computer are
accepted.
"""

import os
from pathlib import Path
from typing import Optional

from dotenv import set_key
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from apps.api.app.core.security import require_api_key

router = APIRouter(prefix="/connections", tags=["Connections"])

ENV_PATH = Path(__file__).resolve().parents[5] / ".env"
KEYS = {
    "LONGCAT_API_KEY_2": "Second LongCat account (backup brain when the first hits a rate limit or error)",
    "DECODO_API_KEY": "Decodo web search (Google results for Hermes, research and the committee)",
    "TAVILY_API_KEY": "Tavily web search (backup)",
    "UPSTOX_ANALYTICS_TOKEN": "Upstox Analytics Token (1-year, read-only): real-time NSE/MCX prices, 1-minute bars, history since 2022",
    "TELEGRAM_BOT_TOKEN": "Telegram bot token (trade alerts, end-of-day review)",
    "TELEGRAM_CHAT_ID": "Telegram chat id",
    "LONGCAT_DAILY_TOKEN_LIMIT": "LongCat tokens allowed per day (agents pause at this cap; the day-trading desk keeps running)",
}
PLAIN = {"LONGCAT_DAILY_TOKEN_LIMIT": "1500000"}  # settings, not secrets: shown in full


def _local_only(request: Request) -> None:
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        raise HTTPException(403, "Keys can only be changed from this computer.")


def _state(name: str) -> dict:
    if name in PLAIN:
        v = os.getenv(name) or PLAIN[name]
        return {"name": name, "label": KEYS[name], "set": True, "plain": True, "value": v}
    v = os.getenv(name) or ""
    return {"name": name, "label": KEYS[name], "set": bool(v), "ends_with": v[-4:] if len(v) >= 8 else None}


@router.get("")
async def list_keys():
    return [_state(k) for k in KEYS]


class KeyUpdate(BaseModel):
    name: str
    value: Optional[str] = None  # empty or null removes the key


@router.post("", dependencies=[Depends(require_api_key)])
async def save_key(req: KeyUpdate, request: Request):
    _local_only(request)
    if req.name not in KEYS:
        raise HTTPException(400, f"Unknown key. Allowed: {', '.join(KEYS)}")
    value = (req.value or "").strip()
    if req.name in PLAIN and value and value != "0" and (not value.isdigit() or int(value) < 100_000):
        raise HTTPException(400, "Enter a whole number of tokens, at least 100000 (0 means no daily cap).")
    if any(c in value for c in "\r\n\"'") or len(value) > 500:
        raise HTTPException(400, "That value has characters a key never contains.")
    if not ENV_PATH.exists():
        ENV_PATH.touch()
    set_key(str(ENV_PATH), req.name, value, quote_mode="never")
    if value:
        os.environ[req.name] = value
    else:
        os.environ.pop(req.name, None)
    out = _state(req.name)
    if req.name in ("DECODO_API_KEY", "TAVILY_API_KEY") and value:
        from agents import web_research
        res = await web_research.web_search("NIFTY 50 today", 3, news=True)
        out["test"] = {"working": bool(res), "provider": web_research.provider_name(), "results": res[:3],
                       "error": None if res else web_research.LAST_ERROR.get("decodo")}
    if req.name == "UPSTOX_ANALYTICS_TOKEN" and value:  # prove the token works the moment it is saved
        from packages.market_data import upstox
        try:
            q = await upstox.ltp(["RELIANCE", "^NSEI", "MCX:CRUDEOIL"])
            out["test"] = {"working": bool(q), "prices": q, "error": None if q else upstox.LAST_ERROR["error"]}
        except Exception as exc:  # noqa: BLE001
            out["test"] = {"working": False, "error": str(exc)[:300]}
    return out
