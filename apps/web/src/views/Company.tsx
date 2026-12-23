"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { when } from "@/lib/market";
import { ErrorNote, Loading, useLoad } from "@/components/ui";

/* Live company map. Work flows left to right; Hermes and the owner sit on top; the day desk and the audit
   team run along the bottom. Pure SVG + CSS animation, so it runs smoothly full screen with no extra library. */

const VW = 2000, VH = 1230;
const POS: Record<string, [number, number]> = {
  Owner: [1000, 70],
  Sentinel: [520, 200], "Company Brain": [800, 200], Hermes: [1080, 200], "Hermes (Chief Supervisor)": [1360, 200],
  "Market Scanner": [110, 470], "Web Researcher": [310, 470],
  "Fundamentals Analyst": [540, 330], "Technical Analyst": [540, 410], "Sentiment Analyst": [540, 490],
  "News & Macro Analyst": [540, 570], "Chart Reader": [540, 650],
  "Bullish Researcher": [780, 440], "Bearish Researcher": [780, 540],
  "Lead Trader": [1010, 490],
  "Aggressive Risk Debator": [1240, 340], "Conservative Risk Debator": [1240, 420], "Neutral Risk Arbiter": [1240, 500],
  "Risk Manager": [1240, 580], "Chief Risk Officer": [1240, 660],
  "Portfolio Manager": [1470, 490], Autopilot: [1700, 440], "Execution Desk": [1890, 540],
  "Day-Trading Desk": [140, 900], "Intraday Risk Officer": [350, 900],
  "Strategy Lab": [140, 1060], "ORB Desk": [380, 1060], "VWAP Pullback Desk": [600, 1060], "Mean Reversion Desk": [820, 1060],
  "Gap & Go Desk": [1040, 1060], "Breakout Desk": [1260, 1060],
  "ORB+ Desk (tuned)": [380, 1150], "Gap & Go+ Desk (tuned)": [600, 1150], "Research Desk": [820, 1150],
  "Scalping Desk": [1560, 1150], "Nifty Futures Scalping Desk": [1780, 1150],
  "Post-Mortem Analyst": [640, 900], "Post-Trade Reflector": [850, 900], "Backtest Agency": [1060, 900],
  "Backtest Chief Auditor": [1270, 900],
  "Multibagger Desk": [1560, 900], "Corporate Research Agent": [1780, 900], "Chief Multibagger Strategist": [1670, 1000],
};
const W = 168, H = 50;
const COLOR: Record<string, { core: string; glow: string; label: string }> = {
  working: { core: "#22E07A", glow: "#22E07A", label: "Working" },
  standby: { core: "#FFC233", glow: "#FFB000", label: "Standby" },
  stopped: { core: "#FF4D4D", glow: "#FF2E2E", label: "Stopped" },
};
const SHORT: Record<string, string> = {
  "Hermes (Chief Supervisor)": "Hermes · Supervisor", "Aggressive Risk Debator": "Aggressive risk", "Conservative Risk Debator": "Conservative risk",
  "Neutral Risk Arbiter": "Neutral arbiter", "Chief Multibagger Strategist": "Multibagger chief", "Corporate Research Agent": "Corporate research",
  "Backtest Chief Auditor": "Chief Auditor", "Intraday Risk Officer": "Intraday risk", "News & Macro Analyst": "News & macro",
  "Fundamentals Analyst": "Fundamentals", "Post-Mortem Analyst": "Post-mortem", "Post-Trade Reflector": "Trade reflector",
  "Technical Analyst": "Technicals", "Day-Trading Desk": "Head of day trading", "Mean Reversion Desk": "Mean reversion desk",
  "VWAP Pullback Desk": "VWAP pullback desk", "Nifty Futures Scalping Desk": "Nifty futures scalper", "Sentiment Analyst": "Sentiment", "Bullish Researcher": "Bull researcher", "Bearish Researcher": "Bear researcher",
};
const DEPT_TINT: Record<string, string> = {
  board: "#7C5CFF", lead: "#5B8CFF", scan: "#20C4E8", research: "#3AA0FF", debate: "#B06BFF", trading: "#2BD9A6",
  risk: "#FF7A59", pm: "#FFD166", exec: "#2BD9A6", desks: "#3EF0B0", scalp: "#FF9F43", day: "#22E07A", audit: "#9AA8C7", long: "#E86BD8",
};
const short = (a: string) => SHORT[a] || a;
const inr = (v: number) => `${v < 0 ? "−" : "+"}₹${Math.abs(Math.round(v)).toLocaleString("en-IN")}`;

