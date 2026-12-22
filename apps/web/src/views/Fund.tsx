"use client";

import React, { useState } from "react";
import { api, Market } from "@/lib/api";
import { curOf, display, money, num, pct, tone, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, Toggle, Transcript, useLoad, verdictTone } from "@/components/ui";

const PRESETS = {
  IN: "RELIANCE, HDFCBANK, ICICIBANK, INFY, TCS",
  US: "AAPL.US, NVDA.US, MSFT.US, AMZN.US, JPM.US",
};

function Account({ market }: { market: Market }) {
  const a = useLoad(() => api.paper(market), [market], 15000);
  const x = a.data as any;
  const c = market === "US" ? "$" : "₹";
  return (
    <Panel title={market === "IN" ? "India paper account (₹)" : "US paper account ($)"}
      aside={x ? `${x.open_positions_count} open · fees ${money(x.total_fees_paid, c, 0)}` : null}>
      {a.error ? <ErrorNote error={a.error} onRetry={a.reload} /> : !x ? <Loading /> : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Stat label="Portfolio value" value={money(x.total_portfolio_value, c, 0)} sub={`started at ${money(x.initial_capital, c, 0)}`} />
            <Stat label="Total P&L" value={money(x.total_pnl, c, 0)} sub={pct(x.total_pnl_pct)} valueClass={tone(x.total_pnl)} />
            <Stat label="Unrealised" value={money(x.unrealized_pnl, c, 0)} valueClass={tone(x.unrealized_pnl)} />
            <Stat label="Cash" value={money(x.cash_balance, c, 0)} />
          </div>
          {!x.valuation_complete && <p className="hint text-caution">No live price for {x.stale_price_symbols.join(", ")}; valued at cost.</p>}
          {x.positions.length ? (
            <table className="tbl">
              <thead><tr><th>Holding</th><th className="num">Qty</th><th className="num">Avg</th><th className="num">Live</th><th className="num">P&L</th><th className="num">Stop / target</th></tr></thead>
              <tbody>
                {x.positions.map((p: any) => (
                  <tr key={p.symbol}>
                    <td className="font-semibold">{display(p.symbol)}</td>
                    <td className="num">{p.quantity}</td>
                    <td className="num">{num(p.average_price)}</td>
                    <td className="num">{num(p.current_price)}</td>
                    <td className={`num ${tone(p.unrealized_pnl)}`}>{money(p.unrealized_pnl, c, 0)} <span className="text-xs">{pct(p.unrealized_pnl_pct)}</span></td>
                    <td className="num text-muted">{num(p.stop_loss)} / {num(p.target)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <Empty>No open positions yet. The fund buys only when the committee says BUY and the portfolio manager approves.</Empty>}
        </div>
      )}
    </Panel>
  );
}

const BUCKET: Record<string, string> = { large: "Large caps", mid: "Mid caps", small: "Small caps" };

function ScanPanel({ market }: { market: Market }) {
  const r = useLoad(() => api.scan(market), [market], 60000);
  const [busy, setBusy] = useState(false);
  const x = r.data as any;
  const missing = (r.error as any)?.status === 404;
  const c = market === "US" ? "$" : "₹";
  const run = async () => { setBusy(true); try { r.setData(await api.scanNow(market)); } catch (e) { /* shown below */ } finally { setBusy(false); } };
  return (
    <Panel title={market === "IN" ? "India scan: NIFTY 100, Midcap 150, Smallcap 250" : "US scan: S&P 500, 400, 600"}
      aside={x ? `${when(x.scanned_at)} · ${x.seconds}s` : null}>
      {missing ? (
        <Empty action={<button className="btn-quiet" disabled={busy} onClick={run}>{busy ? "Screening…" : "Screen now (no tokens)"}</button>}>
          No scan yet. It runs at the start of each whole-market cycle while this exchange is open.
        </Empty>
      ) : r.error ? <ErrorNote error={r.error} onRetry={r.reload} /> : !x ? <Loading /> : (
        <div className="space-y-4">
          <div className="grid grid-cols-4 gap-3">
            <Stat label="Screened" value={x.funnel.universe} />
            <Stat label="Liquid" value={x.funnel.universe - x.funnel.no_data - x.funnel.illiquid_or_short} />
            <Stat label="In uptrend" value={x.funnel.candidates} />
            <Stat label="No data" value={x.funnel.no_data} valueClass={x.funnel.no_data ? "text-caution" : ""} />
          </div>
          <div className="grid gap-4 md:grid-cols-3">
            {(["large", "mid", "small"] as const).map((b) => (
              <div key={b}>
                <div className="mb-1 text-sm font-semibold">{BUCKET[b]}</div>
                <ol className="space-y-1 text-sm">
                  {(x.top[b] || []).slice(0, 6).map((row: any) => (
                    <li key={row.symbol} className="flex items-baseline justify-between gap-2" title={`${row.name} · ${c}${num(row.price)}`}>
                      <span className="truncate">{display(row.symbol)}</span>
                      <span className="num text-xs text-muted">{row.score} · <span className={tone(row.mom_12_1)}>{pct(row.mom_12_1 * 100, 0)}</span></span>
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
          <p className="hint">Score is a 0–100 rank inside each size bucket: 40% 12-1 month momentum, 25% 3-month return against the benchmark, 20% closeness to the 52-week high, 15% volume surge. Only stocks above their 50-day average qualify. It decides what the committee looks at, not what the fund buys.</p>
        </div>
      )}
    </Panel>
  );
}

export default function FundView() {
  const s = useLoad(() => api.sentinel(), [], 5000);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [wl, setWl] = useState<string | null>(null);
  const x = s.data as any;
  const cfg = x?.config;
  const watch = wl ?? (cfg ? cfg.watchlist.join(", ") : "");

  const act = async (fn: () => Promise<any>) => {
    setBusy(true); setErr(null);
    try { await fn(); await s.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  const list = () => watch.split(/[,\s]+/).map((t: string) => t.trim().toUpperCase()).filter(Boolean);
  const tb = x?.token_budget;

  return (
    <div className="space-y-5">
      <PageHeader title="Command center"
        lead="Each cycle the scanner screens every large, mid and small-cap stock, the 14-agent committee reviews the best candidates, and the fund places paper orders when the portfolio manager approves. It closes positions at their stop, target or time limit. India and US stocks each trade only while their own exchange is open."
        actions={cfg && (cfg.enabled
          ? <button className="btn-danger" disabled={busy} onClick={() => act(() => api.autopilot(false))}>Stop autopilot</button>
          : <button className="btn-primary" disabled={busy} onClick={() => act(() => api.autopilot(true, cfg.universe_mode === "watchlist" ? { watchlist: list(), universe_mode: "watchlist" } : { universe_mode: "scan" }))}>Start autopilot</button>)} />

      <ErrorNote error={err || s.error} onRetry={s.reload} />

      {x && (
        <section className="panel grid gap-5 p-5 md:grid-cols-[1.2fr_1fr_1fr_1fr]">
          <div>
            <div className="text-xs text-muted">Autopilot</div>
            <div className="mt-1 flex items-center gap-2 text-lg font-semibold">
              <span className={`inline-block h-2.5 w-2.5 rounded-full ${cfg.enabled ? (x.activity === "idle" ? "bg-gain" : "animate-pulse bg-lapis") : "bg-faint"}`} />
              {cfg.enabled ? (x.activity === "idle" ? "On, waiting for next cycle" : `Working: ${x.activity}`) : "Off"}
            </div>
            <div className="mt-1 text-xs text-muted">{x.market_session}{x.market_open ? "" : " (NSE closed)"}</div>
          </div>
          <Stat label="Last cycle" value={when(x.last_cycle_at).slice(11) || "—"} sub={when(x.last_cycle_at).slice(0, 10)} />
          <Stat label="Next cycle" value={x.next_cycle_at ? when(x.next_cycle_at).slice(11) : "on start"} sub={cfg.interval_minutes ? `every ${cfg.interval_minutes} min in market hours` : "non-stop in market hours"} />
          <Stat label="LongCat tokens today" value={tb ? `${(tb.today / 1000).toFixed(0)}k` : "—"}
            sub={tb ? `of ${(tb.daily_limit / 1e6).toFixed(1)}M daily · ${(tb.remaining / 1e6).toFixed(1)}M left in total` : ""} />
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <Account market="IN" />
        <Account market="US" />
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_380px]">
        <Panel title="Desk transcript" aside="Live, newest first" pad={false}>
          <div className="max-h-[560px] overflow-y-auto px-5">
            {!x ? <Loading /> : x.log.length ? <Transcript lines={x.log} newestFirst /> : <Empty>Nothing yet. Start the autopilot or run a cycle.</Empty>}
          </div>
        </Panel>

        <Panel title="Settings">
          {!cfg ? <Loading /> : (
            <div className="space-y-4">
              <div className="text-sm">
                What the committee reviews
                <div className="mt-1.5 grid gap-1.5">
                  {[["scan", "Whole market", "Scanner picks the best large, mid and small caps each cycle"],
                    ["watchlist", "My watchlist", "The same fixed list every cycle"]].map(([v, l, h]) => (
                    <label key={v} className="flex cursor-pointer items-start gap-2.5">
                      <input type="radio" name="mode" className="mt-1 accent-[#2547D0]" checked={(cfg.universe_mode || "watchlist") === v}
                        onChange={() => act(() => api.sentinelConfig({ universe_mode: v }))} />
                      <span>{l}<span className="block text-xs text-muted">{h}</span></span>
                    </label>
                  ))}
                </div>
              </div>
              {cfg.universe_mode === "scan" ? (
                <label className="block text-sm">
                  Candidates per size bucket, per market
                  <select className="field mt-1" value={cfg.scan_per_bucket || 1}
                    onChange={(e) => act(() => api.sentinelConfig({ scan_per_bucket: Number(e.target.value) }))}>
                    {[1, 2, 3].map((n) => <option key={n} value={n}>{n} large + {n} mid + {n} small ({n * 3} committees, about {n * 100}k tokens)</option>)}
                  </select>
                </label>
              ) : (<>
              <label className="block text-sm">
                Watchlist <span className="text-xs text-muted">(up to 10; US tickers end in .US)</span>
                <textarea className="field mt-1 h-20" value={watch} onChange={(e) => setWl(e.target.value)} />
              </label>
              <div className="flex flex-wrap gap-2 text-xs">
                <button className="btn-quiet" onClick={() => setWl(PRESETS.IN)}>India large caps</button>
                <button className="btn-quiet" onClick={() => setWl(PRESETS.US)}>US large caps</button>
                <button className="btn-quiet" onClick={() => setWl(`${PRESETS.IN}, ${PRESETS.US}`)}>Both</button>
              </div>
              </>)}
              <label className="block text-sm">
                Committee cycle every
                <select className="field mt-1" value={cfg.interval_minutes}
                  onChange={(e) => act(() => api.sentinelConfig({ interval_minutes: Number(e.target.value) }))}>
                  {[0, 15, 30, 45, 60, 120].map((m) => <option key={m} value={m}>{m ? `${m} minutes` : "Non-stop (back to back)"}</option>)}
                </select>
              </label>
              <Toggle checked={cfg.auto_paper_trade} label="Place paper orders on approval"
                onChange={(v) => act(() => api.sentinelConfig({ auto_paper_trade: v }))} />
              <Toggle checked={cfg.web_research} label="Add web research to each run" hint="Slower, uses more tokens"
                onChange={(v) => act(() => api.sentinelConfig({ web_research: v }))} />
              <Toggle checked={cfg.telegram_alerts} label="Telegram alert on each approved trade"
                onChange={(v) => act(() => api.sentinelConfig({ telegram_alerts: v }))} />
              <div className="flex flex-wrap gap-2 pt-1">
                {cfg.universe_mode !== "scan" && <button className="btn-quiet" disabled={busy || wl === null} onClick={() => act(async () => { await api.sentinelConfig({ watchlist: list() }); setWl(null); })}>Save watchlist</button>}
                <button className="btn-quiet" disabled={busy} onClick={() => act(() => api.sentinelRunNow())}>Run a cycle now</button>
              </div>
              <p className="hint">Positions are checked against their stop and target every minute until the closing bell, whatever the cycle length.</p>
            </div>
          )}
        </Panel>
      </div>

      <div className="grid gap-5 xl:grid-cols-2">
        <ScanPanel market="IN" />
        <ScanPanel market="US" />
      </div>

      <Panel title="Committee decisions" aside="Latest 30" pad={false}>
        {!x ? <div className="p-5"><Loading /></div> : x.runs.length ? (
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl">
              <thead><tr><th>Time</th><th>Stock</th><th>Call</th><th className="num">Entry</th><th className="num">Stop</th><th className="num">Target</th><th className="num">Conf.</th><th>Manager</th><th>Order</th></tr></thead>
              <tbody>
                {x.runs.slice(0, 30).map((r: any) => (
                  <tr key={r.decision_id} title={r.memo}>
                    <td className="text-muted">{when(r.started_at)}</td>
                    <td className="font-semibold">{display(r.symbol)}</td>
                    <td><Tag t={verdictTone(r.action)}>{r.action}</Tag></td>
                    <td className="num">{money(r.entry_price, curOf(r.symbol))}</td>
                    <td className="num text-muted">{num(r.stop_loss)}</td>
                    <td className="num text-muted">{num(r.target_1)}</td>
                    <td className="num">{r.confidence != null ? `${Math.round(r.confidence * 100)}%` : "—"}</td>
                    <td><Tag t={verdictTone(r.pm_decision)}>{r.pm_decision}</Tag></td>
                    <td className="text-muted">{r.paper || "none"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="p-5"><Empty>No decisions yet. The first finishes a few minutes after a cycle starts.</Empty></div>}
      </Panel>
    </div>
  );
}
