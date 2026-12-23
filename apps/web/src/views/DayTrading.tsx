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

function Desks({ d }: { d: any }) {
  const lab = useLoad(() => api.dayLab("IN"), [], 30000);
  const L = lab.data as any;
  const teams = Object.entries(d?.teams || {}) as [string, any][];
  if (!teams.length) return null;
  return (
    <Panel title="Trading desks (India)" aside={L?.running ? "Strategy Lab is testing now…" : L?.run_at ? `Strategy Lab tested ${L.stocks_tested} stocks, ${when(L.run_at)}` : "Strategy Lab has not run yet"}>
      <p className="mb-3 text-sm text-muted">Each desk is its own unit with its own setup, its own 3 slots and its own daily cap, and scans every bar at the same time as the others. A desk trades only if the Strategy Lab found its setup made money after costs over the last ~60 sessions.</p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr>
            <th className="py-1.5 pr-3">Desk</th><th className="pr-3">Status</th><th className="pr-3 text-right">Lab trades</th>
            <th className="pr-3 text-right">Lab win %</th><th className="pr-3 text-right">Lab R / trade</th>
            <th className="pr-3 text-right">Open</th><th className="pr-3 text-right">Today</th><th className="text-right">Since start</th></tr></thead>
          <tbody>
            {teams.map(([k, t]) => (
              <tr key={k} className="border-t border-rule">
                <td className="py-2 pr-3"><div className="font-semibold">{t.team}</div><div className="text-xs text-muted">{t.lab?.label}</div></td>
                <td className="pr-3">{t.enabled ? <Tag t="gain">Trading</Tag> : <Tag t="loss">Off</Tag>}<div className="mt-0.5 text-xs text-muted">{t.lab?.why || "not tested yet"}</div></td>
                <td className="pr-3 text-right">{t.lab?.signals ?? "—"}</td>
                <td className="pr-3 text-right">{t.lab?.win_rate_pct ?? "—"}</td>
                <td className={`pr-3 text-right font-semibold ${tone(t.lab?.expectancy_R)}`}>{t.lab?.expectancy_R != null ? (t.lab.expectancy_R > 0 ? "+" : "") + t.lab.expectancy_R.toFixed(2) : "—"}</td>
                <td className="pr-3 text-right">{t.open}</td>
                <td className={`pr-3 text-right ${tone(t.today_pnl)}`}>{t.today_trades} · {money(t.today_pnl, "₹", 0)}</td>
                <td className={`text-right ${tone(t.pnl)}`}>{t.trades} · {money(t.pnl, "₹", 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function Scalping() {
  const q = useLoad(() => api.scalping(), [], 15000);
  const x = q.data as any;
  if (!x) return null;
  const units = Object.entries(x.units || {}) as [string, any][];
  return (
    <Panel title="Scalping desks (own ₹10 lakh book)" aside={x.running_test ? "1-minute test running…" : x.lab_run_at ? `tested ${when(x.lab_run_at)}` : "not tested yet"}>
      <p className="mb-3 text-sm text-muted">A separate unit. Trades with the intraday trend on 1-minute bars: a pullback to the 9-EMA, then a break of that bar. Stop about 0.12% or 1 ATR, target 1.5× the stop, out within 15 minutes. It trades only if its 1-minute test (last ~7 sessions) made money after costs. Risk per scalp: ₹2,500 including fees.</p>
      <div className="mb-3 flex flex-wrap gap-6 text-sm">
        <span>Equity <b>{money(x.equity, "₹", 0)}</b></span>
        <span>Since start <b className={tone(x.total_realized)}>{money(x.total_realized, "₹", 0)}</b></span>
        <span>Today <b className={tone(x.today?.realized)}>{money(x.today?.realized ?? 0, "₹", 0)}</b> · {x.today?.trades ?? 0} trades · fees {money(x.today?.fees ?? 0, "₹", 0)}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-muted"><tr>
            <th className="py-1.5 pr-3">Desk</th><th className="pr-3">Status</th><th className="pr-3 text-right">Test trades / day</th>
            <th className="pr-3 text-right">Test win %</th><th className="pr-3 text-right">R / trade</th><th className="pr-3 text-right">Test ₹ / day (avg · worst)</th>
            <th className="pr-3 text-right">Open</th><th className="text-right">Today</th></tr></thead>
          <tbody>
            {units.map(([k, u]) => (
              <tr key={k} className="border-t border-rule">
                <td className="py-2 pr-3 font-semibold">{u.desk}</td>
                <td className="pr-3">{u.enabled ? <Tag t="gain">Trading</Tag> : <Tag t="loss">Off</Tag>}<div className="mt-0.5 text-xs text-muted">{u.lab?.why || "not tested yet"}</div></td>
                <td className="pr-3 text-right">{u.lab ? `${u.lab.trades} · ${u.lab.trades_per_day}` : "—"}</td>
                <td className="pr-3 text-right">{u.lab?.win_rate_pct ?? "—"}</td>
                <td className={`pr-3 text-right font-semibold ${tone(u.lab?.expectancy_R)}`}>{u.lab?.expectancy_R ?? "—"}</td>
                <td className="pr-3 text-right">{u.lab?.rupees_per_day_avg != null ? `${money(u.lab.rupees_per_day_avg, "₹", 0)} · ${money(u.lab.rupees_worst_day, "₹", 0)}` : "—"}</td>
                <td className="pr-3 text-right">{u.open.length}</td>
                <td className={`text-right ${tone(u.today_pnl)}`}>{u.today_trades} · {money(u.today_pnl, "₹", 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {x.recent_trades?.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs">
          {x.recent_trades.slice(0, 8).map((t: any) => (
            <li key={t.trade_id}>{when(t.entry_time).slice(11, 16)} {t.side} {t.symbol} x{t.quantity} at {t.entry_price}
              {t.exit_price != null ? <> → {t.exit_price} ({t.exit_reason}) <b className={tone(t.pnl)}>{money(t.pnl, "₹", 0)}</b></> : " · open"}</li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export default function DayTradingView() {
  const r = useLoad(() => api.dayDesk(), [], 10000);
  const x = r.data as any;
  return (
    <div className="space-y-6">
      <PageHeader title="Day trading"
        lead="Five intraday desks share one paper book (₹10 lakh India, $100k US): opening-range breakout, VWAP pullback, mean reversion, gap and go, and the 30-minute breakout. Every 5 minutes each desk reads live bars for the most traded stocks and looks for its own setup. Each trade risks 0.5% of capital including fees, the stop moves to entry plus fees at +1R, all desks stop for the day after a 2% loss, and everything is flat 15 minutes before the close. It runs inside the autopilot: nothing to start here." />
      <ErrorNote error={r.error} onRetry={r.reload} />
      {!x ? <Loading /> : (
        <>
          <Desks d={x.IN} />
          <Scalping />
          <Book market="IN" d={x.IN} />
          <Book market="US" d={x.US} />
          <p className="hint">Most intraday systems lose money after costs. This book shows exactly how this one does, trade by trade, fees included (0.05% a side in India, 0.01% in the US).</p>
        </>
      )}
    </div>
  );
}
