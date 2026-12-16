/**
 * Market AI — Typed REST client for the FastAPI backend.
 * All endpoints are routed under `/api/v1` (see apps/api/app/core/config.py).
 */

import type {
  MarketStatusResponse,
  IndexQuote,
  Candle,
  MarketBreadth,
  FiiDiiActivity,
  SectorPerformance,
  MarketRegimeState,
  Quote,
} from "@/types";

// Empty = same origin: Next.js proxies /api/v1 to FastAPI (see next.config.ts).
const BASE_URL =
  (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_URL) || "";
const API = `${BASE_URL}/api/v1`;

// Set NEXT_PUBLIC_MARKET_AI_API_KEY to the same value as MARKET_AI_API_KEY to switch on API-key protection.
// Fine for a dashboard that only you open on your own PC; anyone who can load the page can read it.
const API_KEY = (typeof process !== "undefined" && process.env.NEXT_PUBLIC_MARKET_AI_API_KEY) || "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    cache: "no-store",
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(API_KEY ? { "X-API-Key": API_KEY } : {}),
      ...((init?.headers as Record<string, string>) || {}),
    },
  });
  if (!res.ok) {
    const body = await res.text().catch(() => "");
    throw new Error(`${res.status} ${res.statusText} — ${path} — ${body.slice(0, 200)}`);
  }
  if (res.status === 204) return undefined as unknown as T;
  return (await res.json()) as T;
}

const GET  = <T,>(path: string) => request<T>(path);
const POST = <T,>(path: string, body?: unknown) =>
  request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined });
const DEL  = <T,>(path: string) => request<T>(path, { method: "DELETE" });

