"""
Market AI — Trading Firm Command Line Interface (CLI)
Interactive CLI runner for the multi-agent trading firm.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import asyncio
import argparse
from typing import Optional
from dotenv import load_dotenv

# Ensure UTF-8 output encoding across all terminals (including Windows cp1252)
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Load .env variables
load_dotenv()

from agents.orchestrator import TradingFirmOrchestrator
from packages.market_data.universe import INDIAN_EQUITY_UNIVERSE

# ANSI Terminal Colors
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"


def print_banner():
    banner = f"""
{CYAN}{BOLD}================================================================================
          MARKET AI — AUTONOMOUS MULTI-AGENT TRADING FIRM (INDIA)
================================================================================{RESET}
{DIM}  Specialized Agents: Fundamentals | Technicals | Sentiment | Macro
  Debate Team:        Bullish Researcher vs Bearish Researcher
  Governance:         Lead Trader -> Risk Committee -> Risk Manager -> Portfolio Manager
  Brain:              LongCat 2.5 (every agent) + shared firm memory{RESET}
--------------------------------------------------------------------------------
"""
    print(banner)


def _money(v):
    return f"₹{v:,.2f}" if isinstance(v, (int, float)) else "—"


async def run_cli(symbol: str, llm_provider: Optional[str] = None, execute_paper: bool = False):
    print_banner()
    symbol = symbol.upper().strip()
    orchestrator = TradingFirmOrchestrator(provider_name=llm_provider)
    status = orchestrator.llm.status()
    print(f"{YELLOW}[+] Target:{RESET} {BOLD}{symbol}{RESET}")
    print(f"{DIM}[*] Brain:{RESET} {CYAN}{status['brain'] or 'NOT CONFIGURED — set LONGCAT_API_KEY in .env'}{RESET}")
    print(f"{DIM}[*] Running 14 agents on live data (this takes 1-3 minutes)...{RESET}\n", flush=True)

    result = await orchestrator.hermes.execute_supervisory_workflow(symbol, execute_paper=execute_paper)

    quote = result["quote"]
    analysts = result["analyst_reports"]
    debate = result["debate"]
    trade = result["trade_proposal"]
    risk = result["risk_evaluation"]
    pm = result["portfolio_decision"]

    print(f"{GREEN}[✓] {result['company_name']} live price:{RESET} {BOLD}{_money(quote['last_price'])}{RESET} "
          f"({quote['percent_change']:+.2f}%)  data: {result['data_mode']}\n")
    for key, label in (("fundamentals", "Fundamentals"), ("technicals", "Technicals"),
                       ("sentiment", "Sentiment"), ("macro", "Macro")):
        print(f"  {BOLD}• {label}:{RESET} {analysts[key].get('summary')}")
    print(f"\n{BOLD}{MAGENTA}>>> BULL vs BEAR <<<{RESET}")
    print(f"  {GREEN}{BOLD}[BULL]{RESET} {debate['bull_case']['thesis']}")
    for c in debate["bull_case"].get("catalysts", []):
        print(f"    + {c}")
    print(f"  {RED}{BOLD}[BEAR]{RESET} {debate['bear_case']['thesis']}")
    for t in debate["bear_case"].get("risk_triggers", []):
        print(f"    - {t}")
    print(f"\n{BOLD}{YELLOW}>>> LEAD TRADER <<<{RESET}")
    print(f"  Action {BOLD}{trade['action']}{RESET} | entry {_money(trade['entry_price'])} | stop {_money(trade.get('stop_loss'))} "
          f"| T1 {_money(trade.get('target_1'))} | T2 {_money(trade.get('target_2'))} | R:R {trade.get('risk_reward_ratio')} "
          f"| confidence {trade.get('confidence')}")
    print(f"  {trade.get('rationale')}")
    for n in trade.get("guardrail_notes", []):
        print(f"  {DIM}guardrail: {n}{RESET}")
    print(f"\n{BOLD}{CYAN}>>> RISK <<<{RESET}\n  {risk.get('summary')}")
    print(f"\n{BOLD}{GREEN}>>> PORTFOLIO MANAGER: {pm['decision']} <<<{RESET}\n  {pm.get('executive_memo')}")
    if pm.get("paper_execution"):
        print(f"  Paper execution: {pm['paper_execution']}")
    b = result["brain"]
    print(f"\n{DIM}LongCat calls: {b['llm_calls_this_run']} | tokens: {b['tokens_this_run']} | {b['seconds']}s | "
          f"decision {result['decision_id']} saved to firm memory | dossier: {result.get('dossier_file_path')}{RESET}\n")


def main():
    parser = argparse.ArgumentParser(description="Market AI — Autonomous Multi-Agent Trading Firm CLI")
    parser.add_argument(
        "--symbol",
        "-s",
        type=str,
        default="RELIANCE",
        help="Indian stock symbol (e.g. RELIANCE, TCS, HDFCBANK, INFY, TATAMOTORS)",
    )
    parser.add_argument(
        "--llm",
        "-l",
        type=str,
        choices=["longcat", "openrouter", "deepseek", "openai"],
        default=None,
        help="Preferred brain (default: longcat)",
    )
    parser.add_argument("--paper", action="store_true", help="Book the approved trade in the paper account")
    parser.add_argument(
        "--interactive",
        "-i",
        action="store_true",
        help="Launch interactive stock selector",
    )

    args = parser.parse_args()

    if args.interactive:
        print_banner()
        print(f"{BOLD}Available Indian Equities Universe:{RESET}")
        for idx, stock in enumerate(INDIAN_EQUITY_UNIVERSE[:10], 1):
            print(f"  [{idx}] {stock['symbol']} — {stock['name']} ({stock['sector']})")
        print("  ...")
        try:
            choice = input(f"\n{BOLD}Enter symbol name (or number 1-10): {RESET}").strip().upper()
            if choice.isdigit() and 1 <= int(choice) <= 10:
                symbol = INDIAN_EQUITY_UNIVERSE[int(choice) - 1]["symbol"]
            else:
                symbol = choice or "RELIANCE"
        except (KeyboardInterrupt, EOFError):
            print("\nAborted.")
            sys.exit(0)
    else:
        symbol = args.symbol

    asyncio.run(run_cli(symbol, args.llm, args.paper))


if __name__ == "__main__":
    main()
