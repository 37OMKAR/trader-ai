"""Market AI — per-user paper accounts shared by the API and the agent firm.

Accounts are saved to artifacts/paper/<user>.json after every order, so the autonomous
fund's positions, cash and trade log survive API restarts.
"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List

from services.paper_trading.account import PaperTradingAccount

DEFAULT_CAPITAL = float(os.getenv("PAPER_CAPITAL", "1000000"))
PAPER_DIR = Path(os.getenv("PAPER_DIR", "artifacts/paper"))
_ACCOUNTS: Dict[str, PaperTradingAccount] = {}
_FIELDS = ("account_id", "name", "initial_capital", "cash_balance", "realized_pnl", "total_fees_paid",
           "positions", "trade_history")


def _path(user_id: str) -> Path:
    return PAPER_DIR / f"{re.sub(r'[^A-Za-z0-9_-]', '_', user_id)}.json"


def save_account(user_id: str) -> None:
    acc = _ACCOUNTS.get(user_id)
    if acc is None:
        return
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _path(user_id).with_suffix(".tmp")
    tmp.write_text(json.dumps({k: getattr(acc, k) for k in _FIELDS}, indent=1, default=str), encoding="utf-8")
    tmp.replace(_path(user_id))


def _new(user_id: str, capital: float) -> PaperTradingAccount:
    acc = PaperTradingAccount(account_id=f"HERMES_ALPHA_{user_id.upper()}",
                              name=f"Hermes Alpha Fund — {user_id}", initial_capital=capital)
    acc._on_change = lambda: save_account(user_id)  # type: ignore[attr-defined]
    return acc


def _blocked(user_id: str) -> List[Path]:
    """A corrupt account file that was moved aside blocks the account until a person restores or deletes it."""
    stem = _path(user_id).stem
    return sorted(PAPER_DIR.glob(f"{stem}.corrupt-*.json")) if PAPER_DIR.exists() else []


def get_account(user_id: str = "public") -> PaperTradingAccount:
    acc = _ACCOUNTS.get(user_id)
    if acc is None:
        bad = _blocked(user_id)
        if bad:
            raise RuntimeError(f"Paper account '{user_id}' is locked: its file was unreadable and was moved to "
                               f"{bad[-1].name}. Restore that file (rename it to {_path(user_id).name}) or delete it "
                               f"to start a fresh account.")
        acc = _new(user_id, DEFAULT_CAPITAL)
        p = _path(user_id)
        if p.exists():
            try:
                for k, v in json.loads(p.read_text(encoding="utf-8")).items():
                    if k in _FIELDS:
                        setattr(acc, k, v)
            except Exception as exc:  # noqa: BLE001 — never silently replace the fund's history
                import time as _t
                bad = p.with_suffix(f".corrupt-{int(_t.time())}.json")
                p.replace(bad)
                raise RuntimeError(f"Paper account file for '{user_id}' was unreadable ({exc}). It was moved to "
                                   f"{bad.name}; restore it, or delete it to start a fresh account.") from exc
        _ACCOUNTS[user_id] = acc
    return acc


def reset_account(user_id: str, capital: float) -> PaperTradingAccount:
    if _blocked(user_id):
        raise RuntimeError(f"Paper account '{user_id}' is locked by an unreadable file; resolve it before resetting.")
    _ACCOUNTS[user_id] = _new(user_id, capital)
    save_account(user_id)
    return _ACCOUNTS[user_id]
