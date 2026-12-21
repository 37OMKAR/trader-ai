"use client";

import React, { useMemo } from "react";
import { api } from "@/lib/api";
import { curOf, display, money, num, tone, when } from "@/lib/market";
import { ErrorNote, Loading, PageHeader, Tag, useLoad, verdictTone } from "@/components/ui";

// The firm's agencies and who sits in each. Names match the agents' own names in the log.
const AGENCIES: { name: string; job: string; seats: string[] }[] = [
  { name: "Leadership", job: "Direction, approvals, memos", seats: ["Hermes", "Hermes (Chief Supervisor)", "Company Brain", "Portfolio Manager"] },
  { name: "Research agency", job: "Reads the data and the news", seats: ["Fundamentals Analyst", "Technical Analyst", "Sentiment Analyst", "News & Macro Analyst", "Corporate Research Agent", "Chart Reader"] },
  { name: "Debate chamber", job: "Argues both sides", seats: ["Bullish Researcher", "Bearish Researcher"] },
  { name: "Trading desk", job: "Turns the debate into a trade", seats: ["Lead Trader", "Execution Desk"] },
  { name: "Risk agency", job: "Size, limits, vetoes", seats: ["Aggressive Risk Debator", "Conservative Risk Debator", "Neutral Risk Arbiter", "Risk Manager", "Intraday Risk Officer"] },
  { name: "Desks", job: "Run all day without being asked", seats: ["Market Scanner", "Day-Trading Desk", "Multibagger Desk", "Post-Trade Reflector", "Sentinel"] },
];
const WORKING_MS = 4 * 60 * 1000;
const VERDICT = /^\[?(STRONG_BUY|STRONG_SELL|BUY|SELL|HOLD|BULLISH|BEARISH|NEUTRAL|STRONG|MODERATE|WEAK|APPROVE|APPROVED|REJECT|REJECTED|DEFER|NO_TRADE|APPROVED_WITH_SIZE_CUT|AGGRESSIVE|CONSERVATIVE|INSUFFICIENT_DATA)\]?(?:\s*\(\d+\/100\))?\s*[—:-]?\s*/;
const TIER: Record<string, string> = { deep: "2.5 deep", fast: "2.5 fast", flash: "Flash" };

