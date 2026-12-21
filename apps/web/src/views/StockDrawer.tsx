"use client";

import React, { useEffect } from "react";
import { api } from "@/lib/api";
import { curOf, display, money, num, pct, tone } from "@/lib/market";
import { ErrorNote, Loading, Stat, Tag, useLoad, verdictTone } from "@/components/ui";

export default function StockDrawer({ symbol, onClose }: { symbol: string; onClose: () => void }) {
  const d = useLoad(() => api.details(symbol), [symbol]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  const x = d.data as any;
  const c = curOf(symbol);
  const f = x?.fundamentals || {};
  const pf = x?.features?.price_features || {};
  const sig = x?.prediction || {};
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-ink/25" onClick={onClose}>
      <aside role="dialog" aria-label={`${display(symbol)} company file`} onClick={(e) => e.stopPropagation()}
        className="h-full w-full max-w-xl overflow-y-auto border-l border-rule bg-surface p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-xl font-bold">{display(symbol)}</h2>
            <div className="text-sm text-muted">{x?.name}{x?.sector ? ` · ${x.sector}` : ""}</div>
          </div>
          <button className="btn-quiet" onClick={onClose}>Close</button>
        </div>
        {d.error && <div className="mt-4"><ErrorNote error={d.error} onRetry={d.reload} /></div>}
        {!x && !d.error && <Loading what="Opening the company file" />}
        {x && (
          <div className="mt-5 space-y-6">
            <div className="grid grid-cols-3 gap-4">
              <Stat label="Price" value={money(x.quote.last_price, c)} sub={<span className={tone(x.quote.percent_change)}>{pct(x.quote.percent_change)} today</span>} />
              <Stat label="52-week range" value={`${num(x.quote.low_52w, 0)}–${num(x.quote.high_52w, 0)}`} />
              <Stat label="Market cap" value={f.market_cap_cr ? `₹${num(f.market_cap_cr, 0)} cr` : "—"} sub={c === "$" ? "INR-equivalent" : undefined} />
            </div>
            <section>
              <h3 className="panel-title mb-2">Valuation and quality</h3>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-3">
                {[["P/E", num(f.pe_ratio)], ["Forward P/E", num(f.forward_pe)], ["P/B", num(f.pb_ratio)], ["ROE", pct(f.roe_pct, 1, false)],
                  ["Operating margin", pct(f.operating_margin_pct, 1, false)], ["Debt/equity", num(f.debt_to_equity)],
                  ["Revenue growth", pct(f.revenue_growth_pct, 1)], ["Earnings growth", pct(f.earnings_growth_pct, 1)], ["Dividend yield", pct(f.dividend_yield_pct, 2, false)]]
                  .map(([k, v]) => <div key={k}><dt className="text-xs text-muted">{k}</dt><dd>{v}</dd></div>)}
              </dl>
              {f.unavailable && <p className="hint mt-2">Fundamentals unavailable: {f.unavailable}</p>}
            </section>
            <section>
              <h3 className="panel-title mb-2">Trend</h3>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-3">
                {[["RSI (14)", num(pf.rsi_14, 1)], ["20-day avg", num(pf.sma_20)], ["50-day avg", num(pf.sma_50)],
                  ["5-day return", pct(pf.return_5d_pct)], ["20-day return", pct(pf.return_20d_pct)], ["ATR (14)", num(pf.atr_14)]]
                  .map(([k, v]) => <div key={k}><dt className="text-xs text-muted">{k}</dt><dd>{v}</dd></div>)}
              </dl>
            </section>
            <section>
              <h3 className="panel-title mb-2">Signal model, next 5 days</h3>
              {sig.unavailable ? <p className="hint">{sig.unavailable}</p> : (
                <div className="space-y-1.5 text-sm">
                  <div className="flex items-center gap-2">
                    <Tag t={verdictTone(sig.direction)}>{(sig.direction || "").replace("_", " ")}</Tag>
                    <span>{Math.round((sig.probability_outperform ?? 0) * 100)}% chance to beat the benchmark</span>
                  </div>
                  <p className="hint">Out-of-sample AUC {num(sig.model_card?.test_auc, 3)} ({sig.model_card?.skill}). 0.50 is a coin flip. See Signals for the full model card.</p>
                </div>
              )}
            </section>
            {f.business_summary && <section><h3 className="panel-title mb-2">Business</h3><p className="text-sm leading-relaxed text-ink/85">{f.business_summary}</p></section>}
            {x.upcoming_events && (
              <section>
                <h3 className="panel-title mb-2">Coming up</h3>
                <ul className="text-sm">{Object.entries(x.upcoming_events).slice(0, 4).map(([k, v]: any) => <li key={k}><span className="text-muted">{k}:</span> {String(v)}</li>)}</ul>
              </section>
            )}
            <p className="hint">Data: {x.data_provider}; fundamentals from {f.data_source || "Yahoo Finance"}.</p>
          </div>
        )}
      </aside>
    </div>
  );
}
