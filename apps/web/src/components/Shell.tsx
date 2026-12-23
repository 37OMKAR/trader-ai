"use client";

import React, { useEffect, useState } from "react";
import { api, Market } from "@/lib/api";
import { MARKET, useMarket } from "@/lib/market";

export type PageId = "boardroom" | "company" | "live" | "futures" | "commodities" | "reports" | "floor" | "journal" | "fund" | "daytrading" | "scanner" | "markets" | "signals" | "options" | "hermes" | "committee" | "multibagger" | "audit"
  | "research" | "strategy" | "portfolio" | "settings";

const NAV: { group: string; items: { id: PageId; label: string; note?: string }[] }[] = [
  { group: "Fund", items: [
    { id: "boardroom", label: "Boardroom", note: "Every agency and agent, live" },
    { id: "company", label: "Company map", note: "Who is working, live flow" },
    { id: "reports", label: "Reports from Hermes", note: "Hourly and end-of-day, to you" },
    { id: "floor", label: "Trading floor", note: "Committees stock by stock, order tape" },
    { id: "journal", label: "Trade journal", note: "Why each trade, where P&L came from" },
    { id: "fund", label: "Command center", note: "Autopilot paper fund" },
    { id: "daytrading", label: "Day trading", note: "Intraday desk, live blotter" },
    { id: "portfolio", label: "Portfolio", note: "Positions, risk, alerts" },
  ] },
  { group: "Markets", items: [
    { id: "live", label: "Live market", note: "Breadth, sectors, movers, live" },
    { id: "futures", label: "Futures & OI", note: "Build-up across all F&O" },
    { id: "commodities", label: "Commodities", note: "Gold, silver, crude, MCX" },
    { id: "scanner", label: "Market scanner", note: "Every large, mid, small cap" },
    { id: "markets", label: "Markets", note: "Indices, stocks, sectors" },
    { id: "signals", label: "Signals", note: "Trained model, honest score" },
    { id: "options", label: "Options chain", note: "OI, Greeks, PCR, max pain" },
  ] },
  { group: "Agents", items: [
    { id: "hermes", label: "Ask Hermes", note: "Chief agent chat" },
    { id: "committee", label: "Committee", note: "14 agents decide a trade" },
    { id: "multibagger", label: "Multibagger desk", note: "12 analysts, long horizon" },
    { id: "research", label: "Company research", note: "Deep dive on one stock" },
  ] },
  { group: "Proof", items: [
    { id: "audit", label: "Independent audit", note: "Every call graded" },
    { id: "strategy", label: "Strategy lab", note: "Rules, backtests" },
  ] },
  { group: "", items: [{ id: "settings", label: "Settings & status" }] },
];

export function Sidebar({ page, setPage }: { page: PageId; setPage: (p: PageId) => void }) {
  return (
    <nav aria-label="Main" className="flex h-full w-60 shrink-0 flex-col border-r border-rule bg-surface">
      <div className="px-5 pb-4 pt-5">
        <div className="text-lg font-bold leading-tight">Trader Pro</div>
        <div className="text-xs text-muted">AI research desk · paper money</div>
      </div>
      <div className="flex-1 overflow-y-auto px-3 pb-4">
        {NAV.map((g) => (
          <div key={g.group || "end"} className="mb-3">
            {g.group && <div className="px-2 pb-1 pt-2 text-xs font-medium text-faint">{g.group}</div>}
            {g.items.map((it) => {
              const on = page === it.id;
              return (
                <button key={it.id} onClick={() => setPage(it.id)} aria-current={on ? "page" : undefined}
                  className={`group block w-full rounded px-2.5 py-2 text-left transition-colors ${on ? "bg-lapis-soft" : "hover:bg-sunk"}`}>
                  <span className={`block text-sm font-semibold ${on ? "text-lapis" : "text-ink"}`}>{it.label}</span>
                  {it.note && <span className="block text-xs text-muted">{it.note}</span>}
                </button>
              );
            })}
          </div>
        ))}
      </div>
    </nav>
  );
}

function useClock(tz: string) {
  const [t, setT] = useState<string>("");
  useEffect(() => {
    const f = () => setT(new Date().toLocaleTimeString("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit" }));
    f();
    const i = setInterval(f, 15000);
    return () => clearInterval(i);
  }, [tz]);
  return t;
}

function MarketClock({ m, active, onPick, session }: { m: Market; active: boolean; onPick: () => void; session?: any }) {
  const time = useClock(m === "IN" ? "Asia/Kolkata" : "America/New_York");
  const open = session?.is_open;
  return (
    <button onClick={onPick} aria-pressed={active}
      className={`flex items-center gap-3 rounded-md border px-3.5 py-2 text-left transition-colors ${active ? "border-lapis bg-lapis-soft" : "border-rule bg-surface hover:border-lapis/50"}`}>
      <span className={`h-2 w-2 shrink-0 rounded-full ${open ? "bg-gain" : "bg-faint"}`} aria-hidden />
      <span>
        <span className={`block text-sm font-semibold ${active ? "text-lapis" : "text-ink"}`}>
          {MARKET[m].label} <span className="font-normal text-muted">{time} {m === "IN" ? "IST" : "ET"}</span>
        </span>
        <span className="block text-xs text-muted">{session ? (open ? "Open now" : session.session_name?.replace("Market ", "")) : "…"}</span>
      </span>
    </button>
  );
}

export function TopBar() {
  const { market, setMarket } = useMarket();
  const [s, setS] = useState<Record<string, any>>({});
  const [budget, setBudget] = useState<any>(null);
  useEffect(() => {
    const load = async () => {
      const [a, b, h] = await Promise.allSettled([api.status("IN"), api.status("US"), api.health()]);
      setS({ IN: a.status === "fulfilled" ? a.value : null, US: b.status === "fulfilled" ? b.value : null });
      if (h.status === "fulfilled") setBudget(h.value?.llm?.token_budget ?? null);
    };
    load();
    const i = setInterval(load, 60000);
    return () => clearInterval(i);
  }, []);
  const used = budget && budget.budget ? Math.min(100, (budget.used / budget.budget) * 100) : null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-rule bg-paper/95 px-6 py-3 backdrop-blur">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Choose market">
        <MarketClock m="IN" active={market === "IN"} onPick={() => setMarket("IN")} session={s.IN} />
        <MarketClock m="US" active={market === "US"} onPick={() => setMarket("US")} session={s.US} />
      </div>
      {budget && !budget.error && (
        <div className="min-w-[15rem] text-right" title="LongCat token budget">
          <div className="text-xs text-muted">
            LongCat tokens left <span className="font-semibold text-ink">{(budget.remaining / 1e6).toFixed(2)}M</span>
            {" "}of {(budget.budget / 1e6).toFixed(0)}M · today {(budget.today / 1e6).toFixed(2)}M
          </div>
          <div className="mt-1 h-1.5 rounded bg-rule"><div className="h-1.5 rounded bg-lapis" style={{ width: `${100 - (used ?? 0)}%` }} /></div>
        </div>
      )}
      {budget?.error && <div className="text-xs text-loss">{budget.error}</div>}
    </div>
  );
}
