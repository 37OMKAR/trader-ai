"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { MARKET, display, num, useMarket, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Strip, Tag, Transcript, useLoad, verdictTone } from "@/components/ui";

const BUCKETS: [string, string, string][] = [
  ["loss_over_70pct", "Lose 70%+", "#BF3A2B"], ["roughly_flat_0_3x", "Up to 3×", "#C7CDD5"], ["x3_to_10x", "3–10×", "#9FB2EE"],
  ["x10_to_30x", "10–30×", "#5F7DE0"], ["x30_to_100x", "30–100×", "#2547D0"], ["gain_over_100x", "100×+", "#1A3399"],
];

function Pick({ p }: { p: any }) {
  const d = p.decision || {};
  const s = p.snapshot || {};
  const probs = d.outcome_probabilities_pct;
  const [open, setOpen] = useState(false);
  return (
    <section className="panel p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-lg font-bold">{display(p.symbol)} <span className="text-sm font-normal text-muted">{s.company_name}</span></h3>
          <div className="text-xs text-muted">{s.sector}{s.market_cap_display ? ` · market cap ${s.market_cap_display}` : ""}</div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Tag t={verdictTone(d.verdict)}>{d.verdict}</Tag>
          {d.conviction && <Tag>{d.conviction} conviction</Tag>}
        </div>
      </div>
      <div className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-5">
        <Stat label="Expected multiple" value={d.expected_multiple != null ? `${num(d.expected_multiple, 2)}×` : "—"} sub={`over ${d.horizon_years || "—"} years`} />
        <Stat label="Factor score" value={num(p.factors?.score, 1)} sub={`Yartseva ${num(p.factors?.yartseva, 0)} · SQGLP ${num(p.factors?.sqglp, 0)}`} />
        <Stat label="Panel votes" value={d.panel_votes ? Object.entries(d.panel_votes).map(([k, v]) => `${v} ${k}`).join(", ") : "—"} sub={`${d.analysts_voting ?? "—"} voted, ${d.analysts_abstained ?? 0} abstained`} />
        <Stat label="ROCE" value={s.roce_pct != null ? `${num(s.roce_pct, 1)}%` : "—"} sub={`revenue CAGR ${s.revenue_cagr_pct != null ? num(s.revenue_cagr_pct, 1) + "%" : "—"}`} />
        <Stat label="Max position" value={d.max_position_pct_of_risk_capital != null ? `${d.max_position_pct_of_risk_capital}%` : "—"} sub="of risk capital" />
      </div>
      <div className="mt-4">
        {probs ? <Strip parts={BUCKETS.map(([k, l, c]) => ({ label: l, value: Math.round(Number(probs[k]) || 0), color: c }))} />
          : <p className="text-sm text-caution">The strategist did not return valid odds, so none are shown.</p>}
      </div>
      {d.thesis && <p className="mt-4 text-sm leading-relaxed">{d.thesis}</p>}
      {d.honest_note && <p className="mt-2 text-sm text-muted">{d.honest_note}</p>}
      <button className="mt-3 text-sm text-lapis underline-offset-2 hover:underline" onClick={() => setOpen(!open)}>
        {open ? "Hide" : "Show"} the {p.views?.length || 0} analyst views, milestones and kill criteria
      </button>
      {open && (
        <div className="mt-3 space-y-4">
          <div className="grid gap-3 md:grid-cols-2">
            {(p.views || []).map((v: any) => (
              <div key={v.agent} className="rounded border border-rule p-3">
                <div className="flex items-center justify-between gap-2">
                  <div><div className="text-sm font-semibold">{v.agent}</div><div className="text-xs text-faint">in the spirit of {v.inspired_by}</div></div>
                  {v.abstained ? <Tag>abstained</Tag> : <Tag t={verdictTone(v.verdict)}>{v.verdict} {v.score != null ? `· ${v.score}` : ""}</Tag>}
                </div>
                <p className="mt-2 text-xs leading-relaxed text-muted">{v.thesis}</p>
              </div>
            ))}
          </div>
          <div className="grid gap-4 md:grid-cols-2 text-sm">
            <div><div className="font-semibold">Milestones to watch</div><ul className="mt-1 list-disc pl-5 text-muted">{(d.milestones_to_watch || []).map((m: string) => <li key={m}>{m}</li>)}</ul></div>
            <div><div className="font-semibold">Kill criteria</div><ul className="mt-1 list-disc pl-5 text-muted">{(d.kill_criteria || []).map((m: string) => <li key={m}>{m}</li>)}</ul></div>
          </div>
        </div>
      )}
    </section>
  );
}

