"use client";

import React, { useState } from "react";
import { Area, CartesianGrid, Line, ComposedChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { MARKET, curOf, display, money, num, pct, tone, useMarket } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad, verdictTone } from "@/components/ui";
import StockDrawer from "@/views/StockDrawer";

function sma(xs: number[], n: number, i: number) {
  if (i + 1 < n) return null;
  let s = 0;
  for (let k = i - n + 1; k <= i; k++) s += xs[k];
  return s / n;
}

export default function MarketsView() {
  const { market } = useMarket();
  const M = MARKET[market];
  const [symbol, setSymbol] = useState<string>(M.benchmark);
  const [drawer, setDrawer] = useState<string | null>(null);
  const idx = useLoad(() => api.indices(market), [market], 30000);
  const chartSym = (idx.data || []).some((i: any) => i.symbol === symbol) ? symbol : M.benchmark;
  const hist = useLoad(() => api.history(chartSym, 260), [chartSym]);
  const regime = useLoad(() => api.regime(market), [market], 120000);
  const breadth = useLoad(() => api.breadth(market), [market], 60000);
  const sectors = useLoad(() => api.sectors(market), [market], 60000);
  const stocks = useLoad(() => api.stocks(market), [market], 30000);
  const flows = useLoad(() => (market === "IN" ? api.flows() : Promise.resolve(null)), [market]);

  const closes = (hist.data || []).map((c: any) => c.close);
  const series = (hist.data || []).map((c: any, i: number) => ({
    d: String(c.timestamp).slice(0, 10), close: c.close, sma50: sma(closes, 50, i), sma200: sma(closes, 200, i),
  }));
  const last = closes.at(-1), first = closes[0];
  const r = regime.data as any;

  return (
    <div className="space-y-5">
      <PageHeader title={`${M.label} markets`}
        lead={market === "IN"
          ? "Live NSE/BSE data from Yahoo Finance and NSE India. Click an index to chart it, or a stock to open its file."
          : "Live NYSE/Nasdaq data from Yahoo Finance. Sectors are the Select Sector SPDR ETFs. Click a stock to open its file."} />

      <ErrorNote error={idx.error} onRetry={idx.reload} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {(idx.data || []).map((i: any) => (
          <button key={i.symbol} onClick={() => setSymbol(i.symbol)}
            className={`panel px-4 py-3 text-left transition-colors ${chartSym === i.symbol ? "border-lapis ring-1 ring-lapis" : "hover:border-lapis/50"}`}>
            <div className="truncate text-xs text-muted">{i.name}</div>
            <div className="mt-0.5 text-lg font-semibold">{num(i.current_value)}</div>
            <div className={`text-xs ${tone(i.percent_change)}`}>{pct(i.percent_change)} · {num(i.change)}</div>
          </button>
        ))}
        {idx.loading && !idx.data && <Loading what="Loading indices" />}
      </div>

      <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
        <Panel title={`${chartSym}, last ${series.length} sessions`}
          aside={last && first ? <span className={tone(last - first)}>{pct((last / first - 1) * 100)} over the period</span> : null}>
          {hist.error ? <ErrorNote error={hist.error} /> : !series.length ? <Loading what="Loading price history" /> : (
            <div className="h-[300px]">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={series} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
                  <CartesianGrid stroke="#E7EBEF" vertical={false} />
                  <XAxis dataKey="d" tick={{ fontSize: 11, fill: "#8B95A3" }} tickLine={false} axisLine={false} minTickGap={40} />
                  <YAxis domain={["auto", "auto"]} tick={{ fontSize: 11, fill: "#8B95A3" }} tickLine={false} axisLine={false} width={64}
                    tickFormatter={(v) => Number(v).toLocaleString("en-IN", { maximumFractionDigits: 0 })} />
                  <Tooltip contentStyle={{ border: "1px solid #DCE1E7", borderRadius: 6, fontSize: 12 }}
                    formatter={(v: any, n: any) => [num(v), n === "close" ? "Close" : n === "sma50" ? "50-day avg" : "200-day avg"]} />
                  <Area type="monotone" dataKey="close" stroke="#2547D0" strokeWidth={1.8} fill="#2547D0" fillOpacity={0.06} />
                  <Line type="monotone" dataKey="sma50" stroke="#9A6A0B" strokeWidth={1.2} dot={false} />
                  <Line type="monotone" dataKey="sma200" stroke="#5A6675" strokeWidth={1.2} strokeDasharray="4 3" dot={false} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          )}
          <div className="mt-2 flex gap-4 text-xs text-muted">
            <span><span className="mr-1 inline-block h-0.5 w-4 bg-lapis align-middle" />Close</span>
            <span><span className="mr-1 inline-block h-0.5 w-4 bg-caution align-middle" />50-day average</span>
            <span><span className="mr-1 inline-block h-0.5 w-4 border-t border-dashed border-muted align-middle" />200-day average</span>
          </div>
        </Panel>

        <Panel title="Market regime" aside={r ? `evidence ${Math.round(r.probability * 100)}% bullish · ${Math.round(r.confidence * 100)}% of signals had data` : null}>
          {regime.error ? <ErrorNote error={regime.error} /> : !r ? <Loading what="Reading the trend" /> : (
            <div className="space-y-3">
              <Tag t={verdictTone(r.regime)}>{r.regime.replace("_", " ")}</Tag>
              <ul className="space-y-1.5 text-sm">
                {r.drivers.filter((d: string) => !d.startsWith("Evidence")).map((d: string) => <li key={d} className="text-gain">+ <span className="text-ink">{d}</span></li>)}
                {r.risks.map((d: string) => <li key={d} className="text-loss">− <span className="text-ink">{d}</span></li>)}
              </ul>
              <p className="hint">Regime uses the 50/200-day averages, distance from the 52-week high, the 20-day return, {M.vix}, breadth{market === "IN" ? " and FII/DII flows" : ""}.</p>
            </div>
          )}
        </Panel>
      </div>

      <div className="grid gap-5 lg:grid-cols-3">
        <Panel title="Sectors today" className="lg:col-span-2" aside={market === "US" ? "Select Sector SPDR ETFs" : "NIFTY sector indices"}>
          {sectors.error ? <ErrorNote error={sectors.error} /> : !sectors.data ? <Loading /> : (
            <div className="grid gap-x-8 gap-y-2 sm:grid-cols-2">
              {[...sectors.data].sort((a: any, b: any) => b.percent_change - a.percent_change).map((s: any) => {
                const w = Math.min(100, Math.abs(s.percent_change) * 40);
                return (
                  <div key={s.sector_name} className="grid grid-cols-[1fr_4.5rem] items-center gap-3 text-sm">
                    <div className="min-w-0">
                      <div className="truncate">{s.sector_name}</div>
                      <div className="mt-1 h-1.5 rounded bg-sunk">
                        <div className={`h-1.5 rounded ${s.percent_change >= 0 ? "bg-gain" : "bg-loss"}`} style={{ width: `${w}%` }} />
                      </div>
                    </div>
                    <div className={`num ${tone(s.percent_change)}`}>{pct(s.percent_change)}</div>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>
        <div className="space-y-5">
          <Panel title="Breadth" aside={(breadth.data as any)?.universe}>
            {breadth.error ? <ErrorNote error={breadth.error} /> : !breadth.data ? <Loading /> : (
              <div className="grid grid-cols-3 gap-3">
                <Stat label="Advancing" value={(breadth.data as any).advances} valueClass="text-gain" />
                <Stat label="Declining" value={(breadth.data as any).declines} valueClass="text-loss" />
                <Stat label="A/D ratio" value={num((breadth.data as any).advance_decline_ratio)} />
              </div>
            )}
          </Panel>
          {market === "IN" && (
            <Panel title="Institutional flows" aside={(flows.data as any)?.date ? `NSE, ${(flows.data as any).date}` : null}>
              {flows.error ? <ErrorNote error={flows.error} /> : !flows.data ? <Loading /> : (
                <div className="grid grid-cols-3 gap-3">
                  <Stat label="FII net" value={money((flows.data as any).fii_net, "₹", 0)} sub="crore" valueClass={tone((flows.data as any).fii_net)} />
                  <Stat label="DII net" value={money((flows.data as any).dii_net, "₹", 0)} sub="crore" valueClass={tone((flows.data as any).dii_net)} />
                  <Stat label="Total" value={money((flows.data as any).total_institutional_net, "₹", 0)} sub="crore" valueClass={tone((flows.data as any).total_institutional_net)} />
                </div>
              )}
            </Panel>
          )}
        </div>
      </div>

      <Panel title={`Tracked ${market === "IN" ? "NSE" : "US"} large caps`} aside="Click a row for the company file" pad={false}>
        {stocks.error ? <div className="p-5"><ErrorNote error={stocks.error} /></div> : !stocks.data ? <div className="p-5"><Loading /></div> : (
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl">
              <thead><tr><th>Company</th><th className="num">Price</th><th className="num">Change</th><th className="num">Day range</th><th className="num">Volume</th></tr></thead>
              <tbody>
                {[...stocks.data].sort((a: any, b: any) => b.percent_change - a.percent_change).map((s: any) => (
                  <tr key={s.symbol} className="cursor-pointer" onClick={() => setDrawer(s.symbol)}>
                    <td><span className="font-semibold">{display(s.symbol)}</span> <span className="text-muted">{s.company_name}</span></td>
                    <td className="num">{money(s.last_price, curOf(s.symbol))}</td>
                    <td className={`num ${tone(s.percent_change)}`}>{pct(s.percent_change)}</td>
                    <td className="num text-muted">{num(s.low)} – {num(s.high)}</td>
                    <td className="num text-muted">{Number(s.volume).toLocaleString("en-IN")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!stocks.data.length && <Empty>No quotes came back from Yahoo.</Empty>}
          </div>
        )}
      </Panel>

      {drawer && <StockDrawer symbol={drawer} onClose={() => setDrawer(null)} />}
    </div>
  );
}
