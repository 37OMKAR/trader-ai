"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { num, pct, tone, useMarket } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad, verdictTone } from "@/components/ui";

export default function OptionsView() {
  const { market } = useMarket();
  const [sym, setSym] = useState("NIFTY");
  const uni = useLoad(() => api.fnoUniverse(), []);
  const ch = useLoad(() => (market === "IN" ? api.chain(sym, 21) : Promise.resolve(null)), [sym, market], 60000);
  const c = ch.data as any;

  if (market === "US") {
    return (
      <div className="space-y-5">
        <PageHeader title="Options chain" />
        <Panel><Empty>Options data comes from NSE, so this page covers Indian indices and F&O stocks only. Switch the market to India at the top to use it.</Empty></Panel>
      </div>
    );
  }

  const maxOi = c ? Math.max(1, ...c.strikes.flatMap((r: any) => [r.call.open_interest || 0, r.put.open_interest || 0])) : 1;

  return (
    <div className="space-y-5">
      <PageHeader title="Options chain"
        lead="Live NSE option chain for the nearest expiry, refreshed every minute. Bars show open interest: the strikes where most contracts sit often act as support (puts) and resistance (calls)."
        actions={
          <select className="field w-56" value={sym} onChange={(e) => setSym(e.target.value)} aria-label="Underlying">
            {((uni.data || [{ symbol: "NIFTY", name: "NIFTY 50" }]) as any[]).map((u) => <option key={u.symbol} value={u.symbol}>{u.symbol}{u.name && u.name !== u.symbol ? ` · ${u.name}` : ""}</option>)}
          </select>} />

      <ErrorNote error={ch.error} onRetry={ch.reload} />
      {!c && !ch.error && <Loading what="Fetching the chain from NSE" />}
      {c && (
        <>
          <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-6">
            <Stat label="Spot" value={num(c.spot_price)} />
            <Stat label="Expiry" value={c.expiry_date} />
            <Stat label="ATM strike" value={num(c.atm_strike, 0)} />
            <Stat label="Put/call OI" value={num(c.pcr_oi)} sub={c.pcr_oi > 1 ? "more puts written" : "more calls written"} />
            <Stat label="Max pain" value={num(c.max_pain, 0)} sub="strike where option buyers lose most" />
            <div><div className="text-xs text-muted">Read</div><div className="mt-1"><Tag t={verdictTone(c.sentiment)}>{c.sentiment || "—"}</Tag></div></div>
          </section>

          <Panel title={`${c.symbol} · ${c.strikes.length} strikes around the money`} pad={false}>
            <div className="overflow-x-auto px-5 pb-3">
              <table className="tbl">
                <thead>
                  <tr><th className="num">Call OI</th><th className="num">OI chg</th><th className="num">IV</th><th className="num">LTP</th>
                    <th className="text-center">Strike</th>
                    <th className="num">LTP</th><th className="num">IV</th><th className="num">OI chg</th><th className="num">Put OI</th></tr>
                </thead>
                <tbody>
                  {c.strikes.map((r: any) => {
                    const atm = r.strike_price === c.atm_strike;
                    const itmCall = r.strike_price < c.spot_price;
                    return (
                      <tr key={r.strike_price} className={atm ? "bg-lapis-soft" : ""}>
                        <td className={`num relative ${itmCall ? "bg-sunk" : ""}`}>
                          <span className="absolute inset-y-1 right-0 bg-loss/15" style={{ width: `${(r.call.open_interest || 0) / maxOi * 100}%` }} />
                          <span className="relative">{(r.call.open_interest || 0).toLocaleString("en-IN")}</span>
                        </td>
                        <td className={`num ${tone(r.call.oi_change)}`}>{(r.call.oi_change || 0).toLocaleString("en-IN")}</td>
                        <td className="num text-muted">{num(r.call.iv, 1)}</td>
                        <td className="num">{num(r.call.ltp)} <span className={`text-xs ${tone(r.call.change_pct)}`}>{pct(r.call.change_pct, 0)}</span></td>
                        <td className="text-center font-semibold">{num(r.strike_price, 0)}</td>
                        <td className="num">{num(r.put.ltp)} <span className={`text-xs ${tone(r.put.change_pct)}`}>{pct(r.put.change_pct, 0)}</span></td>
                        <td className="num text-muted">{num(r.put.iv, 1)}</td>
                        <td className={`num ${tone(r.put.oi_change)}`}>{(r.put.oi_change || 0).toLocaleString("en-IN")}</td>
                        <td className={`num relative ${!itmCall ? "bg-sunk" : ""}`}>
                          <span className="absolute inset-y-1 left-0 bg-gain/15" style={{ width: `${(r.put.open_interest || 0) / maxOi * 100}%` }} />
                          <span className="relative">{(r.put.open_interest || 0).toLocaleString("en-IN")}</span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="hint mt-3">Shaded cells are in the money. The highlighted row is the at-the-money strike. IV in %.</p>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}
