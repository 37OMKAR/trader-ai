<div align="center">

<img src="https://img.shields.io/badge/TRADER%20PRO-AUTONOMOUS%20AI%20FUND-6d28d9?style=for-the-badge&labelColor=0b1120" alt="Trader Pro" height="42"/>

# Trader Pro · Hermes AI Fund for Indian Markets

### An AI investment firm that runs itself: 14 LongCat 2.5 agents research NSE stocks on live data, debate, size risk, trade a paper fund on autopilot, and get audited by an independent backtesting agency.

<p>
  <img alt="Brain" src="https://img.shields.io/badge/Brain-LongCat%202.5-8b5cf6?style=for-the-badge">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-backend-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="Next.js" src="https://img.shields.io/badge/Next.js-15-000000?style=for-the-badge&logo=next.js&logoColor=white">
</p>
<p>
  <img alt="Tests" src="https://img.shields.io/badge/tests-106%20passing-success?style=flat-square">
  <img alt="Agents" src="https://img.shields.io/badge/agents-14%20%2B%20Hermes%20chief-blueviolet?style=flat-square">
  <img alt="Data" src="https://img.shields.io/badge/data-live%20Yahoo%20%2B%20NSE%2C%20no%20dummy%20data-orange?style=flat-square">
  <img alt="Money" src="https://img.shields.io/badge/money-paper%20only-lightgrey?style=flat-square">
</p>

<img src="docs/screenshots/autopilot.png" alt="Autopilot Fund cockpit" width="100%"/>

<sub>The Autopilot Fund cockpit: open paper positions, the trade log with the reason for every order, and the live feed of what each agent is thinking.</sub>

</div>

> **Paper trading only.** Trader Pro never places real orders and never touches a broker account. It is a research and learning tool, **not investment advice**.

---

## Contents

