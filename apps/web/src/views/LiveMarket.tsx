"use client";

import React from "react";
import { api } from "@/lib/api";
import { num, pct, tone } from "@/lib/market";
import { ErrorNote, Loading, PageHeader, Panel, Stat, useLoad } from "@/components/ui";

const heat = (v: number) => {
  const a = Math.min(1, Math.abs(v) / 2.5);
  return v >= 0 ? `rgba(22,163,74,${0.12 + a * 0.55})` : `rgba(220,38,38,${0.12 + a * 0.55})`;
};

function Movers({ title, rows }: { title: string; rows: any[] }) {
  return (
    <Panel title={title} pad={false}>
      <table className="w-full text-sm">
        <tbody>
          {rows.map((s) => (
            <tr key={s.symbol} className="border-t border-rule first:border-0">
              <td className="px-4 py-1.5"><div className="font-semibold">{s.symbol}</div><div className="text-xs text-muted">{s.industry}</div></td>
              <td className="num px-2">{num(s.last)}</td>
              <td className={`num px-4 font-semibold ${tone(s.change_pct)}`}>{pct(s.change_pct)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

export default function LiveMarketView() {
  const q = useLoad(() => api.liveMarket(), [], 5000);
  const x = q.data as any;
  if (q.error && !x) return <ErrorNote error={q.error} onRetry={q.reload} />;
  if (!x) return <Loading what="Loading the live market from Upstox" />;
  const b = x.breadth;
  const total = Math.max(1, b.advancing + b.declining + b.unchanged);
  return (
    <div className="space-y-5">
      <PageHeader title="Live market" lead={`Official NSE data from Upstox, refreshed every 5 seconds. Updated ${String(x.at).slice(11, 19)}.`} />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {x.indices.map((i: any) => (
          <div key={i.name} className="rounded-lg border border-rule bg-surface p-3">
            <div className="text-xs text-muted">{i.name}</div>
            <div className="text-lg font-semibold">{num(i.last)}</div>
            <div className={`text-sm font-semibold ${i.name === "India VIX" ? tone(-(i.change_pct || 0)) : tone(i.change_pct)}`}>{pct(i.change_pct)}</div>
          </div>
        ))}
      </div>

      <Panel title="Market breadth" aside={`${b.stocks} stocks (NIFTY 500)`}>
        <div className="flex h-4 overflow-hidden rounded">
          <div className="bg-gain" style={{ width: `${(b.advancing / total) * 100}%` }} />
          <div className="bg-rule" style={{ width: `${(b.unchanged / total) * 100}%` }} />
          <div className="bg-loss" style={{ width: `${(b.declining / total) * 100}%` }} />
        </div>
        <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
          <Stat label="Advancing" value={b.advancing} valueClass="text-gain" />
          <Stat label="Declining" value={b.declining} valueClass="text-loss" />
          <Stat label="Advance / decline" value={b.ad_ratio ?? "—"} />
          <Stat label="Above VWAP" value={`${b.above_vwap}`} sub={`of ${b.stocks}`} />
          <Stat label="Near 52-week high" value={b.near_52w_high} valueClass="text-gain" />
          <Stat label="Near 52-week low" value={b.near_52w_low} valueClass="text-loss" />
          <Stat label="Circuit (upper / lower)" value={`${b.at_upper_circuit} / ${b.at_lower_circuit}`} />
        </div>
      </Panel>

      <Panel title="Sector heatmap" aside="average move of the stocks in each industry">
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-6">
          {x.heatmap.map((h: any) => (
            <div key={h.industry} className="rounded-md p-2.5" style={{ background: heat(h.avg_change_pct) }}>
              <div className="truncate text-sm font-semibold">{h.industry}</div>
              <div className="text-lg font-bold">{pct(h.avg_change_pct)}</div>
              <div className="text-xs text-ink/70">{h.up} of {h.stocks} up</div>
            </div>
          ))}
        </div>
        {x.sectors.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2 text-sm">
            {x.sectors.map((s: any) => (
              <span key={s.name} className="rounded border border-rule px-2 py-1">{s.name.replace("Nifty ", "")} <b className={tone(s.change_pct)}>{pct(s.change_pct)}</b></span>
            ))}
          </div>
        )}
      </Panel>

      <div className="grid gap-5 lg:grid-cols-3">
        <Movers title="Top gainers" rows={x.gainers} />
        <Movers title="Top losers" rows={x.losers} />
        <Panel title="Volume shockers" aside="2× or more of normal volume" pad={false}>
          <table className="w-full text-sm"><tbody>
            {x.volume_shockers.length === 0 && <tr><td className="px-4 py-3 text-muted">None yet today.</td></tr>}
            {x.volume_shockers.map((s: any) => (
              <tr key={s.symbol} className="border-t border-rule first:border-0">
                <td className="px-4 py-1.5 font-semibold">{s.symbol}</td>
                <td className="num px-2 font-semibold">{s.vol_x}×</td>
                <td className={`num px-4 ${tone(s.change_pct)}`}>{pct(s.change_pct)}</td>
              </tr>
            ))}
          </tbody></table>
        </Panel>
      </div>

      {x.global?.length > 0 && (
        <Panel title="Global cues" aside="last close (delayed)">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {x.global.map((g: any) => (
              <div key={g.symbol}><div className="text-xs text-muted">{g.name}</div><div className="font-semibold">{num(g.last)}</div><div className={`text-sm ${tone(g.change_pct)}`}>{pct(g.change_pct)}</div></div>
            ))}
          </div>
        </Panel>
      )}
    </div>
  );
}
