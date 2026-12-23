"use client";

import React from "react";
import { api } from "@/lib/api";
import { num, pct, tone } from "@/lib/market";
import { ErrorNote, Loading, PageHeader, Panel, useLoad } from "@/components/ui";

export default function CommoditiesView() {
  const q = useLoad(() => api.liveCommodities(), [], 5000);
  const lab = useLoad(() => api.commodityLab(), [], 60000);
  const dk = useLoad(() => api.commodityDesk(), [], 15000);
  const D = dk.data as any;
  const x = q.data as any;
  const L = lab.data as any;
  if (q.error && !x) return <ErrorNote error={q.error} onRetry={q.reload} />;
  if (!x) return <Loading what="Loading MCX from Upstox" />;
  return (
    <div className="space-y-5">
      <PageHeader title="Commodities (MCX)" lead={`Gold, silver, crude oil, natural gas and base metals: the nearest futures contract, live from Upstox. ${x.note} Updated ${String(x.at).slice(11, 19)}.`} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {x.rows.map((r: any) => {
          const range = r.high && r.low && r.high > r.low ? ((r.last - r.low) / (r.high - r.low)) * 100 : null;
          return (
            <div key={r.symbol} className="rounded-lg border border-rule bg-surface p-4">
              <div className="flex items-baseline justify-between"><div className="font-semibold">{r.name}</div><div className="text-xs text-muted">{r.contract}</div></div>
              <div className="mt-1 text-2xl font-bold">{num(r.last)}</div>
              <div className={`text-sm font-semibold ${tone(r.change_pct)}`}>{pct(r.change_pct)}</div>
              {range != null && (
                <div className="mt-3">
                  <div className="relative h-1.5 rounded bg-rule"><div className="absolute -top-1 h-3.5 w-1 rounded bg-ink" style={{ left: `${range}%` }} /></div>
                  <div className="mt-1 flex justify-between text-xs text-muted"><span>low {num(r.low)}</span><span>high {num(r.high)}</span></div>
                </div>
              )}
              <div className="mt-2 text-xs text-muted">OI {(r.oi || 0).toLocaleString("en-IN")}{r.oi_change_pct != null && <> (<span className={tone(r.oi_change_pct)}>{pct(r.oi_change_pct)}</span>)</>} · lot {r.lot_size}{r.buildup ? ` · ${r.buildup}` : ""}</div>
            </div>
          );
        })}
      </div>
      {D && (
        <Panel title="MCX commodities desk (paper book)" aside={D.session?.open ? `on shift until ${D.session.close}` : "MCX closed: off shift"}>
          <p className="mb-3 text-sm text-muted">
            Its own ₹10 lakh paper book. It trades the nearest futures contract on the five day-desk setups, sized in lots, at half risk while
            you keep every desk forced on, and is flat before MCX closes. Equity ₹{num(D.equity)} · realized{" "}
            <span className={`font-semibold ${tone(D.total_realized)}`}>₹{num(D.total_realized)}</span>
            {D.today ? <> · today {D.today.trades} trades, <span className={tone(D.today.realized)}>₹{num(D.today.realized)}</span></> : null}
            {!D.enabled && <> · <b>off</b> (turn on “force every desk” to run it)</>}
          </p>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {Object.values(D.teams || {}).map((t: any) => (
              <div key={t.desk} className="rounded-lg border border-rule p-3 text-sm">
                <div className="font-semibold">{t.desk}</div>
                <div className="text-muted">{t.trades} trades · {t.wins} wins · P&L <span className={tone(t.pnl)}>₹{num(t.pnl)}</span> · today {t.today_trades} (<span className={tone(t.today_pnl)}>₹{num(t.today_pnl)}</span>)</div>
                {t.open.map((p: any) => (
                  <div key={p.trade_id} className="mt-1 text-xs">Open: {p.side} {String(p.symbol).replace("MCX:", "")} {p.lots} lot(s) at {num(p.entry_price)}, stop {num(p.stop)}, target {num(p.target)}</div>
                ))}
              </div>
            ))}
          </div>
          {D.recent_trades?.length > 0 && (
            <table className="mt-3 w-full text-sm"><thead className="text-left text-xs text-muted"><tr><th className="py-1">Time</th><th>Contract</th><th>Side</th><th className="text-right">Lots</th><th className="text-right">Entry</th><th className="text-right">Exit</th><th className="text-right">P&L</th><th className="pl-3">Why</th></tr></thead>
              <tbody>{D.recent_trades.slice(0, 15).map((t: any) => (
                <tr key={t.trade_id} className="border-t border-rule"><td className="py-1.5">{String(t.entry_time).slice(11, 16)}</td><td>{String(t.symbol).replace("MCX:", "")}</td><td>{t.side}</td>
                  <td className="num">{t.lots}</td><td className="num">{num(t.entry_price)}</td><td className="num">{t.exit_price != null ? num(t.exit_price) : "open"}</td>
                  <td className={`num ${tone(t.pnl)}`}>{t.pnl != null ? `₹${num(t.pnl)}` : "—"}</td><td className="pl-3 text-xs text-muted">{t.why}</td></tr>))}</tbody></table>
          )}
        </Panel>
      )}
      {L?.setups && (
        <Panel title="Strategy Lab on commodities" aside={L.run_at ? `tested ${String(L.run_at).slice(0, 16).replace("T", " ")}` : ""}>
          <p className="mb-2 text-sm text-muted">Every day-desk setup replayed on each contract's 5-minute history with futures costs. A commodity desk trades only a setup that made money here.</p>
          <table className="w-full text-sm"><thead className="text-left text-xs text-muted"><tr><th className="py-1">Setup</th><th className="text-right">Trades</th><th className="text-right">Win %</th><th className="text-right">R / trade</th><th className="pl-3">Verdict</th></tr></thead>
            <tbody>{Object.entries(L.setups).map(([k, v]: any) => (
              <tr key={k} className="border-t border-rule"><td className="py-1.5">{v.label}</td><td className="num">{v.signals}</td><td className="num">{v.win_rate_pct ?? "—"}</td>
                <td className={`num font-semibold ${tone(v.expectancy_R)}`}>{v.expectancy_R ?? "—"}</td><td className="pl-3 text-xs text-muted">{v.why}</td></tr>))}</tbody></table>
        </Panel>
      )}
    </div>
  );
}
