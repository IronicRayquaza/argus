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
      <div className="grid grid-cols-1 gap-8 border-b border-[var(--rule)] pb-10 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <h1 className="type-section-heading text-[var(--ink)]">
            Every number comes from committed JSON and live HydraDB parity.
          </h1>
        </div>
        <div className="lg:col-span-6 lg:col-start-7">
          <p className="type-lead max-w-[60ch] text-[var(--ink-muted)]">
            All baselines and Argus share the exact same model (
            <code className="font-mono-code text-[0.9em]">openai/gpt-oss-120b</code>, low reasoning
            effort), prompt template, temperature 0, and 4,000-token context cap.
          </p>
          <div className="mt-5 flex flex-wrap gap-6 font-heading text-[0.9375rem]">
            <a
              href={SITE_LINKS.preregistration}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>Pre-registration</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
            <a
              href={SITE_LINKS.benchmarkRepo}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>Reproduction guide</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
            <a
              href={SITE_LINKS.challenges}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>Engineering challenges</span>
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
              <th className="px-4 py-3.5">System</th>
              <th className="px-4 py-3.5 text-right">N</th>
              <th className="px-4 py-3.5 text-right">Accuracy</th>
              <th className="px-4 py-3.5 text-right">Macro-F1</th>
              <th className="px-4 py-3.5 text-right">Evid. Recall</th>
              <th className="px-4 py-3.5 text-right">Tokens</th>
              <th className="px-4 py-3.5 text-right">Ret+Graph p50</th>
              <th className="px-4 py-3.5 text-right">Cost / Q</th>
              <th className="px-4 py-3.5">Ours vs Base (95% CI)</th>
              <th className="px-4 py-3.5 text-right">McNemar p</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((sysName) => {
              const row = systems[sysName];
              const isOurs = sysName === "ours";
              const comp = comps[sysName];
              const latMs = (row.retrieval_ms_p50 + row.graph_ms_p50).toFixed(1);
              const ciStr = isOurs
                ? "baseline target"
                : comp
                  ? `${comp.delta_pp >= 0 ? "+" : ""}${comp.delta_pp.toFixed(2)} pp [${comp.ci95_low_pp.toFixed(2)}, ${comp.ci95_high_pp.toFixed(2)}]`
                  : "-";
              return (
                <tr
                  key={sysName}
                  className={`border-b border-[var(--rule)] last:border-b-0 ${
                    isOurs ? "bg-[var(--cobalt-tint)]/55 font-medium" : ""
                  }`}
                >
                  <td className="px-4 py-3.5 font-mono-code text-[0.875rem]">{sysName}</td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">{row.n}</td>
                  <td className="px-4 py-3.5 text-right font-heading">
                    {(row.accuracy * 100).toFixed(2)}%
                  </td>
                  <td className="px-4 py-3.5 text-right">{row.macro_f1.toFixed(4)}</td>
                  <td className="px-4 py-3.5 text-right">{row.evidence_recall_mean.toFixed(4)}</td>
                  <td className="px-4 py-3.5 text-right text-[var(--ink-muted)]">
                    {row.mean_context_tokens.toFixed(1)}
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
                  Loading committed results from /api/benchmark...
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Live /api/verify parity */}
      <section className="mt-14 grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-10 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <h2 className="type-item-heading text-[var(--ink)]">Live HydraDB passage parity</h2>
        </div>
        <div className="space-y-4 lg:col-span-6 lg:col-start-7">
          <p className="type-body text-[var(--ink-muted)]">
            Re-runs <code className="font-mono-code text-[0.9em]">retrieve_ours</code> live in
            HydraDB on loaded agreements and asserts every returned passage ID matches{" "}
            <code className="font-mono-code text-[0.9em]">
              cnli_{data?.split || "dev50"}_ours.json
            </code>
            .
          </p>
          <button
            type="button"
            disabled={verifying}
            onClick={runVerify}
            className="btn-primary"
          >
            {verifying ? "Checking HydraDB parity..." : "Run /api/verify parity check"}
          </button>

          {verifyState && (
            <div className="rounded-[10px] border border-[var(--rule)] bg-[var(--bg-surface)] p-4 font-mono-code text-[0.84rem]">
              Status:{" "}
              <strong className="text-[var(--cobalt)]">
                {verifyState.status.toUpperCase()}
              </strong>{" "}
              {typeof verifyState.checked === "number" && (
                <span>
                  ({verifyState.matched || 0}/{verifyState.checked} matched on split{" "}
                  {verifyState.split || "-"})
                </span>
              )}
              {verifyState.reason && (
                <p className="mt-1 text-[var(--ink-muted)]">{verifyState.reason}</p>
              )}
            </div>
          )}
        </div>
      </section>

      {/* Stratified Wins & Misses */}
      <section className="mt-14 border-t border-[var(--rule)] pt-10">
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-5">
            <h2 className="type-item-heading text-[var(--ink)]">
              Stratified predictions (wins and misses)
            </h2>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-4 lg:col-span-6 lg:col-start-7">
            <p className="type-small text-[var(--ink-muted)]">
              Drawn directly from recorded predictions without cherry-picking.
            </p>
            <div className="flex gap-2">
              {(["all", "wins", "misses"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setFilter(f)}
                  className={`cursor-pointer rounded-[9px] border px-3 py-1 font-heading text-[0.82rem] capitalize ${
                    filter === f
                      ? "border-[var(--cobalt)] bg-[var(--cobalt-tint)] text-[var(--cobalt)]"
                      : "border-[var(--rule)] bg-[var(--bg-surface)] text-[var(--ink-muted)]"
                  }`}
                >
                  {f}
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
                Gold: <span className="text-[var(--ink)]">{s.gold_answer}</span> · Pred:{" "}
                <span className="text-[var(--ink)]">{s.pred_answer}</span>
              </div>
              <div className="font-mono-code text-[0.78rem] text-[var(--ink-muted)] lg:col-span-3">
                Passages: {s.passage_ids.length} · Graph paths: {s.graph_paths.length}
              </div>
              <div className="font-mono-code inline-flex items-center gap-1.5 text-[0.82rem] lg:col-span-2 lg:justify-end">
                {s.correct ? (
                  <span className="inline-flex items-center gap-1 text-[var(--cobalt)]">
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    WIN
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[var(--ink-muted)]">
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                    MISS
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
