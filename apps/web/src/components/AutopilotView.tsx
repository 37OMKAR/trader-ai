"use client";

import React, { useEffect, useState } from "react";
import { Bot, Power, Play, Wallet, Activity, ClipboardCheck } from "lucide-react";
import { MarketAPI } from "@/lib/api";

const inr = (v: any) => (v === null || v === undefined ? "—" : `₹${Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`);
const pc = (v: any) => (v === null || v === undefined ? "—" : `${v}%`);
const tone = (v: any) => (Number(v) >= 0 ? "text-emerald-400" : "text-rose-400");
const t16 = (s?: string) => (s ? s.slice(0, 16).replace("T", " ") : "—");

export function AutopilotView() {
  const [s, setS] = useState<any>(null);
  const [fund, setFund] = useState<any>(null);
  const [audit, setAudit] = useState<any>(null);
  const [watch, setWatch] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    try {
      const st: any = await MarketAPI.getSentinel();
      setS(st);
      setWatch((w) => w || (st.config.watchlist || []).join(", "));
      setFund(await MarketAPI.getPaperAccountSummary());
      try { setAudit(await MarketAPI.backtestLatest()); } catch { /* none yet */ }
      setErr(null);
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, []);

  const on = !!(s?.config?.enabled && s?.config?.auto_paper_trade);
  const toggle = async () => {
    setBusy(true);
    try {
      await MarketAPI.autopilot(!on, watch.split(",").map((x) => x.trim()).filter(Boolean));
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
    setBusy(false);
  };
  const runNow = async () => { await MarketAPI.runSentinelNow(); load(); };
  const saveWatch = async () => {
    await MarketAPI.configureSentinel({ watchlist: watch.split(",").map((x) => x.trim()).filter(Boolean) });
    load();
  };

  const a = audit?.metrics?.all_directional_calls;

  return (
    <div className="space-y-5 font-mono text-xs">
      <div className="terminal-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Bot className={`w-8 h-8 ${on ? "text-emerald-400 animate-pulse" : "text-[#64748b]"}`} />
          <div>
            <h2 className="text-base font-bold text-white">AUTONOMOUS PAPER FUND — AUTOPILOT {on ? "ON" : "OFF"}</h2>
            <div className="text-[#64748b] max-w-3xl">
              Hermes runs the full committee on the watchlist every {s?.config?.interval_minutes ?? "—"} min in market hours, books
              approved BUYs in the paper account, exits on stop, target or after {s?.config?.max_holding_days ?? 20} days, sets the
              house view each morning, learns from past calls, and the independent Backtest Agency audits everything after the close.
              Simulated money only.
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          <button onClick={toggle} disabled={busy || !s}
            className={`flex items-center gap-1.5 px-4 py-2 rounded font-bold text-white disabled:opacity-50 ${on ? "bg-rose-600 hover:bg-rose-500" : "bg-emerald-600 hover:bg-emerald-500"}`}>
            <Power className="w-4 h-4" />{on ? "Stop autopilot" : "Start autopilot"}
          </button>
          <button onClick={runNow} disabled={!s || s.activity !== "idle"}
            className="flex items-center gap-1.5 px-3 py-2 rounded bg-[#151b2c] border border-emerald-500/40 text-emerald-300 disabled:opacity-50">
            <Play className="w-4 h-4" />Run a cycle now
          </button>
        </div>
      </div>

      {err && <div className="terminal-card p-3 text-rose-300">{err}</div>}

      <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
        {[
          ["Fund value", inr(fund?.total_portfolio_value), tone(fund?.total_pnl)],
          ["Total P&L", `${inr(fund?.total_pnl)} (${pc(fund?.total_pnl_pct)})`, tone(fund?.total_pnl)],
          ["Realized", inr(fund?.realized_pnl), tone(fund?.realized_pnl)],
          ["Cash", inr(fund?.cash_balance), "text-white"],
          ["Market", s ? `${s.market_session}` : "—", s?.market_open ? "text-emerald-400" : "text-amber-300"],
          ["Brain is", s ? (s.activity === "idle" ? `idle · next ${t16(s.next_cycle_at).slice(11)}` : s.activity) : "—", "text-cyan-300"],
        ].map(([k, v, c]) => (
          <div key={k} className="terminal-card p-3"><div className="text-[#64748b]">{k}</div><div className={`text-sm font-bold mt-1 ${c}`}>{v}</div></div>
        ))}
      </div>

      {s?.token_budget && (() => {
        const b = s.token_budget; const m = (n: number) => `${(n / 1e6).toFixed(2)}M`;
        const pct = Math.min(100, (b.used / b.budget) * 100), dpct = b.daily_limit ? Math.min(100, (b.today / b.daily_limit) * 100) : 0;
        return (
          <div className="terminal-card p-3 space-y-2">
            <div className="flex flex-wrap gap-x-6 gap-y-1 text-[#cbd5e1]">
              <span className="text-white font-bold">LONGCAT TOKEN BUDGET</span>
              <span>Used {m(b.used)} of {m(b.budget)} ({b.used_pct}%)</span>
              <span className="text-emerald-400">Left {m(b.remaining)}</span>
              <span>Today {m(b.today)}{b.daily_limit ? ` / ${m(b.daily_limit)} cap` : ""}</span>
              <span>≈ {b.tokens_per_committee ? `${Math.round(b.tokens_per_committee / 1000)}k per committee · ${b.committees_left} committees left` : "cost per committee after the first run"}</span>
              <span>{b.days_left_at_current_rate ? `≈ ${b.days_left_at_current_rate} days at current pace` : ""}</span>
            </div>
            <div className="h-1.5 bg-[#1e293b] rounded"><div className="h-1.5 rounded bg-violet-500" style={{ width: `${pct}%` }} /></div>
            {b.daily_limit > 0 && <div className="h-1 bg-[#1e293b] rounded"><div className={`h-1 rounded ${dpct > 90 ? "bg-rose-500" : "bg-cyan-500"}`} style={{ width: `${dpct}%` }} /></div>}
          </div>
        );
      })()}

      <div className="terminal-card p-3 flex flex-wrap items-center gap-2">
        <span className="text-[#94a3b8]">Watchlist (max 10):</span>
        <input value={watch} onChange={(e) => setWatch(e.target.value)} className="flex-1 min-w-[260px] bg-[#0b1020] border border-[#1e293b] rounded px-2 py-1 text-white" />
        <button onClick={saveWatch} className="px-3 py-1 rounded bg-[#151b2c] border border-cyan-500/40 text-cyan-300">Save</button>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <div className="terminal-card p-4">
          <div className="flex items-center gap-2 text-white font-bold mb-2"><Wallet className="w-4 h-4" />OPEN PAPER POSITIONS</div>
          {!fund?.positions?.length ? <div className="text-[#64748b]">No open positions. The fund only buys when the committee and risk limits approve.</div> : (
            <table className="w-full"><thead><tr className="text-[#64748b] text-left"><th>Symbol</th><th>Qty</th><th>Avg</th><th>LTP</th><th>Stop</th><th>Target</th><th>P&L</th></tr></thead>
              <tbody>{fund.positions.map((p: any) => (
                <tr key={p.symbol} className="border-t border-[#1e293b] text-[#cbd5e1]"><td className="py-1 text-white">{p.symbol}</td><td>{p.quantity}</td><td>{p.average_price}</td>
                  <td>{p.current_price}</td><td>{p.stop_loss}</td><td>{p.target}</td>
                  <td className={tone(p.unrealized_pnl)}>{inr(p.unrealized_pnl)} ({p.unrealized_pnl_pct}%)</td></tr>
              ))}</tbody></table>
          )}
          <div className="text-white font-bold mt-4 mb-2">TRADE LOG</div>
          {!fund?.trade_history?.length ? <div className="text-[#64748b]">No paper orders yet.</div> : (
            <div className="max-h-72 overflow-y-auto"><table className="w-full"><thead><tr className="text-[#64748b] text-left"><th>Time</th><th>Side</th><th>Symbol</th><th>Qty</th><th>Price</th><th>P&L</th><th>Why</th></tr></thead>
              <tbody>{fund.trade_history.map((o: any) => (
                <tr key={o.order_id} className="border-t border-[#1e293b] text-[#cbd5e1]"><td className="py-1">{t16(o.timestamp)}</td>
                  <td className={o.action === "BUY" ? "text-emerald-400" : "text-rose-400"}>{o.action}</td><td>{o.symbol}</td><td>{o.quantity}</td><td>{o.price}</td>
                  <td className={o.pnl == null ? "" : tone(o.pnl)}>{o.pnl == null ? "" : inr(o.pnl)}</td>
                  <td className="text-[#94a3b8]">{o.source ? `[${o.source}] ` : ""}{o.reason || ""}</td></tr>
              ))}</tbody></table></div>
          )}
        </div>

        <div className="terminal-card p-4">
          <div className="flex items-center gap-2 text-white font-bold mb-2"><Activity className="w-4 h-4" />LIVE BRAIN FEED</div>
          <div className="max-h-[480px] overflow-y-auto space-y-1">
            {(s?.log || []).slice().reverse().slice(0, 80).map((l: any, i: number) => (
              <div key={i} className={`border-l-2 pl-2 ${l.kind === "error" ? "border-rose-500 text-rose-300" : l.kind === "thinking" ? "border-[#334155] text-[#64748b]" : "border-cyan-500 text-[#cbd5e1]"}`}>
                <span className="text-[#64748b]">{t16(l.time).slice(11)} </span><span className="text-cyan-300">{l.agent}</span>
                {l.symbol ? <span className="text-amber-300"> [{l.symbol}]</span> : null}: {String(l.message || "").slice(0, 400)}
              </div>
            ))}
            {!s?.log?.length && <div className="text-[#64748b]">Nothing yet. Start the autopilot or run a cycle.</div>}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <div className="terminal-card p-4">
          <div className="text-white font-bold mb-2">COMMITTEE DECISIONS</div>
          {!s?.runs?.length ? <div className="text-[#64748b]">No cycles yet.</div> : (
            <table className="w-full"><thead><tr className="text-[#64748b] text-left"><th>Time</th><th>Symbol</th><th>Call</th><th>Entry</th><th>Stop</th><th>Target</th><th>PM</th><th>Paper</th></tr></thead>
              <tbody>{s.runs.map((r: any) => (
                <tr key={r.decision_id} className="border-t border-[#1e293b] text-[#cbd5e1]" title={r.memo}><td className="py-1">{t16(r.started_at)}</td><td className="text-white">{r.symbol}</td>
                  <td>{r.action}</td><td>{r.entry_price}</td><td>{r.stop_loss ?? "—"}</td><td>{r.target_1 ?? "—"}</td><td>{r.pm_decision}</td><td>{r.paper ?? "—"}</td></tr>
              ))}</tbody></table>
          )}
        </div>
        <div className="terminal-card p-4">
          <div className="flex items-center gap-2 text-white font-bold mb-2"><ClipboardCheck className="w-4 h-4" />INDEPENDENT AUDIT (latest)</div>
          {!audit ? <div className="text-[#64748b]">No audit yet. It runs after each close, or open Backtest Agency and press Run audit now.</div> : (
            <div className="space-y-1 text-[#cbd5e1]">
              <div>{t16(audit.generated_at)} · graded {audit.counts.graded} of {audit.counts.calls_recorded} calls</div>
              <div>Win rate {pc(a?.win_rate_pct)} · avg net {pc(a?.avg_net_return_pct)} · alpha vs NIFTY {pc(a?.avg_alpha_vs_nifty_pct)} · profit factor {a?.profit_factor ?? "—"}</div>
              <div className="text-[#94a3b8] whitespace-pre-wrap max-h-48 overflow-y-auto mt-2">{String(audit.auditor_opinion || "").slice(0, 1500)}</div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
