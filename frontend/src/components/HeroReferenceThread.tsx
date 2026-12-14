"use client";

import { useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { Check, CornerDownRight, Minus } from "lucide-react";

type TraceMode = "term" | "ref" | "vector";

interface TraceScenario {
  id: TraceMode;
  tabLabel: string;
  edgeChain: string;
  targetSection: string;
  targetClauseId: string;
  targetTitle: string;
  targetText: string;
  vectorVerdict: string;
  vectorNote: string;
  argusVerdict: string;
  argusCitations: string;
  threadPath: string;
  nodeX: number;
}

const SCENARIOS: Record<TraceMode, TraceScenario> = {
  term: {
    id: "term",
    tabLabel: "Confidential Information",
    edgeChain: "Clause [sec:2::c0] -> USES_TERM -> DefinedTerm -> DEFINED_BY -> Clause [sec:1::c0]",
    targetSection: "Section 1(a)",
    targetClauseId: "sec:1::c0",
    targetTitle: "Definition surfaced via HydraDB (20.9 ms p50)",
    targetText:
      '"Confidential Information" means all non-public technical, financial, business, or orally conveyed information, including software, prototypes, trade secrets, and customer lists.',
    vectorVerdict: "NotMentioned",
    vectorNote: "Misses Section 1(a) because it lacks the word 'reverse engineer'.",
    argusVerdict: "Entailment",
    argusCitations: "[sec:2::c0, sec:1::c0]",
    threadPath: "M 148 8 C 148 34, 62 24, 62 56",
    nodeX: 148,
  },
  ref: {
    id: "ref",
    tabLabel: "Section 3",
    edgeChain: "Clause [sec:2::c0] -> REFERS_TO -> Section 3 -> CONTAINS -> Clause [sec:3::c0]",
    targetSection: "Section 3(b)",
    targetClauseId: "sec:3::c0",
    targetTitle: "Cross-referenced exception via HydraDB (20.9 ms p50)",
    targetText:
      "If Receiving Party is required by law, regulation, or judicial process to disclose Confidential Information, Receiving Party shall provide prompt prior written notice.",
    vectorVerdict: "NotMentioned",
    vectorNote: "Top-2 chunks contain Section 2(a) obligations without Section 3 notice carve-out.",
    argusVerdict: "Entailment",
    argusCitations: "[sec:2::c0, sec:3::c0]",
    threadPath: "M 412 8 C 412 34, 62 24, 62 56",
    nodeX: 412,
  },
  vector: {
    id: "vector",
    tabLabel: "Without graph (Vector RAG)",
    edgeChain: "Graph walk disabled — cosine top-2 chunks only (69.43% recall on dev50)",
    targetSection: "No target traversed",
    targetClauseId: "none",
    targetTitle: "Flat retrieval stops at the seed clause",
    targetText:
      "Embedding similarity fetches Section 2(a) alone. The defining clause in Section 1(a) and the exception in Section 3(b) share few query keywords and stay below the cutoff.",
    vectorVerdict: "NotMentioned",
    vectorNote: "Incomplete legal context causes false abstention or wrong choice.",
    argusVerdict: "Disabled",
    argusCitations: "[sec:2::c0]",
    threadPath: "M 62 8 L 62 56",
    nodeX: 62,
  },
};

export function HeroReferenceThread() {
  const [mode, setMode] = useState<TraceMode>("term");
  const prefersReducedMotion = useReducedMotion();
  const active = SCENARIOS[mode];
  const isGraphActive = mode !== "vector";

  return (
    <div className="w-full">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="type-small text-[var(--ink-muted)]">
          Click &ldquo;Confidential Information&rdquo; or &ldquo;Section 3&rdquo; to trace the graph walk.
        </p>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Trace mode">
          {(["term", "ref", "vector"] as TraceMode[]).map((id) => {
            const selected = mode === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setMode(id)}
                aria-pressed={selected}
                className={`rounded-[9px] border px-3 py-1.5 font-heading text-[0.8125rem] font-medium transition-colors ${
                  selected
                    ? "border-[var(--cobalt)] bg-[var(--cobalt-tint)] text-[var(--cobalt)]"
                    : "border-[var(--rule)] bg-[var(--bg-surface)] text-[var(--ink-muted)] hover:border-[var(--ink-muted)] hover:text-[var(--ink)]"
                }`}
              >
                {SCENARIOS[id].tabLabel}
              </button>
            );
          })}
        </div>
      </div>

      <div className="rounded-[12px] border border-[var(--rule)] bg-[var(--bg-surface)] p-5 sm:p-6">
        <div className="flex items-center justify-between gap-3 border-b border-[var(--rule)] pb-3">
          <span className="font-mono-code text-[0.78rem] text-[var(--ink-muted)]">
            SEED CLAUSE · Section 2(a) [sec:2::c0]
          </span>
          <span className="font-mono-code text-[0.78rem] text-[var(--cobalt)]">
            hybrid rank #1
          </span>
        </div>

        <p className="mt-4 font-body text-[0.98rem] leading-[1.65] text-[var(--ink)]">
          Subject to{" "}
          <button
            type="button"
            onClick={() => setMode("ref")}
            className={`cursor-pointer rounded-[4px] border-b-2 px-1 py-0.5 font-medium transition-colors ${
              mode === "ref"
                ? "border-[var(--cobalt)] bg-[var(--cobalt-tint)] text-[var(--cobalt)]"
                : "border-[var(--cobalt-bright)] text-[var(--ink)] hover:bg-[var(--cobalt-tint)]"
            }`}
          >
            Section 3
          </button>
          , Receiving Party shall hold all{" "}
          <button
            type="button"
            onClick={() => setMode("term")}
            className={`cursor-pointer rounded-[4px] border-b-2 px-1 py-0.5 font-medium transition-colors ${
              mode === "term"
                ? "border-[var(--cobalt)] bg-[var(--cobalt-tint)] text-[var(--cobalt)]"
                : "border-[var(--cobalt-bright)] text-[var(--ink)] hover:bg-[var(--cobalt-tint)]"
            }`}
          >
            Confidential Information
          </button>{" "}
          in strict confidence and shall not reverse engineer any prototypes embodying such
          information.
        </p>

        <div className="my-2 overflow-visible" aria-hidden="true">
          <svg
            viewBox="0 0 560 64"
            className="h-14 w-full overflow-visible"
            preserveAspectRatio="none"
          >
            <circle
              cx={active.nodeX}
              cy="8"
              r="4"
              fill={isGraphActive ? "#1E40AF" : "#4A5260"}
            />
            <motion.path
              key={active.id}
              d={active.threadPath}
              fill="none"
              stroke={isGraphActive ? "#1E40AF" : "#9CA3AF"}
              strokeWidth={isGraphActive ? "2" : "1.5"}
              strokeDasharray={isGraphActive ? "0" : "5 5"}
              initial={prefersReducedMotion ? { pathLength: 1 } : { pathLength: 0 }}
              animate={{ pathLength: 1 }}
              transition={{ duration: 0.42, ease: "easeOut" }}
            />
            <circle
              cx="62"
              cy="56"
              r="4"
              fill={isGraphActive ? "#1E40AF" : "#9CA3AF"}
            />
          </svg>
        </div>

        <div
          className={`rounded-[10px] border p-4 transition-colors ${
            isGraphActive
              ? "border-[var(--cobalt-bright)] bg-[#EEF3FF]"
              : "border-[var(--rule)] bg-[var(--bg-paper-soft)]"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-mono-code text-[0.76rem] text-[var(--cobalt)]">
              <CornerDownRight className="h-3.5 w-3.5" aria-hidden="true" />
              {active.edgeChain}
            </span>
          </div>
          <p className="mt-2 font-heading text-[0.95rem] font-medium text-[var(--ink)]">
            {active.targetSection} — {active.targetTitle}
          </p>
          <p className="mt-1.5 text-[0.92rem] leading-[1.58] text-[var(--ink-muted)]">
            {active.targetText}
          </p>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 border-t border-[var(--rule)] pt-4 sm:grid-cols-2">
          <div className="rounded-[9px] border border-[var(--rule)] bg-[var(--bg-paper)] p-3">
            <div className="flex items-center justify-between text-[0.78rem] font-mono-code text-[var(--ink-muted)]">
              <span>VECTOR RAG</span>
              <span className="inline-flex items-center gap-1 text-[var(--ink-muted)]">
                <Minus className="h-3.5 w-3.5" aria-hidden="true" />
                {active.vectorVerdict}
              </span>
            </div>
            <p className="mt-1 text-[0.84rem] leading-[1.45] text-[var(--ink-muted)]">
              {active.vectorNote}
            </p>
          </div>

          <div
            className={`rounded-[9px] border p-3 ${
              isGraphActive
                ? "border-[var(--cobalt)] bg-[var(--cobalt-tint)]"
                : "border-[var(--rule)] bg-[var(--bg-paper)]"
            }`}
          >
            <div className="flex items-center justify-between text-[0.78rem] font-mono-code text-[var(--cobalt)]">
              <span>ARGUS (HYDRADB)</span>
              <span className="inline-flex items-center gap-1 font-medium">
                {isGraphActive && <Check className="h-3.5 w-3.5" aria-hidden="true" />}
                {active.argusVerdict}
              </span>
            </div>
            <p className="mt-1 font-mono-code text-[0.82rem] leading-[1.45] text-[var(--ink)]">
              Cited: {active.argusCitations}
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