export default function MultibaggerView() {
  const { market } = useMarket();
  const latest = useLoad(() => api.mbLatest(), []);
  const [run, setRun] = useState<any>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const [topN, setTopN] = useState(3);
  const busy = run?.status === "RUNNING";

  const start = async () => {
    setErr(null); setEvents([]);
    try {
      const { run_id } = await api.mbScan(market, topN);
      setRun({ status: "RUNNING" });
      let since = 0;
      for (;;) {
        await new Promise((r) => setTimeout(r, 3000));
        const r: any = await api.mbRun(run_id, since);
        since = r.next ?? since + (r.events?.length || 0);
        if (r.events?.length) setEvents((e) => [...e, ...r.events]);
        setRun(r);
        if (r.status !== "RUNNING") { latest.reload(); break; }
      }
    } catch (e) { setErr(e); setRun(null); }
  };

  const x = (run?.result || latest.data) as any;
  const missing = (latest.error as any)?.status === 404;

  return (
    <div className="space-y-5">
      <PageHeader title="Multibagger desk"
        lead={`Long-horizon research for ${MARKET[market].label} small and mid caps. A factor screen (Yartseva 2025 and Motilal Oswal SQGLP, with forensic checks) ranks every liquid stock, then 12 analysts with different investing lenses argue each finalist and a strategist gives honest odds. It runs by itself every weekend; you can also start it here.`}
        actions={<>
          <select className="field w-40" value={topN} onChange={(e) => setTopN(Number(e.target.value))} aria-label="Finalists">
            {[1, 2, 3, 5].map((n) => <option key={n} value={n}>{n} finalist{n > 1 ? "s" : ""}</option>)}
          </select>
          <button className="btn-primary" disabled={busy} onClick={start}>{busy ? "Desk at work…" : `Scan ${market === "IN" ? "India" : "US"} now`}</button>
        </>} />
      <ErrorNote error={err || (run?.status === "ERROR" ? new Error(run.error) : null) || (!missing ? latest.error : null)} />

      {(busy || events.length > 0) && (
        <Panel title="Live desk transcript" pad={false}>
          <div className="max-h-[420px] overflow-y-auto px-5"><Transcript lines={events} newestFirst /></div>
        </Panel>
      )}

      {!x && latest.loading ? <Loading /> : !x ? <Panel><Empty>No scan yet. The weekend routine runs India on Saturday and the US on Sunday, or start one now.</Empty></Panel> : (
        <>
          <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-6">
            <Stat label="Universe" value={x.funnel?.universe} sub={x.universe_source?.slice(0, 40)} />
            <Stat label="Liquid" value={x.funnel?.liquid} />
            <Stat label="Statements read" value={x.funnel?.snapshot_ok} />
            <Stat label="Vetoed" value={x.funnel?.vetoed} sub="forensic red flags" />
            <Stat label="Ranked" value={x.funnel?.ranked} />
            <Stat label="Finished" value={when(x.finished_at).slice(11)} sub={when(x.finished_at).slice(0, 10)} />
          </section>
          <div className="space-y-4">{(x.picks || []).map((p: any) => <Pick key={p.symbol} p={p} />)}</div>
          <Panel title="Factor screen, top 25" pad={false}>
            <div className="overflow-x-auto px-5 pb-3">
              <table className="tbl">
                <thead><tr><th>Stock</th><th>Index</th><th className="num">Score</th><th className="num">Yartseva</th><th className="num">SQGLP</th><th className="num">Piotroski</th><th className="num">FCF yield</th><th className="num">ROCE</th><th className="num">Rev. CAGR</th><th>Flags</th></tr></thead>
                <tbody>
                  {(x.screen || []).slice(0, 25).map((r: any) => (
                    <tr key={r.symbol}>
                      <td><span className="font-semibold">{display(r.symbol)}</span> <span className="text-xs text-muted">{r.company_name}</span></td>
                      <td className="text-xs text-muted">{r.index}</td>
                      <td className="num">{num(r.score, 1)}</td><td className="num">{num(r.yartseva, 0)}</td><td className="num">{num(r.sqglp, 0)}</td>
                      <td className="num">{r.piotroski ?? "—"}</td>
                      <td className="num">{r.fcf_yield_pct != null ? `${num(r.fcf_yield_pct, 1)}%` : "—"}</td>
                      <td className="num">{r.roce_pct != null ? `${num(r.roce_pct, 1)}%` : "—"}</td>
                      <td className="num">{r.revenue_cagr_pct != null ? `${num(r.revenue_cagr_pct, 1)}%` : "—"}</td>
                      <td className="text-xs text-caution">{(r.flags || []).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
          {x.disclaimer && <p className="hint">{x.disclaimer}</p>}
        </>
      )}
    </div>
  );
}
