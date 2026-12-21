"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { curOf, display, money, num, pct, tone, useMarket, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad, verdictTone } from "@/components/ui";

const pick = (o: any, ...ks: string[]) => { for (const k of ks) if (o?.[k] != null && o[k] !== "") return o[k]; return null; };

function CaseDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const c = useLoad(() => api.committeeCase(id), [id]);
  const x = c.data as any;
  const t = x?.trade_proposal;
  const pm = x?.portfolio_decision;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/25" onClick={onClose}>
      <aside role="dialog" aria-label="Committee case" onClick={(e) => e.stopPropagation()} className="h-full w-full max-w-3xl overflow-y-auto border-l border-rule bg-surface p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold">{display(x?.symbol)} <span className="text-sm font-normal text-muted">{x?.company_name}</span></h2>
            <div className="text-xs text-muted">Decision {id} · {when(x?.timestamp || x?.record?.recorded_at)}</div>
          </div>
          <button className="btn-quiet" onClick={onClose}>Close</button>
        </div>
        <ErrorNote error={c.error} />
        {!x ? <Loading /> : x.summary_only ? (
          <div className="mt-5 space-y-3 text-sm">
            <p className="text-muted">{x.note}</p>
            <p className="leading-relaxed">{x.record?.thesis}</p>
          </div>
        ) : (
          <div className="mt-5 space-y-6">
            <section>
              <h3 className="panel-title">1. What the market looked like</h3>
              <p className="mt-1 text-sm">Live price {money(x.quote?.last_price ?? x.quote?.price, curOf(x.symbol))} ({pct(x.quote?.percent_change)}) · regime {x.market_regime?.regime || x.market_regime?.name || "—"}</p>
              {x.news?.length > 0 && <ul className="mt-2 list-disc pl-5 text-sm text-muted">{x.news.slice(0, 5).map((n: any, i: number) => <li key={i}>{typeof n === "string" ? n : n.title}</li>)}</ul>}
              {x.web_research?.length > 0 && (
                <div className="mt-2 text-sm"><div className="font-semibold">Web search (Decodo)</div>
                  <ul className="list-disc pl-5 text-muted">{x.web_research.slice(0, 5).map((w: any, i: number) => <li key={i}><a className="text-lapis hover:underline" href={w.url} target="_blank" rel="noreferrer">{w.title}</a></li>)}</ul></div>
              )}
            </section>
            <section>
              <h3 className="panel-title">2. Four analysts</h3>
              <div className="mt-2 grid gap-3 md:grid-cols-2">
                {Object.entries(x.analyst_reports || {}).map(([k, r]: any) => (
                  <div key={k} className="rounded border border-rule p-3">
                    <div className="flex items-center justify-between"><span className="text-sm font-semibold capitalize">{k}</span>
                      <Tag t={verdictTone(pick(r, "rating", "signal", "sentiment", "stance", "outlook"))}>{pick(r, "rating", "signal", "sentiment", "stance", "outlook") || "—"}</Tag></div>
                    <p className="mt-1 text-xs leading-relaxed">{r?.summary}</p>
                    {r?.confidence != null && <div className="mt-1 text-xs text-muted">confidence {Math.round(r.confidence * 100)}%</div>}
                  </div>
                ))}
              </div>
            </section>
            <section>
              <h3 className="panel-title">3. Bull versus bear</h3>
              <div className="mt-2 grid gap-3 md:grid-cols-2">
                {(["bull_case", "bear_case"] as const).map((k) => {
                  const b = x.debate?.[k];
                  return <div key={k} className={`rounded border p-3 text-xs leading-relaxed ${k === "bull_case" ? "border-gain/30 bg-gain-soft" : "border-loss/30 bg-loss-soft"}`}>
                    <div className="mb-1 text-sm font-semibold">{k === "bull_case" ? "Bull" : "Bear"} {b?.strength ? `· ${b.strength}` : ""}</div>
                    {pick(b, "thesis", "argument", "summary", "case")}
                    {Array.isArray(b?.key_points) && <ul className="mt-1 list-disc pl-4">{b.key_points.map((p: string) => <li key={p}>{p}</li>)}</ul>}
                  </div>;
                })}
              </div>
            </section>
            <section>
              <h3 className="panel-title">4. The trade the Lead Trader proposed</h3>
              <div className="mt-2 grid grid-cols-2 gap-3 md:grid-cols-5">
                <Stat label="Action" value={t?.action} valueClass={t?.action === "BUY" ? "text-gain" : t?.action === "SELL" ? "text-loss" : ""} />
                <Stat label="Entry" value={num(t?.entry_price)} />
                <Stat label="Stop" value={num(t?.stop_loss)} valueClass="text-loss" />
                <Stat label="Target" value={num(t?.target_1)} valueClass="text-gain" />
                <Stat label="Confidence" value={t?.confidence != null ? `${Math.round(t.confidence * 100)}%` : "—"} />
              </div>
              <p className="mt-2 text-sm leading-relaxed">{t?.rationale}</p>
              {t?.guardrail_notes?.length > 0 && <p className="mt-1 text-xs text-caution">Guardrails: {t.guardrail_notes.join("; ")}</p>}
            </section>
            <section>
              <h3 className="panel-title">5. Risk checks</h3>
              <div className="mt-2 grid gap-3 md:grid-cols-3">
                {Object.entries(x.risk_committee || {}).map(([k, r]: any) => (
                  <div key={k} className="rounded border border-rule p-3 text-xs leading-relaxed">
                    <div className="text-sm font-semibold capitalize">{k.replace("_", " ")}</div>
                    {pick(r, "stance", "recommendation", "verdict") && <Tag t={verdictTone(pick(r, "stance", "recommendation", "verdict"))}>{pick(r, "stance", "recommendation", "verdict")}</Tag>}
                    <p className="mt-1">{pick(r, "argument", "rationale", "summary", "reasoning")}</p>
                  </div>
                ))}
              </div>
              <p className="mt-2 text-sm"><span className="font-semibold">Risk limits:</span> {x.risk_evaluation?.status} · {x.risk_evaluation?.summary}</p>
            </section>
            <section>
              <h3 className="panel-title">6. Portfolio manager</h3>
              <div className="mt-1 flex items-center gap-2"><Tag t={verdictTone(pm?.decision)}>{pm?.decision}</Tag>
                {pm?.paper_execution && <span className="text-sm text-muted">order {pm.paper_execution.status}{pm.paper_execution.order ? `: ${pm.paper_execution.order.quantity} at ${num(pm.paper_execution.order.price)}` : ""}</span>}</div>
              <p className="mt-2 text-sm leading-relaxed">{pm?.executive_memo}</p>
            </section>
            {x.hermes_executive_briefing && <section><h3 className="panel-title">Hermes briefing</h3><p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed">{x.hermes_executive_briefing}</p></section>}
          </div>
        )}
      </aside>
    </div>
  );
}

