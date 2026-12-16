"use client";

import React, { useState, useEffect } from "react";
import { 
  Cpu, 
  Sparkles, 
  Activity, 
  CheckCircle2, 
  ShieldAlert, 
  TrendingUp, 
  BrainCircuit, 
  Sliders, 
  Search, 
  Play, 
  Zap, 
  Layers,
  Terminal,
  Volume2,
  Video,
  Send,
  Code2,
  Clock,
  CheckCircle,
  AlertCircle,
  Copy,
  Check,
  RefreshCw,
  Server,
  ArrowRight,
  Database,
  Lock,
  Globe
} from "lucide-react";
import { MarketAPI } from "@/lib/api";

interface SkillItem {
  skill_id: string;
  name: string;
  category: string;
  status: string;
  version: string;
  description: string;
  latency_ms?: number;
  tools_used: string[];
}

export function HermesSkillsView() {
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedCategory, setSelectedCategory] = useState("ALL");
  const [searchTerm, setSearchTerm] = useState("");
  const [activeSkill, setActiveSkill] = useState<SkillItem | null>(null);
  
  // Sandbox State
  const [sandboxStock, setSandboxStock] = useState<string>("RELIANCE");
  const [sandboxRisk, setSandboxRisk] = useState<number>(5.0);
  const [sandboxConfidence, setSandboxConfidence] = useState<number>(85);
  const [sandboxResult, setSandboxResult] = useState<any>(null);
  const [isRunningSandbox, setIsRunningSandbox] = useState(false);
  const [copiedJson, setCopiedJson] = useState(false);
  const [activeInspectorTab, setActiveInspectorTab] = useState<"sandbox" | "architecture" | "telemetry" | "prompt">("sandbox");

  useEffect(() => {
    MarketAPI.listSkills()
      .then((data) => {
        const list = (data as unknown) as SkillItem[];
        setSkills(list);
        if (list.length > 0) setActiveSkill(list[0]);
        setLoading(false);
      })
      .catch((err) => {
        console.error("Failed to load skills:", err);
        setLoading(false);
      });
  }, []);

  const categories = [
    { id: "ALL", label: "All Skills (12)" },
    { id: "QUANT_ANALYSIS", label: "Technical & Quant" },
    { id: "FUNDAMENTAL", label: "Fundamentals" },
    { id: "DERIVATIVES", label: "F&O Derivatives" },
    { id: "MACRO", label: "Macro & News" },
    { id: "AGENT_DEBATE", label: "Bull/Bear Debate" },
    { id: "RISK_GOVERNANCE", label: "Kelly Risk Arbiter" },
    { id: "QUANT_EVOLUTION", label: "Genetic Evolution" },
    { id: "SELF_LEARNING", label: "Reflection Memory" },
    { id: "MULTIMODAL_VOICE", label: "Neural TTS Voice" },
    { id: "MULTIMODAL_VIDEO", label: "Talking Avatar" },
    { id: "CONNECTORS", label: "Telegram Dispatcher" },
  ];

  const filteredSkills = skills.filter((s) => {
    const matchesCat = selectedCategory === "ALL" || s.category === selectedCategory;
    const matchesSearch =
      s.name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      s.description.toLowerCase().includes(searchTerm.toLowerCase()) ||
      s.skill_id.toLowerCase().includes(searchTerm.toLowerCase());
    return matchesCat && matchesSearch;
  });

  // Every skill runs against the real API on live data. Skills that need the whole
  // LongCat committee point you to the Hermes Agent Hub, where you can watch it run.
  const runSkillSandbox = async (skill: SkillItem) => {
    setIsRunningSandbox(true);
    setSandboxResult(null);
    const sym = sandboxStock;
    const t0 = performance.now();
    let output: unknown;
    let status = "COMPLETED_SUCCESS";
    try {
      switch (skill.skill_id) {
        case "SKILL_TECHNICAL_CHART_ANALYSIS":
          output = await MarketAPI.getStockFeatures(sym); break;
        case "SKILL_FUNDAMENTAL_VALUATION_AUDIT":
          output = ((await MarketAPI.getStockDetails(sym)) as any).fundamentals; break;
        case "SKILL_SENTIMENT_DERIVATIVES_DECODER": {
          const c: any = await MarketAPI.getOptionChain(sym, 11);
          output = { symbol: sym, expiry: c.expiry_date, pcr_oi: c.pcr_oi, pcr_volume: c.pcr_volume, max_pain: c.max_pain,
                     sentiment: c.sentiment, fii_dii: await MarketAPI.getFiiDii(), source: c.data_source };
          break;
        }
        case "SKILL_MACRO_GEOPOLITICAL_SENTINEL":
          output = await MarketAPI.getMarketRegime(); break;
        case "SKILL_POST_TRADE_ALPHA_REFLECTION":
          output = await MarketAPI.getBrainMemory(sym); break;
        case "SKILL_TINYFISH_LIVE_WEB_RESEARCH":
          output = await MarketAPI.getDeepResearch(sym); break;
        case "SKILL_STRATEGY_GENETIC_MUTATION":
          output = await MarketAPI.getStrategyTemplates(); break;
        case "SKILL_TELEGRAM_WHATSAPP_DISPATCHER":
          output = await (await fetch("/api/v1/telegram/status")).json(); break;
        default:
          status = "RUN_IN_AGENT_HUB";
          output = { message: `"${skill.name}" is part of the full LongCat committee. Open Hermes Agent Hub and press Run committee for ${sym} to watch it live.` };
      }
    } catch (e) {
      status = "FAILED";
      output = { error: e instanceof Error ? e.message : String(e) };
    }
    setSandboxResult({
      skill_id: skill.skill_id,
      executed_at: new Date().toISOString(),
      latency_ms: Math.round(performance.now() - t0),
      status,
      output,
    });
    setIsRunningSandbox(false);
  };

  const copyResultToClipboard = () => {
    if (sandboxResult) {
      navigator.clipboard.writeText(JSON.stringify(sandboxResult.output, null, 2));
      setCopiedJson(true);
      setTimeout(() => setCopiedJson(false), 2000);
    }
  };

  return (
    <div className="space-y-6">
      {/* Top Banner Header */}
      <div className="bg-gradient-to-r from-emerald-950/70 via-[#0a0f1d]/90 to-indigo-950/70 border border-emerald-500/30 rounded-2xl p-6 relative overflow-hidden backdrop-blur-xl shadow-2xl">
        <div className="absolute -right-10 -top-10 w-72 h-72 bg-emerald-500/10 rounded-full blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-6">
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-emerald-400 font-mono text-xs uppercase tracking-widest">
              <BrainCircuit className="w-4 h-4 text-emerald-400 animate-pulse" />
              <span>Hermes Autonomous Multi-Agent Command & Capabilities Matrix</span>
            </div>
            <h1 className="text-2xl lg:text-3xl font-extrabold text-white tracking-tight flex items-center gap-3">
              <span>Hermes Agent Running Skills</span>
              <span className="text-xs px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-300 font-mono border border-emerald-500/40">
                {skills.length} REGISTERED
              </span>
            </h1>
            <p className="text-slate-300 text-sm max-w-3xl leading-relaxed">
              The specialized skills running inside the Hermes trading firm. Every skill runs deterministically or neuro-symbolically across live Indian equities, options chains, risk arbiters, and multimodal broadcasting channels.
            </p>
          </div>

          {/* Quick Metrics */}
          <div className="grid grid-cols-3 gap-3 shrink-0">
            <div className="bg-slate-950/80 border border-emerald-500/30 px-4 py-2.5 rounded-xl text-center font-mono">
              <div className="text-[10px] text-slate-400 uppercase">Registered Skills</div>
              <div className="text-xl font-bold text-emerald-400">{loading ? "…" : skills.length}</div>
            </div>
            <div className="bg-slate-950/80 border border-cyan-500/30 px-4 py-2.5 rounded-xl text-center font-mono">
              <div className="text-[10px] text-slate-400 uppercase">Last sandbox run</div>
              <div className="text-xl font-bold text-cyan-400">{sandboxResult ? `${sandboxResult.latency_ms} ms` : "—"}</div>
            </div>
            <div className="bg-slate-950/80 border border-purple-500/30 px-4 py-2.5 rounded-xl text-center font-mono">
              <div className="text-[10px] text-slate-400 uppercase">Last run status</div>
              <div className="text-sm font-bold text-purple-400 pt-1">{sandboxResult ? sandboxResult.status : "not run yet"}</div>
            </div>
          </div>
        </div>
      </div>

      {/* Category Navigation & Search */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex items-center gap-1.5 overflow-x-auto pb-2 scrollbar-none">
          {categories.map((cat) => (
            <button
              key={cat.id}
              onClick={() => setSelectedCategory(cat.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-mono font-medium transition whitespace-nowrap ${
                selectedCategory === cat.id
                  ? "bg-emerald-600 text-white shadow-lg shadow-emerald-600/30 ring-1 ring-emerald-400"
                  : "bg-slate-900/90 text-slate-400 hover:text-white border border-slate-800"
              }`}
            >
              {cat.label}
            </button>
          ))}
        </div>

        <div className="relative min-w-[260px]">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search skill, tool or engine..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-9 pr-3 py-1.5 bg-slate-900 border border-slate-800 rounded-lg text-xs text-slate-200 focus:outline-none focus:border-emerald-500 font-mono"
          />
        </div>
      </div>

      {/* Main Content: Skill Cards + Expanded Inspector Panel */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left Column: Skill Cards List */}
        <div className="lg:col-span-6 space-y-3">
          {loading && (
            <div className="space-y-3">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="p-4 rounded-xl border border-slate-800/80 bg-slate-900/70 animate-pulse space-y-3">
                  <div className="h-3 w-32 bg-slate-800 rounded" />
                  <div className="h-4 w-56 bg-slate-800 rounded" />
                  <div className="h-3 w-full bg-slate-800/70 rounded" />
                </div>
              ))}
            </div>
          )}

          {!loading && filteredSkills.length === 0 && (
            <div className="p-12 rounded-xl border border-slate-800 bg-slate-900/70 text-center space-y-2">
              <div className="text-sm font-semibold text-slate-200">No skills match this filter</div>
              <div className="text-xs text-slate-400 max-w-sm mx-auto">
                {skills.length === 0
                  ? "The Hermes registry returned no skills. Start the API, then refresh — twelve skills should appear here."
                  : "Try a different category or clear the search box."}
              </div>
            </div>
          )}

          {!loading && filteredSkills.map((skill) => {
            const isSelected = activeSkill?.skill_id === skill.skill_id;
            return (
              <div
                key={skill.skill_id}
                onClick={() => {
                  setActiveSkill(skill);
                  setSandboxResult(null);
                }}
                className={`p-4 rounded-xl border transition cursor-pointer flex flex-col justify-between gap-3 ${
                  isSelected
                    ? "bg-slate-900 border-emerald-500/70 shadow-lg shadow-emerald-950/50 ring-1 ring-emerald-500/40"
                    : "bg-slate-900/70 border-slate-800/90 hover:border-slate-700 hover:bg-slate-900"
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-emerald-400 font-semibold">{skill.skill_id}</span>
                      <span className="px-1.5 py-0.5 bg-slate-800 text-[10px] font-mono text-slate-300 rounded border border-slate-700">
                        v{skill.version}
                      </span>
                      <span className="px-1.5 py-0.5 bg-emerald-500/10 text-[10px] font-mono text-emerald-400 rounded border border-emerald-500/20">
                        {skill.category}
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-white tracking-tight">{skill.name}</h3>
                  </div>

                  <div className="flex items-center gap-1.5 text-xs font-mono text-slate-300 bg-slate-950 px-2 py-1 rounded border border-slate-800">
                    <Zap className="w-3 h-3 text-amber-400" />
                    <span>{skill.category}</span>
                  </div>
                </div>

                <p className="text-xs text-slate-400 leading-relaxed">{skill.description}</p>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-800/80 text-[11px] font-mono text-slate-400">
                  <div className="flex items-center gap-1.5">
                    <Layers className="w-3 h-3 text-purple-400" />
                    <span>Stack: {skill.tools_used.join(" • ")}</span>
                  </div>
                  <div className="flex items-center gap-1 text-emerald-400 font-medium">
                    <span className="w-2 h-2 rounded-full bg-emerald-400 pulse-active shadow-glow-green" />
                    <span>ACTIVE RUNNING</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>

        {/* Right Column: Deep-Dive Skill Telemetry & Live Interactive Sandbox */}
        <div className="lg:col-span-6 space-y-4">
          {activeSkill ? (
            <div className="bg-[#090e18] border border-slate-800 rounded-xl p-5 space-y-5 sticky top-20 shadow-2xl">
              {/* Header */}
              <div className="flex items-center justify-between border-b border-slate-800/80 pb-4">
                <div className="flex items-center gap-2.5">
                  <div className="p-2 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-400">
                    <Terminal className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-white font-mono">{activeSkill.name}</h3>
                    <div className="text-xs text-slate-400 font-mono">{activeSkill.skill_id}</div>
                  </div>
                </div>
                <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400 text-xs font-mono font-semibold">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 pulse-active shadow-glow-green" />
                  <span>READY</span>
                </div>
              </div>

              {/* Sub-Tabs for Inspector */}
              <div className="flex items-center gap-2 border-b border-slate-800/80 pb-2">
                {[
                  { id: "sandbox", label: "Live Sandbox Runner" },
                  { id: "architecture", label: "Architecture Flow" },
                  { id: "telemetry", label: "Live Telemetry" },
                  { id: "prompt", label: "Prompt & Schema" },
                ].map((t) => (
                  <button
                    key={t.id}
                    onClick={() => setActiveInspectorTab(t.id as any)}
                    className={`px-3 py-1 rounded-md text-xs font-mono font-medium transition ${
                      activeInspectorTab === t.id
                        ? "bg-slate-800 text-emerald-400 border border-emerald-500/30"
                        : "text-slate-400 hover:text-white"
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              {/* TAB 1: Live Sandbox Runner */}
              {activeInspectorTab === "sandbox" && (
                <div className="space-y-4">
                  {/* Parameter Controls */}
                  <div className="grid grid-cols-2 gap-3 bg-slate-950/70 p-3.5 rounded-lg border border-slate-800">
                    <div>
                      <label className="text-[11px] font-mono text-slate-400 block mb-1">TARGET SYMBOL</label>
                      <select
                        value={sandboxStock}
                        onChange={(e) => setSandboxStock(e.target.value)}
                        className="w-full bg-slate-900 border border-slate-800 text-xs text-white rounded p-1.5 font-mono focus:outline-none focus:border-emerald-500"
                      >
                        <option value="RELIANCE">RELIANCE.NS</option>
                        <option value="TCS">TCS.NS</option>
                        <option value="HDFCBANK">HDFCBANK.NS</option>
                        <option value="INFY">INFY.NS</option>
                        <option value="TATAMOTORS">TATAMOTORS.NS</option>
                      </select>
                    </div>

                    <div>
                      <label className="text-[11px] font-mono text-slate-400 block mb-1">
                        RISK BUDGET: <span className="text-emerald-400 font-bold">{sandboxRisk}%</span>
                      </label>
                      <input
                        type="range"
                        min="1"
                        max="15"
                        step="0.5"
                        value={sandboxRisk}
                        onChange={(e) => setSandboxRisk(parseFloat(e.target.value))}
                        className="w-full accent-emerald-500"
                      />
                    </div>
                  </div>

                  {/* Run Button */}
                  <button
                    onClick={() => runSkillSandbox(activeSkill)}
                    disabled={isRunningSandbox}
                    className="w-full py-3 bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 disabled:opacity-50 text-white rounded-xl text-xs font-bold font-mono flex items-center justify-center gap-2 shadow-lg shadow-emerald-600/30 transition"
                  >
                    {isRunningSandbox ? (
                      <span className="flex items-center gap-2">
                        <RefreshCw className="w-4 h-4 animate-spin text-white" />
                        Executing Skill Autonomous Pipeline on {sandboxStock}...
                      </span>
                    ) : (
                      <span className="flex items-center gap-2">
                        <Play className="w-4 h-4 fill-current text-white" />
                        Execute Live Skill Simulation on {sandboxStock}
                      </span>
                    )}
                  </button>

                  {/* Output Terminal */}
                  {sandboxResult ? (
                    <div className="bg-slate-950 rounded-xl border border-emerald-500/40 overflow-hidden text-xs font-mono space-y-2">
                      <div className="bg-slate-900/90 px-4 py-2 flex items-center justify-between border-b border-slate-800">
                        <span className="text-emerald-400 font-bold flex items-center gap-1.5">
                          <CheckCircle className="w-3.5 h-3.5" />
                          Execution Output (Status: {sandboxResult.status} • Measured: {sandboxResult.latency_ms} ms)
                        </span>
                        <button
                          onClick={copyResultToClipboard}
                          className="flex items-center gap-1 text-[10px] text-slate-400 hover:text-white transition"
                        >
                          {copiedJson ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                          <span>{copiedJson ? "Copied" : "Copy JSON"}</span>
                        </button>
                      </div>
                      <pre className="p-4 text-[11px] text-slate-200 overflow-x-auto max-h-64 scrollbar-thin">
                        {JSON.stringify(sandboxResult.output, null, 2)}
                      </pre>
                    </div>
                  ) : (
                    <div className="p-6 bg-slate-950/60 rounded-xl border border-dashed border-slate-800 text-center text-slate-500 text-xs font-mono">
                      Click the green execute button above to trigger an autonomous simulation of <span className="text-slate-300">{activeSkill.name}</span>.
                    </div>
                  )}
                </div>
              )}

              {/* TAB 2: Architecture Flow */}
              {activeInspectorTab === "architecture" && (
                <div className="space-y-4 text-xs font-mono">
                  <div className="bg-slate-950 p-4 rounded-xl border border-slate-800 space-y-3">
                    <div className="text-slate-300 font-bold text-sm">Pipeline Execution Flow</div>
                    <div className="flex items-center gap-2 text-slate-400">
                      <div className="px-2 py-1 bg-slate-900 rounded border border-slate-700 text-cyan-400">
                        1. NSE Market Feed / Yahoo
                      </div>
                      <ArrowRight className="w-3 h-3 text-slate-500" />
                      <div className="px-2 py-1 bg-slate-900 rounded border border-slate-700 text-emerald-400">
                        2. {activeSkill.skill_id}
                      </div>
                      <ArrowRight className="w-3 h-3 text-slate-500" />
                      <div className="px-2 py-1 bg-slate-900 rounded border border-slate-700 text-purple-400">
                        3. Hermes Synthesis
                      </div>
                    </div>
                    <p className="text-slate-400 text-xs leading-relaxed pt-2">
                      This skill operates as a sovereign quantitative service within the Hermes trading firm. Outputs are passed through the 3-Way Risk Committee (Neutral Half-Kelly Arbiter) before committing to paper positions in <code className="text-emerald-400">market_ai.db</code>.
                    </p>
                  </div>
                </div>
              )}

              {/* TAB 3: Live Telemetry */}
              {activeInspectorTab === "telemetry" && (
                <div className="space-y-3 text-xs font-mono bg-slate-950 p-4 rounded-xl border border-slate-800">
                  <div className="flex justify-between border-b border-slate-800 pb-2">
                    <span className="text-slate-400">Assigned Multi-Agent Role:</span>
                    <span className="text-emerald-400 font-bold">Hermes Sovereign Specialist</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-2">
                    <span className="text-slate-400">Inference Engine:</span>
                    <span className="text-sky-400">Nous Hermes-3 70B + DeepSeek-V3 Fallback</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-2">
                    <span className="text-slate-400">Target Latency SLA:</span>
                    <span className="text-amber-400">measured when you run it below</span>
                  </div>
                  <div className="flex justify-between border-b border-slate-800 pb-2">
                    <span className="text-slate-400">Persistence Target:</span>
                    <span className="text-purple-400">SQLite market_ai.db / TimescaleDB</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-slate-400">Memory Bank Access:</span>
                    <span className="text-emerald-400">Long-Term Post-Trade Reflection Active</span>
                  </div>
                </div>
              )}

              {/* TAB 4: Prompt & Schema */}
              {activeInspectorTab === "prompt" && (
                <div className="space-y-3 text-xs font-mono">
                  <div className="bg-slate-950 p-3.5 rounded-xl border border-slate-800 space-y-2">
                    <div className="text-slate-400 font-bold">System Directive Header:</div>
                    <div className="text-slate-300 text-[11px] bg-slate-900 p-2.5 rounded border border-slate-800 leading-relaxed">
                      {`You are an elite institutional quantitative specialist executing ${activeSkill.name}. Adhere strictly to SEBI risk boundaries, 2 ATR trailing stops, and Half-Kelly position sizing.`}
                    </div>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="bg-slate-900/90 border border-slate-800 rounded-xl p-12 text-center text-slate-400 text-xs font-mono">
              Select a skill from the left column to inspect telemetry, schemas, and live sandbox execution.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
