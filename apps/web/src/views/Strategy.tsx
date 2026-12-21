"use client";

import React, { useState } from "react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { curOf, money, num, pct, tone, useMarket } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Seg, Stat, Tag, useLoad } from "@/components/ui";

function rulesText(g: any): string {
  if (!g?.conditions?.length) return "—";
  return g.conditions.map((c: any) => `${c.feature} ${c.operator} ${c.threshold}`).join(` ${g.logical_operator || "AND"} `);
}

export default function StrategyView() {
  const { market } = useMarket();
  const [tab, setTab] = useState<"lab" | "compare">("lab");
  const tpl = useLoad(() => api.templates(), []);
  const [strategy, setStrategy] = useState<any>(null);
  const [symbol, setSymbol] = useState(market === "US" ? "AAPL.US" : "RELIANCE");
  const [idea, setIdea] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [bt, setBt] = useState<any>(null);
  const [asset, setAsset] = useState(market === "US" ? "AAPL.US" : "RELIANCE");
  const [board, setBoard] = useState<any>(null);

  const s = strategy || ((tpl.data as any[]) || [])[0];
  const c = curOf(symbol);
  const run = async (fn: () => Promise<void>) => { setBusy(true); setErr(null); try { await fn(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  const m = bt?.metrics || {};

  return (
    <div className="space-y-5">
      <PageHeader title="Strategy lab"
        lead="Write a rule-based strategy in plain English or start from a template, then test it on a year of real daily prices with costs. Compare runs every template on one stock and ranks them."
        actions={<Seg label="Mode" value={tab} onChange={setTab} options={[{ value: "lab", label: "Build and test" }, { value: "compare", label: "Compare templates" }]} />} />
      <ErrorNote error={err} />

      {tab === "lab" ? (
        <>
          <div className="grid gap-5 xl:grid-cols-[1fr_1fr]">
            <Panel title="Describe an idea">
              <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => setStrategy(await api.strategyFromPrompt(idea))); }}>
                <textarea className="field h-24" value={idea} onChange={(e) => setIdea(e.target.value)}
                  placeholder="Buy when RSI drops below 30 and price is above the 200-day average; 3% stop, 8% target" aria-label="Strategy idea" />
                <button className="btn-primary" disabled={busy || !idea.trim()}>Turn into rules</button>
              </form>
            </Panel>
            <Panel title="Or pick a template">
              {!tpl.data ? <Loading /> : (
                <select className="field" value={s?.strategy_id || ""} onChange={(e) => setStrategy(((tpl.data as any[]) || []).find((t) => t.strategy_id === e.target.value))} aria-label="Template">
                  {(tpl.data as any[]).map((t) => <option key={t.strategy_id} value={t.strategy_id}>{t.name}</option>)}
                </select>
              )}
              {s && <p className="mt-3 text-sm text-muted">{s.description}</p>}
            </Panel>
          </div>

          {s && (
            <Panel title={s.name} aside={s.category}>
              <dl className="grid gap-2 text-sm md:grid-cols-3">
                <div><dt className="text-muted">Entry</dt><dd>{rulesText(s.entry_rules)}</dd></div>
                <div><dt className="text-muted">Exit</dt><dd>{rulesText(s.exit_rules)}</dd></div>
                <div><dt className="text-muted">Risk</dt><dd>stop {s.risk_management?.stop_loss_pct}% · target {s.risk_management?.take_profit_pct}%</dd></div>
              </dl>
              <form className="mt-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => setBt(await api.backtest(s, symbol.toUpperCase(), market === "US" ? 100000 : 1000000))); }}>
                <input className="field w-56" value={symbol} onChange={(e) => setSymbol(e.target.value)} aria-label="Stock to test on" />
                <button className="btn-primary" disabled={busy}>{busy ? "Testing…" : "Backtest on one year"}</button>
              </form>
            </Panel>
          )}

          {bt && (
            <>
              <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-6">
                <Stat label="Return" value={pct(m.total_return_pct)} valueClass={tone(m.total_return_pct)} sub={`${bt.start_date?.slice(0, 10)} to ${bt.end_date?.slice(0, 10)}`} />
                <Stat label="Max drawdown" value={pct(m.max_drawdown_pct)} valueClass="text-loss" />
                <Stat label="Sharpe" value={num(m.sharpe_ratio)} />
                <Stat label="Trades" value={m.total_trades} sub={`${num(m.win_rate_pct, 1)}% won`} />
                <Stat label="Profit factor" value={num(m.profit_factor)} />
                <Stat label="Final equity" value={money(m.final_equity, c, 0)} />
              </section>
              <Panel title="Equity curve">
                <div className="h-[260px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={(bt.equity_curve || []).map((p: any) => ({ d: String(p.timestamp).slice(0, 10), e: p.equity }))}>
                      <CartesianGrid stroke="#E7EBEF" vertical={false} />
                      <XAxis dataKey="d" tick={{ fontSize: 11, fill: "#8B95A3" }} tickLine={false} axisLine={false} minTickGap={40} />
                      <YAxis domain={["auto", "auto"]} tick={{ fontSize: 11, fill: "#8B95A3" }} tickLine={false} axisLine={false} width={72} tickFormatter={(v) => Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 })} />
                      <Tooltip contentStyle={{ border: "1px solid #DCE1E7", borderRadius: 6, fontSize: 12 }} formatter={(v: any) => [money(v, c, 0), "Equity"]} />
                      <Area type="monotone" dataKey="e" stroke="#2547D0" strokeWidth={1.6} fill="#2547D0" fillOpacity={0.07} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              </Panel>
              <Panel title="Trades" pad={false}>
                {bt.trades?.length ? (
                  <div className="overflow-x-auto px-5 pb-3"><table className="tbl"><thead><tr><th>Entry</th><th>Exit</th><th className="num">Entry px</th><th className="num">Exit px</th><th>Reason</th><th className="num">P&L</th></tr></thead>
                    <tbody>{bt.trades.map((t: any, i: number) => (
                      <tr key={i}><td className="text-muted">{t.entry_time?.slice(0, 10)}</td><td className="text-muted">{t.exit_time?.slice(0, 10)}</td><td className="num">{num(t.entry_price)}</td><td className="num">{num(t.exit_price)}</td>
                        <td className="text-muted">{t.exit_reason?.replace("_", " ").toLowerCase()}</td><td className={`num ${tone(t.pnl_inr)}`}>{money(t.pnl_inr, c, 0)} ({pct(t.pnl_pct)})</td></tr>
                    ))}</tbody></table></div>
                ) : <div className="p-5"><Empty>The rules never triggered in this period.</Empty></div>}
              </Panel>
            </>
          )}
        </>
      ) : (
        <>
          <Panel title="Rank every template on one stock">
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); run(async () => setBoard(await api.tournament(asset.toUpperCase()))); }}>
              <input className="field w-56" value={asset} onChange={(e) => setAsset(e.target.value)} aria-label="Stock" />
              <button className="btn-primary" disabled={busy}>{busy ? "Running all templates…" : "Compare"}</button>
            </form>
          </Panel>
          {board && (
            <Panel title={`${board.total_competitors} strategies on ${board.evaluated_asset}`} pad={false}>
              <div className="overflow-x-auto px-5 pb-3"><table className="tbl"><thead><tr><th>Rank</th><th>Strategy</th><th className="num">Score</th><th className="num">Return</th><th className="num">Max DD</th><th className="num">Sharpe</th><th className="num">Trades</th><th className="num">Win rate</th></tr></thead>
                <tbody>{board.leaderboard.map((r: any) => (
                  <tr key={r.strategy_id}><td className="num">{r.rank}</td><td><span className="font-semibold">{r.name}</span> {r.badge && <Tag>{r.badge}</Tag>}</td><td className="num">{num(r.strategy_score, 1)}</td>
                    <td className={`num ${tone(r.metrics.total_return_pct)}`}>{pct(r.metrics.total_return_pct)}</td><td className="num text-loss">{pct(r.metrics.max_drawdown_pct)}</td>
                    <td className="num">{num(r.metrics.sharpe_ratio)}</td><td className="num">{r.metrics.total_trades}</td><td className="num">{num(r.metrics.win_rate_pct, 1)}%</td></tr>
                ))}</tbody></table></div>
            </Panel>
          )}
          {!board && !busy && <Panel><Empty>Pick a stock and compare.</Empty></Panel>}
        </>
      )}
    </div>
  );
}
