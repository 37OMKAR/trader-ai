"use client";

import React, { useEffect, useState } from "react";
import { BrainCircuit, Send, RefreshCw, BookOpen, Compass, AlertTriangle } from "lucide-react";
import { MarketAPI } from "@/lib/api";
import { formatNumber } from "@/lib/utils";

type Msg = { role: "user" | "assistant"; content: string; meta?: any };

export function CompanyBrainView() {
  const [status, setStatus] = useState<any>(null);
  const [memory, setMemory] = useState<any>(null);
  const [houseView, setHouseView] = useState<any>(null);
  const [question, setQuestion] = useState("");
  const [symbol, setSymbol] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = async () => {
    try {
      const [s, m] = await Promise.all([MarketAPI.getBrainStatus(), MarketAPI.getBrainMemory()]);
      setStatus(s);
      setMemory(m);
      setHouseView((m as any)?.house_view);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => { refresh(); }, []);

  const run = async (label: string, fn: () => Promise<void>) => {
    setBusy(label);
    setError(null);
    try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); refresh(); }
  };

  // Chat goes to the Hermes agent loop: it plans, calls tools, delegates to subagents,
  // runs the committee if needed, and we show every step live.
  const ask = (q?: string) => {
    const text = ((q ?? question) + (symbol ? ` (focus: ${symbol})` : "")).trim();
    if (!text || busy) return;
    setQuestion("");
    setMsgs((prev) => [...prev, { role: "user", content: text }, { role: "assistant", content: "", meta: { steps: [] } }]);
    run("ask", async () => {
      const { run_id } = await MarketAPI.hermesChat(text);
      let since = 0;
      for (;;) {
        await new Promise((r) => setTimeout(r, 2000));
        const st = await MarketAPI.hermesRun(run_id, since);
        since = st.next_since;
        setMsgs((prev) => {
          const copy = [...prev];
          const last = { ...copy[copy.length - 1] };
          last.meta = { steps: [...(last.meta?.steps || []), ...(st.events || []).filter((e: any) => e.kind !== "final")] };
          if (st.status === "DONE") last.content = st.answer;
          if (st.status === "FAILED") last.content = `Error: ${st.error}`;
          copy[copy.length - 1] = last;
          return copy;
        });
        if (st.status !== "RUNNING") break;
      }
    });
  };

  const usage = status?.usage;

  return (
    <div className="space-y-5 font-mono text-xs">
      <div className="terminal-card p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <BrainCircuit className="w-5 h-5 text-cyan-400" />
            <h2 className="text-base font-bold text-white">HERMES — CHIEF AGENT ({status?.brain || "not configured"})</h2>
          </div>
          <div className="text-[#64748b] mt-0.5">
            Hermes plans, calls tools, delegates parallel work to subagents, can run the 14-agent committee, and remembers (memory + skills). Every step shows live.
          </div>
        </div>
        <div className="flex flex-wrap gap-3 text-[10px] text-[#94a3b8]">
          <span>Model: <span className="text-cyan-400">{status?.providers?.[0]?.resolved_model || status?.providers?.[0]?.models?.[0] || "—"}</span></span>
          <span>Calls: {usage?.calls ?? 0}</span>
          <span>Tokens: {formatNumber(usage?.total_tokens ?? 0)}</span>
          <span>Decisions: {memory?.stats?.decisions ?? 0}</span>
          <span>Lessons: {memory?.stats?.lessons ?? 0}</span>
        </div>
      </div>

      {status && !status.configured && (
        <div className="terminal-card p-4 border-amber-500/40 text-amber-300">
          LongCat key missing. Add <code>LONGCAT_API_KEY=...</code> to the <code>.env</code> file in the project folder and restart the API.
        </div>
      )}
      {error && (
        <div className="terminal-card p-3 border-rose-500/40 bg-rose-950/20 text-rose-300 flex gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" /><span>{error}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* Chat */}
        <div className="lg:col-span-2 terminal-card p-4 flex flex-col min-h-[460px]">
          <div className="flex-1 space-y-3 overflow-y-auto pr-1">
            {msgs.length === 0 && (
              <div className="text-[#64748b] space-y-2">
                <div>Ask the firm anything. It answers from the live market and its own memory.</div>
                {["What is the market telling us today?", "Which sectors are leading and why?", "What have we learned from our past trades?"].map((q) => (
                  <button key={q} onClick={() => ask(q)} className="block text-cyan-400 hover:underline text-left">→ {q}</button>
                ))}
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={m.role === "user" ? "text-right" : ""}>
                <div className={`inline-block max-w-[90%] p-3 rounded-lg text-left whitespace-pre-wrap leading-relaxed ${
                  m.role === "user" ? "bg-cyan-600/20 text-white" : "bg-[#0c1220] border border-[#1e293b] text-[#cbd5e1]"}`}>
                  {m.meta?.steps?.length > 0 && (
                    <div className="mb-2 pb-2 border-b border-[#1e293b] space-y-0.5 text-[10px] text-[#64748b] max-h-56 overflow-y-auto">
                      {m.meta.steps.map((e: any, j: number) => (
                        <div key={j}><span className="text-cyan-500">{e.agent}</span> {e.kind === "tool_call" ? "▶" : e.kind === "committee" ? "🏛" : "◀"} {e.message}</div>
                      ))}
                    </div>
                  )}
                  {m.content || (m.role === "assistant" ? <span className="text-cyan-400 animate-pulse">Hermes is working…</span> : null)}
                </div>
              </div>
            ))}

          </div>
          <div className="flex gap-2 pt-3 border-t border-[#1e293b] mt-3">
            <input value={symbol} onChange={(e) => setSymbol(e.target.value.toUpperCase())} placeholder="Symbol (optional)"
              className="w-32 bg-[#090d16] border border-[#1e293b] rounded px-2 py-2 text-white" />
            <input value={question} onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask()}
              placeholder="Give Hermes a task, e.g. compare HDFCBANK and ICICIBANK and run the committee on the better one" className="flex-1 bg-[#090d16] border border-[#1e293b] rounded px-3 py-2 text-white" />
            <button onClick={() => ask()} disabled={!!busy} className="px-3 rounded bg-cyan-600 hover:bg-cyan-500 text-white disabled:opacity-50">
              <Send className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* House view + memory */}
        <div className="space-y-5">
          <div className="terminal-card p-4 space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-white font-bold"><Compass className="w-4 h-4 text-amber-400" />HOUSE VIEW</div>
              <button onClick={() => run("hv", async () => { const v: any = await MarketAPI.refreshHouseView(); setHouseView(v); })}
                disabled={!!busy} className="flex items-center gap-1 text-cyan-400 disabled:opacity-50">
                <RefreshCw className={`w-3.5 h-3.5 ${busy === "hv" ? "animate-spin" : ""}`} /> Refresh
              </button>
            </div>
            {houseView?.stance ? (
              <>
                <div className="text-amber-300 font-bold">{houseView.stance}</div>
                <p className="text-[#cbd5e1] leading-relaxed">{houseView.summary}</p>
                {houseView.playbook?.length > 0 && (
                  <ul className="text-[#94a3b8] list-disc pl-4">{houseView.playbook.map((p: string) => <li key={p}>{p}</li>)}</ul>
                )}
                <div className="text-[10px] text-[#64748b]">Updated {houseView.updated_at?.slice(0, 16)}</div>
              </>
            ) : <div className="text-[#64748b]">No house view yet. Press Refresh to have LongCat read the live market.</div>}
          </div>

          <div className="terminal-card p-4 space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-white font-bold"><BookOpen className="w-4 h-4 text-cyan-400" />LESSONS LEARNED</div>
              <button onClick={() => run("reflect", async () => { await MarketAPI.reflectBrain(); })}
                disabled={!!busy} className="flex items-center gap-1 text-cyan-400 disabled:opacity-50" title="Grade decisions older than 3 days against live prices">
                <RefreshCw className={`w-3.5 h-3.5 ${busy === "reflect" ? "animate-spin" : ""}`} /> Review trades
              </button>
            </div>
            {memory?.lessons?.length ? memory.lessons.slice(0, 6).map((l: any) => (
              <div key={l.lesson_id} className="p-2 rounded bg-[#0c1220] border border-[#1e293b] text-[10px] text-[#94a3b8]">
                <div className="flex justify-between text-white"><span>{l.symbol} • {l.trade_action}</span>
                  <span className={l.alpha_vs_nifty_pct >= 0 ? "text-emerald-400" : "text-rose-400"}>{l.alpha_vs_nifty_pct}% α</span></div>
                <div>{l.lesson}</div>
              </div>
            )) : <div className="text-[#64748b]">No lessons yet. They appear after the committee's calls are a few days old and you press Review trades.</div>}
          </div>

          <div className="terminal-card p-4 space-y-2">
            <div className="text-white font-bold">RECENT DECISIONS</div>
            {memory?.decisions?.length ? memory.decisions.slice(0, 8).map((d: any) => (
              <div key={d.decision_id} className="flex justify-between text-[10px] text-[#94a3b8]">
                <span>{d.recorded_at?.slice(0, 10)} {d.symbol}</span>
                <span className="text-white">{d.action} @ ₹{d.entry_price} • {d.pm_decision}</span>
              </div>
            )) : <div className="text-[#64748b]">Run the committee in the Hermes Agent Hub to record decisions.</div>}
          </div>
        </div>
      </div>
    </div>
  );
}
