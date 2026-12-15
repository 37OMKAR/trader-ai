"""
Market AI — live connectivity check. Run this first on your PC:

    python scripts/live_check.py

It checks, one by one, with real calls:
  1. LongCat 2.5 (your LONGCAT_API_KEY from .env) — model name + a JSON reply
  2. Yahoo Finance — NIFTY 50 and RELIANCE live quotes, 1y history, fundamentals, news
  3. NSE India — FII/DII flows, NIFTY 500 breadth, NIFTY option chain
Nothing is faked: each line says OK or the exact error.
"""

import asyncio
import os as _os
import sys as _sys

if _os.name == "nt":
    _os.system("")  # enable ANSI colours in the Windows console
try:
    _sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402
import logging  # noqa: E402

logging.getLogger("yfinance").setLevel(logging.CRITICAL)

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

G, R, Y, B, N = "\033[92m", "\033[91m", "\033[93m", "\033[1m", "\033[0m"


async def step(label, coro_fn):
    t0 = time.time()
    try:
        detail = await coro_fn()
        print(f"  {G}OK{N}   {label} ({time.time() - t0:.1f}s) — {detail}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"  {R}FAIL{N} {label} — {type(exc).__name__}: {str(exc)[:300]}")
        return False


async def main():
    from agents.llm_provider import LLMClient, USAGE
    from packages.market_data import intel
    from packages.market_data.nse_client import nse_client
    from packages.market_data.yahoo_provider import YahooFinanceMarketDataProvider
    from packages.derivatives_engine.option_chain import fetch_live_option_chain

    ok = True
    print(f"\n{B}1. LongCat brain{N}")
    if not os.getenv("LONGCAT_API_KEY"):
        print(f"  {R}FAIL{N} LONGCAT_API_KEY is not set in .env")
        ok = False
    else:
        llm = LLMClient()

        async def chat():
            out = await llm.generate_json("You are a test.", "Reply with ok=true and the model you are.",
                                          '{"ok": true, "model": "..."}', agent="live_check")
            return f"model={USAGE.last_model} reply={out} latency={USAGE.last_latency_ms}ms"

        ok &= await step("LongCat chat completion", chat)

    print(f"\n{B}2. Yahoo Finance{N}")
    y = YahooFinanceMarketDataProvider()

    async def q():
        n, r = await y.get_quote("NIFTY 50"), await y.get_quote("RELIANCE")
        return f"NIFTY 50 {n.last_price} ({n.percent_change:+.2f}%), RELIANCE ₹{r.last_price}"

    async def h():
        c = await y.get_history("RELIANCE", "1D", limit=260)
        return f"{len(c)} daily candles, last close ₹{c[-1].close} on {c[-1].timestamp.date()}"

    async def f():
        d = await intel.get_fundamentals("RELIANCE")
        return f"P/E {d['pe_ratio']}, ROE {d['roe_pct']}%, D/E {d['debt_to_equity']}"

    async def nws():
        items = await intel.get_news("RELIANCE", 3)
        return f"{len(items)} headlines; first: {items[0]['title'][:70] if items else '—'}"

    async def mac():
        m = await intel.get_macro_snapshot()
        return f"USD/INR {(m.get('usdinr') or {}).get('value')}, Brent {(m.get('brent_crude_usd') or {}).get('value')}"

    for label, fn in (("quotes", q), ("history", h), ("fundamentals", f), ("news", nws), ("macro", mac)):
        ok &= await step(label, fn)

    print(f"\n{B}3. NSE India{N}  {Y}(NSE sometimes blocks automated requests; the app keeps working without it){N}")

    async def fii():
        rows = await nse_client.fii_dii()
        return f"{len(rows)} rows, {rows[0].get('date') if rows else ''}"

    async def br():
        b = await y.get_market_breadth()
        return f"{b.advances} adv / {b.declines} dec ({b.universe})"

    async def oc():
        c = await fetch_live_option_chain("NIFTY", 11)
        return f"expiry {c['expiry_date']}, PCR {c['pcr_oi']}, max pain {c['max_pain']}"

    for label, fn in (("FII/DII", fii), ("market breadth", br), ("option chain", oc)):
        await step(label, fn)

    print(f"\n{G if ok else R}{B}{'All core checks passed.' if ok else 'Some core checks failed — see above.'}{N}\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
