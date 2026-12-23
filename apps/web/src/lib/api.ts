/**
 * Trader Pro — REST client. Same-origin `/api/v1` is proxied by Next.js to FastAPI (next.config.ts).
 * Every market-aware call takes `market` ("IN" | "US").
 */

export type Market = "IN" | "US";
export type J = Record<string, any>;

const BASE = (typeof process !== "undefined" && process.env.NEXT_PUBLIC_API_URL) || "";
// Set NEXT_PUBLIC_MARKET_AI_API_KEY (apps/web/.env.local) to the same value as MARKET_AI_API_KEY to switch on key protection.
const KEY = (typeof process !== "undefined" && process.env.NEXT_PUBLIC_MARKET_AI_API_KEY) || "";

export class ApiError extends Error {
  constructor(public status: number, public detail: string, public path: string) {
    super(detail || `HTTP ${status}`);
  }
}

async function req<T = any>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}/api/v1${path}`, {
    cache: "no-store",
    ...init,
    headers: { "Content-Type": "application/json", ...(KEY ? { "X-API-Key": KEY } : {}), ...((init?.headers as J) || {}) },
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    let detail = text;
    try { const j = JSON.parse(text); detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j); } catch { /* plain text */ }
    throw new ApiError(res.status, detail.slice(0, 400), path);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}
const get = <T = any>(p: string) => req<T>(p);
const post = <T = any>(p: string, body?: unknown) => req<T>(p, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
const del = <T = any>(p: string) => req<T>(p, { method: "DELETE" });
const q = encodeURIComponent;

export const api = {
  // markets
  status: (m: Market) => get(`/market/status?market=${m}`),
  indices: (m: Market) => get<J[]>(`/market/indices?market=${m}`),
  history: (symbol: string, limit = 260) => get<J[]>(`/market/indices/${q(symbol)}/history?timeframe=1D&limit=${limit}`),
  stocks: (m: Market) => get<J[]>(`/market/stocks?market=${m}&limit=40`),
  breadth: (m: Market) => get(`/market/breadth?market=${m}`),
  sectors: (m: Market) => get<J[]>(`/market/sectors?market=${m}`),
  regime: (m: Market) => get(`/market/regime?market=${m}`),
  flows: () => get(`/market/fii-dii`),
  details: (symbol: string) => get(`/market/stocks/${q(symbol)}/details`),
  signals: (symbols: string[], horizon: string) => get<J[]>(`/market/predictions-batch?symbols=${q(symbols.join(","))}&horizon=${horizon}`),
  modelCard: (m: Market, horizon: string) => get(`/market/model-card?market=${m}&horizon=${horizon}`),
  // options (India)
  fnoUniverse: () => get<J[]>(`/derivatives/fno-universe`),
  chain: (symbol: string, strikes = 21) => get(`/derivatives/option-chain/${q(symbol)}?strikes=${strikes}`),
  // fund / autopilot
  sentinel: () => get(`/sentinel/status`),
  sentinelConfig: (c: J) => post(`/sentinel/config`, c),
  sentinelRunNow: () => post(`/sentinel/run-now`),
  autopilot: (on: boolean, opts: J = {}) => post(`/sentinel/autopilot`, { on, ...opts }),
  scan: (m: Market, full = false) => get(`/sentinel/scan?market=${m}&full=${full}`),
  scanNow: (m: Market, full = false) => post(`/sentinel/scan?market=${m}&full=${full}`),
  webCheck: () => get(`/research/web-search`),
  dayDesk: () => get(`/sentinel/daytrading`),
  scalping: () => get(`/sentinel/scalping`),
  liveMarket: () => get(`/live/market`),
  liveFutures: () => get(`/live/futures`),
  liveCommodities: () => get(`/live/commodities`),
  commodityLab: () => get(`/sentinel/commodities/lab`),
  commodityDesk: () => get(`/sentinel/commodities/desk`),
  upstox: () => get(`/sentinel/upstox`),
  dayLab: (m: Market) => get(`/sentinel/daytrading/lab?market=${m}`),
  floor: () => get(`/sentinel/floor`),
  brains: () => get(`/brains`),
  reports: () => get<J[]>(`/sentinel/reports`),
  golive: () => get(`/sentinel/golive`),
  company: () => get(`/sentinel/company`),
  morningNow: (m: Market) => post(`/sentinel/morning?market=${m}`),
  transcripts: () => get(`/sentinel/transcripts`),
  reportNow: (m: Market) => post(`/sentinel/reports?market=${m}`),
  setBrain: (agent: string, tier: string) => post(`/brains`, { agent, tier }),
  chartReader: (on: boolean) => post(`/brains/chart-reader`, { on }),
  journal: (m: Market) => get(`/sentinel/journal?market=${m}`),
  committeeCase: (id: string) => get(`/sentinel/case/${q(id)}`),
  connections: () => get<J[]>(`/connections`),
  saveConnection: (name: string, value: string) => post(`/connections`, { name, value }),
  paper: (m: Market) => get(`/paper/account/summary?market=${m}`),
  order: (o: J) => post(`/paper/orders/place`, o),
  resetPaper: (m: Market, initial_balance: number) => post(`/paper/account/reset?market=${m}`, { initial_balance }),
  risk: () => post(`/risk/portfolio-analysis`, {}),
  alerts: () => get<J[]>(`/alerts/rules`),
  alertHistory: () => get<J[]>(`/alerts/history`),
  addAlert: (r: J) => post(`/alerts/rules`, r),
  deleteAlert: (id: string) => del(`/alerts/rules/${q(id)}`),
  // agents
  hermesChat: (message: string) => post<{ run_id: string }>(`/hermes/chat`, { message, session_id: "dashboard" }),
  hermesRun: (id: string, since = 0) => get(`/hermes/runs/${q(id)}?since=${since}`),
  hermesState: () => get(`/hermes/state`),
  brain: () => get(`/brain/status`),
  memory: () => get(`/brain/memory`),
  houseView: () => post(`/brain/house-view`),
  reflect: () => post(`/brain/reflect`),
  committeeStart: (symbol: string) => post<{ run_id: string }>(`/agent-hub/runs/${q(symbol)}?research=false`),
  committeeRun: (id: string, since = 0) => get(`/agent-hub/runs/${q(id)}?since=${since}`),
  committeeRuns: () => get<J[]>(`/agent-hub/runs`),
  research: (symbol: string) => get(`/research/deep-dive/${q(symbol)}`),
  // multibagger + audit
  mbScan: (market: Market, top_n: number, symbols?: string[]) => post(`/multibagger/scan`, { market, top_n, symbols }),
  mbRun: (id: string, since = 0) => get(`/multibagger/runs/${q(id)}?since=${since}`),
  mbLatest: () => get(`/multibagger/latest`),
  mbUniverse: () => get(`/multibagger/universe`),
  auditRun: () => post(`/backtest-agency/run`),
  auditStatus: () => get(`/backtest-agency/status`),
  auditLatest: () => get(`/backtest-agency/latest`),
  auditReports: () => get<string[]>(`/backtest-agency/reports`),
  // strategy lab
  templates: () => get<J[]>(`/strategies/templates`),
  strategyFromPrompt: (prompt: string) => post(`/strategies/generate-from-prompt`, { prompt }),
  backtest: (strategy: J, symbol: string, capital: number) => post(`/strategies/backtest`, { strategy, symbol, capital }),
  tournament: (asset: string) => get(`/tournaments/leaderboard?asset=${q(asset)}`),
  // settings
  health: () => get(`/healthz`),
  telegram: () => get(`/telegram/status`),
  telegramPing: (message: string) => post(`/telegram/test-ping`, { message }),
};