1. [What it is, in one minute](#1-what-it-is-in-one-minute)
2. [What it does — feature tour with screenshots](#2-what-it-does--feature-tour-with-screenshots)
3. [System map](#3-system-map)
4. [How a decision is made — the 14-agent committee](#4-how-a-decision-is-made--the-14-agent-committee)
5. [Hermes chief agent and subagents](#5-hermes-chief-agent-and-subagents)
6. [Autopilot — a day in the life of the fund](#6-autopilot--a-day-in-the-life-of-the-fund)
7. [The Independent Backtest Agency](#7-the-independent-backtest-agency)
8. [Safety: what the AI can and cannot do](#8-safety-what-the-ai-can-and-cannot-do)
9. [Install and run (Windows)](#9-install-and-run-windows)
10. [Configuration (.env)](#10-configuration-env)
11. [Using the real Nous Hermes Agent with Trader Pro (MCP)](#11-using-the-real-nous-hermes-agent-with-trader-pro-mcp)
12. [API reference](#12-api-reference)
13. [Repository map](#13-repository-map)
14. [Where data is stored](#14-where-data-is-stored)
15. [Testing](#15-testing)
16. [Troubleshooting](#16-troubleshooting)
17. [Every screen](#17-every-screen)

---

## 1. What it is, in one minute

Trader Pro is set up like a small investment firm in which every employee is an AI agent:

| Role in the firm | Who does it | What they do |
|---|---|---|
| **CEO** | **Hermes** (chief agent) | Takes your questions, plans, calls tools, sends parallel work to subagents, runs the committee, remembers lessons and skills |
| **Analysts** (4) | Fundamentals, Technical, Sentiment & Derivatives, News & Macro | Each reads the live data room and writes a structured view |
| **Researchers** (2) | Bullish and Bearish Researcher | Argue the bull case and the bear case against each other |
| **Lead Trader** | Trader agent | Turns the debate into a concrete order: action, entry, stop, two targets, confidence |
| **Risk committee** (3) | Aggressive, Conservative, Neutral arbiter | Argue about position size; the arbiter uses half-Kelly scaled by India VIX |
| **Risk limits** | Code, not AI | Hard rules (reward:risk ≥ 1.5, stop ≤ 6%, position ≤ 15%, risk per trade ≤ 1% of the fund) |
| **Portfolio Manager** | PM agent | APPROVE / REJECT / DEFER. Can never approve what the risk limits rejected |
| **Writer** | Hermes briefing | Writes the executive memo and the full dossier |
| **Reflector** | Post-trade reviewer | Grades old calls against what the price did and saves lessons into firm memory |
| **Sentinel** | Always-on scheduler | Runs the firm by itself during NSE hours: autopilot trading, exits, daily routines |
| **Auditor** | **Independent Backtest Agency** | Outside the firm. Grades every call with no look-ahead and writes the audit report |

Every agent "thinks" with **LongCat 2.5** (`https://api.longcat.chat`), and every number comes from **live market data**: Yahoo Finance for prices, fundamentals and news, and NSE India for the option chain, FII/DII flows and breadth. If live data is unavailable, the API returns **HTTP 503 with the reason**. It never fills the gap with invented numbers.

---

## 2. What it does — feature tour with screenshots

> These screenshots were taken from a real run of this codebase using its **offline test mode** (simulated prices and the test brain), so they could be captured without API keys. On your PC the same screens show live NSE prices and LongCat's real answers.

### 2.1 Autopilot Fund — the fund runs itself
<img src="docs/screenshots/autopilot.png" width="100%"/>

**One button: Start autopilot.** From then on, during NSE market hours:
- every *N* minutes (default 120), the full 14-agent committee runs on each stock in your watchlist (up to 10)
- when the Portfolio Manager **approves a BUY**, the order is booked in the **paper account** at the live price, with stop and target attached
- every minute, the **position manager** checks live prices and sells a position automatically on a **stop-loss**, a **target**, or after **20 days** (configurable)
- every morning, the Company Brain sets the **house view** and the Reflector grades old calls
- after the close (16:15 IST), the **Independent Backtest Agency** audits every call

What you see on the page: fund value, P&L, cash, market session, what the brain is doing right now, open positions with live P&L, and the **trade log, where each order records why it happened** (`[committee] Committee approved BUY (confidence 0.58)` or `[autopilot] target hit (LTP 1065 ≥ target 1060)`). Alongside these are the live brain feed, the committee decisions, and the latest audit.

The paper book is **saved to disk** (`artifacts/paper/public.json`) after every order, so it survives restarts.

### 2.2 Hermes Agent Hub — watch the committee argue, live
<img src="docs/screenshots/agentactivity.png" width="100%"/>

Pick a stock and press **Run committee**. The **Live committee discussion** feed fills in stage by stage as each agent finishes: data room → 4 analysts in parallel → bull vs bear → lead trader → risk committee → risk limits → portfolio manager → briefing. A full run on LongCat 2.5 takes **about 3–8 minutes** and roughly **10 LLM calls / ~60k tokens**, because LongCat reasons step by step. **Export Dossier** downloads the full report as Markdown.

### 2.3 Hermes Chief Agent — chat with the firm
<img src="docs/screenshots/brain.png" width="100%"/>

Talk to Hermes in plain English: *"Compare HDFCBANK and ICICIBANK for a 1-month swing trade and run the committee on the better one."* Hermes **plans, calls tools** (quote, technicals, fundamentals, news, option chain, committee, paper portfolio…) and **delegates parallel work to subagents**. Every step is shown live. The side panel shows the **house view**, **lessons learned** and **recent decisions**.

### 2.4 Independent Backtest Agency — who audits the AI?
<img src="docs/screenshots/backtestagency.png" width="100%"/>

A separate agency that grades every call the firm ever made **against prices after the call**. It reports win rate, net return after costs, **alpha vs NIFTY 50**, profit factor, R-multiple, drawdown, Sharpe, confidence calibration, and **a hit-rate scorecard for every agent**. A skeptical Chief Auditor (a separate LongCat persona that never sees the firm's reasoning) writes the opinion. **Download report (.md)** saves the full report. More in [section 7](#7-the-independent-backtest-agency).

### 2.4b Multibagger Discovery Agency — research-grade hunting for 10-baggers, with honest odds
Built on what the evidence says actually predicts very large winners, and audited by two independent reviewer agents.

**Evidence it is built on**
| Source | What it found | How it is used |
|---|---|---|
| Yartseva, *The Alchemy of Multibagger Stocks* (Birmingham City Univ., CAFE WP 33, 2025) — 464 US stocks that rose 10x+ in 2009-2024 | Free-cash-flow yield is the strongest predictor; then book-to-market (with positive operating profit), small size, ROA; assets growing faster than EBITDA cuts next-year return by 4-11 pts; stocks near their 12-month high do worse; 3/6-month momentum reverses; past earnings growth is **not** predictive | Yartseva factor model (45% of the score) |
| Motilal Oswal 19th Wealth Creation Study (2014) — 47 Indian 100-baggers, 1994-2014 | Size, Quality, Growth, Longevity, Price (SQGLP); typical start ≈ ₹250 cr market cap, little known | SQGLP model (40%); growth down-weighted because of Yartseva |
| Piotroski (2000), Beneish (1999), Altman | Fundamental strength; earnings-manipulation risk; distress | Piotroski (15%) and forensic flags / vetoes |
| virattt/ai-hedge-fund (open-source investor agents) | Code computes all numbers into one shared snapshot; personas only reason over it; failures abstain; identical inputs cached | Architecture of the 12 analysts |

**Pipeline**
1. **Universe:** every stock in NIFTY Midcap 150 + Smallcap 250 + Microcap 250, downloaded live from niftyindices.com (651 stocks), or your own list.
2. **Liquidity:** 3 months of real traded value; under ₹1 cr/day is skipped. Nothing is cut silently; the funnel shows every count.
3. **Snapshot (code):** up to 4 years of annual statements plus 1 year of prices per stock. It computes FCF yield, book-to-market, ROA, ROCE, margins, CAGRs, cash conversion, split- and bonus-adjusted dilution, Piotroski, Beneish, Altman, and a reverse DCF (the growth today's price already implies). Missing data stays missing; it is never set to zero. Currency mismatches and NaN prices fail loudly.
4. **Factor score:** Yartseva + SQGLP + Piotroski, counted only over checks that had data. Vetoes for negative equity and illiquidity; 8 points off per severe forensic flag.
5. **12 analysts** (Buffett, Munger/Fisher, Lynch, Jhunjhunwala/Damani, first-principles, disruptive innovation, Damodaran valuation, Graham/Pabrai value, forensic, O'Neil/Druckenmiller momentum, sector cycle, devil's advocate). Each gets its own quantitative checklist and must cite the figures it relies on. A failed or malformed answer **abstains** and doesn't count as a vote. Identical inputs are cached, so re-running costs no tokens.
6. **Strategist** sees every analyst (input is never truncated). Its outcome odds are blended 50/50 with a house prior set by the factor score, and the tails are capped (100x+ ≤ 1%, 10x+ ≤ 15%). If its answer is unusable: no odds and no position.
7. **Hard rules:** STARTER POSITION needs at least 8 valid analyst views, fewer than 2 severe forensic flags, enough factor data and a valid strategist decision.
8. **Tracking:** every pick is graded by the Backtest Agency from the next open. It is compared with NIFTY over the same sessions. Delisted or suspended picks count as losses, each stock counts once, and AVOID picks act as the control group.

The house prior and the expected multiple are **uncalibrated judgements** until enough picks have matured. A deep-dive costs about 150k tokens per stock; the token budget guard applies.

### 2.5 Hermes Sentinel — the always-on settings
<img src="docs/screenshots/sentinel.png" width="100%"/>

The control panel behind the autopilot: watchlist, interval, market-hours-only, Telegram alerts, auto paper trading, optional web search, and the daily independent audit. Also shows the full agent log.

### 2.6 Live markets: overview, indices, equities, sectors
<img src="docs/screenshots/overview.png" width="100%"/>

NIFTY 50, SENSEX, NIFTY BANK and FINNIFTY live tiles, an intraday-to-daily chart with SMA, the **AI market regime** (bull/bear/sideways with drivers), market breadth (advances/declines, 52-week highs and lows, circuits), FII/DII flows and a sector heatmap.

### 2.7 F&O derivatives
<img src="docs/screenshots/derivatives.png" width="100%"/>

The live NSE option chain for indices and F&O stocks: OI, IV, LTP, Black-Scholes **delta per strike**, OI build-up classification (long build-up, short covering…), **max pain**, **put-call ratio** and expiry.

### 2.8 Paper trading terminal
<img src="docs/screenshots/paper.png" width="100%"/>

Place your own paper orders on live prices, with realistic slippage and Indian costs (STT, brokerage). Shows positions with live mark-to-market and the fills log. This is the same account the autopilot trades.

More screens (predictions, research, strategy lab, tournaments, risk/VaR, alerts, tutor, settings) are in [section 17](#17-every-screen).

---

## 3. System map

```mermaid
flowchart LR
    subgraph YOU["👤 You"]
        B["Browser<br/>localhost:3000"]
        TG["Telegram<br/>(optional)"]
        HA["Nous Hermes Agent<br/>(optional, via MCP)"]
    end

    subgraph WEB["Next.js 15 dashboard · apps/web"]
        UI["22 pages<br/>Autopilot · Agent Hub · Hermes chat<br/>Backtest Agency · Markets · F&O · Paper"]
        PX["/api/v1/* proxy"]
    end

    subgraph API["FastAPI · apps/api · :8000"]
        R["REST routers"]
        WS["WebSocket ticker"]
        SEN["🛰 Sentinel<br/>autopilot loop"]
    end

    subgraph FIRM["Agent firm · agents/"]
        HER["🧠 Hermes chief agent<br/>tools + subagents"]
        COM["14-agent committee"]
        CB["Company Brain<br/>house view · reflection"]
        MEM[("Firm memory<br/>decisions · lessons")]
    end

    subgraph SVC["Services"]
        PT["Paper trading<br/>persisted book"]
        BTA["⚖️ Independent<br/>Backtest Agency"]
        OTHER["Predictions · risk/VaR · alerts<br/>strategy lab · tutor · voice"]
    end

    subgraph EXT["Outside world"]
        LC["LongCat 2.5 API"]
        YF["Yahoo Finance"]
        NSE["NSE India"]
    end

    B --> UI --> PX --> R
    WS -.live prices.-> UI
    HA -->|MCP tools| R
    R --> HER & COM & CB & PT & BTA & OTHER
    SEN --> COM & CB & PT & BTA
    HER --> COM
    COM & HER & CB & BTA --> LC
    COM & CB --> MEM
    BTA -.reads calls only.-> MEM
    COM & HER & BTA & PT --> YF & NSE
    SEN --> TG
```

**How the pieces connect**
- The dashboard talks to the API through a **same-origin proxy** (`/api/v1/*` → `127.0.0.1:8000`), so it works in any browser without CORS problems. Live prices stream over a WebSocket every 15 seconds.
- The API starts the **Sentinel** in the background when it boots. The Sentinel is the only thing that acts on its own, and only when you switch it on.
- All agents share **one LongCat client** (retries, a concurrency limit, a token budget and usage statistics) and **one firm memory** file.
- The Backtest Agency reads **only the recorded calls** from firm memory (never the reasoning) plus raw price history.

---

## 4. How a decision is made — the 14-agent committee

```mermaid
flowchart TD
    S(["Run committee on SYMBOL"]) --> DR["📦 Data room<br/>live quote · 260 daily candles · NIFTY · indices<br/>breadth · FII/DII · macro · fundamentals · news · option chain"]
    DR --> A1["Fundamentals<br/>Analyst"] & A2["Technical<br/>Analyst"] & A3["Sentiment &<br/>Derivatives Analyst"] & A4["News & Macro<br/>Analyst"]
    A1 & A2 & A3 & A4 --> BULL["🐂 Bullish Researcher"] & BEAR["🐻 Bearish Researcher"]
    BULL <-.optional rebuttal round.-> BEAR
    BULL & BEAR --> LT["🎯 Lead Trader<br/>BUY / SELL / HOLD · entry · stop · T1 · T2 · confidence"]
    LT --> GR{{"Guardrails (code)<br/>entry within ±3% of live price<br/>ATR-based stop/target repair<br/>allocation ≤ 15%"}}
    GR --> AG["Aggressive<br/>Debator"] & CO["Conservative<br/>Debator"]
    AG & CO --> NA["⚖️ Neutral Arbiter<br/>half-Kelly × VIX factor<br/>capped at 1.25× Kelly"]
    NA --> RL{{"🛑 Hard risk limits (code)<br/>R:R ≥ 1.5 · stop ≤ 6%<br/>position ≤ 15% · risk ≤ 1% of fund"}}
    RL --> PM["👔 Portfolio Manager<br/>APPROVE / REJECT / DEFER"]
    PM -->|approved + autopilot on| PAPER[("📒 Paper order")]
    PM --> BRIEF["📝 Hermes briefing + dossier"]
    BRIEF --> MEM[("🧠 Firm memory<br/>decision + every agent's view")]
```

**What each stage actually receives and returns**

| Stage | Input | Output (JSON) |
|---|---|---|
| Data room | the symbol | live quote, 260 daily bars, NIFTY bars, indices, breadth, FII/DII, macro (US 10Y, Brent, USD/INR), fundamentals, news. Labelled `LIVE` or `SIMULATED_TEST_DATA` |
| Technical | data room + computed indicators (SMA/EMA, Wilder RSI, ATR, MACD, volatility, swing levels, MA alignment, relative strength vs NIFTY) | trend, key levels, setup, summary |
| Fundamentals | P/E, P/B, ROE, D/E, growth, ownership | rating, valuation view, risks |
| Sentiment | news + option chain PCR | sentiment class and score 0–100 |
| News & Macro | macro snapshot + regime + news | macro bias, drivers |
| Bull / Bear | all four reports (+ opponent in a rebuttal round) | thesis, conviction, catalysts / risks |
| Lead Trader | debate + live price + ATR | action, entry, stop, target_1, target_2, confidence |
| Risk committee | trade + VIX + volatility | allocation %, Kelly maths, rationale |
| Risk limits | trade + fund value | approved yes/no, max shares, reasons (pure code) |
| PM | everything above + current paper portfolio | decision, memo, conditions, review trigger |

Every committee decision is stored in **firm memory** together with **each agent's own view** (e.g. Technical = BULLISH, Bear = MODERATE). That is what lets the Backtest Agency score each agent separately later.

**Agents use firm memory.** Each agent's prompt includes the firm charter, its role, the live data room, and the relevant part of firm memory: the house view, recent decisions on this stock, and lessons learned from past mistakes.

---

## 5. Hermes chief agent and subagents

Hermes follows the agent loop of the **Nous Research Hermes Agent**: think → call a tool → read the result → repeat, until it can answer. For bigger jobs it **delegates to subagents that run in parallel**, each with its own clean context and a narrow goal.

```mermaid
sequenceDiagram
    autonumber
    participant U as You
    participant H as Hermes (LongCat 2.5)
    participant T as Tools
    participant S1 as Subagent A
    participant S2 as Subagent B
    U->>H: "Compare HDFCBANK and ICICIBANK, run the committee on the better one"
    H->>T: market_overview()
    T-->>H: indices, regime, breadth
    par delegate_task (parallel, max 5, depth 1)
        H->>S1: goal: technicals + fundamentals of HDFCBANK
        S1->>T: technicals, fundamentals, news
        S1-->>H: summary
    and
        H->>S2: goal: technicals + fundamentals of ICICIBANK
        S2->>T: technicals, fundamentals, news
        S2-->>H: summary
    end
    H->>T: run_committee("HDFCBANK")
    T-->>H: decision + memo
    H->>T: memory_write / skill_manage (what it learned)
    H-->>U: comparison table + verdict + committee result
```

**Hermes's tools (19):**

| Group | Tools |
|---|---|
| Market | `market_overview`, `quote`, `technicals`, `fundamentals`, `news`, `option_chain` |
| Firm | `run_committee`, `paper_portfolio`, `paper_order`, `backtest_report` |
| Alerts & time | `set_alert`, `send_telegram`, `schedule_task`, `list_tasks`, `cancel_task` |
| Memory & learning | `memory_write` (MEMORY.md / USER.md), `skill_manage` (save reusable procedures), `session_search` (recall past chats) |
| Team | `delegate_task` (up to 5 parallel subagents) |

Hermes's long-term memory lives in `artifacts/hermes/`: `MEMORY.md` (what it knows), `USER.md` (what it knows about you), `skills/*.md` (procedures it saved, such as a morning routine), `sessions.jsonl` (past chats) and `jobs.json` (scheduled tasks that the Sentinel runs).

LongCat sometimes answers in its own tool-call markup (`<longcat_tool_call>…`). Hermes parses that format as well as plain JSON.

---

## 6. Autopilot — a day in the life of the fund

```mermaid
flowchart LR
    M["🌅 09:15<br/>House view<br/>+ reflection on past calls"] --> C1["🧠 Committee cycle<br/>on watchlist"] --> C2["🧠 Cycle<br/>(+120 min)"] --> C3["🧠 Cycle<br/>(+120 min)"] --> CL["🔔 15:30<br/>market close"] --> AU["⚖️ 16:15<br/>Independent audit<br/>+ Telegram summary"]
    PM["📒 Position manager · every minute 09:15–15:30<br/>stop / target / time exits at live price"] -.runs alongside.- C1 & C2 & C3
```

```mermaid
flowchart LR
    T(("⏱ every minute")) --> O{"Autopilot on<br/>and NSE open?"}
    O -->|no| W["wait"]
    O -->|yes| D{"cycle due?"}
    D -->|yes| C["Committee on each<br/>watchlist stock"] --> A{"PM approved BUY?"}
    A -->|yes| BUY["📒 Paper BUY at live price<br/>with stop + target"]
    A -->|no| LOG["Log the decision"]
    O -->|yes| PMG["Check each open position<br/>against live price"]
    PMG --> X{"stop hit? target hit?<br/>held ≥ 20 days?"}
    X -->|yes| SELL["📒 Paper SELL + reason<br/>+ Telegram"]
    X -->|no| HOLD["keep"]
```

**Rules the autopilot follows**
- It trades **long only**. A bearish (SELL) call is recorded and graded, but the fund only sells shares it already holds.
- It buys only after **all** of these: the PM approves, the hard risk limits pass, and the price is live.
- Position size comes from the risk limits (`max_approved_shares`), never from the LLM alone.
- Exits are code, not AI: stop, target, or time limit, at the live price.
- If a price feed fails, it skips that symbol rather than guessing.
- **Switch it off at any time** with *Stop autopilot*. Positions stay open in the paper book.

---

## 7. The Independent Backtest Agency

> *"Who checks that the AI is actually any good?"* The Backtest Agency does. It sits outside the firm, and its numbers are computed by code, not by an LLM.

```mermaid
flowchart TD
    M[("Firm memory<br/>recorded calls only:<br/>symbol · time · action · entry · stop · targets · agent views")] --> SEL
    P[("ML prediction registry")] --> PRED
    H[("Price history<br/>bars dated AFTER each call")] --> SIM & VIEWS & PRED
    SEL["Pick calls with entry + time"] --> SIM["Simulate each trade<br/>(no look-ahead)"]
    SIM --> MET["Metrics<br/>win rate · net return after costs · alpha vs NIFTY<br/>profit factor · R-multiple · drawdown · Sharpe<br/>HOLD accuracy · confidence calibration"]
    M --> VIEWS["Score every agent's view<br/>direction hit rate at 5 and 20 sessions"]
    PRED["Score ML predictions<br/>per horizon (deduplicated)"]
    PF[("Paper fund's actual book")] --> REP
    MET & VIEWS & PRED --> AUD["🕵️ Chief Auditor (LongCat)<br/>sees only the numbers<br/>told to be skeptical"]
    AUD --> REP["📄 Report<br/>artifacts/backtests/*.md + *.json<br/>portal page · Telegram summary"]
```

**How a call is graded (the exact rules)**

| Rule | Why |
|---|---|
| Only bars dated **after** the call are used | No look-ahead: the agency can't use information the firm didn't have |
| A call made during market hours fills at the recorded entry; a call made outside market hours fills at the **next session's open** | You could not have bought at yesterday's close at 9 pm |
| If one bar touches **both** stop and target, the **stop counts first** | Conservative: daily bars can't show which came first |
| A gap through a level fills at the **open**, not the level | Realistic slippage on gaps |
| Round-trip costs of **0.15%** are deducted (`BACKTEST_COST_PCT`) | STT, brokerage and slippage |
| Holding period up to **20 sessions** (`BACKTEST_HORIZON_DAYS`), then exit at the close | Matches the swing-trade horizon |
| SELL calls are simulated as shorts | Grades the call itself, even though the paper fund is long-only |
| HOLD is correct if the stock moved **less than ±3%** (`BACKTEST_HOLD_BAND_PCT`) | "Stay out" was right if nothing happened |
| Calls whose window hasn't finished show as **OPEN** (marked to market) or **PENDING** | They're never counted as wins or losses early |
| Results are reported for **all calls** and for **PM-approved calls only** | Shows whether the PM's filter adds value |
| Fewer than 30 graded calls → the auditor says the result **is not yet reliable** | Avoids over-reading a small sample |

**When it runs:** automatically every trading day at **16:15 IST** while the Sentinel is on (`daily_backtest_audit`), or on demand from the **Backtest Agency** page or `POST /api/v1/backtest-agency/run`. Hermes can also read it with its `backtest_report` tool.

---

## 8. Safety: what the AI can and cannot do

| ✅ It can | ❌ It cannot |
|---|---|
| Read live market data | Place a real order, connect a broker, or move money |
| Book **paper** trades when the PM and the risk limits approve, if you turned autopilot on | Override the hard risk limits. They're code that the LLM never controls |
| Exit paper positions on stop / target / time | Invent prices. Missing data returns 503 with the reason |
| Send you Telegram alerts (if configured) | Read your `.env` or keys through any endpoint |
| Write to its own memory and skills files | Run the analysis endpoints as trades. Analysis never places orders by itself |

- **Secrets:** API keys live only in `.env`, which is gitignored. `.env.example` has empty values only.
- **Write protection:** set `MARKET_AI_API_KEY`, and order, reset and brain-write endpoints then require an `X-API-Key` header.
- **Prompt hygiene:** web pages and news are given to agents as data, inside the data room, never as instructions.

---

## 9. Install and run (Windows)

**You need:** Windows 10/11, **Python 3.11+**, **Node.js 20+**, **Git**, and a **LongCat API key** (https://longcat.chat/platform/api_keys).

```bat
git clone https://github.com/37OMKAR/trader-ai.git
cd trader-ai
copy .env.example .env
notepad .env          &:: paste your key after LONGCAT_API_KEY=
setup.bat             &:: creates the Python venv, installs Python + Node packages
start_all.bat         &:: starts API (:8000) + dashboard (:3000) and opens the browser
```

| Script | What it does |
|---|---|
| `setup.bat` | One-time install of everything |
| `start_all.bat` | Starts the API and the dashboard, each in its own window, and opens http://localhost:3000 |
| `start_api.bat` | API only: installs missing packages, kills anything already on port 8000, runs uvicorn with auto-reload, logs to `logs\api.log` |
| `start_web.bat` | Dashboard only: kills anything on port 3000 and logs to `logs\web.log` |
| `live_check.bat` | Checks your setup end to end (LongCat key and model, Yahoo, NSE option chain, FII/DII, breadth) and writes `logs\live_check.log` |
| `setup_hermes_agent.bat` / `start_hermes.bat` | Optional: install and run the real Nous Hermes Agent wired to Trader Pro ([section 11](#11-using-the-real-nous-hermes-agent-with-trader-pro-mcp)) |

**First run, step by step**
1. Run `live_check.bat`. Every line should say **OK**. If LongCat fails, check the key in `.env`.
2. Run `start_all.bat` and wait until the browser opens on **Autopilot Fund**.
3. Open **Hermes Agent Hub**, pick RELIANCE and press **Run committee**. You'll see all 14 agents work, live, in about 3–8 minutes.
4. Back on **Autopilot Fund**, set your watchlist and press **Start autopilot**. It trades during NSE hours (09:15–15:30 IST, Mon–Fri, excluding holidays). Outside market hours, **Run a cycle now** runs one cycle immediately.
5. The next trading day after 16:15, open **Backtest Agency** to see the audit.

**Linux / macOS:** `pip install -r apps/api/requirements.txt`, `npm install`, then `uvicorn apps.api.app.main:app --port 8000` and `npm run dev --workspace apps/web` (or `cd apps/web && npm run dev`).

---

## 10. Configuration (.env)

| Variable | Default | Meaning |
|---|---|---|
| `LONGCAT_API_KEY` | — | **Required.** The brain |
| `LONGCAT_MODEL` / `LONGCAT_MODEL_FALLBACKS` | `LongCat-2.5` / `LongCat-2.5-Preview,LongCat-2.0` | Model, tried in order if one is rejected |
| `LONGCAT_MAX_TOKENS` | 8192 (min) | LongCat's reasoning counts against this. An empty reply is retried with double the tokens (up to 16,384) |
| `LONGCAT_TIMEOUT` | 600 s | Per call. Gives up after 2 timeouts |
| `LONGCAT_MAX_CONCURRENCY` | 8 | Parallel LLM calls |
| `LONGCAT_TOKEN_BUDGET` | 52,000,000 | Prepaid tokens. Calls stop with a clear message when they're used up |
| `LONGCAT_DAILY_TOKEN_LIMIT` | 1,500,000 | Daily cap (IST day, 0 = none) so the autopilot can't burn the budget. Usage is saved in `artifacts/memory/token_ledger.json` and shown on the Autopilot page |
| `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`, `OPENAI_API_KEY` | — | Optional backup brains, used only if LongCat fails |
| `FIRM_NAME` | Trader Pro Capital | Shown in prompts and reports |
| `HERMES_DEBATE_ROUNDS` | 1 | 2 adds a bull/bear rebuttal round (more tokens) |
| `RISK_MIN_RR`, `RISK_MAX_STOP_PCT`, `RISK_MAX_POSITION_PCT`, `RISK_MAX_TRADE_RISK_PCT` | 1.5, 6, 15, 1.0 | Hard risk limits |
| `DATA_PROVIDER` | `live` | `simulated` is for tests only |
| `PAPER_CAPITAL` | 1,000,000 | Starting paper capital (₹) |
| `BACKTEST_COST_PCT`, `BACKTEST_HORIZON_DAYS`, `BACKTEST_HOLD_BAND_PCT` | 0.15, 20, 3.0 | Backtest Agency rules |
| `TAVILY_API_KEY`, `TINYFISH_API_KEY` | — | Optional web search for agents |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | — | Optional alerts |
| `MARKET_AI_API_KEY` | — | If set, every token-spending or state-changing endpoint needs `X-API-Key` |
| `NEXT_PUBLIC_MARKET_AI_API_KEY` | — | Same value, so the dashboard sends the key (fine for a dashboard only you open) |
| `DATABASE_URL` | sqlite `market_ai.db` | App database |

**Sentinel / autopilot settings** are changed from the portal and saved in `artifacts/memory/sentinel.json`:

| Setting | Default | Meaning |
|---|---|---|
| `enabled` | off | Sentinel on/off |
| `watchlist` | RELIANCE, HDFCBANK, INFY | Up to 10 NSE symbols |
| `interval_minutes` | 120 | Minimum 15 |
| `market_hours_only` | on | Cycles run only while NSE is open |
| `auto_paper_trade` | off | Book approved trades and manage exits |
| `max_holding_days` | 20 | Time exit |
| `telegram_alerts` | on | Alerts on approvals, exits and audits (if Telegram is set) |
| `web_research` | off | Agents also search the web |
| `daily_backtest_audit` | on | Audit at 16:15 IST |

**Start autopilot** turns on `enabled`, `auto_paper_trade`, `market_hours_only` and `daily_backtest_audit` together, then runs a cycle at once.

---

## 11. Using the real Nous Hermes Agent with Trader Pro (MCP)

Besides the built-in Hermes, you can drive the firm from the official **Nous Research Hermes Agent**, using LongCat 2.5 as its model. `hermes/trader_pro_mcp.py` is an **MCP server** that exposes Trader Pro as **19 tools**: `market_overview`, `quote`, `stock_details`, `option_chain`, the four analysts as single agents (`fundamentals_analyst`, `technical_analyst`, `sentiment_analyst`, `macro_analyst`), `run_committee`, `committee_status`, `firm_memory`, `refresh_house_view`, `review_past_decisions`, `paper_portfolio`, `paper_order`, `set_price_alert`, `backtest_report`, `sentinel_status`, `sentinel_configure`.

```mermaid
flowchart LR
    HA["Nous Hermes Agent CLI<br/>model: custom:longcat-api"] -- stdio MCP --> MCP["hermes/trader_pro_mcp.py<br/>19 tools"]
    MCP -- HTTP --> API["Trader Pro API :8000"]
    SOUL["hermes/SOUL.md<br/>CEO persona + rules"] -.-> HA
```

1. Keep the Trader Pro API running (`start_api.bat`).
2. Run `setup_hermes_agent.bat` **yourself**. It installs the Hermes Agent from Nous Research, then runs `hermes/setup_hermes.py`, which adds a `longcat-api` provider and the `trader-pro` MCP server to Hermes's `config.yaml`, copies your LongCat key into Hermes's own `.env`, and installs `SOUL.md`.
3. Run `start_hermes.bat`, then ask, e.g. *"Start the trading day: market overview, refresh the house view, then run the committee on RELIANCE."*

---

## 12. API reference

Base URL `http://127.0.0.1:8000/api/v1`. Interactive docs are at **http://127.0.0.1:8000/docs**. 🔒 = needs `X-API-Key` when `MARKET_AI_API_KEY` is set.

<details open><summary><b>Autopilot, Sentinel and Backtest Agency</b></summary>

| Method | Path | Purpose |
|---|---|---|
| POST 🔒 | `/sentinel/autopilot` | `{"on": true, "watchlist": ["TCS","INFY"]}`: one switch for the autonomous fund |
| GET | `/sentinel/status` | Config, activity, market session, next cycle, decisions, log |
| POST 🔒 | `/sentinel/config` | Change any setting |
| POST 🔒 | `/sentinel/run-now` | Run one full cycle now |
| POST 🔒 | `/backtest-agency/run` | Start an audit (background) |
| GET | `/backtest-agency/status` | Running? last error |
| GET | `/backtest-agency/latest` | Latest full report (JSON, includes markdown) |
| GET | `/backtest-agency/reports` · `/backtest-agency/reports/{name}` | List or download saved reports |
</details>

<details><summary><b>Agents, Hermes and Company Brain</b></summary>

| Method | Path | Purpose |
|---|---|---|
| POST | `/agent-hub/runs/{symbol}` | Start a committee run (background) → `run_id` |
| GET | `/agent-hub/runs/{run_id}?since=N` | Live events and the final result |
| GET | `/agent-hub/runs` · `/agent-hub/roster` | Recent runs · the 14 agents |
| GET | `/agent-hub/deliberations/{symbol}` | Run a committee synchronously |
| POST 🔒 | `/agent-hub/deliberations/{symbol}/execute` | Committee + paper execution if approved |
| POST | `/hermes/chat` | `{"message": "...", "symbol": "optional"}` → `run_id` |
| GET | `/hermes/runs/{run_id}` | Hermes's live steps and answer |
| GET | `/hermes/state` | Memory, user profile, skills, scheduled jobs |
| POST | `/hermes/agent/{role}/{symbol}` | Run a single specialist |
| GET | `/brain/status` · `/brain/memory` · `/brain/house-view` | Firm brain state |
| POST | `/brain/ask` · `/brain/house-view` · `/brain/reflect` | Ask the firm · refresh the house view · grade past calls |
</details>

<details><summary><b>Market data, derivatives, research</b></summary>

| Method | Path | Purpose |
|---|---|---|
| GET | `/market/status` · `/market/indices` · `/market/indices/{symbol}/history` | Session and indices |
| GET | `/market/stocks` · `/market/stocks/{symbol}/details` · `/market/quotes/{symbol}` | Equities |
| GET | `/market/breadth` · `/market/fii-dii` · `/market/sectors` · `/market/regime` | Market internals |
| GET | `/market/features/{symbol}` · `/market/predictions/{symbol}` · `/market/predictions-batch` | Features and ML predictions |
| GET | `/derivatives/option-chain/{symbol}` · `/derivatives/fno-universe` | Live NSE option chain |
| GET | `/research/deep-dive/{symbol}` | LongCat deep research |
| POST | `/tutor/ask` | AI market tutor |
</details>

<details><summary><b>Paper trading, risk, strategies, alerts, voice</b></summary>

| Method | Path | Purpose |
|---|---|---|
| GET | `/paper/account/summary` | Book marked to live prices |
| POST 🔒 | `/paper/orders/place` · `/paper/account/reset` | Manual order · reset |
| POST | `/risk/portfolio-analysis` | VaR / CVaR / beta from real returns |
| GET/POST | `/strategies/templates` · `/strategies/generate-from-prompt` · `/strategies/backtest` | Strategy lab (plain English → rules → backtest) |
| POST | `/evolution/evolve` · GET `/tournaments/leaderboard` | Strategy evolution and tournaments |
| GET/POST/DELETE | `/alerts/rules` · `/alerts/history` | Price/RSI alerts, checked every 60 s |
| GET/POST | `/telegram/status` · `/telegram/test-ping` · `/telegram/broadcast-alert` | Telegram |
| POST | `/voice/synthesize-briefing` · `/voice/generate-avatar` | Spoken briefing and avatar video |
| GET | `/skills` · `/skills/{id}` | Hermes skills matrix |
| POST 🔒 | `/multibagger/scan` · GET `/multibagger/runs/{id}` · `/multibagger/latest` · `/multibagger/picks` · `/multibagger/universe` | Multibagger Discovery Agency |
| GET | `/healthz` (no prefix) | Health, data provider, LLM usage |
</details>

---

## 13. Repository map

```
trader-ai/
├── agents/                      ← the AI firm
│   ├── llm_provider.py          LongCat 2.5 client: retries, token budget, fallbacks, usage stats
│   ├── firm_brain.py            Firm charter, shared memory, BaseAgent.think()
│   ├── data_room.py             Builds the live data pack each agent reads
│   ├── indicators.py            SMA/EMA, Wilder RSI, ATR, MACD, volatility, swings, relative strength
│   ├── analysts/                Fundamentals · Technical · Sentiment · News & Macro
│   ├── researchers/             Bullish · Bearish
│   ├── execution/               Lead Trader (guardrails) · Risk Manager (hard limits) · Portfolio Manager
│   ├── risk_mgmt/               Aggressive · Conservative · Neutral arbiter (half-Kelly × VIX)
│   ├── hermes_brain.py          The 14-agent committee pipeline with live events
│   ├── hermes_agent.py          Hermes chief agent: tool loop, 19 tools, subagents, memory, skills
│   ├── company_brain.py         House view, ask-the-firm, reflection
│   ├── reflection.py            Grades past calls, writes lessons
│   ├── sentinel.py              Always-on autopilot: cycles, exits, daily routines, audit
│   └── tests/                   Fake LongCat server + agent tests
├── apps/
│   ├── api/                     FastAPI app (main.py, endpoints/, core/, tests/)
│   └── web/                     Next.js 15 dashboard (src/app, src/components, src/lib/api.ts)
├── services/
│   ├── backtest_agency/         ⚖️ Independent Backtest Agency + tests
│   ├── paper_trading/           Paper account, order matcher (Indian costs), persisted registry
│   ├── prediction_engine/       ML prediction registry
│   ├── portfolio_intelligence/  VaR / CVaR / beta
│   ├── alert_engine/ · notification_connectors/   Alerts, Telegram, WhatsApp
│   ├── strategy_dsl/ · strategy_evolution/ · tournament_engine/
│   ├── market_tutor/ · research_agent/ · voice_engine/ · regime_engine/ · feature_engine/
├── packages/
│   ├── market_data/             Yahoo provider, NSE client, intel (fundamentals/news/macro), cache, universe
│   ├── derivatives_engine/      Option chain parser, Greeks, max pain, PCR
│   ├── market_calendar/         NSE sessions and holidays (IST)
│   └── shared_types/            Pydantic models
├── hermes/                      MCP server, Hermes Agent setup, SOUL.md
├── scripts/live_check.py        End-to-end live check
├── docs/screenshots/            Images used in this README
└── *.bat                        Windows setup / start scripts
```

---

## 14. Where data is stored

Everything the system generates goes in `artifacts/` (gitignored). Delete that folder and `market_ai.db` to start completely fresh.

| Path | Contents |
|---|---|
| `artifacts/memory/firm_brain.json` | Every decision (with each agent's view), lessons, house view, chats |
| `artifacts/memory/sentinel.json` | Autopilot settings, state, decision list, log |
| `artifacts/paper/public.json` | The paper fund: cash, positions, every order with source and reason |
| `artifacts/backtests/` | `backtest_report_YYYYMMDD_HHMM.md/.json`, `latest.json` |
| `artifacts/hermes/` | `MEMORY.md`, `USER.md`, `skills/`, `sessions.jsonl`, `jobs.json` |
| `artifacts/reports/<SYMBOL>/` | Committee dossiers (analysts, debate, trade plan, risk, memo) |
| `logs/` | `api.log`, `web.log`, `live_check.log` |

---

## 15. Testing

```bash
python -m pytest -q          # 106 tests, fully offline
cd apps/web && npx tsc --noEmit && npx next build
```

The tests run with **no network and no keys**. They use the labelled offline price simulator and a **fake LongCat server** (`agents/tests/fake_longcat.py`) that returns realistic JSON. They cover:
- the agents and the full committee
- Hermes tool calls (including LongCat's native markup) and subagents
- Sentinel cycles and the autopilot switch
- paper-book persistence and automatic exits
- every Backtest Agency rule: no look-ahead, next-open fills, stop-first, costs, the full report
- the API endpoints

To check the **live** stack, run `live_check.bat`.

---

## 16. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Committee shows an error about LongCat | Run `live_check.bat`. Check `LONGCAT_API_KEY` in `.env`; the API reloads by itself |
| Page says **503 — market data unavailable** | Yahoo or NSE is unreachable or rate-limited. Wait and retry. The app never substitutes fake data |
| Committee takes several minutes | Normal: LongCat 2.5 reasons before answering. Each run is ~10 calls / ~60k tokens |
| Autopilot is ON but nothing happens | NSE is closed (`market_hours_only`). Use **Run a cycle now**, or wait for 09:15 IST |
| Autopilot ran but made no trades | The PM rejected or deferred, or the risk limits failed. That's the firm being careful. The reasons are in the decisions table |
| Backtest shows "PENDING" | Calls need completed sessions after them. They're graded automatically over the next days |
| Telegram "not configured" in the log | Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` |
| Port 8000 / 3000 busy | The start scripts kill the old process on that port. Run them again |
| Option chain empty after 15:30 | Expiry rolls over at the close. Refresh |

---

## 17. Every screen

| | |
|---|---|
| **Autopilot Fund** — autonomous paper fund cockpit<br/><img src="docs/screenshots/autopilot.png"/> | **Overview** — indices, chart, regime, breadth, FII/DII, sectors<br/><img src="docs/screenshots/overview.png"/> |
| **Hermes Agent Hub** — live committee discussion<br/><img src="docs/screenshots/agentactivity.png"/> | **Hermes Chief Agent** — chat, tools, subagents, memory<br/><img src="docs/screenshots/brain.png"/> |
| **Backtest Agency** — independent audit<br/><img src="docs/screenshots/backtestagency.png"/> | **Hermes Sentinel** — always-on settings and log<br/><img src="docs/screenshots/sentinel.png"/> |
| **Indices**<br/><img src="docs/screenshots/indices.png"/> | **Equities**<br/><img src="docs/screenshots/stocks.png"/> |
| **F&O Derivatives** — option chain, Greeks, max pain, PCR<br/><img src="docs/screenshots/derivatives.png"/> | **Sectors & Heatmap**<br/><img src="docs/screenshots/sectors.png"/> |
| **AI Predictions** — 1D / 5D / 20D direction forecasts<br/><img src="docs/screenshots/predictions.png"/> | **Deep Research** — LongCat research brief<br/><img src="docs/screenshots/research.png"/> |
| **Hermes Skills Matrix** — every skill, runnable on real APIs<br/><img src="docs/screenshots/skills.png"/> | **Strategy Lab** — plain English → rules → backtest<br/><img src="docs/screenshots/strategylab.png"/> |
| **Strategy Tournaments**<br/><img src="docs/screenshots/tournaments.png"/> | **Paper Trading terminal**<br/><img src="docs/screenshots/paper.png"/> |
| **Portfolio Risk & VaR**<br/><img src="docs/screenshots/risk.png"/> | **Alert Engine** — price and RSI alerts<br/><img src="docs/screenshots/alerts.png"/> |
| **AI Market Tutor**<br/><img src="docs/screenshots/tutor.png"/> | **Settings & APIs**<br/><img src="docs/screenshots/settings.png"/> |

---

<div align="center">

**Built by [Lonewolf37](https://github.com/37OMKAR)** · Brain: LongCat 2.5 · Agent pattern inspired by Nous Research Hermes Agent

<sub>Paper trading and research only. Markets carry risk. Nothing here is investment advice.</sub>

</div>
