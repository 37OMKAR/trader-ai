"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { curOf, display, money, num, useMarket } from "@/lib/market";
import { Empty, ErrorNote, PageHeader, Panel, Stat, Tag, Transcript, useLoad, verdictTone } from "@/components/ui";

const pick = (o: any, ...ks: string[]) => { for (const k of ks) if (o?.[k] != null && o[k] !== "") return o[k]; return null; };

export default function CommitteeView() {
  const { market } = useMarket();
  const stocks = useLoad(() => api.stocks(market), [market]);
  const [sym, setSym] = useState("");
  const [run, setRun] = useState<any>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [err, setErr] = useState<unknown>(null);
  const busy = run?.status === "RUNNING";

  const start = async () => {
    const s = (sym || ((stocks.data as any[]) || [])[0]?.symbol || "").toUpperCase().trim();
    if (!s) return;
    setErr(null); setEvents([]); setRun({ status: "RUNNING", symbol: s });
    try {
      const { run_id } = await api.committeeStart(s);
      let since = 0;
      for (;;) {
        await new Promise((r) => setTimeout(r, 2000));
        const r: any = await api.committeeRun(run_id, since);
        since = r.next_since;
        if (r.events.length) setEvents((e) => [...e, ...r.events]);
        setRun(r);
        if (r.status !== "RUNNING") break;
      }
    } catch (e) { setErr(e); setRun(null); }
  };

  const res = run?.result;
  const t = res?.trade_proposal;
  const pm = res?.portfolio_decision;
  const c = curOf(res?.symbol || sym);

  return (
    <div className="space-y-5">
      <PageHeader title="Committee"
        lead="Run the full 14-agent committee on any stock, the same process the autopilot uses: four analysts, a bull and bear debate, the lead trader, a three-way risk committee, hard risk limits and the portfolio manager. It takes 3 to 8 minutes and about 33k LongCat tokens. Analysis only: nothing is traded from this page."
        actions={
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); start(); }}>
            <input className="field w-64" list="committee-stocks" value={sym} onChange={(e) => setSym(e.target.value)}
              placeholder={market === "US" ? "Ticker, e.g. NVDA.US" : "NSE code, e.g. TATAMOTORS"} aria-label="Stock" />
            <datalist id="committee-stocks">{((stocks.data as any[]) || []).map((s) => <option key={s.symbol} value={s.symbol}>{s.company_name}</option>)}</datalist>
            <button className="btn-primary" disabled={busy}>{busy ? "Committee in session…" : "Convene committee"}</button>
          </form>} />
      <ErrorNote error={err || (run?.status === "FAILED" ? new Error(run.error) : null)} />

      {res && (
        <section className="panel space-y-4 p-5">
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="text-xl font-bold">{display(res.symbol)}</h2>
            <span className="text-muted">{res.company_name}</span>
            <Tag t={verdictTone(t?.action)}>{t?.action}</Tag>
            <Tag t={verdictTone(pm?.decision)}>Manager: {pm?.decision}</Tag>
          </div>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-6">
            <Stat label="Entry" value={money(t?.entry_price, c)} />
            <Stat label="Stop" value={num(t?.stop_loss)} valueClass="text-loss" />
            <Stat label="Target 1" value={num(t?.target_1)} valueClass="text-gain" />
            <Stat label="Target 2" value={num(t?.target_2)} valueClass="text-gain" />
            <Stat label="Confidence" value={t?.confidence != null ? `${Math.round(t.confidence * 100)}%` : "—"} />
            <Stat label="Cost" value={`${((res.brain?.tokens_this_run || 0) / 1000).toFixed(0)}k tokens`} sub={`${res.brain?.seconds}s · ${res.brain?.llm_calls_this_run} calls`} />
          </div>
          {t?.rationale && <p className="text-sm leading-relaxed">{t.rationale}</p>}
          {pm?.executive_memo && <p className="rounded border border-rule bg-sunk p-3 text-sm leading-relaxed"><span className="font-semibold">Portfolio manager: </span>{pm.executive_memo}</p>}
          <div className="grid gap-3 md:grid-cols-4">
            {Object.entries(res.analyst_reports || {}).map(([k, r]: any) => (
              <div key={k} className="rounded border border-rule p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold capitalize">{k}</span>
                  <Tag t={verdictTone(pick(r, "rating", "signal", "sentiment", "stance", "outlook"))}>{pick(r, "rating", "signal", "sentiment", "stance", "outlook") || "—"}</Tag>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-muted">{r?.summary}</p>
              </div>
            ))}
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            {(["bull_case", "bear_case"] as const).map((k) => {
              const b = res.debate?.[k];
              return (
                <div key={k} className={`rounded border p-3 ${k === "bull_case" ? "border-gain/30 bg-gain-soft" : "border-loss/30 bg-loss-soft"}`}>
                  <div className="text-sm font-semibold">{k === "bull_case" ? "Bull case" : "Bear case"} {b?.strength ? `· ${b.strength}` : ""}</div>
                  <p className="mt-1 text-xs leading-relaxed">{pick(b, "thesis", "argument", "summary", "case")}</p>
                </div>
              );
            })}
          </div>
        </section>
      )}

      <Panel title="Transcript" aside={run ? `${display(run.symbol)} · ${run.status}` : null}>
        {events.length ? <Transcript lines={events} /> : <Empty>{busy ? "Collecting live data…" : "Pick a stock and convene the committee to see every agent speak in turn."}</Empty>}
      </Panel>
    </div>
  );
}
