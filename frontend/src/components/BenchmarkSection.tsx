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

const SYSTEM_LABELS: Record<string, string> = {
  vector: "Standard AI search (vector)",
  hybrid: "Keyword + AI search (hybrid)",
  graph_off: "Argus without links (graph_off)",
  same_budget: "Extra nearby text (same_budget)",
  ours: "Argus with links (ours)",
};

function outcomeText(summary: { split: string; systems: Record<string, SystemSummary> }): string {
  const { ours, hybrid, vector } = summary.systems;
  if (!ours || !hybrid) return "";
  const pct = (x: number) => `${(x * 100).toFixed(0)}%`;
  const set = summary.split.startsWith("test") ? "held-out test questions" : "development questions";
  const versus =
    ours.accuracy === hybrid.accuracy
      ? `the same as keyword + AI search`
      : `against ${pct(hybrid.accuracy)} for keyword + AI search`;
  const base = vector ? ` and ${pct(vector.accuracy)} for AI search alone` : "";
  return `On ${ours.n} ${set}, Argus answers ${pct(ours.accuracy)} correctly, ${versus}${base}. The sample is too small to show that links improve accuracy on single NDAs.`;
}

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
      <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-6">
          <h2 className="type-section-heading text-[var(--ink)]">
            Tested against four search methods.
          </h2>
        </div>

        <div className="lg:col-span-5 lg:col-start-8 lg:text-right">
          <p className="type-lead max-w-[46ch] text-[var(--ink-muted)] lg:ml-auto">
            {outcomeText(summary)}
          </p>
        </div>
      </div>

      <div className="mt-10 overflow-x-auto rounded-[10px] border border-[var(--rule)] bg-[var(--bg-surface)]">
        <table className="w-full border-collapse text-left text-[0.9375rem] tabular-nums">
          <thead>
            <tr className="border-b border-[var(--rule)] bg-[var(--bg-paper-soft)] font-heading text-[0.8125rem] font-medium text-[var(--ink-muted)]">
              <th className="px-4 py-3.5">Method</th>
              <th className="px-4 py-3.5 text-right">Questions</th>
              <th className="px-4 py-3.5 text-right">Accuracy</th>
              <th className="px-4 py-3.5 text-right">Balance (F1)</th>
              <th className="px-4 py-3.5 text-right">Evidence Found</th>
              <th className="px-4 py-3.5 text-right">Text Read</th>
              <th className="px-4 py-3.5 text-right">Search Time</th>
              <th className="px-4 py-3.5">Gain vs Method (95% range)</th>
              <th className="px-4 py-3.5 text-right">Significance (p)</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((sysName) => {
              const row = summary.systems[sysName];
              const isOurs = sysName === "ours";
              const comp = summary.comparisons_vs_ours?.[sysName];
              const latMs = (row.retrieval_ms_p50 + row.graph_ms_p50).toFixed(1);
              const ciStr = isOurs
                ? "-"
                : comp
                  ? `${comp.delta_pp >= 0 ? "+" : ""}${comp.delta_pp.toFixed(2)} pts [${comp.ci95_low_pp.toFixed(2)}, ${comp.ci95_high_pp.toFixed(2)}]`
                  : "-";
              const pValStr = isOurs || !comp ? "-" : comp.mcnemar_p.toFixed(4);

              return (
                <tr
                  key={sysName}
                  className={`border-b border-[var(--rule)] last:border-b-0 ${
                    isOurs ? "bg-[var(--cobalt-tint)]/55 font-medium" : ""
                  }`}
                >
                  <td className="px-4 py-3.5 font-heading text-[0.9rem] text-[var(--ink)]">
                    {SYSTEM_LABELS[sysName] || sysName}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">{row.n}</td>
                  <td className="px-4 py-3.5 text-right font-heading text-[var(--ink)]">
                    {(row.accuracy * 100).toFixed(2)}%
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink)]">
                    {row.macro_f1.toFixed(4)}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink)]">
                    {(row.evidence_recall_mean * 100).toFixed(2)}%
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">
                    {row.mean_context_tokens.toFixed(0)} tok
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
          <strong className="font-heading font-medium text-[var(--ink)]">Why NDAs:</strong> We
          first tested merger agreements (MAUD), where our rules helped find more evidence but scored
          lower than keyword search (40.0% vs 46.0%). Following our pre-set cutoff rule, we switched
          the same tool to NDA reviews (ContractNLI).
        </p>
        <div className="lg:col-span-4 lg:text-right">
          <Link href={SITE_LINKS.benchmark} className="text-link-quiet">
            <span>See individual answers &amp; run a live check</span>
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  );
}
