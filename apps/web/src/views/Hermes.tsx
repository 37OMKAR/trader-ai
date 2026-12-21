"use client";

import React, { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { when } from "@/lib/market";
import { ErrorNote, PageHeader, Panel, Tag, Transcript, useLoad, verdictTone } from "@/components/ui";

type Turn = { role: "you" | "hermes"; text: string; events?: any[]; tools?: string[]; failed?: boolean };

const STARTERS = [
  "How is the fund doing today? Give me both paper accounts and the day-trading desk.",
  "Scan the whole Indian market and tell me the three best small caps right now.",
  "Turn on the autopilot in whole-market mode with day trading.",
  "What is the US market doing and what is the regime?",
  "Run the committee on TATAMOTORS and explain the decision.",
];

export default function HermesView() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const end = useRef<HTMLDivElement>(null);
  const mem = useLoad(() => api.memory(), []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns]);

  const send = async (text: string) => {
    if (!text.trim() || busy) return;
    setBusy(true); setErr(null); setMsg("");
    setTurns((t) => [...t, { role: "you", text }, { role: "hermes", text: "", events: [] }]);
    try {
      const { run_id } = await api.hermesChat(text);
      let since = 0;
      for (;;) {
        await new Promise((r) => setTimeout(r, 1500));
        const r: any = await api.hermesRun(run_id, since);
        since = r.next_since;
        setTurns((t) => {
          const c = [...t];
          const last = { ...c[c.length - 1] };
          last.events = [...(last.events || []), ...r.events];
          if (r.status !== "RUNNING") {
            last.text = r.answer || r.error || "";
            last.tools = r.tools_used;
            last.failed = r.status === "FAILED";
          }
          c[c.length - 1] = last;
          return c;
        });
        if (r.status !== "RUNNING") break;
      }
    } catch (e) {
      setErr(e);
      setTurns((t) => t.slice(0, -1));
    } finally {
      setBusy(false);
    }
  };
  const hv = (mem.data as any)?.house_view;

  return (
    <div className="space-y-5">
      <PageHeader title="Ask Hermes"
        lead="Hermes is the chief agent. It can read live markets, scan the whole market, run the committee or the multibagger desk, search the web, place paper orders, switch the autopilot on or off, and hand work to parallel subagents. Ask in plain words." />
      <div className="grid gap-5 xl:grid-cols-[1fr_340px]">
        <Panel pad={false}>
          <div className="flex h-[calc(100vh-260px)] min-h-[480px] flex-col">
            <div className="flex-1 space-y-5 overflow-y-auto p-5">
              {!turns.length && (
                <div className="space-y-2">
                  <p className="text-sm text-muted">Try one of these:</p>
                  {STARTERS.map((s) => (
                    <button key={s} onClick={() => send(s)} className="block w-full rounded border border-rule bg-sunk px-3 py-2 text-left text-sm hover:border-lapis">{s}</button>
                  ))}
                </div>
              )}
              {turns.map((t, i) => t.role === "you" ? (
                <div key={i} className="ml-auto max-w-[80%] rounded-lg bg-lapis px-4 py-2.5 text-sm text-white">{t.text}</div>
              ) : (
                <div key={i} className="max-w-[92%] space-y-2">
                  {!!t.events?.length && (
                    <details className="rounded border border-rule bg-sunk px-3 py-2" open={!t.text}>
                      <summary className="cursor-pointer text-xs text-muted">{t.text ? `Worked through ${t.events.length} steps` : "Working…"}</summary>
                      <Transcript lines={t.events.map((e: any) => ({ ...e, agent: e.agent || (e.tool ? `tool: ${e.tool}` : "Hermes") }))} />
                    </details>
                  )}
                  {t.text ? (
                    <div className={`whitespace-pre-wrap rounded-lg border px-4 py-3 text-sm leading-relaxed ${t.failed ? "border-loss/40 bg-loss-soft text-loss" : "border-rule bg-surface"}`}>
                      {t.text}
                      {!!t.tools?.length && <div className="mt-2 text-xs text-faint">Tools used: {t.tools.join(", ")}</div>}
                    </div>
                  ) : !t.events?.length && <div className="text-sm text-muted">Thinking…</div>}
                </div>
              ))}
              <div ref={end} />
            </div>
            <ErrorNote error={err} />
            <form className="flex gap-2 border-t border-rule p-3" onSubmit={(e) => { e.preventDefault(); send(msg); }}>
              <input className="field flex-1" value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Ask Hermes anything about the markets or the fund" aria-label="Message to Hermes" />
              <button className="btn-primary" disabled={busy || !msg.trim()}>{busy ? "Working…" : "Send"}</button>
            </form>
          </div>
        </Panel>
        <div className="space-y-5">
          <Panel title="House view" aside={hv?.updated_at ? when(hv.updated_at) : null}>
            {!hv ? <p className="text-sm text-muted">Set at the start of each trading day by the Company Brain.</p> : (
              <div className="space-y-2 text-sm">
                <Tag t={verdictTone(hv.stance)}>{hv.stance}</Tag>
                <p className="leading-relaxed">{hv.summary}</p>
                {hv.favoured_sectors?.length > 0 && <p><span className="text-muted">Favour:</span> {hv.favoured_sectors.join(", ")}</p>}
                {hv.avoid_sectors?.length > 0 && <p><span className="text-muted">Avoid:</span> {hv.avoid_sectors.join(", ")}</p>}
              </div>
            )}
          </Panel>
          <Panel title="Firm memory">
            {(mem.data as any)?.stats ? (
              <dl className="grid grid-cols-2 gap-2 text-sm">
                {Object.entries((mem.data as any).stats).filter(([k]) => k !== "path" && k !== "house_view_updated_at").map(([k, v]) => (
                  <React.Fragment key={k}><dt className="text-muted">{k.replace(/_/g, " ")}</dt><dd className="num">{String(v)}</dd></React.Fragment>
                ))}
              </dl>
            ) : <p className="text-sm text-muted">Loading…</p>}
          </Panel>
        </div>
      </div>
    </div>
  );
}
