"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { display, num, pct, tone, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad, verdictTone } from "@/components/ui";

function Metrics({ title, m }: { title: string; m: any }) {
  if (!m || !m.trades) return <Panel title={title}><Empty>No graded trades yet.</Empty></Panel>;
  return (
    <Panel title={title}>
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <Stat label="Trades" value={m.trades} />
        <Stat label="Win rate" value={`${num(m.win_rate_pct, 1)}%`} />
        <Stat label="Avg net return" value={pct(m.avg_net_return_pct)} valueClass={tone(m.avg_net_return_pct)} />
        <Stat label="Avg alpha vs index" value={pct(m.avg_alpha_vs_nifty_pct)} valueClass={tone(m.avg_alpha_vs_nifty_pct)} />
        <Stat label="Profit factor" value={num(m.profit_factor)} />
        <Stat label="Avg R multiple" value={num(m.avg_r_multiple)} />
        <Stat label="Per-trade Sharpe" value={num(m.per_trade_sharpe)} />
        <Stat label="Total net return" value={pct(m.total_net_return_pct)} valueClass={tone(m.total_net_return_pct)} />
      </div>
    </Panel>
  );
}

export default function AuditView() {
  const latest = useLoad(() => api.auditLatest(), []);
  const status = useLoad(() => api.auditStatus(), [], 5000);
  const [err, setErr] = useState<unknown>(null);
  const x = latest.data as any;
  const running = (status.data as any)?.running;
  const missing = (latest.error as any)?.status === 404;

  const runNow = async () => {
    setErr(null);
    try {
      await api.auditRun();
      for (;;) {
        await new Promise((r) => setTimeout(r, 4000));
        const s: any = await api.auditStatus();
        if (!s.running) break;
      }
      latest.reload();
    } catch (e) { setErr(e); }
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Independent audit"
        lead="A separate agency grades every call the firm has made against what prices did next: fills at the next open, costs deducted, compared with the index over the same window. It runs by itself after each close. Nothing here is graded by the agents that made the calls."
        actions={<button className="btn-primary" disabled={running} onClick={runNow}>{running ? "Auditing…" : "Run audit now"}</button>} />
      <ErrorNote error={err || (!missing ? latest.error : null)} />
      {!x && latest.loading ? <Loading /> : !x ? <Panel><Empty>No audit yet. It runs after today's close, or start one now.</Empty></Panel> : (
        <>
          <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-6">
            <Stat label="Calls recorded" value={x.counts.calls_recorded} />
            <Stat label="Directional" value={x.counts.directional} />
            <Stat label="Graded" value={x.counts.graded} />
            <Stat label="Still open" value={x.counts.open} />
            <Stat label="Waiting for data" value={x.counts.pending} />
            <Stat label="Report" value={when(x.generated_at).slice(11)} sub={when(x.generated_at).slice(0, 10)} />
          </section>
          {x.auditor_opinion && (
            <Panel title="Auditor's opinion"><p className="whitespace-pre-wrap text-sm leading-relaxed">{x.auditor_opinion}</p></Panel>
          )}
          <div className="grid gap-5 xl:grid-cols-2">
            <Metrics title="Every directional call" m={x.metrics.all_directional_calls} />
            <Metrics title="Only calls the portfolio manager approved" m={x.metrics.pm_approved_only} />
          </div>
          <div className="grid gap-5 xl:grid-cols-3">
            <Panel title="Paper fund">
              {x.paper_fund ? (
                <div className="grid grid-cols-2 gap-4">
                  <Stat label="Value" value={num(x.paper_fund.total_portfolio_value, 0)} />
                  <Stat label="Return" value={pct(x.paper_fund.total_pnl_pct)} valueClass={tone(x.paper_fund.total_pnl_pct)} />
                  <Stat label="Orders" value={x.paper_fund.orders} />
                  <Stat label="Closed win rate" value={x.paper_fund.closed_win_rate_pct != null ? `${x.paper_fund.closed_win_rate_pct}%` : "—"} />
                </div>
              ) : <Empty>No paper fund data.</Empty>}
            </Panel>
            <Panel title="Signal model, graded">
              {Object.keys(x.ml_predictions || {}).length ? (
                <table className="tbl"><thead><tr><th>Market, horizon</th><th className="num">Signals</th><th className="num">Graded</th><th className="num">Hit rate</th></tr></thead>
                  <tbody>{Object.entries(x.ml_predictions).map(([k, v]: any) => (
                    <tr key={k}><td>{k}</td><td className="num">{v.predictions}</td><td className="num">{v.graded}</td><td className="num">{v.hit_rate_pct != null ? `${v.hit_rate_pct}%` : "—"}</td></tr>
                  ))}</tbody></table>
              ) : <Empty>No logged signals yet.</Empty>}
            </Panel>
            <Panel title="Hold calls">
              <Stat label="Correct (stock stayed in the band)" value={x.metrics.hold_calls?.correct_pct != null ? `${x.metrics.hold_calls.correct_pct}%` : "—"} sub={`${x.metrics.hold_calls?.graded ?? 0} graded`} />
            </Panel>
          </div>
          {x.multibagger_picks?.picks?.length > 0 && (
            <Panel title="Multibagger picks since they were made" pad={false}>
              <div className="overflow-x-auto px-5 pb-3">
                <table className="tbl"><thead><tr><th>Stock</th><th>Picked</th><th>Verdict</th><th className="num">Price then</th><th className="num">Expected</th><th>Status</th></tr></thead>
                  <tbody>{x.multibagger_picks.picks.map((p: any) => (
                    <tr key={`${p.run_id}-${p.symbol}`}><td className="font-semibold">{display(p.symbol)}</td><td className="text-muted">{when(p.picked_at)}</td>
                      <td><Tag t={verdictTone(p.verdict)}>{p.verdict}</Tag></td><td className="num">{num(p.price_at_pick)}</td>
                      <td className="num">{p.expected_multiple != null ? `${num(p.expected_multiple, 2)}×` : "—"}</td><td className="text-muted">{typeof p.status === "string" ? p.status : JSON.stringify(p.status)}</td></tr>
                  ))}</tbody></table>
                <p className="hint mt-2">{x.multibagger_picks.note}</p>
              </div>
            </Panel>
          )}
          <Panel title="Every graded call" pad={false}>
            {x.trades?.length ? (
              <div className="overflow-x-auto px-5 pb-3">
                <table className="tbl"><thead><tr><th>Called</th><th>Stock</th><th>Call</th><th>Manager</th><th className="num">Fill</th><th>Status</th><th className="num">Move</th><th>Note</th></tr></thead>
                  <tbody>{[...x.trades].reverse().map((t: any) => (
                    <tr key={t.decision_id}><td className="text-muted">{when(t.called_at)}</td><td className="font-semibold">{display(t.symbol)}</td>
                      <td><Tag t={verdictTone(t.action)}>{t.action}</Tag></td><td><Tag t={verdictTone(t.pm_decision)}>{t.pm_decision}</Tag></td>
                      <td className="num">{num(t.entry_fill)}</td><td className="text-muted">{t.status}</td>
                      <td className={`num ${tone(t.move_pct)}`}>{pct(t.move_pct)}</td><td className="max-w-sm text-xs text-muted">{t.note}</td></tr>
                  ))}</tbody></table>
              </div>
            ) : <div className="p-5"><Empty>No calls graded yet.</Empty></div>}
          </Panel>
        </>
      )}
    </div>
  );
}
