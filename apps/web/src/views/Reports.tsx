"use client";

import React, { useState } from "react";
import { api, Market } from "@/lib/api";
import { when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Tag, useLoad } from "@/components/ui";

const KIND: Record<string, string> = { morning: "Morning session", hourly: "Hourly report", close: "End-of-day report", now: "Report on request" };

function Scorecards({ sc, cur }: { sc: any; cur: string }) {
  if (!sc) return null;
  const c = sc["Committees"] || {};
  const d = sc["Day-Trading Desk"] || {};
  return (
    <div className="grid gap-3 md:grid-cols-4">
      <div className="rounded border border-rule p-3 text-sm"><div className="font-semibold">Market Scanner</div>
        <div className="text-muted">{sc["Market Scanner"]?.scans ?? 0} scans · {sc["Market Scanner"]?.stocks_sent_to_committee ?? 0} stocks sent on</div></div>
      <div className="rounded border border-rule p-3 text-sm"><div className="font-semibold">Committees</div>
        <div className="text-muted">{c.decisions ?? 0} decisions · {c.by_action?.BUY ?? 0} buy / {c.by_action?.SELL ?? 0} sell / {c.by_action?.HOLD ?? 0} hold · {c.approved_and_filled ?? 0} filled</div>
        {(c.filled_positions_now || []).length > 0 && <ul className="mt-1 text-xs">{c.filled_positions_now.map((p: any) => (
          <li key={p.symbol} className="flex justify-between"><span>{p.symbol.replace(/\.US$/, "")}</span>
            <span className={Number(p.unrealized_pnl) >= 0 ? "text-gain" : "text-loss"}>{p.unrealized_pnl != null ? `${cur}${Math.round(p.unrealized_pnl)}` : "—"}</span></li>))}</ul>}</div>
      <div className="rounded border border-rule p-3 text-sm"><div className="font-semibold">Day-Trading Desk</div>
        <div className="text-muted">{d?.trades ?? 0} trades · {d?.wins ?? 0} wins · fees {cur}{Math.round(d?.fees ?? 0)}</div>
        <div className={Number(d?.realized) >= 0 ? "text-gain" : "text-loss"}>{d?.realized != null ? `${cur}${Math.round(d.realized)} realised` : "no trades"}</div></div>
      <div className="rounded border border-rule p-3 text-sm"><div className="font-semibold">Intraday Risk Officer</div>
        <div className="text-muted">{sc["Intraday Risk Officer"]?.vetoes ?? 0} trades vetoed</div></div>
    </div>
  );
}

function Report({ x }: { x: any }) {
  const cur = x.market === "US" ? "$" : "₹";
  const full = x.risk_view || x.audit_view;
  return (
    <Panel title={<span className="flex items-center gap-2">{full ? "Board pack" : KIND[x.kind] || x.kind} <Tag t="lapis">{x.market === "IN" ? "India" : "US"}</Tag></span>} aside={when(x.created_at)}>
      <div className="space-y-5">
        {x.scorecards && <section><h3 className="panel-title mb-2">1. What each agency did</h3><Scorecards sc={x.scorecards} cur={cur} /></section>}
        {x.risk_view && <section><h3 className="panel-title mb-1">2. Risk team review (Chief Risk Officer)</h3><div className="whitespace-pre-wrap rounded border border-caution/30 bg-caution-soft/40 p-3 text-sm leading-relaxed">{x.risk_view}</div></section>}
        {x.audit_view && <section><h3 className="panel-title mb-1">3. Audit team review (independent Chief Auditor)</h3>
          {x.audit_metrics?.counts && <p className="mb-1 text-xs text-muted">{x.audit_metrics.counts.calls_recorded} calls on record · {x.audit_metrics.counts.graded} graded against later prices · {x.audit_metrics.counts.open} still open</p>}
          <div className="whitespace-pre-wrap rounded border border-lapis/20 bg-lapis-soft/40 p-3 text-sm leading-relaxed">{x.audit_view}</div></section>}
        {x.postmortems?.length > 0 && (
          <section><h3 className="panel-title mb-2">Trade post-mortems: every closed trade audited and replay-tested</h3>
            <div className="space-y-2">{x.postmortems.map((p: any, i: number) => (
              <details key={i} className="rounded border border-rule p-3 text-sm">
                <summary className="cursor-pointer">
                  <span className="font-semibold">{String(p.trade.symbol).replace(/\.US$/, "")}</span> {p.trade.side === "LONG" ? "long" : "short"} ·{" "}
                  <span className={Number(p.trade.pnl) >= 0 ? "text-gain" : "text-loss"}>{cur}{Math.round(p.trade.pnl)}</span> · {p.trade.exit_reason?.toLowerCase().replace("_", " ")} ·{" "}
                  <Tag t={/GOOD/.test(p.review.verdict) ? "gain" : /BAD/.test(p.review.verdict) ? "loss" : "caution"}>{String(p.review.verdict).replace(/_/g, " ")}</Tag>
                </summary>
                <div className="mt-2 space-y-1 text-xs leading-relaxed">
                  <p><b>Logic at entry:</b> {p.trade.why}</p>
                  <p><b>Replay of the same rule:</b> {p.replay?.signals ? `${p.replay.signals} signals in the last ${p.replay.sessions} sessions, ${p.replay.win_rate_pct}% won, ${p.replay.expectancy_R}R per trade after costs` : (p.replay?.note || p.replay?.reason || "not available")}</p>
                  <p className="text-gain"><b>Went right:</b> {p.review.what_went_right}</p>
                  <p className="text-loss"><b>Went wrong:</b> {p.review.what_went_wrong}</p>
                  <p><b>Lesson saved to memory:</b> {p.review.lesson}</p>
                  <p><b>Rule change to test:</b> {p.review.rule_change}</p>
                </div>
              </details>
            ))}</div>
          </section>
        )}
        <section><h3 className="panel-title mb-1">{full ? "4. Hermes reports to you" : "Hermes reports to you"}</h3><div className="whitespace-pre-wrap text-sm leading-relaxed">{x.text}</div></section>
        {x.markdown_file && <a className="btn-quiet inline-block" href={`/api/v1/sentinel/reports/${x.id}/markdown`}>Download the full report (.md)</a>}
      </div>
    </Panel>
  );
}

