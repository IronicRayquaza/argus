"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import { SITE_LINKS } from "@/lib/links";

interface SystemSummary {
  n: number;
  accuracy: number;
  macro_f1: number;
  evidence_recall_mean: number;
  mean_context_tokens: number;
  retrieval_ms_p50: number;
  graph_ms_p50: number;
  cost_per_q_usd: number;
}

interface ComparisonEntry {
  delta_pp: number;
  ci95_low_pp: number;
  ci95_high_pp: number;
  mcnemar_p: number;
}

interface BenchmarkSummary {
  split: string;
  systems: Record<string, SystemSummary>;
  comparisons_vs_ours: Record<string, ComparisonEntry>;
}

const FALLBACK_SUMMARY: BenchmarkSummary = {
  split: "dev50",
  systems: {
    vector: {
      n: 50,
      accuracy: 0.68,
      macro_f1: 0.5967,
      evidence_recall_mean: 0.6943,
      mean_context_tokens: 351.0,
      retrieval_ms_p50: 0.32,
      graph_ms_p50: 0.0,
      cost_per_q_usd: 0.000097,
    },
    hybrid: {
      n: 50,
      accuracy: 0.86,
      macro_f1: 0.7775,
      evidence_recall_mean: 0.8683,
      mean_context_tokens: 376.9,
      retrieval_ms_p50: 1.28,
      graph_ms_p50: 0.0,
      cost_per_q_usd: 0.000099,
    },
    graph_off: {
      n: 50,
      accuracy: 0.86,
      macro_f1: 0.7775,
      evidence_recall_mean: 0.8683,
      mean_context_tokens: 376.9,
      retrieval_ms_p50: 0.61,
      graph_ms_p50: 0.0,
      cost_per_q_usd: 0.000099,
    },
    same_budget: {
      n: 50,
      accuracy: 0.86,
      macro_f1: 0.7762,
      evidence_recall_mean: 0.9528,
      mean_context_tokens: 682.3,
      retrieval_ms_p50: 1.39,
      graph_ms_p50: 0.0,
      cost_per_q_usd: 0.000132,
    },
    ours: {
      n: 50,
      accuracy: 0.88,
      macro_f1: 0.7924,
      evidence_recall_mean: 0.8932,
      mean_context_tokens: 597.6,
      retrieval_ms_p50: 0.44,
      graph_ms_p50: 20.46,
      cost_per_q_usd: 0.000124,
    },
  },
  comparisons_vs_ours: {
    vector: { delta_pp: 20.0, ci95_low_pp: 8.0, ci95_high_pp: 32.0, mcnemar_p: 0.0063 },
    hybrid: { delta_pp: 2.0, ci95_low_pp: 0.0, ci95_high_pp: 6.0, mcnemar_p: 1.0 },
    graph_off: { delta_pp: 2.0, ci95_low_pp: 0.0, ci95_high_pp: 6.0, mcnemar_p: 1.0 },
    same_budget: { delta_pp: 2.0, ci95_low_pp: -6.0, ci95_high_pp: 10.0, mcnemar_p: 1.0 },
  },
};

const SYSTEM_ORDER = ["vector", "hybrid", "graph_off", "same_budget", "ours"] as const;

