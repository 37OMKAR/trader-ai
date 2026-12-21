"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { display, useMarket } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Tag, verdictTone } from "@/components/ui";

function Block({ v }: { v: any }) {
  if (v == null || v === "") return <p className="text-sm text-muted">Nothing found.</p>;
  if (Array.isArray(v)) {
    if (!v.length) return <p className="text-sm text-muted">Nothing found.</p>;
    return <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed">{v.map((x, i) => <li key={i}>{typeof x === "string" ? x : x.title || x.text || x.finding || JSON.stringify(x)}</li>)}</ul>;
  }
  if (typeof v === "object") return <dl className="space-y-1 text-sm">{Object.entries(v).map(([k, x]) => <div key={k}><dt className="inline text-muted">{k.replace(/_/g, " ")}: </dt><dd className="inline">{typeof x === "string" ? x : JSON.stringify(x)}</dd></div>)}</dl>;
  return <p className="whitespace-pre-wrap text-sm leading-relaxed">{String(v)}</p>;
}

export default function ResearchView() {
  const { market } = useMarket();
  const [sym, setSym] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [r, setR] = useState<any>(null);
  const web = React.useRef<any>(null);
  const [webOk, setWebOk] = useState<boolean | null>(null);
  React.useEffect(() => { api.webCheck().then((w: any) => { web.current = w; setWebOk(!!w.working); }).catch(() => setWebOk(false)); }, []);

  const go = async () => {
    const s = sym.trim().toUpperCase();
    if (!s) return;
    setBusy(true); setErr(null); setR(null);
    try { setR(await api.research(s)); } catch (e) { setErr(e); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Company research"
        lead="A deep dive on one company: live web and news search (Decodo), filings and management commentary, summarised by LongCat with every source listed."
        actions={
          <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); go(); }}>
            <input className="field w-64" value={sym} onChange={(e) => setSym(e.target.value)} placeholder={market === "US" ? "Ticker, e.g. AAPL.US" : "NSE code, e.g. INFY"} aria-label="Company" />
            <button className="btn-primary" disabled={busy || !sym.trim()}>{busy ? "Researching…" : "Research"}</button>
          </form>} />
      {webOk === false && (
        <div className="rounded border border-caution/30 bg-caution-soft px-4 py-3 text-sm text-caution">
          Web search is not connected yet, so research uses company data and news feeds only. Paste your Decodo key under Settings → Connections.
        </div>
      )}
      <ErrorNote error={err} />
      {busy && <Loading what="Searching the web and reading sources (up to a minute)" />}
      {!r && !busy && <Panel><Empty>Enter a stock to research.</Empty></Panel>}
      {r && (
        <>
          <section className="panel flex flex-wrap items-center gap-3 p-5">
            <h2 className="text-xl font-bold">{display(r.symbol || sym)}</h2>
            {r.research_grade && <Tag t={verdictTone(String(r.research_grade))}>Grade {String(r.research_grade)}</Tag>}
          </section>
          {r.llm_synthesis && <Panel title="Synthesis"><Block v={r.llm_synthesis} /></Panel>}
          <div className="grid gap-5 xl:grid-cols-3">
            <Panel title="Key findings"><Block v={r.executive_findings} /></Panel>
            <Panel title="Management guidance"><Block v={r.management_guidance} /></Panel>
            <Panel title="Risk factors"><Block v={r.identified_risk_factors} /></Panel>
          </div>
          <Panel title="Sources">
            {(r.research_sources || []).length ? (
              <ol className="list-decimal space-y-1 pl-5 text-sm">
                {r.research_sources.map((s: any, i: number) => {
                  const url = typeof s === "string" ? s : s.url;
                  return <li key={i}><a className="text-lapis underline-offset-2 hover:underline" href={url} target="_blank" rel="noreferrer">{(typeof s === "object" && s.title) || url}</a></li>;
                })}
              </ol>
            ) : <Empty>No sources returned.</Empty>}
          </Panel>
        </>
      )}
    </div>
  );
}
