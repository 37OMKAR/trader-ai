"""
Trader Pro — MCX Commodities Desk: a separate unit with its own ₹10 lakh paper book (paper only, data from Upstox).

Two teams, each with its own slots:
  Energy Desk   crude oil (mini), natural gas (mini)
  Metals Desk   gold (mini), silver (mini), copper, zinc (mini), aluminium (mini), lead (mini)

It trades the whole MCX session (09:00 to 23:30, or 23:55 while the US is on standard time), so the firm keeps
trading after NSE closes at 15:30. Rules: the same five 5-minute setups as the stock desks (setups.py), on the
nearest futures contract, sized in lots. Costs 0.03% a side. Every trade is squared off before MCX closes.
All commodity setups failed their 6-month test, so the desk runs only while the owner forces every desk on
(day_force_all_desks), and then at half risk.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.daytrading import setups as S

logger = logging.getLogger("market_ai.daytrading.commodity")

TEAMS = {"energy": "MCX Energy Desk", "metals": "MCX Metals Desk"}
SYMBOLS = {"MCX:CRUDEOILM": "energy", "MCX:NATGASMINI": "energy",
           "MCX:GOLDM": "metals", "MCX:SILVERM": "metals", "MCX:COPPER": "metals",
           "MCX:ZINCMINI": "metals", "MCX:ALUMINI": "metals", "MCX:LEADMINI": "metals"}
# rupees per ₹1 move in the quoted price, per lot (Upstox's lot_size is in physical units, not price units)
MULTIPLIER = {"CRUDEOIL": 100, "CRUDEOILM": 10, "NATURALGAS": 1250, "NATGASMINI": 250, "GOLD": 100, "GOLDM": 10,
              "SILVER": 30, "SILVERM": 5, "COPPER": 2500, "ZINC": 5000, "ZINCMINI": 1000, "ALUMINIUM": 5000,
              "ALUMINI": 1000, "LEAD": 5000, "LEADMINI": 1000, "NICKEL": 250}
CAPITAL = 1_000_000.0
COST = 0.0003
RISK = 0.005                 # 0.5% of capital per trade (halved while forced on)
MAX_NOTIONAL = 2.0           # total futures notional of one trade <= 2x capital
MAX_OPEN_PER_TEAM, MAX_TRADES_PER_DAY, DAILY_STOP = 3, 20, 0.02
SQUARE_OFF_MIN, NO_ENTRY_MIN, BAR_SECONDS = 15, 45, 300
BOOK_PATH = Path("artifacts/daytrading/commodity_book.json")


def _us_dst(now: datetime) -> bool:
    """US daylight saving time: second Sunday of March to the first Sunday of November."""
    y = now.year
    mar = datetime(y, 3, 8)
    start = mar + timedelta(days=(6 - mar.weekday()) % 7)
    nov = datetime(y, 11, 1)
    end = nov + timedelta(days=(6 - nov.weekday()) % 7)
    n = now.replace(tzinfo=None)
    return start <= n < end


def session(now: datetime) -> Dict[str, Any]:
    """MCX non-agri session in IST: open, minutes to close."""
    if now.weekday() >= 5:
        return {"open": False, "minutes_to_close": 0.0}
    o = now.replace(hour=9, minute=0, second=0, microsecond=0)
    c = now.replace(hour=23, minute=30 if _us_dst(now) else 55, second=0, microsecond=0)
    is_open = o <= now < c
    return {"open": is_open, "minutes_to_close": (c - now).total_seconds() / 60 if is_open else 0.0,
            "close": c.strftime("%H:%M")}


def multiplier(sym: str) -> float:
    return float(MULTIPLIER.get(sym.replace("MCX:", ""), 1))


class CommodityDesk:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or BOOK_PATH)
        self.book: Dict[str, Any] = {"capital": CAPITAL, "cash_pnl": 0.0, "open": {}, "trades": [], "days": {}}
        try:
            self.book.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        self.last_bar = 0.0

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.book, default=str), encoding="utf-8")
        tmp.replace(self.path)

    @staticmethod
    def enabled() -> bool:
        from services.daytrading import desk as D
        from packages.market_data import upstox
        return bool(D.FORCE_ALL) and upstox.configured()

    def _day(self, d: str) -> Dict[str, Any]:
        return self.book["days"].setdefault(d, {"realized": 0.0, "trades": 0, "wins": 0, "fees": 0.0, "halted": False})

    def _close(self, sym: str, px: float, why: str, now: datetime) -> Dict[str, Any]:
        p = self.book["open"].pop(sym)
        sign = 1 if p["side"] == "LONG" else -1
        units = p["lots"] * p["multiplier"]
        fee = COST * px * units
        pnl = sign * (px - p["entry_price"]) * units - p["entry_fee"] - fee
        self.book["cash_pnl"] += pnl
        d = self._day(now.date().isoformat())
        d["realized"] += pnl
        d["trades"] += 1
        d["wins"] += int(pnl > 0)
        d["fees"] += p["entry_fee"] + fee
        if d["realized"] <= -DAILY_STOP * self.book["capital"]:
            d["halted"] = True
        for t in reversed(self.book["trades"]):
            if t["trade_id"] == p["trade_id"]:
                t.update(exit_price=round(px, 2), exit_time=now.isoformat(), exit_reason=why, pnl=round(pnl, 2),
                         fees=round(p["entry_fee"] + fee, 2))
                return t
        return {"pnl": pnl}

    async def tick(self, now: datetime, briefed: bool, log) -> None:
        """Called every minute by the Sentinel. Does nothing outside the MCX session."""
        ses = session(now)
        if not ses["open"] or not (self.enabled() or self.book["open"]):
            return
        bar_due = time.time() - self.last_bar >= BAR_SECONDS - 5
        if not bar_due and not self.book["open"]:
            return
        from services.daytrading.desk import _bars_upstox
        from packages.market_data.universe import to_yahoo
        syms = list(dict.fromkeys(list(self.book["open"]) + (list(SYMBOLS) if bar_due else [])))
        bars = await asyncio.to_thread(_bars_upstox, syms)
        if bar_due:
            self.last_bar = time.time()
        today = now.date().isoformat()
        day = self._day(today)
        mtc = ses["minutes_to_close"]

        for sym in list(self.book["open"]):
            d = bars.get(to_yahoo(sym))
            if not d:
                continue
            p = self.book["open"][sym]
            px, hi, lo = float(d["c"][-1]), float(d["h"][-1]), float(d["l"][-1])
            if d["t"] == p.get("entry_bar"):
                hi = lo = px
            long = p["side"] == "LONG"
            why = None
            if mtc <= SQUARE_OFF_MIN or p["entry_time"][:10] != today:
                why = "SQUARE_OFF"
            elif (lo <= p["stop"]) if long else (hi >= p["stop"]):
                px, why = p["stop"], "STOP"
            elif (hi >= p["target"]) if long else (lo <= p["target"]):
                px, why = p["target"], "TARGET"
            if why:
                t = self._close(sym, px, why, now)
                await log({"agent": TEAMS[p["team"]], "stage": "commodity",
                           "message": f"Closed {p['side']} {sym[4:]} {p['lots']} lot(s) at {px:,.2f} ({why}): P&L ₹{t.get('pnl', 0):+,.0f}."})

        if not bar_due or not self.enabled():
            self._save()
            return
        if not briefed:
            if getattr(self, "_waiting", None) != today:
                self._waiting = today
                await log({"agent": "MCX Energy Desk", "stage": "commodity",
                           "message": "Waiting for Hermes's morning session before the first commodity trade."})
            self._save()
            return
        if day["halted"] or mtc <= NO_ENTRY_MIN or day["trades"] + len(self.book["open"]) >= MAX_TRADES_PER_DAY:
            self._save()
            return
        scanned, fired = 0, 0
        for sym, team in SYMBOLS.items():
            if sym in self.book["open"]:
                continue
            if sum(1 for p in self.book["open"].values() if p["team"] == team) >= MAX_OPEN_PER_TEAM:
                continue
            d = bars.get(to_yahoo(sym))
            if not d:
                continue
            # a stale last bar means no trading in this contract now (holiday, session break): no entry
            try:
                t_last = datetime.fromisoformat(str(d["t"]))
                if abs((now - t_last).total_seconds()) > 20 * 60:
                    continue
            except ValueError:
                pass
            scanned += 1
            sig = S.first_signal(d["o"], d["h"], d["l"], d["c"], d["v"], d["prev_close"], d["warm"], set(S.SETUPS))
            if not sig:
                continue
            px = float(d["c"][-1])
            mult = multiplier(sym)
            cap = self.book["capital"] + self.book["cash_pnl"]
            stop = max(float(sig["stop"]), 0.002 * px)
            loss_per_lot = (stop + 2 * COST * px) * mult
            lots = int(min(RISK * 0.5 * cap / loss_per_lot, MAX_NOTIONAL * cap / (px * mult)))
            if lots < 1:
                continue
            sign = 1 if sig["side"] == "LONG" else -1
            rr = float(sig["target"]) / float(sig["stop"]) if sig.get("target") else 2.0
            pos = {"trade_id": f"CM-{uuid.uuid4().hex[:8].upper()}", "team": team, "symbol": sym, "side": sig["side"],
                   "lots": lots, "multiplier": mult, "entry_price": round(px, 2), "entry_time": now.isoformat(),
                   "entry_bar": d["t"], "stop": round(px - sign * stop, 2), "target": round(px + sign * rr * stop, 2),
                   "setup": sig["setup"], "entry_fee": round(COST * px * lots * mult, 2),
                   "why": f"{S.LABEL.get(sig['setup'], sig['setup'])}: {sig['why']}",
                   "risk_rupees": round(loss_per_lot * lots, 0), "notional": round(px * lots * mult, 0)}
            self.book["open"][sym] = pos
            self.book["trades"].append({**pos, "exit_price": None})
            self.book["trades"] = self.book["trades"][-5000:]
            fired += 1
            await log({"agent": TEAMS[team], "stage": "commodity",
                       "message": f"{'Bought' if sign > 0 else 'Sold short'} {sym[4:]} {lots} lot(s) at {px:,.2f}; stop {pos['stop']:,.2f}, "
                                  f"target {pos['target']:,.2f}, risk ₹{pos['risk_rupees']:,.0f} (half risk: forced on). Why: {pos['why']}."})
        if scanned and not fired and getattr(self, "_quiet_logged", 0) < time.time() - 1800:
            self._quiet_logged = time.time()
            await log({"agent": "MCX Metals Desk", "stage": "commodity",
                       "message": f"Scanned {scanned} MCX contracts on the 5-minute bar: no setup fired. Open trades: {len(self.book['open'])}."})
        self._save()

    def status(self) -> Dict[str, Any]:
        today = datetime.now().date().isoformat()
        closed = [t for t in self.book["trades"] if t.get("exit_price") is not None]
        teams = {}
        for k, name in TEAMS.items():
            c = [t for t in closed if t.get("team") == k]
            td = [t for t in c if str(t.get("entry_time", ""))[:10] == today]
            teams[k] = {"desk": name, "open": [p for p in self.book["open"].values() if p["team"] == k],
                        "trades": len(c), "wins": sum(1 for t in c if (t.get("pnl") or 0) > 0),
                        "pnl": round(sum(t.get("pnl") or 0 for t in c), 2),
                        "today_trades": len(td), "today_pnl": round(sum(t.get("pnl") or 0 for t in td), 2)}
        return {"enabled": self.enabled(), "session": session(datetime.now()), "capital": self.book["capital"],
                "equity": round(self.book["capital"] + self.book["cash_pnl"], 2),
                "total_realized": round(self.book["cash_pnl"], 2), "teams": teams, "today": self.book["days"].get(today),
                "recent_trades": self.book["trades"][-40:][::-1]}


_DESK: Optional[CommodityDesk] = None


def get_commodity_desk() -> CommodityDesk:
    global _DESK
    if _DESK is None:
        _DESK = CommodityDesk()
    return _DESK
