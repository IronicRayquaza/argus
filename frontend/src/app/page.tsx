import { ArrowRight, ArrowUpRight, GitBranch } from "lucide-react";
import { BenchmarkSection } from "@/components/BenchmarkSection";
import { Footer } from "@/components/Footer";
import { HeroReferenceThread } from "@/components/HeroReferenceThread";
import { TopBar } from "@/components/TopBar";
import { SITE_LINKS } from "@/lib/links";

const WORKFLOW_STEPS = [
  {
    num: "01",
    title: "Parse structure without an LLM.",
    body: 'Generic layout and regex rules split plain text or EDGAR HTML into sections, clauses, "Term" means definitions, and cross-references at $0 LLM cost.',
    artifact: "Section 1(a) -> DefinedTerm('Confidential Information') | $0.00",
  },
  {
    num: "02",
    title: "Store the graph in HydraDB.",
    body: "Clauses, sections, and defined terms are ingested through SelfGraph using indexed integer surrogate keys, avoiding full vertex scans.",
    artifact: "MATCH (c:Entity {id: $iid})-[:RELATES]->(t:Entity) | O(1) seek",
  },
  {
    num: "03",
    title: "Walk one hop from hybrid seeds.",
    body: "BM25 and a local 30 MB ONNX embedder (minishlab/potion-base-8M) pick seed clauses; HydraDB walks high-signal definitions and referenced sections in 20.9 ms p50.",
    artifact: "USES_TERM -> DEFINED_BY | REFERS_TO -> CONTAINS | 20.9 ms p50",
  },
  {
    num: "04",
    title: "Answer with verifiable citations.",
    body: "One shared prompt scores every baseline and Argus identically at temperature 0, returning the verdict, rationale, and exact clause IDs.",
    artifact: "Entailment | [sec:2::c0, sec:1::c0] | temperature=0.0",
  },
] as const;

