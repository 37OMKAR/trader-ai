"use client";

import React, { useMemo } from "react";
import { api } from "@/lib/api";
import { curOf, display, money, num, tone, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Tag, useLoad, verdictTone } from "@/components/ui";

// Seat order around the committee table: who speaks when.
const SEATS = [
  "Hermes", "Corporate Research Agent", "Fundamentals Analyst", "Technical Analyst", "Sentiment Analyst", "News & Macro Analyst",
  "Bullish Researcher", "Bearish Researcher", "Lead Trader", "Aggressive Risk Analyst", "Conservative Risk Analyst",
  "Neutral Risk Arbiter", "Risk Manager", "Portfolio Manager", "Hermes (Chief Supervisor)", "Execution Desk",
];
const DESK = ["Market Scanner", "Day-Trading Desk", "Intraday Risk Officer", "Sentinel", "Autopilot", "Company Brain", "Post-Trade Reflector", "Multibagger Desk"];
const seat = (a: string) => { const i = SEATS.findIndex((s) => a?.startsWith(s)); return i < 0 ? 99 : i; };
const initials = (a: string) => a.replace(/\(.*\)/, "").split(/[\s&-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
const VERDICT = /^\[?(STRONG_BUY|STRONG_SELL|BUY|SELL|HOLD|BULLISH|BEARISH|NEUTRAL|STRONG|MODERATE|WEAK|APPROVE|APPROVED|REJECT|REJECTED|DEFER|NO_TRADE|APPROVED_WITH_SIZE_CUT|OUTPERFORM|UNDERPERFORM|AGGRESSIVE|CONSERVATIVE|INSUFFICIENT_DATA)\]?(?:\s*\(\d+\/100\))?\s*[—:-]?\s*/;
const verdictOf = (m: string) => (m.match(VERDICT) || [])[1];

function Lane({ symbol, lines, decision }: { symbol: string; lines: any[]; decision?: any }) {
  // latest word from each seat, in speaking order
  const latest = new Map<string, any>();
  for (const l of lines) if (l.kind !== "thinking" || !latest.has(l.agent)) latest.set(l.agent, l);
  const seats = [...latest.values()].sort((a, b) => seat(a.agent) - seat(b.agent));
  const thinking = seats.filter((l) => l.kind === "thinking").map((l) => l.agent);
  const done = !!decision;
  return (
    <section className="panel flex min-h-[420px] flex-col">
      <header className="flex items-center justify-between gap-2 border-b border-rule px-4 py-3">
        <div>
          <div className="text-lg font-bold">{display(symbol)}</div>
          <div className="text-xs text-muted">{done ? `decided ${when(decision.started_at).slice(11)}` : thinking.length ? `${thinking.length} speaking now` : "in session"}</div>
        </div>
        {done ? (
          <div className="flex flex-col items-end gap-1">
            <Tag t={verdictTone(decision.action)}>{decision.action}</Tag>
            <span className="text-xs text-muted">{decision.pm_decision}{decision.paper ? ` · order ${decision.paper.toLowerCase()}` : ""}</span>
          </div>
        ) : <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-lapis" aria-label="live" />}
      </header>
      <ol className="flex-1 space-y-2.5 overflow-y-auto p-4" style={{ maxHeight: 620 }}>
        {seats.map((l) => {
          const v = verdictOf(l.message || "");
          return (
            <li key={l.agent} className="flex gap-2.5">
              <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[0.65rem] font-bold ${l.kind === "thinking" ? "animate-pulse bg-lapis-soft text-lapis" : l.kind === "error" ? "bg-loss-soft text-loss" : "bg-sunk text-ink"}`}>{initials(l.agent)}</span>
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  <span className="font-semibold text-ink">{l.agent}</span>
                  {v && l.kind !== "thinking" && <Tag t={verdictTone(v)}>{v.replace(/_/g, " ")}</Tag>}
                  <span className="text-faint">{(l.time || "").slice(11, 16)}</span>
                </div>
                <p className={`text-sm leading-snug ${l.kind === "thinking" ? "italic text-faint" : l.kind === "error" ? "text-loss" : "text-ink/90"}`}>
                  {l.kind === "thinking" ? "thinking…" : (l.message || "").replace(VERDICT, "")}
                </p>
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

export default function FloorView() {
  const f = useLoad(() => api.floor(), [], 4000);
  const x = f.data as any;

  const { lanes, desk } = useMemo(() => {
    if (!x) return { lanes: [] as [string, any[]][], desk: [] as any[] };
    const by = new Map<string, any[]>();
    const deskLines: any[] = [];
    const cutoff = Date.now() - 3 * 3600 * 1000;
    for (const l of x.log) {
      if (l.symbol && !DESK.some((d) => l.agent?.startsWith(d)) && Date.parse(l.time) > cutoff) {
        if (!by.has(l.symbol)) by.set(l.symbol, []);
        by.get(l.symbol)!.push(l);
      } else deskLines.push(l);
    }
    const order = [...by.entries()].sort((a, b) => (b[1].at(-1)?.time || "").localeCompare(a[1].at(-1)?.time || ""));
    return { lanes: order.slice(0, 6), desk: deskLines.slice(-60).reverse() };
  }, [x]);

  const decisionFor = (sym: string, lines: any[]) => {
    const first = lines[0]?.time || "";
    return [...(x?.runs || [])].reverse().find((r: any) => r.symbol === sym && r.started_at >= first.slice(0, 16));
  };

  return (
    <div className="space-y-5">
      <PageHeader title="Trading floor"
        lead="The whole firm at work, live. Each column is a stock in front of the committee: analysts research it (with live web search), the bull and bear argue, the trader proposes, three risk officers and the risk limits check it, and the portfolio manager decides. Orders from the swing fund and the day desk land on the tape. Refreshes every 4 seconds." />
      <ErrorNote error={f.error} onRetry={f.reload} />
      {!x ? <Loading /> : (
        <>
          <section className="panel flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-3 text-sm">
            <span className="flex items-center gap-2"><span className={`inline-block h-2.5 w-2.5 rounded-full ${x.config.enabled ? "bg-gain" : "bg-faint"}`} />Autopilot {x.config.enabled ? "on" : "off"}</span>
            <span>Now: <span className="font-semibold">{x.activity}</span></span>
            <span className="text-muted">{x.config.parallel_committees ?? 3} committees at a time · {x.config.scan_per_bucket} per size bucket · {x.config.interval_minutes ? `every ${x.config.interval_minutes} min` : "non-stop"}</span>
            <span className="text-muted">Day desk {x.config.day_trading ? "trading" : "off"}{x.config.day_ai_gate ? " with AI risk officer" : ""} · web research {x.config.web_research ? "on" : "off"}</span>
            {x.multibagger_running && <span className="font-semibold text-lapis">Multibagger desk at work ({x.multibagger_running})</span>}
          </section>

          {lanes.length ? (
            <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
              {lanes.map(([sym, lines]) => <Lane key={sym} symbol={sym} lines={lines} decision={decisionFor(sym, lines)} />)}
            </div>
          ) : <Panel><Empty>No committee in session right now. The next cycle starts at the top of the hour while a market is open.</Empty></Panel>}

          <div className="grid gap-5 xl:grid-cols-[1.4fr_1fr]">
            <Panel title="Order tape" aside="swing fund and day desk, newest first" pad={false}>
              {x.tape.length ? (
                <div className="max-h-[520px] overflow-auto px-5 pb-3">
                  <table className="tbl">
                    <thead><tr><th>Time</th><th>Book</th><th>Stock</th><th>Side</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Booked P&L</th><th>Note</th></tr></thead>
                    <tbody>
                      {x.tape.map((t: any, i: number) => (
                        <tr key={i}>
                          <td className="text-muted">{when(t.time).slice(5)}</td>
                          <td className="text-muted">{t.book}</td>
                          <td className="font-semibold">{display(t.symbol)}</td>
                          <td><Tag t={t.side === "BUY" || t.side === "COVER" ? "gain" : "loss"}>{t.side}</Tag></td>
                          <td className="num">{t.quantity}</td>
                          <td className="num">{num(t.price)}</td>
                          <td className={`num ${tone(t.pnl)}`}>{t.pnl != null ? money(t.pnl, curOf(t.symbol), 0) : "—"}</td>
                          <td className="max-w-xs truncate text-xs text-muted" title={t.note || ""}>{t.note}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : <div className="p-5"><Empty>No orders yet today.</Empty></div>}
            </Panel>
            <Panel title="Desk chatter" aside="scanner, day desk, Hermes" pad={false}>
              <ol className="max-h-[520px] divide-y divide-rule/70 overflow-y-auto px-5">
                {desk.map((l: any, i: number) => (
                  <li key={i} className="py-2 text-sm">
                    <div className="text-xs"><span className={`font-semibold ${l.kind === "error" ? "text-loss" : ""}`}>{l.agent}</span> <span className="text-faint">{(l.time || "").slice(11, 16)}</span></div>
                    <p className={`leading-snug ${l.kind === "thinking" ? "italic text-faint" : l.kind === "error" ? "text-loss" : "text-ink/90"}`}>{l.message}</p>
                  </li>
                ))}
              </ol>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}
