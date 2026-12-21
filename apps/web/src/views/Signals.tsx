"use client";

import React, { useState } from "react";
import { api } from "@/lib/api";
import { MARKET, curOf, display, money, num, useMarket, when } from "@/lib/market";
import { Empty, ErrorNote, Loading, PageHeader, Panel, Seg, Stat, Tag, useLoad, verdictTone } from "@/components/ui";

type H = "1D" | "5D" | "20D";

export default function SignalsView() {
  const { market } = useMarket();
  const M = MARKET[market];
  const [h, setH] = useState<H>("5D");
  const card = useLoad(() => api.modelCard(market, h), [market, h]);
  const stocks = useLoad(() => api.stocks(market), [market]);
  const syms = ((stocks.data || []) as any[]).map((s) => s.symbol);
  const sig = useLoad(() => (syms.length ? api.signals(syms, h) : Promise.resolve([])), [syms.join(","), h]);
  const c = card.data as any;
  const auc = c?.test_auc;
  const edge = auc != null && auc >= 0.52;

  return (
    <div className="space-y-5">
      <PageHeader title="Signals"
        lead={`A logistic-regression model trained on two years of ${M.label} prices predicts whether each stock will beat the ${M.benchmark} over the chosen horizon. It is tested walk-forward on dates it never saw, and the result is shown below as it is.`}
        actions={<Seg label="Horizon" value={h} onChange={setH} options={[{ value: "1D", label: "1 day" }, { value: "5D", label: "5 days" }, { value: "20D", label: "20 days" }]} />} />

      <Panel title="How good is the model?" aside={c ? `trained ${when(c.trained_at)} on ${c.stocks} stocks` : null}>
        {card.error ? <ErrorNote error={card.error} onRetry={card.reload} /> : !c ? <Loading what="Training on live prices (first load takes about a minute)" /> : (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-4 md:grid-cols-5">
              <Stat label="Test AUC" value={num(auc, 3)} sub="0.50 = coin flip" valueClass={edge ? "text-gain" : "text-caution"} />
              <Stat label="Test accuracy" value={`${num(c.test_accuracy * 100, 1)}%`} sub={`base rate ${num(c.test_base_rate * 100, 1)}%`} />
              <Stat label="Test samples" value={Number(c.test_samples).toLocaleString("en-IN")} sub={c.test_period} />
              <Stat label="Train samples" value={Number(c.train_samples).toLocaleString("en-IN")} />
              <Stat label="Verdict" value={edge ? "Small edge" : "No edge"} sub={c.skill} valueClass={edge ? "text-gain" : "text-caution"} />
            </div>
            <p className="text-sm leading-relaxed text-muted">
              {edge
                ? `On unseen dates the model ranked winners above losers slightly better than chance (AUC ${num(auc, 3)}). Treat it as one input for the committee, not a trading system.`
                : `On unseen dates the model did no better than chance (AUC ${num(auc, 3)}), so every signal below reads NO_EDGE. Short-horizon direction is close to random in the research literature; this page says so rather than dress it up.`}
            </p>
            <details className="text-sm">
              <summary className="cursor-pointer text-lapis">Model weights</summary>
              <div className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-5">
                {Object.entries(c.coefficients || {}).map(([k, v]) => (
                  <div key={k} className="flex justify-between gap-2"><span className="text-muted">{k}</span><span className="num">{String(v)}</span></div>
                ))}
              </div>
            </details>
          </div>
        )}
      </Panel>

      <Panel title={`Signals for tracked ${M.label} stocks`} aside={`probability of beating ${M.benchmark} over ${h}`} pad={false}>
        {sig.error ? <div className="p-5"><ErrorNote error={sig.error} /></div> : !sig.data || (stocks.loading && !syms.length) ? <div className="p-5"><Loading /></div> : (
          <div className="overflow-x-auto px-5 pb-3">
            <table className="tbl">
              <thead><tr><th>Stock</th><th className="num">Price</th><th className="num">P(beat)</th><th>Signal</th><th>Biggest drivers</th></tr></thead>
              <tbody>
                {[...(sig.data as any[])].sort((a, b) => b.probability_outperform - a.probability_outperform).map((r) => (
                  <tr key={r.symbol}>
                    <td className="font-semibold">{display(r.symbol)}</td>
                    <td className="num">{money(r.price, curOf(r.symbol))}</td>
                    <td className="num">
                      <span className="inline-flex items-center gap-2">
                        <span className="inline-block h-1.5 w-16 rounded bg-sunk"><span className="block h-1.5 rounded bg-lapis" style={{ width: `${r.probability_outperform * 100}%` }} /></span>
                        {num(r.probability_outperform * 100, 1)}%
                      </span>
                    </td>
                    <td><Tag t={verdictTone(r.direction)}>{r.direction.replace("_", " ")}</Tag></td>
                    <td className="text-xs text-muted">{r.top_drivers.join(" · ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!(sig.data as any[]).length && <Empty>No signals: the stock list came back empty.</Empty>}
          </div>
        )}
      </Panel>
    </div>
  );
}
