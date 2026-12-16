"use client";

import React, { useEffect, useState } from "react";
import { ClipboardCheck, Play, Download, AlertTriangle } from "lucide-react";
import { MarketAPI } from "@/lib/api";

const fmt = (v: any) => (v === null || v === undefined ? "—" : v);

export function BacktestAgencyView() {
  const [report, setReport] = useState<any>(null);
  const [status, setStatus] = useState<any>(null);
  const [reports, setReports] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const s: any = await MarketAPI.backtestStatus();
      setStatus(s);
      setReports((await MarketAPI.backtestReports()) as string[]);
      if (!s.running) {
        try { setReport(await MarketAPI.backtestLatest()); } catch { /* none yet */ }
      }
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const run = async () => {
    setError(null);
    try { await MarketAPI.backtestRun(); load(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  const m = report?.metrics;
  const rows: [string, string][] = [
    ["Trades", "trades"], ["Win rate %", "win_rate_pct"], ["Avg net return %", "avg_net_return_pct"],
    ["Total net return %", "total_net_return_pct"], ["Avg alpha vs NIFTY %", "avg_alpha_vs_nifty_pct"],
    ["Profit factor", "profit_factor"], ["Avg R multiple", "avg_r_multiple"], ["Per-trade Sharpe", "per_trade_sharpe"],
  ];

  return (
    <div className="space-y-5 font-mono text-xs">
      <div className="terminal-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <ClipboardCheck className="w-5 h-5 text-amber-400" />
            <h2 className="text-base font-bold text-white">INDEPENDENT BACKTEST AGENCY</h2>
          </div>
          <div className="text-[#64748b] mt-0.5 max-w-3xl">
            Grades every call the firm made against real prices after the call: no look-ahead, conservative fills, costs deducted,
            alpha vs NIFTY 50, and a hit rate for every agent. Reads only the recorded calls, never the agents' reasoning.
            Runs automatically after each market close while Sentinel is on.
          </div>
        </div>
        <div className="flex gap-2">
          <button onClick={run} disabled={status?.running}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-white font-bold disabled:opacity-50">
            <Play className="w-4 h-4" />{status?.running ? "Auditing…" : "Run audit now"}
          </button>
          {reports[0] && (
            <a href={`/api/v1/backtest-agency/reports/${reports[0]}`} download={reports[0]}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#151b2c] border border-amber-500/40 text-amber-300">
              <Download className="w-4 h-4" />Download report (.md)
            </a>
          )}
        </div>
      </div>

      {(error || status?.error) && (
        <div className="terminal-card p-3 border-rose-500/40 text-rose-300 flex gap-2"><AlertTriangle className="w-4 h-4" />{error || status?.error}</div>
      )}

      {!report && !status?.running && <div className="terminal-card p-8 text-center text-[#94a3b8]">No report yet. Press <span className="text-amber-300">Run audit now</span>.</div>}

      {report && (
        <>
          <div className="text-[#64748b]">
            Report {report.generated_at?.slice(0, 16).replace("T", " ")} IST · calls {report.counts.calls_recorded} · graded {report.counts.graded} ·
            open {report.counts.open} · pending {report.counts.pending} · HOLD {report.counts.hold}
          </div>
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="terminal-card p-4">
              <div className="text-white font-bold mb-2">RESULTS (graded BUY/SELL calls, after {report.method.round_trip_cost_pct}% costs)</div>
              <table className="w-full">
                <thead><tr className="text-[#64748b] text-left"><th>Metric</th><th>All calls</th><th>PM-approved</th></tr></thead>
                <tbody>{rows.map(([label, k]) => (
                  <tr key={k} className="border-t border-[#1e293b]"><td className="py-1 text-[#94a3b8]">{label}</td>
                    <td className="text-white">{fmt(m.all_directional_calls[k])}</td><td className="text-white">{fmt(m.pm_approved_only[k])}</td></tr>
                ))}</tbody>
              </table>
              <div className="mt-2 text-[#94a3b8]">HOLD calls graded {m.hold_calls.graded} · correct {fmt(m.hold_calls.correct_pct)}%</div>
            </div>
            <div className="terminal-card p-4">
              <div className="text-white font-bold mb-2">AGENT SCORECARD (direction hit rate)</div>
              <table className="w-full">
                <thead><tr className="text-[#64748b] text-left"><th>Agent</th><th>5-day</th><th>20-day</th></tr></thead>
                <tbody>{Object.entries(report.agent_scorecard).map(([a, s]: any) => (
                  <tr key={a} className="border-t border-[#1e293b]"><td className="py-1 text-[#94a3b8]">{a}</td>
                    <td className="text-white">{fmt(s["5d"].hit_rate_pct)}% <span className="text-[#64748b]">({s["5d"].graded})</span></td>
                    <td className="text-white">{fmt(s["20d"].hit_rate_pct)}% <span className="text-[#64748b]">({s["20d"].graded})</span></td></tr>
                ))}</tbody>
              </table>
              {report.ml_predictions && !report.ml_predictions.unavailable && (
                <div className="mt-3 text-[#94a3b8]">ML model: {Object.entries(report.ml_predictions).map(([h, s]: any) => `${h} ${fmt(s.hit_rate_pct)}% (${s.graded})`).join(" · ")}</div>
              )}
            </div>
          </div>
          {report.multibagger_picks?.picks?.length > 0 && (
            <div className="terminal-card p-4 overflow-x-auto">
              <div className="text-white font-bold mb-2">MULTIBAGGER AGENCY PICKS — tracked since the pick</div>
              <table className="w-full"><thead><tr className="text-[#64748b] text-left"><th>Picked</th><th>Symbol</th><th>Verdict</th><th>Expected</th><th>P(10x+)</th><th>Entry</th><th>Now</th><th>Multiple</th><th>vs NIFTY %</th><th>Days</th></tr></thead>
                <tbody>{report.multibagger_picks.picks.map((x: any, i: number) => (
                  <tr key={i} className="border-t border-[#1e293b] text-[#cbd5e1]"><td className="py-1">{x.picked_at?.slice(0, 10)}</td><td className="text-white">{x.symbol}</td>
                    <td>{x.verdict}</td><td>{x.expected_multiple == null ? "—" : `${x.expected_multiple}x`}</td><td>{x.p_10x_plus == null ? "—" : `${x.p_10x_plus}%`}</td><td>{fmt(x.entry_next_open)}</td><td>{fmt(x.last)}</td>
                    <td>{fmt(x.multiple_so_far)}{x.multiple_so_far ? "x" : ""}</td><td>{fmt(x.alpha_pct)}</td><td>{fmt(x.days)}</td></tr>
                ))}</tbody></table>
              <div className="text-[10px] text-[#64748b] mt-1">{report.multibagger_picks.note}</div>
            </div>
          )}
          <div className="terminal-card p-4">
            <div className="text-white font-bold mb-2">CHIEF AUDITOR'S OPINION (independent LongCat auditor)</div>
            <div className="text-[#cbd5e1] whitespace-pre-wrap leading-relaxed">{report.auditor_opinion}</div>
          </div>
          <div className="terminal-card p-4 overflow-x-auto">
            <div className="text-white font-bold mb-2">EVERY CALL</div>
            <table className="w-full text-[11px]">
              <thead><tr className="text-[#64748b] text-left"><th>Called</th><th>Symbol</th><th>Action</th><th>PM</th><th>Status</th><th>Fill</th><th>Exit</th><th>Net %</th><th>Alpha %</th></tr></thead>
              <tbody>{report.trades.map((t: any, i: number) => (
                <tr key={i} className="border-t border-[#1e293b] text-[#cbd5e1]">
                  <td className="py-1">{t.called_at?.slice(0, 16).replace("T", " ")}</td><td>{t.symbol}</td><td>{t.action}</td><td>{fmt(t.pm_decision)}</td>
                  <td>{t.status}</td><td>{fmt(t.entry_fill)}</td><td>{fmt(t.exit_reason)}</td>
                  <td className={(t.net_return_pct ?? t.move_pct ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}>{fmt(t.net_return_pct ?? t.move_pct)}</td>
                  <td>{fmt(t.alpha_pct)}</td>
                </tr>
              ))}</tbody>
            </table>
            <div className="text-[10px] text-[#64748b] mt-2">Method: {report.method.fills}. {report.method.look_ahead}. Horizon {report.method.horizon_sessions} sessions. Paper-trading research, not investment advice.</div>
          </div>
        </>
      )}
    </div>
  );
}