function edgePath(a: [number, number], b: [number, number]) {
  const [x1, y1] = a, [x2, y2] = b;
  if (Math.abs(x2 - x1) < 50) {
    const sx = x1 + W / 2, ex = x2 + W / 2, dx = 54;
    return `M${sx},${y1} C${sx + dx},${y1} ${ex + dx},${y2} ${ex},${y2}`;
  }
  if (Math.abs(y2 - y1) > 200 && Math.abs(x2 - x1) < 260) {  // mostly vertical: leave from top/bottom edges
    const sy = y2 > y1 ? y1 + H / 2 : y1 - H / 2, ey = y2 > y1 ? y2 - H / 2 : y2 + H / 2, my = (sy + ey) / 2;
    return `M${x1},${sy} C${x1},${my} ${x2},${my} ${x2},${ey}`;
  }
  const sx = x2 > x1 ? x1 + W / 2 : x1 - W / 2, ex = x2 > x1 ? x2 - W / 2 : x2 + W / 2, mx = (sx + ex) / 2;
  return `M${sx},${y1} C${mx},${y1} ${mx},${y2} ${ex},${y2}`;
}

function Spark({ values, w = 180, h = 44 }: { values: number[]; w?: number; h?: number }) {
  if (values.length < 2) return <div className="text-[11px] text-[#7F93B5]">needs 2 sessions</div>;
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values), span = hi - lo || 1;
  const pts = values.map((v, i) => [i * (w / (values.length - 1)), h - ((v - lo) / span) * (h - 4) - 2]);
  const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const zero = h - ((0 - lo) / span) * (h - 4) - 2;
  const up = values[values.length - 1] >= 0;
  const c = up ? "#22E07A" : "#FF5C5C";
  return (
    <svg width={w} height={h} className="block">
      <defs>
        <linearGradient id="sparkfill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor={c} stopOpacity="0.35" /><stop offset="1" stopColor={c} stopOpacity="0" />
        </linearGradient>
      </defs>
      <line x1={0} x2={w} y1={zero} y2={zero} stroke="#3A4C6E" strokeDasharray="3 3" />
      <path d={`${d} L${w},${h} L0,${h} Z`} fill="url(#sparkfill)" />
      <path d={d} fill="none" stroke={c} strokeWidth={2} style={{ filter: `drop-shadow(0 0 4px ${c})` }} />
      <circle cx={pts[pts.length - 1][0]} cy={pts[pts.length - 1][1]} r={3.2} fill={c} />
    </svg>
  );
}