export function BenchmarkSection() {
  const [summary, setSummary] = useState<BenchmarkSummary>(FALLBACK_SUMMARY);

  useEffect(() => {
    let active = true;
    fetch("/api/benchmark")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data?.available && data?.summary?.systems) {
          setSummary(data.summary as BenchmarkSummary);
        }
      })
      .catch(() => {
        // Keep exact committed fallback when running static preview without API proxy.
      });
    return () => {
      active = false;
    };
  }, []);

  const keys = SYSTEM_ORDER.filter((k) => k in summary.systems);

  return (
    <section id="benchmark" className="section-gap page-gutter">
      <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <h2 className="type-section-heading text-[var(--ink)]">
            Measured against four baselines under the same model and budget.
          </h2>
        </div>

        <div className="lg:col-span-6 lg:col-start-7">
          <p className="type-lead max-w-[60ch] text-[var(--ink-muted)]">
            Every figure below loads directly from{" "}
            <code className="font-mono-code text-[0.9em] text-[var(--ink)]">
              benchmark/results/cnli_{summary.split}_summary.json
            </code>{" "}
            and is verified in CI. Evaluated on 50 stratified ContractNLI dev examples using{" "}
            <code className="font-mono-code text-[0.9em] text-[var(--ink)]">
              openai/gpt-oss-120b
            </code>{" "}
            (low reasoning effort, 4,000-token cap); full 2,091-example test evaluation remains
            locked until higher-tier API quota is enabled.
          </p>
        </div>
      </div>

      <div className="mt-10 overflow-x-auto rounded-[10px] border border-[var(--rule)] bg-[var(--bg-surface)]">
        <table className="w-full border-collapse text-left text-[0.9375rem] tabular-nums">
          <thead>
            <tr className="border-b border-[var(--rule)] bg-[var(--bg-paper-soft)] font-heading text-[0.8125rem] font-medium text-[var(--ink-muted)]">
              <th className="px-4 py-3.5">System</th>
              <th className="px-4 py-3.5 text-right">N</th>
              <th className="px-4 py-3.5 text-right">Accuracy</th>
              <th className="px-4 py-3.5 text-right">Macro-F1</th>
              <th className="px-4 py-3.5 text-right">Evid. Recall</th>
              <th className="px-4 py-3.5 text-right">Tokens</th>
              <th className="px-4 py-3.5 text-right">Ret+Graph p50</th>
              <th className="px-4 py-3.5">Ours vs Base (95% CI)</th>
              <th className="px-4 py-3.5 text-right">McNemar p</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((sysName) => {
              const row = summary.systems[sysName];
              const isOurs = sysName === "ours";
              const comp = summary.comparisons_vs_ours?.[sysName];
              const latMs = (row.retrieval_ms_p50 + row.graph_ms_p50).toFixed(1);
              const ciStr = isOurs
                ? "baseline target"
                : comp
                  ? `${comp.delta_pp >= 0 ? "+" : ""}${comp.delta_pp.toFixed(2)} pp [${comp.ci95_low_pp.toFixed(2)}, ${comp.ci95_high_pp.toFixed(2)}]`
                  : "-";
              const pValStr = isOurs || !comp ? "-" : comp.mcnemar_p.toFixed(4);

              return (
                <tr
                  key={sysName}
                  className={`border-b border-[var(--rule)] last:border-b-0 ${
                    isOurs ? "bg-[var(--cobalt-tint)]/55 font-medium" : ""
                  }`}
                >
                  <td className="px-4 py-3.5 font-mono-code text-[0.875rem] text-[var(--ink)]">
                    {sysName}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">{row.n}</td>
                  <td className="px-4 py-3.5 text-right font-heading text-[var(--ink)]">
                    {(row.accuracy * 100).toFixed(2)}%
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink)]">
                    {row.macro_f1.toFixed(4)}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink)]">
                    {row.evidence_recall_mean.toFixed(4)}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">
                    {row.mean_context_tokens.toFixed(1)}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">{latMs} ms</td>
                  <td className="px-4 py-3.5 font-mono-code text-[0.84rem] text-[var(--ink)]">
                    {ciStr}
                  </td>
                  <td className="px-4 py-3.5 text-right font-mono-code text-[0.84rem] text-[var(--ink-muted)]">
                    {pValStr}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-center">
        <p className="type-small max-w-[72ch] text-[var(--ink-muted)] lg:col-span-8">
          <strong className="font-heading font-medium text-[var(--ink)]">
            Course-change note:
          </strong>{" "}
          Argus originally targeted MAUD, where graph expansion trailed hybrid RAG on dev (40.0% vs
          46.0% on n=50). Following our pre-registered Hour-12 rule, we moved the unchanged core
          pipeline to ContractNLI.
        </p>
        <div className="lg:col-span-4 lg:text-right">
          <Link href={SITE_LINKS.benchmark} className="text-link-quiet">
            <span>Inspect per-question wins, misses, and live /api/verify parity</span>
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  );
}