export const MarketAPI = {
  // ─── Market Intelligence ─────────────────────────────────────────────
  getMarketStatus:   ()                                                      => GET<MarketStatusResponse>("/market/status"),
  getIndices:        ()                                                      => GET<IndexQuote[]>("/market/indices"),
  getIndexHistory:   (symbol: string, timeframe = "1D", limit = 60)          =>
    GET<Candle[]>(`/market/indices/${encodeURIComponent(symbol)}/history?timeframe=${timeframe}&limit=${limit}`),
  getMarketBreadth:  ()                                                      => GET<MarketBreadth>("/market/breadth"),
  getFiiDii:         ()                                                      => GET<FiiDiiActivity>("/market/fii-dii"),
  getSectors:        ()                                                      => GET<SectorPerformance[]>("/market/sectors"),
  getMarketRegime:   ()                                                      => GET<MarketRegimeState>("/market/regime"),
  getStocks:         (limit = 20)                                            => GET<Quote[]>(`/market/stocks?limit=${limit}`),
  getStockFeatures:  (symbol: string)                                        => GET<Record<string, unknown>>(`/market/features/${encodeURIComponent(symbol)}`),
  getStockDetails:   (symbol: string)                                        => GET<Record<string, unknown>>(`/market/stocks/${encodeURIComponent(symbol)}/details`),
  getStockPrediction:(symbol: string, horizon?: string)                      =>
    GET<Record<string, unknown>>(`/market/predictions/${encodeURIComponent(symbol)}${horizon ? `?horizon=${horizon}` : ""}`),
  getStockPredictionsBatch: (symbols: string[], horizon = "5D")              =>
    GET<Array<Record<string, unknown>>>(`/market/predictions-batch?symbols=${encodeURIComponent(symbols.join(","))}&horizon=${horizon}`),

  // ─── Derivatives ─────────────────────────────────────────────────────
  getFnoUniverse:    ()                                                      => GET<Record<string, unknown>[]>("/derivatives/fno-universe"),
  getOptionChain:    (symbol: string, strikes = 17)                          =>
    GET<Record<string, unknown>>(`/derivatives/option-chain/${encodeURIComponent(symbol)}?strikes=${strikes}`),

  // ─── Strategy Lab ────────────────────────────────────────────────────
  getStrategyTemplates:        ()                                            => GET<Record<string, unknown>[]>("/strategies/templates"),
  generateStrategyFromPrompt:  (prompt: string)                              => POST<Record<string, unknown>>("/strategies/generate-from-prompt", { prompt }),
  runBacktest:                 (strategy: unknown, symbol: string, capital = 1_000_000) =>
    POST<Record<string, unknown>>("/strategies/backtest", { strategy, symbol, capital }),

  // ─── Paper Trading ───────────────────────────────────────────────────
  getPaperAccountSummary: ()                                                 => GET<Record<string, unknown>>("/paper/account/summary"),
  placePaperOrder:        (payload: {
    symbol: string; action: string; quantity: number;
    order_type?: string; limit_price?: number;
    stop_loss?: number | null; target?: number | null;
  })                                                                         => POST<Record<string, unknown>>("/paper/orders/place", payload),
  resetPaperAccount:      (initial_balance = 1_000_000)                      => POST<Record<string, unknown>>("/paper/account/reset", { initial_balance }),

  // ─── Tournaments & Evolution ─────────────────────────────────────────
  getTournamentLeaderboard: (asset?: string) =>
    GET<Record<string, unknown>>(`/tournaments/leaderboard${asset ? `?asset=${encodeURIComponent(asset)}` : ""}`),

  // ─── Hermes Agent Hub ────────────────────────────────────────────────
  getAgentDeliberations: (symbol: string, research = true)                   => GET<Record<string, unknown>>(`/agent-hub/deliberations/${encodeURIComponent(symbol)}?research=${research}`),

  // ─── Research ────────────────────────────────────────────────────────
  getDeepResearch:   (symbol: string)                                        => GET<Record<string, unknown>>(`/research/deep-dive/${encodeURIComponent(symbol)}`),

  // ─── Alerts ──────────────────────────────────────────────────────────
  getAlertRules:     ()                                                      => GET<Record<string, unknown>[]>("/alerts/rules"),
  getAlertHistory:   ()                                                      => GET<Record<string, unknown>[]>("/alerts/history"),
  createAlertRule:   (rule: Record<string, unknown>)                         => POST<Record<string, unknown>>("/alerts/rules", rule),
  deleteAlertRule:   (ruleId: string)                                        => DEL<Record<string, unknown>>(`/alerts/rules/${encodeURIComponent(ruleId)}`),

  // ─── Portfolio Risk ──────────────────────────────────────────────────
  getPortfolioRiskAnalysis: ()                                               => POST<Record<string, unknown>>("/risk/portfolio-analysis", {}),

  // ─── Market Tutor ────────────────────────────────────────────────────
  askMarketTutor:    (question: string)                                      => POST<Record<string, unknown>>("/tutor/ask", { question }),

  // ─── Voice & Avatar ──────────────────────────────────────────────────
  synthesizeBriefing: (text: string)                                         => POST<Record<string, unknown>>("/voice/synthesize-briefing", { text }),
  generateAvatar:     (text: string, image_path?: string)                    => POST<Record<string, unknown>>("/voice/generate-avatar", { text, image_path }),

  // ─── Telegram ────────────────────────────────────────────────────────
  telegramTestPing:   (message: string)                                      => POST<Record<string, unknown>>("/telegram/test-ping", { message }),
  telegramBroadcast:  (payload: {
    symbol: string; action: string;
    entry_price: number; target_1: number; stop_loss: number; rationale: string;
  })                                                                         => POST<Record<string, unknown>>("/telegram/broadcast-alert", payload),

  // ─── Company Brain (LongCat 2.5) ─────────────────────────────────────
  getBrainStatus:    ()                                                      => GET<Record<string, unknown>>("/brain/status"),
  getBrainMemory:    (symbol?: string)                                       => GET<Record<string, unknown>>(`/brain/memory${symbol ? `?symbol=${encodeURIComponent(symbol)}` : ""}`),
  askBrain:          (question: string, symbol?: string, history?: Array<{ role: string; content: string }>) =>
    POST<Record<string, unknown>>("/brain/ask", { question, symbol, history }),
  refreshHouseView:  ()                                                      => POST<Record<string, unknown>>("/brain/house-view"),
  reflectBrain:      ()                                                      => POST<Record<string, unknown>>("/brain/reflect"),
  startAgentRun:     (symbol: string, research = true)                       => POST<{ run_id: string }>(`/agent-hub/runs/${encodeURIComponent(symbol)}?research=${research}`),
  getAgentRun:       (runId: string, since = 0)                              => GET<Record<string, any>>(`/agent-hub/runs/${encodeURIComponent(runId)}?since=${since}`),
  hermesChat:        (message: string, session_id = "dashboard")             => POST<{ run_id: string }>("/hermes/chat", { message, session_id }),
  hermesRun:         (runId: string, since = 0)                              => GET<Record<string, any>>(`/hermes/runs/${encodeURIComponent(runId)}?since=${since}`),
  hermesState:       ()                                                      => GET<Record<string, any>>("/hermes/state"),
  multibaggerScan:   (symbols?: string[], top_n = 3)                         => POST<Record<string, any>>("/multibagger/scan", { symbols, top_n }),
  multibaggerRun:    (id: string, since = 0)                                 => GET<Record<string, any>>(`/multibagger/runs/${id}?since=${since}`),
  multibaggerLatest: ()                                                      => GET<Record<string, any>>("/multibagger/latest"),
  multibaggerUniverse: ()                                                    => GET<Record<string, any>>("/multibagger/universe"),
  backtestRun:       ()                                                      => POST<Record<string, any>>("/backtest-agency/run"),
  backtestStatus:    ()                                                      => GET<Record<string, any>>("/backtest-agency/status"),
  backtestLatest:    ()                                                      => GET<Record<string, any>>("/backtest-agency/latest"),
  backtestReports:   ()                                                      => GET<string[]>("/backtest-agency/reports"),
  autopilot:         (on: boolean, watchlist?: string[])                     => POST<Record<string, any>>("/sentinel/autopilot", { on, watchlist }),
  getSentinel:       ()                                                      => GET<Record<string, any>>("/sentinel/status"),
  configureSentinel: (changes: Record<string, unknown>)                      => POST<Record<string, any>>("/sentinel/config", changes),
  runSentinelNow:    ()                                                      => POST<Record<string, any>>("/sentinel/run-now"),
  runAndPaperTrade:  (symbol: string)                                        => POST<Record<string, unknown>>(`/agent-hub/deliberations/${encodeURIComponent(symbol)}/execute`),

  // ─── Skills Registry ─────────────────────────────────────────────────
  listSkills:        ()                                                      => GET<Record<string, unknown>[]>("/skills"),
  getSkill:          (id: string)                                            => GET<Record<string, unknown>>(`/skills/${encodeURIComponent(id)}`),
};

export type { MarketStatusResponse, IndexQuote, Candle, MarketBreadth,
              FiiDiiActivity, SectorPerformance, MarketRegimeState, Quote };
