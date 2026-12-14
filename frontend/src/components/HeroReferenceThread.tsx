"use client";

import { useState } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowDown, Check, Minus } from "lucide-react";

type EngineMode = "argus" | "vector";
type TraceTarget = "term" | "ref";

const TRACE_TARGETS: Record<
  TraceTarget,
  {
    label: string;
    edgeLabel: string;
    targetSection: string;
    targetText: string;
    citedId: string;
  }
> = {
  term: {
    label: "Confidential Information",
    edgeLabel: "Follows defined term link (20.9 ms)",
    targetSection: "Section 1(a) — Definition",
    targetText:
      '"Confidential Information" includes technical, business, and spoken information summarized within 30 days.',
    citedId: "sec:1::c0",
  },
  ref: {
    label: "Section 3",
    edgeLabel: "Follows section cross-reference (20.9 ms)",
    targetSection: "Section 3(b) — Exceptions",
    targetText:
      "Notice required before legal disclosure; one backup copy may be kept after the contract ends.",
    citedId: "sec:3::c0",
  },
};

export function HeroReferenceThread() {
  const [engine, setEngine] = useState<EngineMode>("argus");
  const [target, setTarget] = useState<TraceTarget>("term");
  const prefersReducedMotion = useReducedMotion();

  const activeTarget = TRACE_TARGETS[target];
  const isArgus = engine === "argus";

  return (
    <div className="w-full rounded-[12px] border border-[var(--rule)] bg-[var(--bg-surface)] p-5 sm:p-6">
      {/* Top interactive bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--rule)] pb-4">
        <div>
          <p className="font-mono-code text-[0.74rem] text-[var(--ink-muted)]">
            TRY IT · CLICK A HIGHLIGHTED PHRASE OR SWITCH SEARCH MODE
          </p>
          <p className="mt-1 font-heading text-[0.98rem] font-medium text-[var(--ink)]">
            &ldquo;Does this NDA cover spoken information?&rdquo;
          </p>
        </div>

        <div className="flex gap-1.5" role="group" aria-label="Search method">
          <button
            type="button"
            onClick={() => setEngine("argus")}
            aria-pressed={isArgus}
            className={`cursor-pointer rounded-[9px] border px-3 py-1.5 font-heading text-[0.82rem] font-medium transition-colors ${
              isArgus
                ? "border-[var(--cobalt)] bg-[var(--cobalt)] text-[#FAF9F5]"
                : "border-[var(--rule)] bg-[var(--bg-paper)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            Argus (with links)
          </button>
          <button
            type="button"
            onClick={() => setEngine("vector")}
            aria-pressed={!isArgus}
            className={`cursor-pointer rounded-[9px] border px-3 py-1.5 font-heading text-[0.82rem] font-medium transition-colors ${
              !isArgus
                ? "border-[var(--ink)] bg-[var(--ink)] text-[#FAF9F5]"
                : "border-[var(--rule)] bg-[var(--bg-paper)] text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            Standard AI search
          </button>
        </div>
      </div>

      {/* Step 1: Found clause */}
      <div className="mt-4 rounded-[10px] border border-[var(--rule)] bg-[var(--bg-paper)] p-4">
        <div className="font-mono-code flex items-center justify-between text-[0.74rem] text-[var(--ink-muted)]">
          <span>FOUND CLAUSE · Section 2(a) [sec:2::c0]</span>
          <span>top match</span>
        </div>
        <p className="mt-2 text-[0.94rem] leading-[1.65] text-[var(--ink)]">
          Subject to{" "}
          <button
            type="button"
            onClick={() => {
              setEngine("argus");
              setTarget("ref");
            }}
            className={`inline cursor-pointer rounded-[6px] px-1.5 py-0.5 font-medium transition-colors ${
              isArgus && target === "ref"
                ? "bg-[var(--cobalt-tint)] text-[var(--cobalt)] ring-1 ring-[var(--cobalt)]"
                : "bg-[var(--bg-paper-soft)] text-[var(--ink)] hover:bg-[var(--cobalt-tint)] hover:text-[var(--cobalt)]"
            }`}
          >
            Section 3
          </button>
          , Receiving Party shall hold{" "}
          <button
            type="button"
            onClick={() => {
              setEngine("argus");
              setTarget("term");
            }}
            className={`inline cursor-pointer rounded-[6px] px-1.5 py-0.5 font-medium transition-colors ${
              isArgus && target === "term"
                ? "bg-[var(--cobalt-tint)] text-[var(--cobalt)] ring-1 ring-[var(--cobalt)]"
                : "bg-[var(--bg-paper-soft)] text-[var(--ink)] hover:bg-[var(--cobalt-tint)] hover:text-[var(--cobalt)]"
            }`}
          >
            Confidential Information
          </button>{" "}
          in confidence and shall not reverse engineer prototypes.
        </p>
      </div>

      {/* Connected vertical bridge */}
      <div className="flex flex-col items-center py-2">
        <div
          className={`h-5 w-px ${
            isArgus ? "bg-[var(--cobalt)]" : "border-l border-dashed border-[var(--ink-muted)]"
          }`}
        />
        <motion.div
          key={`${engine}-${target}`}
          initial={prefersReducedMotion ? false : { opacity: 0.5, y: -3 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
          className={`my-1 inline-flex items-center gap-1.5 rounded-[8px] border px-3 py-1 font-mono-code text-[0.74rem] ${
            isArgus
              ? "border-[var(--cobalt-bright)] bg-[var(--cobalt-tint)] text-[var(--cobalt)]"
              : "border-[var(--rule)] bg-[var(--bg-paper-soft)] text-[var(--ink-muted)]"
          }`}
        >
          <ArrowDown className="h-3 w-3 shrink-0" aria-hidden="true" />
          <span>{isArgus ? activeTarget.edgeLabel : "Stops here — ignores linked sections"}</span>
        </motion.div>
        <div
          className={`h-5 w-px ${
            isArgus ? "bg-[var(--cobalt)]" : "border-l border-dashed border-[var(--ink-muted)]"
          }`}
        />
      </div>

      {/* Step 2: Linked clause */}
      <motion.div
        key={`target-${engine}-${target}`}
        initial={prefersReducedMotion ? false : { opacity: 0.7 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.2 }}
        className={`rounded-[10px] border p-4 transition-colors ${
          isArgus
            ? "border-[var(--cobalt)] bg-[#EEF3FF]"
            : "border-dashed border-[var(--rule)] bg-[var(--bg-paper-soft)] opacity-75"
        }`}
      >
        <div className="font-mono-code flex items-center justify-between text-[0.74rem]">
          <span className={isArgus ? "text-[var(--cobalt)]" : "text-[var(--ink-muted)]"}>
            {isArgus
              ? `LINKED CLAUSE · ${activeTarget.targetSection} [${activeTarget.citedId}]`
              : `MISSED · ${activeTarget.targetSection}`}
          </span>
          <span className={isArgus ? "text-[var(--cobalt)]" : "text-[var(--ink-muted)]"}>
            {isArgus ? "fetched via HydraDB" : "left out by standard search"}
          </span>
        </div>
        <p className="mt-2 text-[0.92rem] leading-[1.58] text-[var(--ink)]">
          {activeTarget.targetText}
        </p>
      </motion.div>

      {/* Final verdict strip */}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--rule)] pt-3.5 font-mono-code text-[0.82rem]">
        <span className="text-[var(--ink-muted)]">
          {isArgus ? "Answer with linked clause:" : "Answer without link:"}
        </span>
        {isArgus ? (
          <span className="inline-flex items-center gap-1.5 font-medium text-[var(--cobalt)]">
            <Check className="h-4 w-4" aria-hidden="true" />
            Yes, covered · Proved with [sec:2::c0, {activeTarget.citedId}]
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 text-[var(--ink-muted)]">
            <Minus className="h-4 w-4" aria-hidden="true" />
            Not found — missed the definition
          </span>
        )}
      </div>
    </div>
  );
}
