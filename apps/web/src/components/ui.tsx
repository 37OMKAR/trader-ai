"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "@/lib/api";

/* ── data hook ──────────────────────────────────────────────────────────────────────────────── */
export function useLoad<T>(fn: () => Promise<T>, deps: React.DependencyList = [], everyMs?: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const alive = useRef(true);
  const run = useCallback(async () => {
    try {
      const d = await fn();
      if (alive.current) { setData(d); setError(null); }
    } catch (e) {
      if (alive.current) setError(e);
    } finally {
      if (alive.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => {
    alive.current = true;
    setLoading(true);
    run();
    const t = everyMs ? setInterval(run, everyMs) : undefined;
    return () => { alive.current = false; if (t) clearInterval(t); };
  }, [run, everyMs]);
  return { data, error, loading, reload: run, setData };
}

export function errorText(e: unknown): string {
  if (!e) return "";
  if (e instanceof ApiError) {
    if (e.status === 503) return `Live data unavailable: ${e.detail}`;
    if (e.status === 401) return "The API needs a key. Set NEXT_PUBLIC_MARKET_AI_API_KEY in apps/web/.env.local to match MARKET_AI_API_KEY.";
    if (e.status === 429) return e.detail;
    return `${e.detail || "Request failed"} (HTTP ${e.status})`;
  }
  if (e instanceof TypeError) return "Can't reach the Trader Pro API on port 8000. Start it with start_api.bat.";
  return e instanceof Error ? e.message : String(e);
}

/* ── layout ─────────────────────────────────────────────────────────────────────────────────── */
export function PageHeader({ title, lead, actions }: { title: string; lead?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-4 pb-5">
      <div className="max-w-3xl">
        <h1 className="text-2xl font-bold">{title}</h1>
        {lead && <p className="mt-1.5 text-sm text-muted leading-relaxed">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Panel({ title, aside, children, className = "", pad = true }: {
  title?: React.ReactNode; aside?: React.ReactNode; children: React.ReactNode; className?: string; pad?: boolean;
}) {
  return (
    <section className={`panel ${className}`}>
      {(title || aside) && (
        <div className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-4 pb-3 border-b border-rule">
          {title && <h2 className="panel-title">{title}</h2>}
          {aside && <div className="text-xs text-muted">{aside}</div>}
        </div>
      )}
      <div className={pad ? "p-5" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, valueClass = "" }: { label: string; value: React.ReactNode; sub?: React.ReactNode; valueClass?: string }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-muted">{label}</div>
      <div className={`mt-0.5 text-xl font-semibold leading-tight break-words ${valueClass}`}>{value}</div>
      {sub && <div className="mt-0.5 text-xs text-muted truncate">{sub}</div>}
    </div>
  );
}

const TAG: Record<string, string> = {
  gain: "bg-gain-soft text-gain", loss: "bg-loss-soft text-loss", caution: "bg-caution-soft text-caution",
  lapis: "bg-lapis-soft text-lapis", plain: "bg-sunk text-muted border border-rule",
};
export function Tag({ children, t = "plain" }: { children: React.ReactNode; t?: keyof typeof TAG | string }) {
  return <span className={`chip ${TAG[t] || TAG.plain}`}>{children}</span>;
}

export function verdictTone(v?: string): string {
  const s = (v || "").toUpperCase();
  if (/(STRONG_YES|YES|BUY|BULL|APPROVE|STARTER|OUTPERFORM|LONG|FAVOURABLE|FAVORABLE|POSITIVE)/.test(s)) return "gain";
  if (/(STRONG_NO|NO\b|SELL|BEAR|REJECT|AVOID|UNDERPERFORM|SHORT|NEGATIVE)/.test(s)) return "loss";
  if (/(HOLD|NEUTRAL|MAYBE|WATCH|DEFER|RANGE|TRANSITION|NO_EDGE|HIGH_VOL)/.test(s)) return "caution";
  return "plain";
}

/* ── states ─────────────────────────────────────────────────────────────────────────────────── */
export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <div role="alert" className="flex items-start justify-between gap-3 rounded border border-loss/30 bg-loss-soft px-4 py-3 text-sm text-loss">
      <span>{errorText(error)}</span>
      {onRetry && <button className="shrink-0 underline underline-offset-2" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function Empty({ children, action }: { children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 py-6 text-sm text-muted">
      <div>{children}</div>
      {action}
    </div>
  );
}

export function Loading({ what = "Loading live data" }: { what?: string }) {
  return (
    <div className="flex items-center gap-2 py-6 text-sm text-muted" aria-live="polite">
      <span className="inline-block h-3 w-3 animate-spin rounded-full border-2 border-lapis border-t-transparent" />
      {what}…
    </div>
  );
}

/* ── controls ───────────────────────────────────────────────────────────────────────────────── */
export function Seg<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: React.ReactNode }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded border border-rule bg-sunk p-0.5">
      {options.map((o) => (
        <button key={o.value} role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={`rounded px-3 py-1.5 text-sm font-medium transition-colors ${value === o.value ? "bg-surface text-ink shadow-[0_1px_0_#DCE1E7]" : "text-muted hover:text-ink"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3 py-1.5">
      <input type="checkbox" className="mt-0.5 h-4 w-4 accent-[#2547D0]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="text-sm">
        {label}
        {hint && <span className="block text-xs text-muted">{hint}</span>}
      </span>
    </label>
  );
}

/* ── agent transcript: who said what, in order ──────────────────────────────────────────────── */
export function Transcript({ lines, newestFirst = false, max = 400 }: {
  lines: { time?: string; agent?: string; symbol?: string; message?: string; kind?: string }[];
  newestFirst?: boolean; max?: number;
}) {
  const list = (newestFirst ? [...lines].reverse() : lines).slice(0, max);
  if (!list.length) return null;
  return (
    <ol className="divide-y divide-rule/70">
      {list.map((l, i) => (
        <li key={i} className={`grid grid-cols-[7.5rem_1fr] gap-3 py-2.5 text-sm ${l.kind === "thinking" ? "text-faint" : ""}`}>
          <div className="min-w-0">
            <div className={`truncate font-semibold ${l.kind === "error" ? "text-loss" : l.kind === "thinking" ? "text-faint" : "text-ink"}`}>{l.agent}</div>
            <div className="text-xxs text-faint">{(l.time || "").slice(11, 19)}{l.symbol ? ` · ${l.symbol.replace(/\.US$/, "")}` : ""}</div>
          </div>
          <p className={`leading-relaxed ${l.kind === "error" ? "text-loss" : l.kind === "thinking" ? "italic" : "text-ink/90"}`}>{l.message}</p>
        </li>
      ))}
    </ol>
  );
}

/* ── probability strip ──────────────────────────────────────────────────────────────────────── */
export function Strip({ parts }: { parts: { label: string; value: number; color: string }[] }) {
  return (
    <div>
      <div className="flex h-3 overflow-hidden rounded-sm bg-sunk">
        {parts.map((p) => p.value > 0 && <div key={p.label} style={{ width: `${p.value}%`, background: p.color }} title={`${p.label}: ${p.value}%`} />)}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {parts.map((p) => (
          <span key={p.label} className="inline-flex items-center gap-1.5">
            <span className="inline-block h-2 w-2 rounded-sm" style={{ background: p.color }} />{p.label} {p.value}%
          </span>
        ))}
      </div>
    </div>
  );
}
