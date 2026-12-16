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
    MarketAPI.multibaggerUniverse().then(setUni).catch(() => {});
    MarketAPI.multibaggerLatest().then(setReport).catch(() => {});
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
      } catch (e) { setErr(e instanceof Error ? e.message : String(e)); }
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
            Screens fast-growing NSE mid and small caps on live data, then 10 analysts each apply a different school of
            investing (moat, quality compounder, ten-bagger, India multibagger, first principles, disruptive innovation,
            forensic accounting, momentum, sector cycle, devil's advocate). A chief strategist gives honest odds for every
            outcome from wipe-out to 100x. Every pick is graded later by the Backtest Agency.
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
          placeholder={`blank = built-in hunting ground (${uni?.symbols?.length ?? "~90"} growth mid/small caps) or e.g. DIXON, KAYNES, BSE`}
          className="flex-1 min-w-[320px] bg-[#0b1020] border border-[#1e293b] rounded px-2 py-1.5 text-white" />
        <span className="text-[#94a3b8]">Deep-dive top</span>
        <select value={topN} onChange={(e) => setTopN(Number(e.target.value))} className="bg-[#0b1020] border border-[#1e293b] rounded px-2 py-1.5 text-white">
          {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <span className="text-[#64748b]">≈ {Math.round(((uni?.estimated_tokens_per_candidate ?? 120000) * topN) / 1000)}k tokens</span>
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
          <div className="text-[#64748b]">Last scan {report.finished_at?.slice(0, 16).replace("T", " ")} IST · {report.universe_size} stocks screened · data: {report.data}</div>
          {report.picks.map((p: any) => {
            const d = p.decision, c = p.candidate, pr = d.outcome_probabilities_pct;
            return (
              <div key={p.symbol} className="terminal-card p-4 space-y-3">
                <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1">
                  <span className="text-lg font-bold text-white">{p.symbol}</span>
                  <span className="text-[#94a3b8]">{c.company_name} · {f(c.sector)}</span>
                  <span className={`font-bold ${VCOL[d.verdict]}`}>{d.verdict.replace("_", " ")}</span>
                  <span className="text-white">Expected ≈ {d.expected_multiple}x</span>
                  <span className="text-violet-300">P(10x+) {(pr.gain_10x_to_100x + pr.gain_over_100x).toFixed(1)}%</span>
                  <span className="text-rose-300"><Skull className="w-3.5 h-3.5 inline" /> P(lose &gt;70%) {pr.loss_over_70pct}%</span>
                  <span className="text-[#94a3b8]">Max size {d.max_position_pct_of_risk_capital}% of risk capital · {d.horizon_years}y</span>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-6 gap-2 text-[#94a3b8]">
                  <div>Price ₹{c.price}</div><div>Mkt cap ₹{f(c.market_cap_cr)} cr</div><div>Revenue g {f(c.revenue_growth_pct)}%</div>
                  <div>Earnings g {f(c.earnings_growth_pct)}%</div><div>ROE {f(c.roe_pct)}% · D/E {f(c.debt_to_equity)}</div><div>1y {c.return_1y_pct}% · screen {c.screen_score}</div>
                </div>
                <div>
                  <div className="flex h-5 rounded overflow-hidden">
                    {BUCKETS.map(([k, , col]) => pr[k] > 0 && <div key={k} className={`${col}`} style={{ width: `${pr[k]}%` }} title={`${k}: ${pr[k]}%`} />)}
                  </div>
                  <div className="flex flex-wrap gap-3 mt-1 text-[10px] text-[#94a3b8]">
                    {BUCKETS.map(([k, label, col]) => <span key={k}><span className={`inline-block w-2 h-2 mr-1 ${col}`} />{label} {pr[k]}%</span>)}
                  </div>
                </div>
                <div className="text-[#cbd5e1]"><span className="text-white font-bold">Thesis: </span>{d.thesis}</div>
                <div className="grid md:grid-cols-2 gap-3 text-[#cbd5e1]">
                  <div><span className="text-emerald-400">Agree: </span>{d.agreement}</div>
                  <div><span className="text-amber-300">Disagree: </span>{d.disagreement}</div>
                  <div><span className="text-white">Watch: </span>{d.milestones_to_watch.join(" · ")}</div>
                  <div><span className="text-rose-300">Sell if: </span>{d.kill_criteria.join(" · ")}</div>
                </div>
                {d.honest_note && <div className="text-amber-200 italic">{d.honest_note}</div>}
                <button onClick={() => setOpen(open === p.symbol ? null : p.symbol)} className="text-violet-300 underline">
                  {open === p.symbol ? "Hide" : "Show"} the 10 analysts ({Object.entries(d.panel_votes).filter(([, n]: any) => n).map(([k, n]) => `${n} ${k}`).join(", ")})
                </button>
                {open === p.symbol && (
                  <div className="grid md:grid-cols-2 gap-2">
                    {p.views.map((v: any) => (
                      <div key={v.agent} className="border border-[#1e293b] rounded p-2">
                        <div className="flex justify-between"><span className="text-white font-bold">{v.agent}</span>
                          <span className={VCOL[v.verdict]}>{v.verdict} · {f(v.score)}/100</span></div>
                        <div className="text-[10px] text-[#64748b]">lens: {v.inspired_by}</div>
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
            <div className="text-white font-bold mb-2">SCREENER RANKING (live data, top 30)</div>
            <table className="w-full"><thead><tr className="text-[#64748b] text-left"><th>#</th><th>Symbol</th><th>Score</th><th>Mkt cap cr</th><th>Rev g %</th><th>EPS g %</th><th>ROE %</th><th>D/E</th><th>1y %</th><th>Below high %</th></tr></thead>
              <tbody>{report.screen.map((r: any, i: number) => (
                <tr key={r.symbol} className="border-t border-[#1e293b] text-[#cbd5e1]"><td className="py-1">{i + 1}</td><td className="text-white">{r.symbol}</td><td>{r.screen_score}</td>
                  <td>{f(r.market_cap_cr)}</td><td>{f(r.revenue_growth_pct)}</td><td>{f(r.earnings_growth_pct)}</td><td>{f(r.roe_pct)}</td><td>{f(r.debt_to_equity)}</td>
                  <td>{r.return_1y_pct}</td><td>{r.pct_below_52w_high}</td></tr>
              ))}</tbody></table>
          </div>
          <div className="text-[10px] text-[#64748b]">{report.disclaimer}</div>
        </>
      )}
    </div>
  );
}
