"use client";

import React, { useMemo, useState } from "react";
import { api } from "@/lib/api";
import { MARKET, display, money, num, pct, tone, useMarket, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Seg, Stat, Tag, useLoad } from "@/components/ui";
import StockDrawer from "@/views/StockDrawer";

type B = "all" | "large" | "mid" | "small";
const LISTS = { IN: "NIFTY 100 (large), Midcap 150 (mid), Smallcap 250 (small)", US: "S&P 500 (large), MidCap 400 (mid), SmallCap 600 (small)" };

export default function ScannerView() {
  const { market } = useMarket();
  const r = useLoad(() => api.scan(market, true), [market], 120000);
  const [bucket, setBucket] = useState<B>("all");
  const [uptrendOnly, setUptrendOnly] = useState(true);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [drawer, setDrawer] = useState<string | null>(null);
  const x = r.data as any;
  const missing = (r.error as any)?.status === 404;
  const c = market === "US" ? "$" : "₹";

  const rows = useMemo(() => {
    if (!x) return [];
    const all = (bucket === "all" ? ["large", "mid", "small"] : [bucket]).flatMap((b) => x.top[b] || []);
    return all.filter((row: any) => (!uptrendOnly || row.above_sma50) && (!q || `${row.symbol} ${row.name}`.toLowerCase().includes(q.toLowerCase())))
      .sort((a: any, b: any) => (b.score ?? 0) - (a.score ?? 0));
  }, [x, bucket, uptrendOnly, q]);

  const screen = async () => {
    setBusy(true); setErr(null);
    try { r.setData(await api.scanNow(market, true)); } catch (e) { setErr(e); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-5">
      <PageHeader title={`${MARKET[market].label} market scanner`}
        lead={`Every stock in the ${LISTS[market]}, ranked inside its size bucket on 12-1 month momentum (40%), 3-month return against the ${MARKET[market].benchmark} (25%), closeness to the 52-week high (20%) and a volume surge (15%). The autopilot runs this at the start of every cycle and sends the top large, mid and small cap to the committee. It costs no LLM tokens.`}
        actions={<button className="btn-primary" disabled={busy} onClick={screen}>{busy ? "Screening every stock…" : "Screen now"}</button>} />
      <ErrorNote error={err || (!missing ? r.error : null)} onRetry={r.reload} />

      {missing && !x ? <Panel><Empty action={<button className="btn-quiet" disabled={busy} onClick={screen}>{busy ? "Screening…" : "Screen now"}</button>}>No {MARKET[market].label} scan yet. It runs automatically while this exchange is open.</Empty></Panel>
        : !x ? <Loading /> : (
        <>
          <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-6">
            <Stat label="Stocks screened" value={x.funnel.universe} />
            <Stat label="Liquid" value={x.funnel.universe - x.funnel.no_data - x.funnel.illiquid_or_short} sub={market === "IN" ? "≥ ₹5 cr a day" : "≥ $10M a day"} />
            <Stat label="In an uptrend" value={x.funnel.candidates} sub="above 50-day average" />
            <Stat label="Below trend" value={x.funnel.below_trend} />
            <Stat label="No price data" value={x.funnel.no_data} valueClass={x.funnel.no_data ? "text-caution" : ""} />
            <Stat label="Scanned" value={when(x.scanned_at).slice(11)} sub={`${when(x.scanned_at).slice(0, 10)} · ${x.seconds}s`} />
          </section>

          <Panel title={`${rows.length} stocks`} aside={x.source} pad={false}>
            <div className="flex flex-wrap items-center gap-3 px-5 pt-4">
              <Seg label="Size" value={bucket} onChange={setBucket} options={[{ value: "all", label: "All sizes" }, { value: "large", label: "Large" }, { value: "mid", label: "Mid" }, { value: "small", label: "Small" }]} />
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-[#2547D0]" checked={uptrendOnly} onChange={(e) => setUptrendOnly(e.target.checked)} />Uptrend only</label>
              <input className="field w-56" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a stock" aria-label="Find a stock" />
            </div>
            <div className="overflow-x-auto px-5 pb-3 pt-2">
              <table className="tbl">
                <thead><tr><th>Stock</th><th>Size</th><th className="num">Score</th><th className="num">Price</th><th className="num">12-1m</th><th className="num">3m vs index</th><th className="num">Of 52w high</th><th className="num">Volume surge</th><th className="num">Today</th><th className="num">Traded / day</th><th>Trend</th></tr></thead>
                <tbody>
                  {rows.slice(0, 400).map((row: any) => (
                    <tr key={row.symbol} className="cursor-pointer" onClick={() => setDrawer(row.symbol)}>
                      <td><span className="font-semibold">{display(row.symbol)}</span> <span className="text-xs text-muted">{row.name}</span></td>
                      <td className="text-muted">{row.bucket}</td>
                      <td className="num font-semibold">{num(row.score, 1)}</td>
                      <td className="num">{money(row.price, c)}</td>
                      <td className={`num ${tone(row.mom_12_1)}`}>{pct(row.mom_12_1 * 100, 0)}</td>
                      <td className={`num ${tone(row.rel_3m)}`}>{pct(row.rel_3m * 100, 1)}</td>
                      <td className="num">{num(row.near_high * 100, 0)}%</td>
                      <td className="num">{num(row.vol_surge, 2)}×</td>
                      <td className={`num ${tone(row.ret_1d)}`}>{pct(row.ret_1d * 100, 2)}</td>
                      <td className="num text-muted">{market === "IN" ? `₹${num(row.adtv / 1e7, 0)} cr` : `$${num(row.adtv / 1e6, 0)}M`}</td>
                      <td>{row.above_sma50 ? <Tag t="gain">up</Tag> : <Tag t="loss">down</Tag>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!rows.length && <Empty>No stock matches these filters.</Empty>}
            </div>
          </Panel>
          <p className="hint">The score decides what the committee looks at, not what the fund buys. Click any row for the company file.</p>
        </>
      )}
      {drawer && <StockDrawer symbol={drawer} onClose={() => setDrawer(null)} />}
    </div>
  );
}
