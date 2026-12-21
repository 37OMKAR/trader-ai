"use client";

import React from "react";
import { api, Market } from "@/lib/api";
import { display, money, num, pct, tone, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad } from "@/components/ui";

function Book({ market, d }: { market: Market; d: any }) {
  const c = market === "US" ? "$" : "₹";
  const today = d.days.at(-1);
  const trades = [...d.recent_trades].reverse();
  const status = useLoad(() => api.status(market), [market], 60000);
  const st = status.data as any;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-baseline gap-3 border-b border-rule pb-2">
        <h2 className="text-xl font-bold">{market === "IN" ? "India book (NSE, ₹)" : "US book (NYSE/Nasdaq, $)"}</h2>
        {st && <span className={`text-sm ${st.is_open ? "text-gain" : "text-muted"}`}>
          {st.is_open ? "Market open: trading" : `Market closed · opens ${String(st.next_open || "").slice(0, 16)}${market === "US" ? " (20:00 IST)" : ""}`}</span>}
      </div>
      <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-5">
        <Stat label={`${market === "IN" ? "India" : "US"} desk equity`} value={money(d.equity, c, 0)} sub={`started ${money(d.capital, c, 0)}`} />
        <Stat label="Realised since start" value={money(d.total_realized, c, 0)} sub={pct(d.return_pct, 2)} valueClass={tone(d.total_realized)} />
        <Stat label="Today" value={today ? money(today.realized, c, 0) : "—"} sub={today ? `${today.trades} closed · fees ${money(today.fees, c, 0)}` : "no trades yet"} valueClass={tone(today?.realized)} />
        <Stat label="Win rate" value={d.win_rate_pct != null ? `${d.win_rate_pct}%` : "—"} sub={`${d.trades} closed trades`} />
        <Stat label="Open now" value={d.open.length} sub={today?.halted ? "halted: daily loss limit" : "max 8"} valueClass={today?.halted ? "text-loss" : ""} />
      </section>

      <Panel title="Open positions" aside="checked every minute; squared off 15 min before the close" pad={false}>
        {d.open.length ? (
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl">
              <thead><tr><th>Stock</th><th>Side</th><th className="num">Qty</th><th className="num">Entry</th><th className="num">Stop</th><th className="num">Target</th><th>Opened</th><th>Why</th></tr></thead>
              <tbody>
                {d.open.map((p: any) => (
                  <tr key={p.trade_id}>
                    <td className="font-semibold">{display(p.symbol)}</td>
                    <td><Tag t={p.side === "LONG" ? "gain" : "loss"}>{p.side === "LONG" ? "Long" : "Short"}</Tag></td>
                    <td className="num">{p.quantity}</td>
                    <td className="num">{num(p.entry_price)}</td>
                    <td className="num text-loss">{num(p.stop)}{p.moved_to_breakeven ? " (at entry)" : ""}</td>
                    <td className="num text-gain">{num(p.target)}</td>
                    <td className="text-muted">{when(p.entry_time).slice(11)}</td>
                    <td className="max-w-md text-xs text-muted">{p.why}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="p-5"><Empty>No open positions. {st && !st.is_open ? "Everything is squared off before the close; the desk resumes when this market opens." : "The desk checks every 5-minute bar and opens a position when all its rules agree."}</Empty></div>}
      </Panel>

      <Panel title="Trade blotter" aside="every buy, short and exit, newest first" pad={false}>
        {trades.length ? (
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl">
              <thead><tr><th>Opened</th><th>Stock</th><th>Side</th><th className="num">Qty</th><th className="num">Entry</th><th className="num">Exit</th><th>Exit reason</th><th className="num">P&L</th></tr></thead>
              <tbody>
                {trades.map((t: any) => (
                  <tr key={t.trade_id} title={t.why}>
                    <td className="text-muted">{when(t.entry_time)}</td>
                    <td className="font-semibold">{display(t.symbol)}</td>
                    <td><Tag t={t.side === "LONG" ? "gain" : "loss"}>{t.side === "LONG" ? "Buy" : "Short"}</Tag></td>
                    <td className="num">{t.quantity}</td>
                    <td className="num">{num(t.entry_price)}</td>
                    <td className="num">{t.exit_price != null ? num(t.exit_price) : "open"}</td>
                    <td className="text-muted">{t.exit_reason ? t.exit_reason.replace("_", " ").toLowerCase() : "—"}</td>
                    <td className={`num ${tone(t.pnl)}`}>{t.pnl != null ? `${money(t.pnl, c, 0)} (${pct(t.pnl_pct)})` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <div className="p-5"><Empty>{market === "US" ? "No US trades yet: the desk starts when NYSE opens at 20:00 IST." : "No trades yet."}</Empty></div>}
      </Panel>

      {d.days.length > 0 && (
        <Panel title="Daily results" pad={false}>
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl">
              <thead><tr><th>Date</th><th className="num">Trades</th><th className="num">Wins</th><th className="num">Fees</th><th className="num">Realised P&L</th></tr></thead>
              <tbody>
                {[...d.days].reverse().map((x: any) => (
                  <tr key={x.date}><td>{x.date}</td><td className="num">{x.trades}</td><td className="num">{x.wins}</td>
                    <td className="num text-muted">{money(x.fees, c, 0)}</td><td className={`num ${tone(x.realized)}`}>{money(x.realized, c, 0)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}

export default function DayTradingView() {
  const r = useLoad(() => api.dayDesk(), [], 10000);
  const x = r.data as any;
  return (
    <div className="space-y-6">
      <PageHeader title="Day trading"
        lead="A rule-based intraday desk on its own paper book (₹10 lakh India, $100k US). Every 5 minutes it reads live bars for the 100 most traded large and mid caps and goes long above VWAP on a fresh 30-minute high on 1.3× volume (or short on the mirror image). It risks 0.5% of capital per trade with a 1.5×ATR stop and a 2R target, moves the stop to entry at +1R, stops for the day after a 2% loss, and is flat 15 minutes before the close. It runs inside the autopilot: nothing to start here." />
      <ErrorNote error={r.error} onRetry={r.reload} />
      {!x ? <Loading /> : (
        <>
          <Book market="IN" d={x.IN} />
          <Book market="US" d={x.US} />
          <p className="hint">Most intraday systems lose money after costs. This book shows exactly how this one does, trade by trade, fees included (0.05% a side in India, 0.01% in the US).</p>
        </>
      )}
    </div>
  );
}
