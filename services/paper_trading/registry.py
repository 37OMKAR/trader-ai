"""Market AI — per-user paper accounts shared by the API and the agent firm.

Accounts are saved to artifacts/paper/<user>.json after every order, so the autonomous
fund's positions, cash and trade log survive API restarts.
"""

import json
import os
import re
from pathlib import Path
from typing import Dict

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


def get_account(user_id: str = "public") -> PaperTradingAccount:
    acc = _ACCOUNTS.get(user_id)
    if acc is None:
        acc = _new(user_id, DEFAULT_CAPITAL)
        p = _path(user_id)
        if p.exists():
            try:
                for k, v in json.loads(p.read_text(encoding="utf-8")).items():
                    if k in _FIELDS:
                        setattr(acc, k, v)
            except Exception:  # noqa: BLE001 — a corrupt file starts a fresh account
                pass
        _ACCOUNTS[user_id] = acc
    return acc


def reset_account(user_id: str, capital: float) -> PaperTradingAccount:
    _ACCOUNTS[user_id] = _new(user_id, capital)
    save_account(user_id)
    return _ACCOUNTS[user_id]
