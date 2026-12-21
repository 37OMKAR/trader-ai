"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { display, money, num, pct, tone, useMarket, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad } from "@/components/ui";

const RULES = ["PRICE_ABOVE", "PRICE_BELOW", "RSI_OVERSOLD", "RSI_OVERBOUGHT", "DRAWDOWN_BREACH"];

export default function PortfolioView() {
  const { market } = useMarket();
  const c = market === "US" ? "$" : "₹";
  const acc = useLoad(() => api.paper(market), [market], 15000);
  const risk = useLoad(() => (market === "IN" ? api.risk() : Promise.resolve(null)), [market]);
  const rules = useLoad(() => api.alerts(), []);
  const hist = useLoad(() => api.alertHistory(), [], 30000);
  const [order, setOrder] = useState({ symbol: "", action: "BUY", quantity: 1 });
  const [alert, setAlert] = useState({ symbol: "", rule_type: "PRICE_ABOVE", threshold: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const x = acc.data as any;
  const r = risk.data as any;

  const act = async (fn: () => Promise<any>, ok: (v: any) => string) => {
    setBusy(true); setErr(null); setMsg(null);
    try { setMsg(ok(await fn())); acc.reload(); rules.reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Portfolio"
        lead={`The ${market === "IN" ? "India (₹)" : "US ($)"} swing-fund paper account that the autopilot trades, with its risk and your price alerts. Manual paper orders fill at the live price.`} />
      <ErrorNote error={err || acc.error} />
      {msg && <div className="rounded border border-gain/30 bg-gain-soft px-4 py-3 text-sm text-gain">{msg}</div>}

      {!x ? <Loading /> : (
        <section className="panel grid grid-cols-2 gap-5 p-5 md:grid-cols-6">
          <Stat label="Portfolio value" value={money(x.total_portfolio_value, c, 0)} />
          <Stat label="Total P&L" value={money(x.total_pnl, c, 0)} sub={pct(x.total_pnl_pct)} valueClass={tone(x.total_pnl)} />
          <Stat label="Realised" value={money(x.realized_pnl, c, 0)} valueClass={tone(x.realized_pnl)} />
          <Stat label="Unrealised" value={money(x.unrealized_pnl, c, 0)} valueClass={tone(x.unrealized_pnl)} />
          <Stat label="Cash" value={money(x.cash_balance, c, 0)} />
          <Stat label="Fees paid" value={money(x.total_fees_paid, c, 0)} />
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <Panel title="Positions" pad={false}>
          {x?.positions?.length ? (
            <div className="overflow-x-auto px-5 pb-3">
              <table className="tbl"><thead><tr><th>Stock</th><th className="num">Qty</th><th className="num">Avg</th><th className="num">Live</th><th className="num">P&L</th><th className="num">Stop</th><th className="num">Target</th><th>Since</th></tr></thead>
                <tbody>{x.positions.map((p: any) => (
                  <tr key={p.symbol}><td className="font-semibold">{display(p.symbol)}</td><td className="num">{p.quantity}</td><td className="num">{num(p.average_price)}</td><td className="num">{num(p.current_price)}</td>
                    <td className={`num ${tone(p.unrealized_pnl)}`}>{money(p.unrealized_pnl, c, 0)} ({pct(p.unrealized_pnl_pct)})</td><td className="num text-muted">{num(p.stop_loss)}</td><td className="num text-muted">{num(p.target)}</td><td className="text-muted">{when(p.entry_time).slice(0, 10)}</td></tr>
                ))}</tbody></table>
            </div>
          ) : <div className="p-5"><Empty>No open positions.</Empty></div>}
        </Panel>
        <Panel title="Manual paper order">
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); act(() => api.order({ ...order, symbol: order.symbol.toUpperCase() }), (v) => v.order ? `${v.order.action} ${v.order.quantity} ${display(v.order.symbol)} filled at ${num(v.order.price)}` : (v.reason || v.message || "Done")); }}>
            <input className="field" value={order.symbol} onChange={(e) => setOrder({ ...order, symbol: e.target.value })} placeholder={market === "US" ? "AAPL.US" : "TCS"} aria-label="Symbol" />
            <div className="flex gap-2">
              <select className="field" value={order.action} onChange={(e) => setOrder({ ...order, action: e.target.value })} aria-label="Side"><option>BUY</option><option>SELL</option></select>
              <input className="field" type="number" min={1} value={order.quantity} onChange={(e) => setOrder({ ...order, quantity: Number(e.target.value) })} aria-label="Quantity" />
            </div>
            <button className="btn-primary w-full" disabled={busy || !order.symbol.trim()}>Place paper order</button>
            <button type="button" className="btn-quiet w-full" disabled={busy}
              onClick={() => confirm(`Reset the ${market} paper account? All positions and history are cleared.`) && act(() => api.resetPaper(market, market === "US" ? 100000 : 1000000), () => "Account reset.")}>Reset account</button>
          </form>
        </Panel>
      </div>

      {x?.trade_history?.length > 0 && (
        <Panel title="Order history" pad={false}>
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl"><thead><tr><th>Time</th><th>Stock</th><th>Side</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Fee</th><th className="num">Realised</th></tr></thead>
              <tbody>{[...x.trade_history].reverse().map((t: any) => (
                <tr key={t.order_id}><td className="text-muted">{when(t.timestamp)}</td><td className="font-semibold">{display(t.symbol)}</td><td><Tag t={t.action === "BUY" ? "gain" : "loss"}>{t.action}</Tag></td>
                  <td className="num">{t.quantity}</td><td className="num">{num(t.price)}</td><td className="num text-muted">{num(t.fee)}</td><td className={`num ${tone(t.realized_pnl)}`}>{t.realized_pnl != null ? money(t.realized_pnl, c, 0) : "—"}</td></tr>
              ))}</tbody></table>
          </div>
        </Panel>
      )}

      {market === "IN" && (
        <Panel title="Risk" aside="historical simulation on real daily returns">
          {risk.error ? <ErrorNote error={risk.error} /> : !r ? <Loading /> : !r.stress_tests?.length ? <Empty>{r.message || "No open positions to measure."}</Empty> : (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <Stat label="1-day VaR 95%" value={money(r.var_95_inr, "₹", 0)} sub={`${r.var_95_pct}% of invested`} />
                <Stat label="1-day VaR 99%" value={money(r.var_99_inr, "₹", 0)} sub={`${r.var_99_pct}%`} />
                <Stat label="Expected shortfall 95%" value={money(r.cvar_95_inr, "₹", 0)} sub={`${r.cvar_95_pct}%`} />
                <Stat label="Concentration" value={r.concentration_risk} />
              </div>
              <table className="tbl"><thead><tr><th>Stress scenario</th><th className="num">Index shock</th><th className="num">Portfolio beta</th><th className="num">Projected loss</th></tr></thead>
                <tbody>{r.stress_tests.map((s: any) => (
                  <tr key={s.scenario_name}><td>{s.scenario_name}</td><td className="num">{pct(s.market_shock_pct, 1)}</td><td className="num">{num(s.portfolio_beta)}</td><td className="num text-loss">{money(s.projected_drawdown_inr, "₹", 0)}</td></tr>
                ))}</tbody></table>
            </div>
          )}
        </Panel>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Price alerts">
          <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e) => {
            e.preventDefault();
            act(() => api.addAlert({ rule_id: `UI_${Date.now().toString(36).toUpperCase()}`, symbol: alert.symbol.toUpperCase(), rule_type: alert.rule_type,
              threshold: Number(alert.threshold), message: `${alert.symbol.toUpperCase()} ${alert.rule_type.toLowerCase().replace("_", " ")} ${alert.threshold}` }), () => "Alert saved.");
          }}>
            <input className="field w-36" value={alert.symbol} onChange={(e) => setAlert({ ...alert, symbol: e.target.value })} placeholder="Symbol" aria-label="Alert symbol" />
            <select className="field w-44" value={alert.rule_type} onChange={(e) => setAlert({ ...alert, rule_type: e.target.value })} aria-label="Rule">{RULES.map((r) => <option key={r} value={r}>{r.replace("_", " ").toLowerCase()}</option>)}</select>
            <input className="field w-28" type="number" step="any" value={alert.threshold} onChange={(e) => setAlert({ ...alert, threshold: e.target.value })} placeholder="Level" aria-label="Threshold" />
            <button className="btn-quiet" disabled={busy || !alert.symbol || !alert.threshold}>Add alert</button>
          </form>
          {(rules.data as any[])?.length ? (
            <ul className="divide-y divide-rule text-sm">{(rules.data as any[]).map((r) => (
              <li key={r.rule_id} className="flex items-center justify-between gap-3 py-2">
                <span><span className="font-semibold">{display(r.symbol)}</span> {r.rule_type.replace("_", " ").toLowerCase()} {r.threshold}</span>
                <button className="text-xs text-loss hover:underline" onClick={() => act(() => api.deleteAlert(r.rule_id), () => "Alert removed.")}>Remove</button>
              </li>
            ))}</ul>
          ) : <Empty>No alerts set. Alerts also go to Telegram when it is connected.</Empty>}
        </Panel>
        <Panel title="Alerts that fired">
          {(hist.data as any[])?.length ? (
            <ul className="divide-y divide-rule text-sm">{(hist.data as any[]).map((a) => (
              <li key={a.alert_id} className="py-2"><span className="text-muted">{when(a.timestamp)}</span> · <span className="font-semibold">{display(a.symbol)}</span> {a.message} <span className="text-muted">({num(a.triggered_value)})</span></li>
            ))}</ul>
          ) : <Empty>Nothing has fired yet.</Empty>}
        </Panel>
      </div>
    </div>
  );
}