function GoLive() {
  const g = useLoad(() => api.golive(), [], 60000);
  const x = g.data as any;
  if (!x) return null;
  const LABEL: Record<string, string> = { trades: "Trades in sample", win_rate: "Win rate", net_after_costs: "Net P&L after costs", profit_factor: "Profit factor", max_drawdown_pct: "Worst drawdown" };
  return (
    <Panel title="Go-live scorecard" aside={`targets: ${x.targets.min_trades}+ trades, ${x.targets.min_win_rate_pct}%+ win rate, no loss after costs · token cost so far ₹${x.token_cost?.inr_all_time ?? 0}`}>
      <div className="grid gap-4 lg:grid-cols-2">
        {x.desks.map((d: any) => {
          const cur = d.market === "US" ? "$" : "₹";
          return (
            <div key={`${d.desk}-${d.market}`} className="rounded border border-rule p-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold">{d.desk} · {d.market === "IN" ? "India" : "US"}</span>
                <Tag t={d.verdict === "PASS" ? "gain" : "caution"}>{d.verdict === "PASS" ? "Ready to go live" : "Not yet"}</Tag>
              </div>
              <table className="tbl mt-2"><tbody>
                {Object.entries(d.checks).map(([k, c]: any) => (
                  <tr key={k}><td>{LABEL[k] || k}</td>
                    <td className="num">{c.value == null ? "—" : k === "net_after_costs" ? `${cur}${Math.round(c.value).toLocaleString("en-IN")}` : k === "win_rate" || k === "max_drawdown_pct" ? `${c.value}%` : String(c.value)}</td>
                    <td className="text-xs text-muted">{c.target}</td>
                    <td>{c.pass ? <span className="text-gain">✓</span> : <span className="text-loss">✗</span>}</td></tr>
                ))}
              </tbody></table>
              {d.weeks?.length > 0 && <div className="mt-2 text-xs text-muted">By week: {d.weeks.map((w: any) => `${w.week} ${w.trades} trades, ${w.win_rate_pct}% won, ${cur}${Math.round(w.net)}`).join(" · ")}</div>}
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function Records() {
  const t = useLoad(() => api.transcripts(), [], 60000);
  const x = t.data as any;
  if (!x) return null;
  const link = (p: string) => `/api/v1/sentinel/transcripts/file?path=${encodeURIComponent(p)}`;
  return (
    <Panel title="Records (Markdown)" aside={`saved on this PC in ${x.folders?.floor} and ${x.folders?.committees}`}>
      <div className="grid gap-4 md:grid-cols-[260px_1fr]">
        <div>
          <div className="mb-1 text-sm font-semibold">Floor transcript, by day</div>
          <ul className="space-y-1 text-sm">{x.floor_days.map((d: string) => <li key={d}><a className="text-lapis hover:underline" href={link(d)}>{d.replace("-floor.md", "")}</a></li>)}</ul>
        </div>
        <div>
          <div className="mb-1 text-sm font-semibold">Committee discussions ({x.committees.length})</div>
          <ul className="grid max-h-64 gap-x-4 gap-y-1 overflow-y-auto text-sm sm:grid-cols-2 xl:grid-cols-3">
            {x.committees.map((c: string) => <li key={c}><a className="text-lapis hover:underline" href={link(c)}>{c.split("/")[0]} · {c.split("/")[1].replace(/-DEC-.*$/, "")}</a></li>)}
          </ul>
        </div>
      </div>
    </Panel>
  );
}

export default function ReportsView() {
  const r = useLoad(() => api.reports(), [], 30000);
  const [busy, setBusy] = useState<Market | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const ask = async (m: Market) => {
    setBusy(m); setErr(null);
    try { await api.reportNow(m); await r.reload(); } catch (e) { setErr(e); } finally { setBusy(null); }
  };
  const list = (r.data as any[]) || [];

  return (
    <div className="space-y-5">
      <PageHeader title="Reports from Hermes"
        lead="After each close (and whenever you ask) the board pack is built in order: every agency's work and scorecard, a post-mortem on every closed trade (replay-tested on 60 sessions, with a lesson saved to memory that the agents read before their next decision), the risk team's review, the independent audit team's grading of every call, then Hermes's report to you answering them. Each pack is saved as a Markdown file. Short hourly updates arrive while a market is open. Reports also go to Telegram when it is connected."
        actions={<>
          <button className="btn-primary" disabled={!!busy} onClick={() => ask("IN")}>{busy === "IN" ? "Hermes is writing…" : "Board pack: India"}</button>
          <button className="btn-quiet" disabled={!!busy} onClick={() => ask("US")}>{busy === "US" ? "Hermes is writing…" : "Board pack: US"}</button>
        </>} />
      <ErrorNote error={err || r.error} />
      <GoLive />
      <Records />
      {!r.data ? <Loading /> : !list.length ? <Panel><Empty>No reports yet. The first arrives within the hour while a market is open, or ask for one now.</Empty></Panel> : (
        <div className="space-y-4">
          {list.map((x) => <Report key={x.id} x={x} />)}
        </div>
      )}
    </div>
  );
}
