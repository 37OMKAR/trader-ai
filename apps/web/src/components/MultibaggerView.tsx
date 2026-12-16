"use client";

import React, { useEffect, useRef, useState } from "react";
import { Rocket, Play, AlertTriangle, Skull } from "lucide-react";
import { MarketAPI } from "@/lib/api";

const BUCKETS: [string, string, string][] = [
  ["loss_over_70pct", "Lose >70%", "bg-rose-600"],
  ["loss_0_to_70pct", "Lose 0–70%", "bg-rose-400"],
  ["gain_1x_to_3x", "1–3x", "bg-slate-400"],
  ["gain_3x_to_10x", "3–10x", "bg-emerald-500"],
  ["gain_10x_to_100x", "10–100x", "bg-violet-500"],
  ["gain_over_100x", "100x+", "bg-amber-400"],
];
const VCOL: Record<string, string> = {
  STRONG_YES: "text-emerald-300", YES: "text-emerald-400", MAYBE: "text-amber-300", NO: "text-rose-400", STRONG_NO: "text-rose-500",
  STARTER_POSITION: "text-emerald-300", WATCHLIST: "text-amber-300", AVOID: "text-rose-400",
};
const f = (v: any) => (v === null || v === undefined ? "—" : v);

export function MultibaggerView() {
  const [uni, setUni] = useState<any>(null);
  const [report, setReport] = useState<any>(null);
  const [run, setRun] = useState<any>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [symbols, setSymbols] = useState("");
  const [topN, setTopN] = useState(3);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const since = useRef(0);

  useEffect(() => {
    MarketAPI.multibaggerUniverse().then(setUni).catch((e) => setErr(`Could not load settings: ${e instanceof Error ? e.message : e}`));
    MarketAPI.multibaggerLatest().then(setReport).catch(() => { /* 404 = no scan yet, which is normal */ });
  }, []);

  useEffect(() => {
    if (!run || run.status !== "RUNNING") return;
    const t = setInterval(async () => {
      try {
        const r: any = await MarketAPI.multibaggerRun(run.run_id, since.current);
        since.current = r.next;
        if (r.events?.length) setEvents((e) => [...e, ...r.events]);
        if (r.status !== "RUNNING") {
          setRun(r);
          if (r.result) setReport(r.result);
          if (r.error) setErr(r.error);
        }
      } catch (e) {
        const msg = e instanceof Error ? e.message : String(e);
        if (msg.startsWith("404")) {
          setErr("This scan is no longer on the server (the API restarted). Start a new scan.");
          setRun((r: any) => (r ? { ...r, status: "LOST" } : r));
        } else {
          setErr(`Temporary error, still polling: ${msg}`);  // keep polling a scan that is still running
        }
      }
    }, 2500);
    return () => clearInterval(t);
  }, [run]);

  const start = async () => {
    setErr(null); setEvents([]); since.current = 0;
    try {
      const syms = symbols.split(",").map((s) => s.trim()).filter(Boolean);
      const r: any = await MarketAPI.multibaggerScan(syms.length ? syms : undefined, topN);
      setRun({ run_id: r.run_id, status: "RUNNING", estimated_tokens: r.estimated_tokens });
    } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
  };

  const running = run?.status === "RUNNING";

  return (
    <div className="space-y-5 font-mono text-xs">
      <div className="terminal-card p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="max-w-4xl">
          <div className="flex items-center gap-2"><Rocket className="w-5 h-5 text-violet-400" />
            <h2 className="text-base font-bold text-white">MULTIBAGGER DISCOVERY AGENCY</h2></div>
          <div className="text-[#94a3b8] mt-1">
            Scans every stock in NIFTY Midcap 150, Smallcap 250 and Microcap 250 on live data. Code reads 4 years of
            statements and scores each company on the research-backed multibagger factors (Yartseva 2025: free cash flow
            yield, book-to-market, small size, profitability, entry low in the 12-month range) and Motilal Oswal's SQGLP
            100x framework, with Piotroski and Beneish forensic checks. The best then go to 12 analysts, each with its own
            quantitative checklist, and a chief strategist. Failed analysts abstain; nothing is faked. Every pick is graded later
            by the Backtest Agency.
          </div>
          <div className="mt-2 text-amber-300 flex gap-1.5"><AlertTriangle className="w-4 h-4 shrink-0" />
            Reality check: very few stocks ever return 100x, and most fast risers fall back hard. The odds below are capped at
            historical base rates (100x+ ≤ 1%, 10x+ ≤ 15%). Treat picks as a small, diversified basket of research ideas, on paper.
          </div>
        </div>
      </div>

      <div className="terminal-card p-4 flex flex-wrap items-center gap-3">
        <span className="text-[#94a3b8]">Stocks to scan:</span>
        <input value={symbols} onChange={(e) => setSymbols(e.target.value)}
          placeholder="blank = all NIFTY Midcap 150 + Smallcap 250 + Microcap 250 (live), or your list e.g. DIXON, KAYNES, BSE"
          className="flex-1 min-w-[320px] bg-[#0b1020] border border-[#1e293b] rounded px-2 py-1.5 text-white" />
        <span className="text-[#94a3b8]">Deep-dive top</span>
        <select value={topN} onChange={(e) => setTopN(Number(e.target.value))} className="bg-[#0b1020] border border-[#1e293b] rounded px-2 py-1.5 text-white">
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        {uni && <span className="text-[#64748b]">≈ {Math.round((uni.estimated_tokens_per_candidate * topN) / 1000)}k tokens</span>}
        <button onClick={start} disabled={running}
          className="flex items-center gap-1.5 px-4 py-1.5 rounded bg-violet-600 hover:bg-violet-500 text-white font-bold disabled:opacity-50">
          <Play className="w-4 h-4" />{running ? "Agency at work…" : "Hunt for multibaggers"}
        </button>
      </div>

      {err && <div className="terminal-card p-3 text-rose-300">{err}</div>}

      {(running || events.length > 0) && (
        <div className="terminal-card p-4">
          <div className="text-white font-bold mb-2">LIVE AGENCY DISCUSSION {running && <span className="text-violet-300 animate-pulse">● running</span>}</div>
          <div className="max-h-80 overflow-y-auto space-y-1">
            {events.slice().reverse().map((e, i) => (
              <div key={i} className={`border-l-2 pl-2 ${e.kind === "thinking" ? "border-[#334155] text-[#64748b]" : "border-violet-500 text-[#cbd5e1]"}`}>
                <span className="text-[#64748b]">{e.time?.slice(11, 19)} </span><span className="text-violet-300">{e.agent}</span>
                {e.symbol && <span className="text-amber-300"> [{e.symbol}]</span>}: {e.message}
              </div>
            ))}
          </div>
        </div>
      )}

      {report && (
        <>
          <div className="terminal-card p-3 text-[#cbd5e1]">
            <span className="text-white font-bold">FUNNEL </span>
            {report.finished_at?.slice(0, 16).replace("T", " ")} IST · {report.universe_source} ·
            universe {f(report.funnel?.universe)}{report.funnel?.liquid !== undefined && <> → liquid {report.funnel.liquid}{report.funnel.truncated ? ` (${report.funnel.truncated} cut)` : ""}</>}
            {" "}→ statements read {f(report.funnel?.snapshot_ok)} (failed {f(report.funnel?.snapshot_failed)}) → vetoed {f(report.funnel?.vetoed)}
            {" "}→ too little data {f(report.funnel?.insufficient_data)} → ranked {f(report.funnel?.ranked)} → deep-dived {report.picks.length}
            <div className="text-[10px] text-[#64748b] mt-1">{report.method?.factors}. {report.method?.odds}. {report.method?.rules}.</div>
          </div>
          {report.picks.map((p: any) => {
            const d = p.decision, c = p.snapshot, pr = d.outcome_probabilities_pct, fz = p.factors, pc = (x: any) => (x === null || x === undefined ? "—" : x);
            return (
              <div key={p.symbol} className="terminal-card p-4 space-y-3">
                <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1">
                  <span className="text-lg font-bold text-white">{p.symbol}</span>
                  <span className="text-[#94a3b8]">{c.company_name} · {f(c.sector)}</span>
                  <span className={`font-bold ${VCOL[d.verdict]}`}>{d.verdict.replace("_", " ")}</span>
                  {pr ? <>
                    <span className="text-white" title={d.expected_multiple_note}>Expected ≈ {d.expected_multiple}x*</span>
                    <span className="text-violet-300">P(10x+) {(pr.gain_10x_to_100x + pr.gain_over_100x).toFixed(1)}%</span>
                    <span className="text-rose-300"><Skull className="w-3.5 h-3.5 inline" /> P(lose &gt;70%) {pr.loss_over_70pct}%</span>
                    <span className="text-[10px] text-[#64748b]">odds = 50% factor prior + 50% strategist, tails capped · *uncalibrated house prior</span>
                  </> : <span className="text-rose-300">No odds: {d.strategist_error || "strategist unavailable"}</span>}
                  <span className="text-[#94a3b8]">Max size {pc(d.max_position_pct_of_risk_capital)}% of risk capital · {pc(d.horizon_years)}y</span>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-6 gap-2 text-[#94a3b8]">
                  <div>Price ₹{c.price} · cap ₹{f(c.market_cap_cr)} cr</div>
                  <div>FCF yield {f(c.fcf_yield_3y_avg_pct)}% · B/M {f(c.book_to_market)}</div>
                  <div>ROCE {f(c.roce_pct)}% · D/E {f(c.debt_to_equity)}</div>
                  <div>Revenue CAGR {f(c.revenue_cagr_pct)}% · profit {f(c.net_income_cagr_pct)}%</div>
                  <div>Price implies {f(c.implied_growth_reverse_dcf_pct)}%/yr growth</div>
                  <div>12m range {f(c.position_in_12m_range_pct)}% · 1y {f(c.return_12m_pct)}%</div>
                </div>
                <div className="flex flex-wrap gap-4 text-[#cbd5e1]">
                  <span>Factor score <b className="text-white">{fz.score}</b></span>
                  <span>Yartseva {fz.yartseva.score}</span><span>SQGLP {fz.sqglp.score}</span>
                  <span>Piotroski {c.piotroski?.score}/{c.piotroski?.tests_available}</span>
                  <span>Beneish {f(c.beneish?.m_score)}</span><span>Cash conversion {f(c.cfo_to_net_income_all_years)}x</span>
                  <span>Promoter/insider {f(c.insider_promoter_holding_pct)}%</span>
                  <span>{d.analysts_voting} analysts voted, {d.analysts_abstained} abstained</span>
                </div>
                {fz.forensic.flags.length > 0 && <div className="text-rose-300">⚠ {fz.forensic.flags.map((x: any) => `[${x.severity}] ${x.text}`).join(" · ")}</div>}
                {d.overrides?.length > 0 && <div className="text-amber-300">Rule: {d.overrides.join(" · ")}</div>}
                {pr && <div>
                  <div className="flex h-5 rounded overflow-hidden">
                    {BUCKETS.map(([k, , col]) => pr[k] > 0 && <div key={k} className={`${col}`} style={{ width: `${pr[k]}%` }} title={`${k}: ${pr[k]}%`} />)}
                  </div>
                  <div className="flex flex-wrap gap-3 mt-1 text-[10px] text-[#94a3b8]">
                    {BUCKETS.map(([k, label, col]) => <span key={k}><span className={`inline-block w-2 h-2 mr-1 ${col}`} />{label} {pr[k]}%</span>)}
                  </div>
                </div>}
                <div className="text-[#cbd5e1]"><span className="text-white font-bold">Thesis: </span>{d.thesis}</div>
                <div className="grid md:grid-cols-2 gap-3 text-[#cbd5e1]">
                  <div><span className="text-emerald-400">Agree: </span>{d.agreement}</div>
                  <div><span className="text-amber-300">Disagree: </span>{d.disagreement}</div>
                  <div><span className="text-white">Watch: </span>{d.milestones_to_watch.join(" · ")}</div>
                  <div><span className="text-rose-300">Sell if: </span>{d.kill_criteria.join(" · ")}</div>
                </div>
                {d.honest_note && <div className="text-amber-200 italic">{d.honest_note}</div>}
                <button onClick={() => setOpen(open === p.symbol ? null : p.symbol)} className="text-violet-300 underline">
                  {open === p.symbol ? "Hide" : "Show"} the 12 analysts ({Object.entries(d.panel_votes).filter(([, n]: any) => n).map(([k, n]) => `${n} ${k}`).join(", ")})
                </button>
                {open === p.symbol && (
                  <div className="grid md:grid-cols-2 gap-2">
                    {p.views.map((v: any) => (
                      <div key={v.agent} className="border border-[#1e293b] rounded p-2">
                        <div className="flex justify-between"><span className="text-white font-bold">{v.agent}</span>
                          <span className={v.abstained ? "text-[#64748b]" : VCOL[v.verdict]}>{v.abstained ? "ABSTAINED" : `${v.verdict} · ${f(v.score)}/100`}{v.cached ? " · cached" : ""}</span></div>
                        <div className="text-[10px] text-[#64748b]">lens: {v.inspired_by} · checklist {v.checklist?.passed}/{v.checklist?.known} passed</div>
                        <div className="text-[10px] text-[#94a3b8]">{(v.checklist?.checks || []).map((k: any) => `${k.pass === null ? "?" : k.pass ? "✓" : "✗"} ${k.check}`).join(" · ")}</div>
                        {v.abstained && <div className="text-[#64748b]">{v.abstain_reason}</div>}
                        {v.figures_cited?.length > 0 && <div className="text-cyan-300 text-[10px]">evidence: {v.figures_cited.join(" · ")}</div>}
                        <div className="text-[#cbd5e1] mt-1">{v.thesis}</div>
                        {v.why_it_could_multiply?.length > 0 && <div className="text-emerald-400 mt-1">+ {v.why_it_could_multiply.join(" · ")}</div>}
                        {v.risks?.length > 0 && <div className="text-rose-300">− {v.risks.join(" · ")}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
          <div className="terminal-card p-4 overflow-x-auto">
            <div className="text-white font-bold mb-2">FACTOR RANKING (live statements, top 50)</div>
            <table className="w-full"><thead><tr className="text-[#64748b] text-left"><th>#</th><th>Symbol</th><th>Index</th><th>Score</th><th>Yartseva</th><th>SQGLP</th><th>F-score</th><th>FCF yld %</th><th>B/M</th><th>Cap cr</th><th>ROCE %</th><th>Rev CAGR %</th><th>Implied g %</th><th>12m pos %</th><th>Flags</th></tr></thead>
              <tbody>{report.screen.map((r: any, i: number) => (
                <tr key={r.symbol} className="border-t border-[#1e293b] text-[#cbd5e1]"><td className="py-1">{i + 1}</td><td className="text-white">{r.symbol}</td><td className="text-[10px]">{f(r.index)}</td>
                  <td className="text-white">{r.score}</td><td>{r.yartseva}</td><td>{r.sqglp}</td><td>{f(r.piotroski)}</td><td>{f(r.fcf_yield_pct)}</td><td>{f(r.book_to_market)}</td>
                  <td>{f(r.market_cap_cr)}</td><td>{f(r.roce_pct)}</td><td>{f(r.revenue_cagr_pct)}</td><td>{f(r.implied_growth_pct)}</td><td>{f(r.range_pos_pct)}</td>
                  <td className="text-rose-300 text-[10px]">{(r.flags || []).join("; ")}</td></tr>
              ))}</tbody></table>
          </div>
          <div className="text-[10px] text-[#64748b]">{report.disclaimer}</div>
        </>
      )}
    </div>
  );
}
