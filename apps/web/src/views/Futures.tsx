"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { num, pct, tone } from "@/lib/market";
import { ErrorNote, Loading, PageHeader, Panel, Seg, useLoad } from "@/components/ui";

const KINDS = ["All", "Long build-up", "Short build-up", "Short covering", "Long unwinding"] as const;
const MEANING: Record<string, string> = {
  "Long build-up": "price up, open interest up: fresh buying",
  "Short build-up": "price down, open interest up: fresh selling",
  "Short covering": "price up, open interest down: sellers exiting",
  "Long unwinding": "price down, open interest down: buyers exiting",
};
const COLOR: Record<string, string> = { "Long build-up": "text-gain", "Short covering": "text-gain", "Short build-up": "text-loss", "Long unwinding": "text-loss" };

export default function FuturesView() {
  const q = useLoad(() => api.liveFutures(), [], 10000);
  const [k, setK] = useState<(typeof KINDS)[number]>("All");
  const x = q.data as any;
  if (q.error && !x) return <ErrorNote error={q.error} onRetry={q.reload} />;
  if (!x) return <Loading what="Loading every F&O future from Upstox" />;
  const rows = x.rows.filter((r: any) => k === "All" || r.buildup === k);
  return (
    <div className="space-y-5">
      <PageHeader title="Futures and open interest" lead={`Near-month futures for all ${x.count} NSE F&O stocks and indices, live from Upstox. Open interest shows where big money is adding or closing positions. Updated ${String(x.at).slice(11, 19)}.`} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {Object.keys(MEANING).map((m) => (
          <button key={m} onClick={() => setK(m as any)} className={`rounded-lg border p-3 text-left ${k === m ? "border-lapis" : "border-rule"} bg-surface`}>
            <div className={`text-2xl font-bold ${COLOR[m]}`}>{x.summary[m] ?? 0}</div>
            <div className="font-semibold">{m}</div>
            <div className="text-xs text-muted">{MEANING[m]}</div>
          </button>
        ))}
      </div>
      <Panel title="All futures" aside={<Seg label="Show" value={k} options={KINDS.map((v) => ({ value: v, label: v }))} onChange={setK} />} pad={false}>
        <div className="max-h-[70vh] overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-left text-xs text-muted"><tr>
              <th className="px-4 py-2">Underlying</th><th className="px-2 text-right">Future</th><th className="px-2 text-right">Change</th>
              <th className="px-2 text-right">Spot</th><th className="px-2 text-right">Premium</th><th className="px-2 text-right">Open interest</th>
              <th className="px-2 text-right">OI change</th><th className="px-4">Build-up</th></tr></thead>
            <tbody>
              {rows.map((r: any) => (
                <tr key={r.underlying} className="border-t border-rule">
                  <td className="px-4 py-1.5"><div className="font-semibold">{r.underlying}</div><div className="text-xs text-muted">{r.contract} · lot {r.lot_size}</div></td>
                  <td className="num px-2">{num(r.last)}</td>
                  <td className={`num px-2 ${tone(r.change_pct)}`}>{pct(r.change_pct)}</td>
                  <td className="num px-2 text-muted">{r.spot != null ? num(r.spot) : "—"}</td>
                  <td className="num px-2">{r.basis_pct != null ? `${r.basis_pct.toFixed(2)}%` : "—"}</td>
                  <td className="num px-2">{(r.oi || 0).toLocaleString("en-IN")}</td>
                  <td className={`num px-2 font-semibold ${tone(r.oi_change_pct)}`}>{pct(r.oi_change_pct)}</td>
                  <td className={`px-4 font-semibold ${COLOR[r.buildup] || "text-muted"}`}>{r.buildup || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </div>
  );
}
