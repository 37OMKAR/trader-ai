"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import type { Market } from "./api";

type Ctx = { market: Market; setMarket: (m: Market) => void };
const MarketCtx = createContext<Ctx>({ market: "IN", setMarket: () => {} });

export function MarketProvider({ children }: { children: React.ReactNode }) {
  const [market, setM] = useState<Market>("IN");
  useEffect(() => {
    try { const m = localStorage.getItem("tp.market"); if (m === "US" || m === "IN") setM(m); } catch { /* storage blocked */ }
  }, []);
  const setMarket = (m: Market) => { setM(m); try { localStorage.setItem("tp.market", m); } catch { /* ignore */ } };
  return <MarketCtx.Provider value={{ market, setMarket }}>{children}</MarketCtx.Provider>;
}
export const useMarket = () => useContext(MarketCtx);

export const MARKET = {
  IN: { label: "India", cur: "₹", locale: "en-IN", benchmark: "NIFTY 50", vix: "INDIA VIX", watch: "RELIANCE, HDFCBANK, INFY" },
  US: { label: "United States", cur: "$", locale: "en-US", benchmark: "S&P 500", vix: "CBOE VIX", watch: "AAPL.US, NVDA.US, MSFT.US" },
} as const;

export const curOf = (symbol?: string) => (symbol && symbol.toUpperCase().endsWith(".US") ? "$" : "₹");
export const display = (symbol?: string) => (symbol ? symbol.replace(/\.US$/i, "") : "");

export function num(v: any, digits = 2): string {
  if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return "—";
  return Number(v).toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
export function money(v: any, cur = "₹", digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return `${n < 0 ? "−" : ""}${cur}${Math.abs(n).toLocaleString(cur === "$" ? "en-US" : "en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}
export function pct(v: any, digits = 2, sign = true): string {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  return `${sign && n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(digits)}%`;
}
export const tone = (v: any) => (v === null || v === undefined ? "text-muted" : Number(v) > 0 ? "text-gain" : Number(v) < 0 ? "text-loss" : "text-muted");
export const when = (iso?: string) => (iso ? iso.slice(0, 16).replace("T", " ") : "—");