function DayTrade({ t, c }: { t: any; c: string }) {
  const [open, setOpen] = useState(false);
  const s = t.signal || {};
  return (
    <>
      <tr className="cursor-pointer" onClick={() => setOpen(!open)}>
        <td className="text-muted">{when(t.entry_time).slice(11)}</td>
        <td className="font-semibold">{display(t.symbol)}{t.small_cap ? <span className="ml-1 text-xs text-caution">small</span> : null}</td>
        <td><Tag t={t.side === "LONG" ? "gain" : "loss"}>{t.side === "LONG" ? "Buy" : "Short"}</Tag></td>
        <td className="num">{t.quantity}</td>
        <td className="num">{num(t.entry_price)}</td>
        <td className="num">{t.exit_price != null ? num(t.exit_price) : "open"}</td>
        <td className="text-muted">{t.exit_reason ? t.exit_reason.replace("_", " ").toLowerCase() : "—"}</td>
        <td className="num text-muted">{t.fees != null ? money(t.fees, c, 0) : "—"}</td>
        <td className={`num ${tone(t.pnl)}`}>{t.pnl != null ? money(t.pnl, c, 0) : "—"}</td>
        <td className="text-lapis">{open ? "Hide" : "Why?"}</td>
      </tr>
      {open && (
        <tr><td colSpan={10} className="bg-sunk">
          <div className="grid gap-4 p-2 text-sm md:grid-cols-3">
            <div>
              <div className="font-semibold">Rules that fired</div>
              {s.rules ? <ul className="mt-1 list-disc pl-5">{s.rules.map((r: string) => <li key={r}>{r}</li>)}</ul> : <p className="mt-1 text-muted">{t.why}</p>}
              {s.ai_check && (
                <div className="mt-2 rounded border border-rule bg-surface p-2 text-xs">
                  <span className="font-semibold">Intraday Risk Officer: {s.ai_check.decision}</span> {s.ai_check.reason}
                  {s.ai_check.headlines?.length > 0 && <ul className="mt-1 list-disc pl-4 text-muted">{s.ai_check.headlines.map((h: string) => <li key={h}>{h}</li>)}</ul>}
                </div>
              )}
            </div>
            <div>
              <div className="font-semibold">Readings at entry</div>
              <dl className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 text-xs">
                <dt className="text-muted">Price</dt><dd>{num(s.price ?? t.entry_price)}</dd>
                <dt className="text-muted">VWAP</dt><dd>{num(s.vwap)}</dd>
                <dt className="text-muted">EMA 9 / 21</dt><dd>{num(s.ema9)} / {num(s.ema21)}</dd>
                <dt className="text-muted">30-min range</dt><dd>{s.range_30m ? `${num(s.range_30m[0])} – ${num(s.range_30m[1])}` : "—"}</dd>
                <dt className="text-muted">Volume</dt><dd>{s.vol_ratio != null ? `${s.vol_ratio}×` : "—"}</dd>
                <dt className="text-muted">Day change</dt><dd>{s.day_change != null ? `${s.day_change}%` : "—"}</dd>
                <dt className="text-muted">ATR (5-min)</dt><dd>{num(s.atr, 3)}</dd>
              </dl>
            </div>
            <div>
              <div className="font-semibold">Risk plan</div>
              {t.plan ? (
                <dl className="mt-1 grid grid-cols-2 gap-x-3 gap-y-0.5 text-xs">
                  <dt className="text-muted">Stop / target</dt><dd>{num(t.stop)} / {num(t.target)}</dd>
                  <dt className="text-muted">Stop basis</dt><dd>{t.plan.stop_basis}</dd>
                  <dt className="text-muted">Money at risk</dt><dd>{money(t.plan.risk_amount, c, 0)}</dd>
                  <dt className="text-muted">Position size</dt><dd>{money(t.plan.position_value, c, 0)}</dd>
                  <dt className="text-muted">Fees, round trip</dt><dd>{money(t.plan.round_trip_cost_est, c, 0)}</dd>
                  <dt className="text-muted">Reward : risk</dt><dd>2 : 1</dd>
                </dl>
              ) : <p className="mt-1 text-xs text-muted">Stop {num(t.stop)} · target {num(t.target)} (opened before risk plans were recorded).</p>}
            </div>
          </div>
        </td></tr>
      )}
    </>
  );
}

