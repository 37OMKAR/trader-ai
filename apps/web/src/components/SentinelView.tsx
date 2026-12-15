"use client";

import React, { useEffect, useState } from "react";
import { Radar, Play, Power, Save, AlertTriangle } from "lucide-react";
import { MarketAPI } from "@/lib/api";

export function SentinelView() {
  const [st, setSt] = useState<any>(null);
  const [watch, setWatch] = useState("");
  const [interval, setIntervalMin] = useState(120);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      const s: any = await MarketAPI.getSentinel();
      setSt(s);
      return s;
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  useEffect(() => {
    load().then((s) => { if (s) { setWatch(s.config.watchlist.join(", ")); setIntervalMin(s.config.interval_minutes); } });
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  const save = async (changes: Record<string, unknown>) => {
    setError(null);
    try { setSt(await MarketAPI.configureSentinel(changes)); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };

  const cfg = st?.config;
  const Toggle = ({ k, label }: { k: string; label: string }) => (
    <label className="flex items-center gap-2 cursor-pointer">
      <input type="checkbox" checked={!!cfg?.[k]} onChange={(e) => save({ [k]: e.target.checked })} />
      <span>{label}</span>
    </label>
  );

  return (
    <div className="space-y-5 font-mono text-xs">
      <div className="terminal-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Radar className={`w-5 h-5 ${cfg?.enabled ? "text-emerald-400 animate-pulse" : "text-[#64748b]"}`} />
            <h2 className="text-base font-bold text-white">HERMES SENTINEL — {cfg?.enabled ? "ON (watching)" : "OFF"}</h2>
          </div>
          <div className="text-[#64748b] mt-0.5">
            Always-on mode: every trading day it sets the house view, grades past calls, and runs the full LongCat committee on your watchlist during NSE hours.
          </div>
        </div>
        <div className="flex gap-2">
          <button onClick={() => save({ enabled: !cfg?.enabled })}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded font-bold text-white ${cfg?.enabled ? "bg-rose-600 hover:bg-rose-500" : "bg-emerald-600 hover:bg-emerald-500"}`}>
            <Power className="w-4 h-4" />{cfg?.enabled ? "Turn off" : "Turn on"}
          </button>
          <button onClick={async () => { await MarketAPI.runSentinelNow(); load(); }}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-cyan-600 hover:bg-cyan-500 text-white font-bold">
            <Play className="w-4 h-4" />Run a cycle now
          </button>
        </div>
      </div>

      {error && <div className="terminal-card p-3 border-rose-500/40 text-rose-300 flex gap-2"><AlertTriangle className="w-4 h-4" />{error}</div>}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="terminal-card p-4 space-y-3">
          <div className="text-white font-bold">SETTINGS</div>
          <div className="space-y-1">
            <div className="text-[#64748b]">Watchlist (comma separated, max 10)</div>
            <input value={watch} onChange={(e) => setWatch(e.target.value.toUpperCase())}
              className="w-full bg-[#090d16] border border-[#1e293b] rounded px-2 py-1.5 text-white" />
          </div>
          <div className="space-y-1">
            <div className="text-[#64748b]">Run every (minutes, min 15)</div>
            <input type="number" value={interval} min={15} onChange={(e) => setIntervalMin(Number(e.target.value))}
              className="w-32 bg-[#090d16] border border-[#1e293b] rounded px-2 py-1.5 text-white" />
          </div>
          <button onClick={() => save({ watchlist: watch.split(",").map((s) => s.trim()).filter(Boolean), interval_minutes: interval })}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#151b2c] border border-cyan-500/40 text-cyan-400">
            <Save className="w-4 h-4" />Save watchlist & interval
          </button>
          <div className="space-y-2 pt-2 border-t border-[#1e293b] text-[#cbd5e1]">
            <Toggle k="market_hours_only" label="Only during NSE market hours" />
            <Toggle k="telegram_alerts" label="Telegram alert on approved BUY/SELL" />
            <Toggle k="auto_paper_trade" label="Auto-book approved trades in PAPER account" />
            <Toggle k="web_research" label="Add web search (needs Tavily/TinyFish key)" />
            <Toggle k="daily_backtest_audit" label="Independent backtest audit after each close" />
          </div>
          <div className="text-[10px] text-amber-300/80 pt-2">
            Each committee run uses ~15 LongCat calls. {cfg ? `${cfg.watchlist.length} stocks every ${cfg.interval_minutes} min.` : ""} Paper trading only — not investment advice.
          </div>
          <div className="text-[10px] text-[#64748b] space-y-0.5 pt-2 border-t border-[#1e293b]">
            <div>Market: {st?.market_session}</div>
            <div>Now: {st?.activity}</div>
            <div>Last cycle: {st?.last_cycle_at?.slice(0, 16).replace("T", " ") || "—"}</div>
            <div>Next cycle: {cfg?.enabled ? (st?.next_cycle_at?.slice(0, 16).replace("T", " ") || "as soon as market opens") : "—"}</div>
          </div>
        </div>

        <div className="lg:col-span-2 space-y-5">
          <div className="terminal-card p-4 space-y-2">
            <div className="text-white font-bold">DECISIONS</div>
            {st?.runs?.length ? st.runs.map((r: any) => (
              <div key={r.decision_id} className="p-2 rounded bg-[#0c1220] border border-[#1e293b] text-[11px]">
                <div className="flex justify-between">
                  <span className="text-white font-bold">{r.symbol} · {r.action} @ ₹{r.entry_price}</span>
                  <span className={r.pm_decision === "APPROVE" ? "text-emerald-400" : "text-[#94a3b8]"}>PM: {r.pm_decision}{r.paper ? ` · paper ${r.paper}` : ""}</span>
                </div>
                <div className="text-[#64748b]">{r.started_at?.slice(0, 16).replace("T", " ")} · stop ₹{r.stop_loss ?? "—"} · target ₹{r.target_1 ?? "—"} · confidence {r.confidence}</div>
                <div className="text-[#cbd5e1] mt-1">{r.memo}</div>
              </div>
            )) : <div className="text-[#64748b]">No sentinel runs yet. Press "Run a cycle now" to see it work.</div>}
          </div>

          <div className="terminal-card p-4 space-y-2">
            <div className="text-white font-bold">LIVE AGENT LOG</div>
            <div className="max-h-[420px] overflow-y-auto space-y-1.5 pr-1">
              {st?.log?.slice().reverse().filter((e: any) => e.kind !== "thinking").map((e: any, i: number) => (
                <div key={i} className={`text-[11px] ${e.kind === "error" ? "text-rose-300" : "text-[#cbd5e1]"}`}>
                  <span className="text-[#64748b]">{e.time?.slice(11, 19)} </span>
                  <span className="text-cyan-400 font-bold">{e.symbol ? `[${e.symbol}] ` : ""}{e.agent}: </span>
                  {e.message}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
