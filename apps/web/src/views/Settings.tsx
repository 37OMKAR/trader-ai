"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { when } from "@/lib/market";
import { ErrorNote, Loading, PageHeader, Panel, Stat, Tag, useLoad } from "@/components/ui";

function Connections({ onSaved }: { onSaved: () => void }) {
  const list = useLoad(() => api.connections(), []);
  const [vals, setVals] = useState<Record<string, string>>({});
  const [res, setRes] = useState<Record<string, any>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const save = async (name: string, value: string) => {
    setBusy(name);
    try {
      const r: any = await api.saveConnection(name, value);
      setRes((x) => ({ ...x, [name]: r }));
      setVals((v) => ({ ...v, [name]: "" }));
      list.reload(); onSaved();
    } catch (e) { setRes((x) => ({ ...x, [name]: { error: e } })); } finally { setBusy(null); }
  };
  return (
    <Panel title="Connections" aside="saved to .env on this PC; applied at once, no restart">
      {!list.data ? <Loading /> : (
        <div className="divide-y divide-rule">
          {(list.data as any[]).map((k) => {
            const r = res[k.name];
            return (
              <form key={k.name} className="grid gap-2 py-3 md:grid-cols-[1fr_1.3fr_auto] md:items-center" onSubmit={(e) => { e.preventDefault(); save(k.name, vals[k.name] || ""); }}>
                <div>
                  <div className="text-sm font-semibold">{k.label}</div>
                  <div className="text-xs text-muted">{k.name} · {k.plain ? <span className="text-ink">now {Number(k.value).toLocaleString("en-IN")}</span> : k.set ? <span className="text-gain">set{k.ends_with ? ` (…${k.ends_with})` : ""}</span> : <span className="text-caution">not set</span>}</div>
                </div>
                <input className="field" type={k.plain ? "number" : "password"} autoComplete="off" spellCheck={false} value={vals[k.name] || ""}
                  onChange={(e) => setVals((v) => ({ ...v, [k.name]: e.target.value }))} placeholder={k.plain ? "New daily cap, e.g. 3000000" : k.set ? "Paste a new key to replace it" : "Paste the key here"} aria-label={k.name} />
                <div className="flex gap-2">
                  <button className="btn-primary" disabled={busy === k.name || !(vals[k.name] || "").trim()}>{busy === k.name ? "Saving and testing…" : "Save"}</button>
                  {k.set && !k.plain && <button type="button" className="btn-quiet" disabled={busy === k.name} onClick={() => save(k.name, "")}>Remove</button>}
                </div>
                {r && (
                  <div className="md:col-span-3 text-sm">
                    {r.error ? <ErrorNote error={r.error} /> : r.test ? (
                      r.test.working
                        ? (r.test.prices
                            ? <span className="text-gain">Saved. Live prices: {Object.entries(r.test.prices as Record<string, any>).map(([k, v]) => `${k.replace("MCX:", "")} ${Number(v.last_price).toLocaleString("en-IN")}`).join(" · ")}</span>
                            : <span className="text-gain">Saved. Test search worked through {r.test.provider}: “{r.test.results?.[0]?.title}”.</span>)
                        : <span className="text-loss">Saved, but the test search failed{r.test.error ? `: ${r.test.error}` : ""}.</span>
                    ) : <span className="text-gain">Saved.</span>}
                  </div>
                )}
              </form>
            );
          })}
        </div>
      )}
    </Panel>
  );
}