export default function CompanyView() {
  const q = useLoad(() => api.company(), [], 3000);
  const desk = useLoad(() => api.dayDesk(), [], 15000);
  const gl = useLoad(() => api.golive(), [], 30000);
  const [pick, setPick] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [full, setFull] = useState(false);
  const [clock, setClock] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [vb, setVb] = useState({ x: 0, y: 0, w: VW, h: VH });
  const [hudOpen, setHudOpen] = useState(true);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const toSvg = (cx: number, cy: number) => {
    const r = svgRef.current!.getBoundingClientRect();
    const sc = Math.max(vb.w / r.width, vb.h / r.height);
    const offX = (r.width * sc - vb.w) / 2, offY = (r.height * sc - vb.h) / 2;
    return { x: vb.x + (cx - r.left) * sc - offX, y: vb.y + (cy - r.top) * sc - offY, sc };
  };
  const zoom = (f: number, cx?: number, cy?: number) => setVb((v) => {
    const w = Math.min(VW * 1.4, Math.max(VW / 5, v.w * f)), h = w * (VH / VW);
    const r = svgRef.current?.getBoundingClientRect();
    const px = cx != null && r ? toSvg(cx, cy!) : { x: v.x + v.w / 2, y: v.y + v.h / 2 };
    const kx = (px.x - v.x) / v.w, ky = (px.y - v.y) / v.h;
    return { x: px.x - kx * w, y: px.y - ky * h, w, h };
  });
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.12 : 0.89, e.clientX, e.clientY); };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  });
  const x = q.data as any;

  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === box.current);
    document.addEventListener("fullscreenchange", on);
    const t = setInterval(() => setClock(new Date().toLocaleTimeString("en-IN", { hour12: false })), 1000);
    return () => { document.removeEventListener("fullscreenchange", on); clearInterval(t); };
  }, []);
  const toggleFull = async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await box.current?.requestFullscreen();
    } catch { /* the browser refused; nothing to do */ }
  };

  const byAgent = useMemo(() => Object.fromEntries((x?.nodes || []).map((n: any) => [n.agent, n])), [x]);
  const moving = useMemo(() => {
    const m = new Map<string, number>();
    for (const e of x?.moving || []) m.set(`${e.from}>${e.to}`, (m.get(`${e.from}>${e.to}`) || 0) + 1);
    return m;
  }, [x]);
  const zones = useMemo(() => (x?.departments || []).map((d: any) => {
    const pts = d.agents.map((a: string) => POS[a]).filter(Boolean);
    if (!pts.length) return null;
    const xs = pts.map((p: number[]) => p[0]), ys = pts.map((p: number[]) => p[1]);
    const working = d.agents.filter((a: string) => byAgent[a]?.status === "working").length;
    return { ...d, working, x: Math.min(...xs) - W / 2 - 14, y: Math.min(...ys) - H / 2 - 28, w: Math.max(...xs) - Math.min(...xs) + W + 28,
             h: Math.max(...ys) - Math.min(...ys) + H + 42 };
  }).filter(Boolean), [x, byAgent]);

  const hud = useMemo(() => {
    const d = (desk.data as any)?.IN;
    if (!d) return null;
    const today = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
    const t = (d.days || []).find((z: any) => z.date === today);
    let run = 0;
    const curve = (d.days || []).map((z: any) => (run += z.realized || 0));
    return { today: t, curve, total: d.total_realized, win: d.win_rate_pct, live: (d.open || []).length };
  }, [desk.data]);
  const g = gl.data as any;
  const goTrades = g?.desks?.find((z: any) => String(z.desk || "").startsWith("Day") && z.market === "IN")?.trades ?? 0;

  if (q.error && !x) return <ErrorNote error={q.error} onRetry={q.reload} />;
  if (!x) return <Loading what="Mapping the company" />;
  const sel = pick ? byAgent[pick] : null;

  return (
    <div ref={box} className={`relative overflow-hidden ${full ? "h-screen w-screen" : "rounded-xl"}`}
      style={{ background: "radial-gradient(1200px 700px at 50% 35%, #142347 0%, #0A1226 55%, #060B18 100%)" }}>
      <style>{`
        .cm-flow { stroke-dasharray: 7 10; animation: cm-dash 1s linear infinite; }
        @keyframes cm-dash { to { stroke-dashoffset: -34; } }
        .cm-halo { animation: cm-halo 1.8s ease-out infinite; transform-box: fill-box; transform-origin: center; }
        @keyframes cm-halo { 0% { opacity: .7; transform: scale(1); } 100% { opacity: 0; transform: scale(1.18, 1.6); } }
        .cm-breathe { animation: cm-breathe 3.2s ease-in-out infinite; }
        @keyframes cm-breathe { 0%,100% { stroke-opacity: .35; } 50% { stroke-opacity: .9; } }
        .cm-grid { animation: cm-drift 60s linear infinite; }
        @keyframes cm-drift { to { transform: translate(-40px, -40px); } }
        .cm-node { transition: transform .25s ease; }
        .cm-node:hover { transform: translateY(-2px); }
        @media (prefers-reduced-motion: reduce) { .cm-flow, .cm-halo, .cm-breathe, .cm-grid { animation: none; } .cm-dot { display: none; } }
      `}</style>

      <div className="relative z-10 flex flex-wrap items-center justify-between gap-3 py-4 pl-5 pr-[270px]">
        <div>
          <div className="text-[11px] font-semibold tracking-wide text-[#7FA6FF]">Trader Pro Capital · live</div>
          <h1 className="text-2xl font-bold text-white">Company map</h1>
          <div className="mt-1 flex flex-wrap items-center gap-4 text-sm text-[#B9C6E0]">
            {(["working", "standby", "stopped"] as const).map((s) => (
              <span key={s} className="flex items-center gap-2">
                <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: COLOR[s].core, boxShadow: `0 0 10px ${COLOR[s].glow}` }} />
                <b className="text-base text-white">{x.counts[s]}</b> {COLOR[s].label.toLowerCase()}
              </span>
            ))}
            <span className="text-[#7F93B5]">{x.market_open ? "Market open" : "Market closed"} · {x.enabled ? "autopilot on" : "autopilot off"} · {clock}</span>
          </div>
        </div>
        <div className="flex gap-2">
          <button onClick={async () => { setBusy(true); try { await api.morningNow("IN"); } finally { setBusy(false); } }} disabled={busy}
            className="rounded-md border border-[#2E4470] bg-[#13213F]/80 px-3 py-2 text-sm font-semibold text-[#CFE0FF] hover:border-[#5B8CFF] disabled:opacity-50">
            {busy ? "Starting…" : "Run morning session"}</button>
          <button onClick={toggleFull}
            className="rounded-md bg-gradient-to-b from-[#4D7CFF] to-[#2A55D8] px-3 py-2 text-sm font-semibold text-white shadow-[0_0_18px_rgba(77,124,255,.45)] hover:brightness-110">
            {full ? "Exit full screen" : "Full screen"}</button>
        </div>
      </div>

      {hud && !hudOpen && (
        <button onClick={() => setHudOpen(true)} className="absolute right-5 top-4 z-20 rounded-md border border-[#2A3E66] bg-[#0E1A33]/90 px-3 py-2 text-sm font-semibold text-[#CFE0FF]">
          Day desk <span className={(hud.today?.realized ?? 0) >= 0 ? "text-[#22E07A]" : "text-[#FF6B6B]"}>{inr(hud.today?.realized ?? 0)}</span></button>
      )}
      {hud && hudOpen && (
        <div className="absolute right-5 top-4 z-20 w-[230px] rounded-lg border border-[#2A3E66] bg-[#0E1A33]/85 p-3 text-[#CFE0FF] shadow-[0_8px_30px_rgba(0,0,0,.45)] backdrop-blur">
          <div className="flex items-center justify-between text-[11px] font-semibold text-[#7FA6FF]">Day desk · India
            <button onClick={() => setHudOpen(false)} className="text-[#8DA0C2] hover:text-white" aria-label="Hide stats">Hide</button></div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className={`text-xl font-bold ${(hud.today?.realized ?? 0) >= 0 ? "text-[#22E07A]" : "text-[#FF6B6B]"}`}>{inr(hud.today?.realized ?? 0)}</span>
            <span className="text-[11px] text-[#8DA0C2]">today</span>
          </div>
          <div className="mt-0.5 text-[12px] text-[#9FB2D4]">{hud.today?.trades ?? 0} trades · {hud.today?.wins ?? 0} wins · {hud.live} open</div>
          <div className="mt-2"><Spark values={hud.curve} w={204} /></div>
          <div className="mt-1 flex justify-between text-[11.5px] text-[#9FB2D4]">
            <span>Since start {inr(hud.total || 0)}</span><span>{hud.win ?? "—"}% win</span>
          </div>
          <div className="mt-2 h-1.5 overflow-hidden rounded bg-[#1B2A48]">
            <div className="h-full rounded bg-gradient-to-r from-[#4D7CFF] to-[#22E07A]" style={{ width: `${Math.min(100, (goTrades / 500) * 100)}%` }} />
          </div>
          <div className="mt-1 text-[11px] text-[#8DA0C2]">Go-live sample: {goTrades} / 500 trades{g?.token_cost?.inr_all_time != null ? ` · tokens ₹${Math.round(g.token_cost.inr_all_time)}` : ""}</div>
        </div>
      )}

      <div className="absolute bottom-4 right-5 z-20 flex overflow-hidden rounded-md border border-[#2E4470] bg-[#0E1A33]/90 text-[#CFE0FF] shadow-lg">
        <button className="px-3 py-1.5 text-lg leading-none hover:bg-[#1B2C55]" onClick={() => zoom(0.8)} aria-label="Zoom in">+</button>
        <button className="border-x border-[#2E4470] px-3 py-1.5 text-lg leading-none hover:bg-[#1B2C55]" onClick={() => zoom(1.25)} aria-label="Zoom out">−</button>
        <button className="px-3 py-1.5 text-sm hover:bg-[#1B2C55]" onClick={() => setVb({ x: 0, y: 0, w: VW, h: VH })}>Fit</button>
      </div>
      <svg ref={svgRef} viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`} preserveAspectRatio="xMidYMid meet"
        className={`relative block w-full touch-none select-none ${drag.current ? "cursor-grabbing" : "cursor-grab"} ${full ? "h-[calc(100vh-110px)]" : "min-h-[560px]"}`} style={full ? undefined : { aspectRatio: `${VW} / ${VH}` }} role="img"
        onPointerDown={(e) => { if ((e.target as Element).closest(".cm-node")) return; (e.currentTarget as Element).setPointerCapture(e.pointerId); drag.current = { x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y }; }}
        onPointerMove={(e) => { const d = drag.current; if (!d) return; const { sc } = toSvg(e.clientX, e.clientY); setVb((v) => ({ ...v, x: d.vx - (e.clientX - d.x) * sc, y: d.vy - (e.clientY - d.y) * sc })); }}
        onPointerUp={() => { drag.current = null; }} onPointerLeave={() => { drag.current = null; }}
        aria-label="Company map: agents, their status and the work flowing between them">
        <defs>
          <pattern id="cm-dots" width="40" height="40" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1.1" fill="#24375C" />
          </pattern>
          <linearGradient id="cm-card" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#24375F" /><stop offset="0.5" stopColor="#1A2A4A" /><stop offset="1" stopColor="#131F38" />
          </linearGradient>
          <linearGradient id="cm-card-sel" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#3150A0" /><stop offset="1" stopColor="#1B2C55" />
          </linearGradient>
          <linearGradient id="cm-shine" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#FFFFFF" stopOpacity="0.16" /><stop offset="0.45" stopColor="#FFFFFF" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="cm-edge-live" x1="0" x2="1">
            <stop offset="0" stopColor="#3D7BFF" /><stop offset="1" stopColor="#7DF0FF" />
          </linearGradient>
          <filter id="cm-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="4" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
          <filter id="cm-soft" x="-30%" y="-30%" width="160%" height="160%">
            <feDropShadow dx="0" dy="6" stdDeviation="7" floodColor="#000" floodOpacity="0.55" />
          </filter>
          {Object.entries(DEPT_TINT).map(([id, c]) => (
            <linearGradient key={id} id={`cm-zone-${id}`} x1="0" x2="1" y1="0" y2="1">
              <stop offset="0" stopColor={c} stopOpacity="0.16" /><stop offset="1" stopColor={c} stopOpacity="0.03" />
            </linearGradient>
          ))}
        </defs>

        <g className="cm-grid"><rect x={-VW} y={-VH} width={VW * 3} height={VH * 3} fill="url(#cm-dots)" /></g>

        {zones.map((z: any) => (
          <g key={z.id}>
            <rect x={z.x} y={z.y} width={z.w} height={z.h} rx={14} fill={`url(#cm-zone-${z.id})`}
              stroke={DEPT_TINT[z.id]} strokeOpacity={z.working ? 0.75 : 0.28} strokeWidth={z.working ? 1.6 : 1}
              className={z.working ? "cm-breathe" : undefined} />
            <text x={z.x + 12} y={z.y + 17} fill={DEPT_TINT[z.id]} fontSize={14} fontWeight={700} letterSpacing={0.4}>{z.name}</text>
            {z.working > 0 && <text x={z.x + z.w - 12} y={z.y + 17} textAnchor="end" fill="#22E07A" fontSize={11} fontWeight={600}>{z.working} active</text>}
          </g>
        ))}

        {x.flows.map(([a, b]: string[]) => {
          const pa = POS[a], pb = POS[b];
          if (!pa || !pb) return null;
          const d = edgePath(pa, pb);
          const hits = moving.get(`${a}>${b}`) || 0;
          const both = byAgent[a]?.status === "working" && byAgent[b]?.status === "working";
          const on = hits > 0 || both;
          const id = `cm-e-${a}-${b}`.replace(/[^a-zA-Z0-9-]/g, "_");
          return (
            <g key={id}>
              <path id={id} d={d} fill="none" stroke="#24365A" strokeWidth={1.3} />
              {on && <path d={d} fill="none" stroke="url(#cm-edge-live)" strokeWidth={2.4} className="cm-flow" filter="url(#cm-glow)" />}
              {on && [0, 0.55, 1.1].slice(0, Math.min(3, Math.max(1, hits))).map((delay) => (
                <circle key={delay} r={4} fill="#BFF6FF" className="cm-dot" filter="url(#cm-glow)">
                  <animateMotion dur="1.65s" begin={`${delay}s`} repeatCount="indefinite"><mpath href={`#${id}`} /></animateMotion>
                </circle>
              ))}
            </g>
          );
        })}

        {x.nodes.map((n: any) => {
          const p = POS[n.agent];
          if (!p) return null;
          const c = COLOR[n.status];
          const isSel = pick === n.agent;
          return (
            <g key={n.agent} transform={`translate(${p[0] - W / 2},${p[1] - H / 2})`}>
              <g className="cm-node" onClick={() => setPick(isSel ? null : n.agent)} style={{ cursor: "pointer" }} role="button" tabIndex={0}
                aria-label={`${n.agent}: ${c.label}`} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") setPick(isSel ? null : n.agent); }}>
                {n.status === "working" && <rect width={W} height={H} rx={11} fill="none" stroke={c.glow} strokeWidth={2} className="cm-halo" />}
                <rect width={W} height={H} rx={11} fill={isSel ? "url(#cm-card-sel)" : "url(#cm-card)"} filter="url(#cm-soft)"
                  stroke={n.status === "working" ? c.glow : n.status === "stopped" ? "#FF4D4D" : isSel ? "#6E95FF" : "#33496F"}
                  strokeWidth={n.status === "standby" && !isSel ? 1 : 1.6} />
                <rect x={1} y={1} width={W - 2} height={H / 2} rx={10} fill="url(#cm-shine)" />
                <circle cx={18} cy={H / 2} r={7} fill={c.glow} opacity={0.25} />
                <circle cx={18} cy={H / 2} r={4.6} fill={c.core} filter="url(#cm-glow)" />
                <text x={34} y={21} fill="#F1F5FF" fontSize={14} fontWeight={650}>{short(n.agent)}</text>
                <text x={34} y={38} fill="#8FA4C8" fontSize={11.5}>
                  {n.status === "working" && n.symbol ? `on ${String(n.symbol).replace(".US", "")} · ` : ""}{n.today ? `${n.today} today` : c.label}
                </text>
              </g>
            </g>
          );
        })}
      </svg>

      {sel ? (
        <div className="absolute bottom-4 left-4 z-10 w-[min(420px,calc(100%-2rem))] rounded-lg border border-[#2A3E66] bg-[#0E1A33]/92 p-4 text-[#DCE6FA] shadow-[0_8px_30px_rgba(0,0,0,.5)] backdrop-blur">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2">
              <span className="inline-block h-3 w-3 rounded-full" style={{ background: COLOR[sel.status].core, boxShadow: `0 0 10px ${COLOR[sel.status].glow}` }} />
              <h2 className="text-base font-bold text-white">{sel.agent}</h2>
            </div>
            <button onClick={() => setPick(null)} className="text-sm text-[#8DA0C2] hover:text-white">Close</button>
          </div>
          <p className="mt-1 text-[13px] text-[#9FB2D4]">{COLOR[sel.status].label}: {sel.why} · {sel.today} messages today{sel.last_at ? ` · last ${when(sel.last_at).slice(11, 16)}` : ""}</p>
          {sel.last_message && <p className="mt-2 max-h-40 overflow-y-auto whitespace-pre-line text-[13px] leading-snug">{sel.last_message}</p>}
        </div>
      ) : (
        <div className="pointer-events-none absolute bottom-4 left-5 z-10 text-[12px] text-[#6F84AA]">
          Drag to move · scroll to zoom · click an agent for what it last said · a moving light is a message being handed on
        </div>
      )}
    </div>
  );
}