export default function HomePage() {
  return (
    <div className="min-h-screen bg-[var(--bg-paper)] text-[var(--ink)]">
      <TopBar />

      <main>
        {/* Hero: 12-column asymmetric split */}
        <section className="page-gutter pt-10 sm:pt-16">
          <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:items-start">
            <div className="flex flex-col justify-between lg:col-span-6">
              <div>
                <h1 className="type-page-title text-[var(--ink)]">
                  Contracts hide their answers in{" "}
                  <span className="font-serif-italic font-normal text-[var(--cobalt)]">
                    defined
                  </span>{" "}
                  terms.
                </h1>

                <p className="type-lead mt-6 max-w-[52ch] text-[var(--ink-muted)]">
                  Flat vector search fetches the clause that states a rule and misses the definition
                  three sections away. Argus walks the contract&apos;s definition and cross-reference
                  graph in HydraDB before the model answers.
                </p>

                <div className="mt-8 flex flex-wrap items-center gap-6">
                  <a href={SITE_LINKS.playground} className="btn-primary">
                    <span>Open the playground</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </a>
                  <a href={SITE_LINKS.benchmarkSection} className="text-link-quiet">
                    <span>Read the benchmark</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </a>
                </div>
              </div>

              <p className="font-mono-code mt-12 border-t border-[var(--rule)] pt-4 text-[0.8rem] text-[var(--ink-muted)]">
                HydraDB 0.5.0 · SelfGraph 0.3.0 · ContractNLI dev50
              </p>
            </div>

            <div className="lg:col-span-6">
              <HeroReferenceThread />
            </div>
          </div>
        </section>

        {/* Section 2: Why flat search misses legal structure */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <h2 className="type-section-heading text-[var(--ink)]">
                Similarity search matches words, not legal structure.
              </h2>
            </div>

            <div className="lg:col-span-6 lg:col-start-7">
              <p className="type-lead max-w-[60ch] text-[var(--ink-muted)]">
                In NDAs and merger agreements, obligations live in one section while definitions,
                carve-outs, and survival periods live in another. Because a definition rarely
                repeats the question&apos;s wording, dense embeddings rank it low.
              </p>
            </div>
          </div>

          <div className="mt-10 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
            <div className="grid grid-cols-1 gap-4 py-6 lg:grid-cols-12 lg:items-baseline">
              <div className="lg:col-span-5">
                <p className="type-row-label text-[var(--ink-muted)]">What vector RAG retrieves</p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7">
                <p className="type-body text-[var(--ink)]">
                  Top-2 chunks by embedding similarity (
                  <span className="font-mono-code font-medium">69.43%</span> evidence recall on
                  ContractNLI dev50).
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 bg-[var(--bg-surface)] px-4 py-6 lg:grid-cols-12 lg:items-baseline lg:px-6">
              <div className="lg:col-span-5">
                <p className="type-row-label inline-flex items-center gap-2 text-[var(--cobalt)]">
                  <GitBranch className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>What Argus walks</span>
                </p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7">
                <p className="type-body text-[var(--ink)]">
                  Hybrid BM25 + ONNX seeds expanded 1 hop over{" "}
                  <code className="font-mono-code text-[0.9em]">USES_TERM → DEFINED_BY</code> and{" "}
                  <code className="font-mono-code text-[0.9em]">REFERS_TO → CONTAINS</code> edges
                  in HydraDB (<span className="font-mono-code font-medium">89.32%</span> evidence
                  recall,{" "}
                  <span className="font-mono-code font-medium text-[var(--cobalt)]">
                    +20.00 pp
                  </span>{" "}
                  accuracy over vector RAG).
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Section 3: How it works — straight numbered rows */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <h2 className="type-section-heading text-[var(--ink)]">
                Four steps from raw agreement to cited verdict.
              </h2>
            </div>

            <div className="lg:col-span-6 lg:col-start-7">
              <p className="type-lead max-w-[60ch] text-[var(--ink-muted)]">
                Both the benchmark harness and the web playground call the same Python core library.
                No parsing rule is tuned to any specific dataset question.
              </p>
            </div>
          </div>

          <div className="mt-10 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
            {WORKFLOW_STEPS.map((step) => (
              <div
                key={step.num}
                className="grid grid-cols-1 gap-6 py-8 lg:grid-cols-12 lg:items-center"
              >
                <div className="flex items-start gap-5 lg:col-span-6">
                  <span className="font-mono-code pt-1 text-[0.9375rem] font-medium text-[var(--cobalt)]">
                    {step.num}
                  </span>
                  <div>
                    <h3 className="type-item-heading text-[var(--ink)]">{step.title}</h3>
                    <p className="type-body mt-2 max-w-[54ch] text-[var(--ink-muted)]">
                      {step.body}
                    </p>
                  </div>
                </div>

                <div className="lg:col-span-5 lg:col-start-8">
                  <div className="rounded-[10px] border border-[var(--rule)] bg-[var(--bg-surface)] px-4 py-3.5 font-mono-code text-[0.82rem] text-[var(--ink)]">
                    {step.artifact}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Section 4: Verified Benchmark Results */}
        <BenchmarkSection />

        {/* Section 5: Single-container architecture */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <h2 className="type-section-heading text-[var(--ink)]">
                Runs HydraDB and FastAPI together in 194 MiB of memory.
              </h2>
            </div>

            <div className="lg:col-span-6 lg:col-start-7">
              <p className="type-lead max-w-[60ch] text-[var(--ink-muted)]">
                No GPU and no separate database host. One container pairs HydraDB 0.5.0 with FastAPI
                and a pre-warmed ONNX embedder inside Render&apos;s 512 MiB free-tier limit
                (measured at 194.1 MiB with 5 NDAs loaded and a live upload).
              </p>

              <div className="mt-8 flex flex-wrap items-center gap-6">
                <a href={SITE_LINKS.playground} className="btn-primary">
                  <span>Open the playground</span>
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                </a>
                <a
                  href={SITE_LINKS.github}
                  target="_blank"
                  rel="noreferrer"
                  className="text-link-quiet"
                >
                  <span>View source on GitHub</span>
                  <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                </a>
              </div>
            </div>
          </div>
        </section>
      </main>

      <Footer />
    </div>
  );
}