function Seat({ name, lines, tier, now }: { name: string; lines: any[]; tier?: string; now: number }) {
  const last = lines.at(-1);
  const spoke = [...lines].reverse().find((l) => l.kind !== "thinking");
  const working = !!last && last.kind === "thinking" && now - Date.parse(last.time) < WORKING_MS;
  const today = lines.filter((l) => l.kind !== "thinking").length;
  const msg = spoke?.message || "";
  const v = (msg.match(VERDICT) || [])[1];
  return (
    <article className={`rounded-md border p-3 transition-colors ${working ? "border-lapis bg-lapis-soft/50" : "border-rule bg-surface"}`}>
      <header className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${working ? "animate-pulse bg-lapis" : spoke && now - Date.parse(spoke.time) < 30 * 60 * 1000 ? "bg-gain" : "bg-faint"}`} />
            <h3 className="truncate text-sm font-semibold">{name}</h3>
          </div>
          <div className="text-xxs text-faint">{tier ? TIER[tier] : "rules, no LLM"} · {today} today</div>
        </div>
        {v && <Tag t={verdictTone(v)}>{v.replace(/_/g, " ")}</Tag>}
      </header>
      <p className={`mt-2 line-clamp-4 text-xs leading-snug ${working ? "italic text-lapis" : "text-ink/85"}`}>
        {working ? `Working on ${display(last.symbol) || "the market"}…` : msg ? msg.replace(VERDICT, "") : "Waiting for work."}
      </p>
      {spoke && !working && <div className="mt-1 text-xxs text-faint">{display(spoke.symbol)}{spoke.symbol ? " · " : ""}{(spoke.time || "").slice(11, 16)}</div>}
    </article>
  );
}

export default function BoardroomView() {
  const f = useLoad(() => api.floor(), [], 3000);
  const b = useLoad(() => api.brains(), [], 60000);
  const x = f.data as any;
  const now = Date.now();

  const bySeat = useMemo(() => {
    const m = new Map<string, any[]>();
    if (!x) return m;
    const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
    for (const l of x.log) {
      if (!String(l.time || "").startsWith(today)) continue;
      const name = String(l.agent || "").startsWith("Hermes subagent") || String(l.agent || "").startsWith("Subagent") ? "Hermes" : l.agent;
      if (!m.has(name)) m.set(name, []);
      m.get(name)!.push(l);
    }
    return m;
  }, [x]);
  const tiers = useMemo(() => Object.fromEntries((((b.data as any)?.agents) || []).map((a: any) => [a.agent, a.tier])), [b.data]);
  const busy = useMemo(() => [...bySeat.entries()].filter(([, ls]) => { const l = ls.at(-1); return l?.kind === "thinking" && now - Date.parse(l.time) < WORKING_MS; }).length, [bySeat, now]);
  const lensActive = [...bySeat.keys()].filter((k) => / (Analyst|Hunter|Specialist)|Wipeout/.test(k) && !AGENCIES.some((a) => a.seats.includes(k)));

  return (
    <div className="space-y-5">
      <PageHeader title="Boardroom"
        lead="Every agent in the firm, grouped by agency, live. A blue card is working right now; green spoke in the last half hour. Each card shows its brain, its latest statement and how much it has done today. Decisions arrive on the right as the portfolio manager makes them." />
      <ErrorNote error={f.error} onRetry={f.reload} />
      {!x ? <Loading /> : (
        <>
          <section className="panel flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-3 text-sm">
            <span className="flex items-center gap-2">
              <span className={`inline-block h-2.5 w-2.5 rounded-full ${x.config.enabled ? "animate-pulse bg-gain" : "bg-faint"}`} />
              Sentinel {x.config.enabled ? "live" : "off"}
            </span>
            <span><span className="font-semibold">{busy}</span> agent{busy === 1 ? "" : "s"} working now</span>
            <span className="min-w-0 truncate text-muted">{x.activity}</span>
            {x.multibagger_running && <span className="font-semibold text-lapis">Multibagger desk at work ({x.multibagger_running})</span>}
            <span className="ml-auto text-xs text-faint">updates every 3 s</span>
          </section>

          <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
            <div className="space-y-5">
              {AGENCIES.map((a) => (
                <section key={a.name}>
                  <div className="mb-2 flex items-baseline gap-2"><h2 className="text-base font-bold">{a.name}</h2><span className="text-xs text-muted">{a.job}</span></div>
                  <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
                    {a.seats.map((s) => <Seat key={s} name={s} lines={bySeat.get(s) || []} tier={tiers[s]} now={now} />)}
                  </div>
                </section>
              ))}
              {lensActive.length > 0 && (
                <section>
                  <div className="mb-2 flex items-baseline gap-2"><h2 className="text-base font-bold">Multibagger lenses</h2><span className="text-xs text-muted">12 investor-style analysts</span></div>
                  <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">
                    {lensActive.map((s) => <Seat key={s} name={s} lines={bySeat.get(s) || []} tier={tiers["Multibagger lens analysts"]} now={now} />)}
                  </div>
                </section>
              )}
            </div>

            <aside className="space-y-5">
              <section className="panel">
                <h2 className="panel-title border-b border-rule px-4 py-3">Decisions</h2>
                <ol className="max-h-[560px] divide-y divide-rule overflow-y-auto">
                  {[...x.runs].reverse().map((r: any) => (
                    <li key={r.decision_id} className="px-4 py-2.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">{display(r.symbol)}</span>
                        <span className="flex gap-1"><Tag t={verdictTone(r.action)}>{r.action}</Tag><Tag t={verdictTone(r.pm_decision)}>{r.pm_decision}</Tag></span>
                      </div>
                      <div className="mt-0.5 text-xs text-muted">
                        {when(r.started_at).slice(11)} · conf {r.confidence != null ? `${Math.round(r.confidence * 100)}%` : "—"}{r.paper ? ` · order ${r.paper.toLowerCase()}` : ""}
                      </div>
                      {r.memo && <p className="mt-1 line-clamp-3 text-xs leading-snug text-ink/80">{r.memo}</p>}
                    </li>
                  ))}
                </ol>
              </section>
              <section className="panel">
                <h2 className="panel-title border-b border-rule px-4 py-3">Latest orders</h2>
                <ol className="max-h-[360px] divide-y divide-rule overflow-y-auto">
                  {x.tape.slice(0, 25).map((t: any, i: number) => (
                    <li key={i} className="flex items-center justify-between gap-2 px-4 py-2 text-sm">
                      <span><Tag t={t.side === "BUY" || t.side === "COVER" ? "gain" : "loss"}>{t.side}</Tag> <span className="font-semibold">{display(t.symbol)}</span> <span className="text-xs text-muted">{t.quantity} @ {num(t.price)}</span></span>
                      <span className={`text-xs ${tone(t.pnl)}`}>{t.pnl != null ? money(t.pnl, curOf(t.symbol), 0) : t.book}</span>
                    </li>
                  ))}
                </ol>
              </section>
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
