"use client";

import React, { useState } from "react";
import { api, Market } from "@/lib/api";
import { when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Tag, useLoad } from "@/components/ui";

const KIND: Record<string, string> = { hourly: "Hourly report", close: "End-of-day report", now: "Report on request" };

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
        lead="Hermes, head of the firm, reports to you every hour while a market is open and again after each close, written only from the firm's own records: money made and lost, what each agency did, what worked, open risk, and the plan. Reports also go to Telegram when it is connected."
        actions={<>
          <button className="btn-primary" disabled={!!busy} onClick={() => ask("IN")}>{busy === "IN" ? "Hermes is writing…" : "Report on India now"}</button>
          <button className="btn-quiet" disabled={!!busy} onClick={() => ask("US")}>{busy === "US" ? "Hermes is writing…" : "Report on US now"}</button>
        </>} />
      <ErrorNote error={err || r.error} />
      {!r.data ? <Loading /> : !list.length ? <Panel><Empty>No reports yet. The first arrives within the hour while a market is open, or ask for one now.</Empty></Panel> : (
        <div className="space-y-4">
          {list.map((x) => (
            <Panel key={x.id} title={<span className="flex items-center gap-2">{KIND[x.kind] || x.kind} <Tag t="lapis">{x.market === "IN" ? "India" : "US"}</Tag></span>} aside={when(x.created_at)}>
              <div className="whitespace-pre-wrap text-sm leading-relaxed">{x.text}</div>
            </Panel>
          ))}
        </div>
      )}
    </div>
  );
}