export default function JournalView() {
  const { market } = useMarket();
  const j = useLoad(() => api.journal(market), [market], 15000);
  const [caseId, setCaseId] = useState<string | null>(null);
  const x = j.data as any;
  const c = market === "US" ? "$" : "₹";
  const dd = x?.day_desk;

  return (
    <div className="space-y-5">
      <PageHeader title="Trade journal"
        lead="Every trade the firm made, why it was made, and where the profit or loss came from. Click a day trade for the exact rules and readings at entry; click a swing trade for the full committee record: the data, four analysts, the bull and bear, the trader's plan, the risk checks and the portfolio manager's memo." />
      <ErrorNote error={j.error} onRetry={j.reload} />
      {!x ? <Loading /> : (
        <>
          <Panel title="Where the day desk's P&L came from" aside="closed trades">
            <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
              <Stat label="Realised P&L" value={money(dd.realized_total, c, 0)} valueClass={tone(dd.realized_total)} />
              <Stat label="Before fees" value={money(dd.gross_before_fees, c, 0)} valueClass={tone(dd.gross_before_fees)} />
              <Stat label="Fees and slippage" value={money(-dd.fees, c, 0)} valueClass="text-loss" />
              <Stat label="Closed trades" value={dd.closed} sub={dd.win_rate_pct != null ? `${dd.win_rate_pct}% won` : ""} />
              <div>
                <div className="text-xs text-muted">By exit</div>
                <ul className="mt-1 space-y-0.5 text-sm">{Object.entries(dd.by_exit).map(([k, v]: any) => (
                  <li key={k}>{k.replace("_", " ").toLowerCase()}: {v.trades} · <span className={tone(v.pnl)}>{money(v.pnl, c, 0)}</span></li>
                ))}</ul>
              </div>
            </div>
          </Panel>

          <Panel title="Day trades" aside="click a row for the reason" pad={false}>
            {dd.trades.length ? (
              <div className="overflow-x-auto px-5 pb-3">
                <table className="tbl">
                  <thead><tr><th>Time</th><th>Stock</th><th>Side</th><th className="num">Qty</th><th className="num">Entry</th><th className="num">Exit</th><th>Exit reason</th><th className="num">Fees</th><th className="num">P&L</th><th /></tr></thead>
                  <tbody>{dd.trades.map((t: any) => <DayTrade key={t.trade_id} t={t} c={c} />)}</tbody>
                </table>
              </div>
            ) : <div className="p-5"><Empty>No day trades yet.</Empty></div>}
          </Panel>

          <Panel title="Swing trades from the committee" aside="click for the full committee record" pad={false}>
            {x.swing_fund.decisions.length ? (
              <div className="overflow-x-auto px-5 pb-3">
                <table className="tbl">
                  <thead><tr><th>Time</th><th>Stock</th><th>Call</th><th className="num">Entry</th><th className="num">Stop</th><th className="num">Target</th><th className="num">Conf.</th><th>Order</th><th>Why, in one line</th></tr></thead>
                  <tbody>{x.swing_fund.decisions.map((r: any) => (
                    <tr key={r.decision_id} className="cursor-pointer" onClick={() => setCaseId(r.decision_id)}>
                      <td className="text-muted">{when(r.started_at)}</td>
                      <td className="font-semibold">{display(r.symbol)}</td>
                      <td><Tag t={verdictTone(r.action)}>{r.action}</Tag></td>
                      <td className="num">{num(r.entry_price)}</td><td className="num text-loss">{num(r.stop_loss)}</td><td className="num text-gain">{num(r.target_1)}</td>
                      <td className="num">{r.confidence != null ? `${Math.round(r.confidence * 100)}%` : "—"}</td>
                      <td className="text-muted">{r.paper}</td>
                      <td className="max-w-md truncate text-xs text-muted" title={r.thesis}>{r.thesis}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            ) : <div className="p-5"><Empty>No swing orders yet.</Empty></div>}
          </Panel>
        </>
      )}
      {caseId && <CaseDrawer id={caseId} onClose={() => setCaseId(null)} />}
    </div>
  );
}