function Brains() {
  const b = useLoad(() => api.brains(), []);
  const [err, setErr] = useState<unknown>(null);
  const x = b.data as any;
  const set = async (agent: string, tier: string) => {
    setErr(null);
    try { await api.setBrain(agent, tier); b.reload(); } catch (e) { setErr(e); }
  };
  return (
    <Panel title="Brains" aside="which LongCat model each agent thinks with; changes apply to its next call">
      <ErrorNote error={err} />
      {!x ? <Loading /> : (
        <div className="space-y-3">
          <p className="text-sm text-muted">
            <b className="text-ink">2.5 deep</b>: LongCat-2.5 with full reasoning, built for long multi-step agent work. <b className="text-ink">2.5 fast</b>: the same model with the long reasoning off. <b className="text-ink">Flash</b>: LongCat-2.6-Flash-Preview, quicker and billed at half.
          </p>
          <label className="flex items-center gap-3 rounded border border-rule bg-sunk px-3 py-2 text-sm">
            <input type="checkbox" className="h-4 w-4 accent-[#2547D0]" checked={!!x.chart_reader}
              onChange={async (e) => { try { await api.chartReader(e.target.checked); b.reload(); } catch (er) { setErr(er); } }} />
            <span><b>Chart Reader</b>: LongCat-2.5 looks at each stock's price chart image (native vision) and reports to the committee. Switches itself off if the API refuses images.</span>
          </label>
          <table className="tbl">
            <thead><tr><th>Agent</th><th>What it does</th><th>Brain</th></tr></thead>
            <tbody>
              {x.agents.map((a: any) => (
                <tr key={a.agent}>
                  <td className="font-semibold">{a.agent}</td>
                  <td className="text-xs text-muted">{a.role}</td>
                  <td>
                    <div role="radiogroup" aria-label={`${a.agent} brain`} className="inline-flex rounded border border-rule bg-sunk p-0.5">
                      {(["deep", "fast", "flash"] as const).map((t) => (
                        <button key={t} role="radio" aria-checked={a.tier === t} onClick={() => set(a.agent, t)}
                          className={`rounded px-2.5 py-1 text-xs font-medium ${a.tier === t ? "bg-surface text-ink shadow-[0_1px_0_#DCE1E7]" : "text-muted hover:text-ink"}`}>
                          {t === "deep" ? "2.5 deep" : t === "fast" ? "2.5 fast" : "Flash"}{a.default === t ? " ·" : ""}
                        </button>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="hint">A dot marks each agent's recommended brain.</p>
        </div>
      )}
    </Panel>
  );
}

export default function SettingsView() {
  const h = useLoad(() => api.health(), [], 15000);
  const tg = useLoad(() => api.telegram(), []);
  const web = useLoad(() => api.webCheck(), []);
  const [ping, setPing] = useState<string | null>(null);
  const [err, setErr] = useState<unknown>(null);
  const x = h.data as any;
  const tb = x?.llm?.token_budget;
  const u = x?.llm?.usage;
  const w = web.data as any;
  const t = tg.data as any;

  return (
    <div className="space-y-5">
      <PageHeader title="Settings and status" lead="Health of every connection the firm depends on. Keys live only in the .env file in the project folder; this page never shows them." />
      <ErrorNote error={h.error || err} onRetry={h.reload} />
      <Connections onSaved={() => { web.reload(); tg.reload(); }} />
      <Brains />
      {!x ? <Loading /> : (
        <>
          <div className="grid gap-5 xl:grid-cols-2">
            <Panel title="LongCat brain" aside={x.llm.brain}>
              <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
                <Stat label="Status" value={x.llm.configured ? "Connected" : "No key"} valueClass={x.llm.configured ? "text-gain" : "text-loss"} />
                <Stat label="Calls since start" value={u?.calls ?? "—"} sub={`${u?.failures ?? 0} failed`} />
                <Stat label="Last latency" value={u?.last_latency_ms ? `${(u.last_latency_ms / 1000).toFixed(1)}s` : "—"} sub={u?.last_model || ""} />
              </div>
              {u?.last_error && <p className="mt-3 text-sm text-loss">Last error: {u.last_error}</p>}
            </Panel>
            <Panel title="Token budget" aside={tb ? `${tb.used_pct}% of ${(tb.budget / 1e6).toFixed(0)}M used` : null}>
              {tb && (
                <div className="space-y-3">
                  <div className="h-2 rounded bg-sunk"><div className="h-2 rounded bg-lapis" style={{ width: `${Math.min(100, tb.used_pct)}%` }} /></div>
                  <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                    <Stat label="Used today" value={`${(tb.today / 1000).toFixed(0)}k`} sub={`free credit left today ${((tb.free_left_today ?? 0) / 1e6).toFixed(2)}M`} />
                    <Stat label="Remaining" value={`${(tb.remaining / 1e6).toFixed(2)}M`} />
                    <Stat label="Average a day" value={`${(tb.avg_per_day_7d / 1000).toFixed(0)}k`} sub="last 7 days" />
                    <Stat label="Lasts about" value={tb.days_left_at_current_rate ? `${tb.days_left_at_current_rate} days` : "—"} sub="at that rate" />
                  </div>
                  <p className="hint">Counted as LongCat bills: the daily free credit ({((tb.daily_free ?? 0) / 1e6).toFixed(0)}M, resets 00:00) is used first, cache hits are free and Flash counts at half. Only usage beyond the free credit comes out of the {(tb.budget / 1e6).toFixed(0)}M package.</p>
                </div>
              )}
            </Panel>
          </div>
          <div className="grid gap-5 xl:grid-cols-3">
            <Panel title="Market data">
              <Stat label="Provider" value={x.data_provider} />
            </Panel>
            <Panel title="Web search">
              {!w ? <Loading /> : (
                <div className="space-y-2">
                  <Stat label="Provider" value={w.provider === "none" ? "Not set" : w.provider} valueClass={w.working ? "text-gain" : "text-caution"} sub={w.working ? `working · ${w.results.length} results for a test query` : w.configured ? `key set, test failed: ${w.error || "no results"}` : "paste the Decodo key in Connections above"} />
                </div>
              )}
            </Panel>
            <Panel title="Telegram">
              {!t ? <Loading /> : (
                <div className="space-y-3">
                  <Tag t={t.configured ? "gain" : "caution"}>{t.configured ? "Connected" : "Not connected"}</Tag>
                  {!t.configured && <p className="text-sm text-muted">Paste the bot token and chat id in Connections above to get trade alerts and the end-of-day review.</p>}
                  {t.configured && <button className="btn-quiet" onClick={async () => { setErr(null); try { await api.telegramPing("Trader Pro test message"); setPing(`Sent ${when(new Date().toISOString())}`); } catch (e) { setErr(e); } }}>Send a test message</button>}
                  {ping && <p className="text-sm text-gain">{ping}</p>}
                </div>
              )}
            </Panel>
          </div>
          {tb?.by_agent && (
            <Panel title="Tokens by agent" pad={false}>
              <div className="overflow-x-auto px-5 pb-3">
                <table className="tbl"><thead><tr><th>Agent</th><th className="num">Tokens</th></tr></thead>
                  <tbody>{Object.entries(tb.by_agent).sort((a: any, b: any) => b[1] - a[1]).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{Number(v).toLocaleString("en-IN")}</td></tr>)}</tbody></table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
