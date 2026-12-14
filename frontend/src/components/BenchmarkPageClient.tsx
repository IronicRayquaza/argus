"use client";

import { useEffect, useState } from "react";
import { ArrowUpRight, Check, X } from "lucide-react";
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

interface BenchmarkSample {
  example_id: string;
  doc_id: string;
  hypothesis_id: string;
  gold_answer: string;
  pred_answer: string;
  correct: boolean;
  passage_ids: string[];
  graph_paths: string[];
}

interface BenchmarkApiPayload {
  available: boolean;
  split: string;
  summary: {
    split: string;
    systems: Record<string, SystemSummary>;
    comparisons_vs_ours: Record<string, ComparisonEntry>;
  };
  samples: BenchmarkSample[];
}

interface VerifyResponse {
  status: string;
  split?: string;
  checked?: number;
  matched?: number;
  reason?: string;
  mismatches?: Array<{ example_id: string }>;
}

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

export function BenchmarkPageClient() {
  const [data, setData] = useState<BenchmarkApiPayload | null>(null);
  const [filter, setFilter] = useState<"all" | "wins" | "misses">("all");
  const [verifyState, setVerifyState] = useState<VerifyResponse | null>(null);
  const [verifying, setVerifying] = useState(false);

  useEffect(() => {
    fetch("/api/benchmark")
      .then((res) => (res.ok ? res.json() : null))
      .then((payload) => {
        if (payload?.available) {
          setData(payload as BenchmarkApiPayload);
        }
      })
      .catch(() => {});
  }, []);

  async function runVerify() {
    setVerifying(true);
    try {
      const res = await fetch("/api/verify");
      const json = (await res.json()) as VerifyResponse;
      setVerifyState(json);
    } catch (err) {
      setVerifyState({
        status: "fail",
        reason: err instanceof Error ? err.message : "Request failed",
      });
    } finally {
      setVerifying(false);
    }
  }

  const systems = data?.summary?.systems || {};
  const comps = data?.summary?.comparisons_vs_ours || {};
  const keys = SYSTEM_ORDER.filter((k) => k in systems);
  const samples = (data?.samples || []).filter((s) => {
    if (filter === "wins") return s.correct;
    if (filter === "misses") return !s.correct;
    return true;
  });

  return (
    <div className="page-gutter pb-16 pt-10">
      <div className="grid grid-cols-1 gap-8 border-b border-[var(--rule)] pb-10 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-6">
          <h1 className="type-section-heading text-[var(--ink)]">
            Every score is saved and verifiable live.
          </h1>
        </div>
        <div className="flex flex-col gap-4 lg:col-span-5 lg:col-start-8 lg:items-end lg:text-right">
          <p className="type-lead max-w-[46ch] text-[var(--ink-muted)]">
            {data
              ? outcomeText(data.summary)
              : "Every method uses the same AI model, prompt, and reading limit."}
          </p>
          <div className="flex flex-wrap justify-end gap-6 font-heading text-[0.9375rem]">
            <a
              href={SITE_LINKS.preregistration}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>Test rules</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
            <a
              href={SITE_LINKS.benchmarkRepo}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>How to re-run</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
            <a
              href={SITE_LINKS.challenges}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>Build log</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>
        </div>
      </div>

      {/* Results table */}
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
              <th className="px-4 py-3.5 text-right">Cost / Q</th>
              <th className="px-4 py-3.5">Gain vs Method (95% range)</th>
              <th className="px-4 py-3.5 text-right">Significance (p)</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((sysName) => {
              const row = systems[sysName];
              const isOurs = sysName === "ours";
              const comp = comps[sysName];
              const latMs = (row.retrieval_ms_p50 + row.graph_ms_p50).toFixed(1);
              const ciStr = isOurs
                ? "-"
                : comp
                  ? `${comp.delta_pp >= 0 ? "+" : ""}${comp.delta_pp.toFixed(2)} pts [${comp.ci95_low_pp.toFixed(2)}, ${comp.ci95_high_pp.toFixed(2)}]`
                  : "-";
              return (
                <tr
                  key={sysName}
                  className={`border-b border-[var(--rule)] last:border-b-0 ${
                    isOurs ? "bg-[var(--cobalt-tint)]/55 font-medium" : ""
                  }`}
                >
                  <td className="px-4 py-3.5 font-heading text-[0.9rem]">
                    {SYSTEM_LABELS[sysName] || sysName}
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">{row.n}</td>
                  <td className="px-4 py-3.5 text-right font-heading">
                    {(row.accuracy * 100).toFixed(2)}%
                  </td>
                  <td className="px-4 py-3.5 text-right">{row.macro_f1.toFixed(4)}</td>
                  <td className="px-4 py-3.5 text-right">
                    {(row.evidence_recall_mean * 100).toFixed(2)}%
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">
                    {row.mean_context_tokens.toFixed(0)} tok
                  </td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">{latMs} ms</td>
                  <td className="px-4 py-3.5 text-right font-mono-code text-[0.82rem] text-[var(--ink-muted)]">
                    ${row.cost_per_q_usd.toFixed(6)}
                  </td>
                  <td className="px-4 py-3.5 font-mono-code text-[0.84rem]">{ciStr}</td>
                  <td className="px-4 py-3.5 text-right font-mono-code text-[0.84rem] text-[var(--ink-muted)]">
                    {isOurs || !comp ? "-" : comp.mcnemar_p.toFixed(4)}
                  </td>
                </tr>
              );
            })}
            {keys.length === 0 && (
              <tr>
                <td colSpan={10} className="px-4 py-8 text-center text-[var(--ink-muted)]">
                  Loading saved results...
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Live /api/verify check */}
      <section className="mt-14 grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-10 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <h2 className="type-item-heading text-[var(--ink)]">Verify results live</h2>
        </div>
        <div className="space-y-4 lg:col-span-6 lg:col-start-7">
          <p className="type-body text-[var(--ink-muted)]">
            Re-runs Argus live against the database and confirms it pulls the exact same contract
            clauses recorded in our saved results.
          </p>
          <button
            type="button"
            disabled={verifying}
            onClick={runVerify}
            className="btn-primary"
          >
            {verifying ? "Checking database..." : "Run live check"}
          </button>

          {verifyState && (
            <div className="rounded-[10px] border border-[var(--rule)] bg-[var(--bg-surface)] p-4 font-mono-code text-[0.84rem]">
              Result:{" "}
              <strong className="text-[var(--cobalt)]">
                {verifyState.status.toUpperCase()}
              </strong>{" "}
              {typeof verifyState.checked === "number" && (
                <span>
                  ({verifyState.matched || 0}/{verifyState.checked} questions matched)
                </span>
              )}
              {verifyState.reason && (
                <p className="mt-1 text-[var(--ink-muted)]">{verifyState.reason}</p>
              )}
            </div>
          )}
        </div>
      </section>

      {/* Sample right and wrong answers */}
      <section className="mt-14 border-t border-[var(--rule)] pt-10">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-5">
            <h2 className="type-item-heading text-[var(--ink)]">
              Sample questions (right and wrong)
            </h2>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-4 lg:col-span-6 lg:col-start-7">
            <p className="type-small text-[var(--ink-muted)]">
              The first six right and first six wrong answers in the saved file.
            </p>
            <div className="flex gap-2">
              {(
                [
                  ["all", "All"],
                  ["wins", "Right"],
                  ["misses", "Wrong"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setFilter(key)}
                  className={`cursor-pointer rounded-[9px] border px-3 py-1 font-heading text-[0.82rem] ${
                    filter === key
                      ? "border-[var(--cobalt)] bg-[var(--cobalt-tint)] text-[var(--cobalt)]"
                      : "border-[var(--rule)] bg-[var(--bg-surface)] text-[var(--ink-muted)]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-6 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
          {samples.map((s) => (
            <div
              key={s.example_id}
              className="grid grid-cols-1 gap-3 py-4 lg:grid-cols-12 lg:items-center"
            >
              <div className="font-mono-code text-[0.84rem] text-[var(--ink)] lg:col-span-3">
                {s.example_id}
              </div>
              <div className="font-mono-code text-[0.82rem] text-[var(--ink-muted)] lg:col-span-4">
                Expected: <span className="text-[var(--ink)]">{s.gold_answer}</span> · Argus:{" "}
                <span className="text-[var(--ink)]">{s.pred_answer}</span>
              </div>
              <div className="font-mono-code text-[0.78rem] text-[var(--ink-muted)] lg:col-span-3">
                Clauses read: {s.passage_ids.length} · Links used: {s.graph_paths.length}
              </div>
              <div className="font-mono-code inline-flex items-center gap-1.5 text-[0.82rem] lg:col-span-2 lg:justify-end">
                {s.correct ? (
                  <span className="inline-flex items-center gap-1 text-[var(--cobalt)]">
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    RIGHT
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[var(--ink-muted)]">
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                    WRONG
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
