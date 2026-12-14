import { ArrowRight, ArrowUpRight, GitBranch } from "lucide-react";
import { BenchmarkSection } from "@/components/BenchmarkSection";
import { Footer } from "@/components/Footer";
import { HeroReferenceThread } from "@/components/HeroReferenceThread";
import { TopBar } from "@/components/TopBar";
import { SITE_LINKS } from "@/lib/links";

const WORKFLOW_STEPS = [
  {
    num: "01",
    title: "Read the contract structure.",
    body: "Splits any PDF, text, or web contract into sections, definitions, and references at $0 AI cost.",
    artifact: "Section 1(a) -> Definition | $0 AI cost",
  },
  {
    num: "02",
    title: "Save every link in HydraDB.",
    body: "Stores each clause alongside links to the terms it defines and the sections it points to.",
    artifact: "Clause -> uses term -> Section 1(a)",
  },
  {
    num: "03",
    title: "Follow the links before answering.",
    body: "Finds matching clauses first, then pulls in linked definitions and cross-references.",
    artifact: "Section 2 -> refers to -> Section 3",
  },
  {
    num: "04",
    title: "Show exact proof.",
    body: "Gives a clear Yes/No/Not mentioned answer with clickable clause proof in the contract.",
    artifact: "Verified answer + [sec:2::c0, sec:1::c0]",
  },
  {
    num: "05",
    title: "Keep up with amendments.",
    body: "Applies each amendment by date, so answers use the wording in force and flag every clause the change affects.",
    artifact: "Section 4: 3 years -> 5 years, from June 1",
  },
] as const;

export default function HomePage() {
  return (
    <div className="min-h-screen bg-[var(--bg-paper)] text-[var(--ink)]">
      <TopBar />

      <main>
        {/* Hero */}
        <section className="page-gutter pt-10 sm:pt-14">
          <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:items-center">
            <div className="flex flex-col justify-between lg:col-span-6">
              <div>
                <h1 className="type-page-title text-[var(--ink)]">
                  Contracts hide answers in{" "}
                  <span className="font-serif-italic font-normal text-[var(--cobalt)]">
                    defined
                  </span>{" "}
                  terms.
                </h1>

                <p className="type-lead mt-5 max-w-[46ch] text-[var(--ink-muted)]">
                  Argus links every clause to its definitions, cross-references, and amendments, then
                  shows the exact text behind each answer.
                </p>

                <div className="mt-8 flex flex-wrap items-center gap-6">
                  <a href={SITE_LINKS.playground} className="btn-primary">
                    <span>Open playground</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </a>
                  <a href={SITE_LINKS.benchmarkSection} className="text-link-quiet">
                    <span>See test results</span>
                    <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </a>
                </div>
              </div>

              <p className="font-mono-code mt-12 border-t border-[var(--rule)] pt-4 text-[0.78rem] text-[var(--ink-muted)]">
                Built on HydraDB · Works on PDF, text, and HTML · fits a 512 MB server
              </p>
            </div>

            <div className="lg:col-span-6">
              <HeroReferenceThread />
            </div>
          </div>
        </section>

        {/* Section 2: Why standard AI search misses definitions */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-6">
              <h2 className="type-section-heading text-[var(--ink)]">
                Word search misses linked clauses.
              </h2>
            </div>

            <div className="lg:col-span-5 lg:col-start-8 lg:text-right">
              <p className="type-lead max-w-[44ch] text-[var(--ink-muted)] lg:ml-auto">
                Definitions and exceptions rarely repeat the question&apos;s words, so meaning-based
                search alone can skip them.
              </p>
            </div>
          </div>

          <div className="mt-8 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
            <div className="grid grid-cols-1 gap-3 py-5 lg:grid-cols-12 lg:items-baseline">
              <div className="lg:col-span-5">
                <p className="type-row-label text-[var(--ink-muted)]">Standard AI search</p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7 lg:text-right">
                <p className="type-body text-[var(--ink)]">
                  Finds <span className="font-mono-code font-medium">69.43%</span> of required
                  evidence on 50 development questions.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 bg-[var(--bg-surface)] px-4 py-5 lg:grid-cols-12 lg:items-baseline lg:px-6">
              <div className="lg:col-span-5">
                <p className="type-row-label inline-flex items-center gap-2 text-[var(--cobalt)]">
                  <GitBranch className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>Argus (follows contract links)</span>
                </p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7 lg:text-right">
                <p className="type-body text-[var(--ink)]">
                  Finds <span className="font-mono-code font-medium">89.32%</span>. A strong keyword
                  + AI search finds <span className="font-mono-code">86.83%</span>, and answers about
                  as accurately.
                </p>
              </div>
            </div>
          </div>
        </section>

        {/* Section 3: How it works */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-6">
              <h2 className="type-section-heading text-[var(--ink)]">
                From upload to an answer you can check.
              </h2>
            </div>

            <div className="lg:col-span-5 lg:col-start-8 lg:text-right">
              <p className="type-lead max-w-[44ch] text-[var(--ink-muted)] lg:ml-auto">
                The playground and the benchmark share the same search code. The AI model may differ.
              </p>
            </div>
          </div>

          <div className="mt-8 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
            {WORKFLOW_STEPS.map((step) => (
              <div
                key={step.num}
                className="grid grid-cols-1 gap-4 py-6 lg:grid-cols-12 lg:items-center"
              >
                <div className="flex items-baseline gap-4 lg:col-span-7">
                  <span className="font-mono-code text-[0.9rem] font-medium text-[var(--cobalt)]">
                    {step.num}
                  </span>
                  <div>
                    <h3 className="type-item-heading text-[var(--ink)]">{step.title}</h3>
                    <p className="type-small mt-1 max-w-[52ch] text-[var(--ink-muted)]">
                      {step.body}
                    </p>
                  </div>
                </div>

                <div className="lg:col-span-5 lg:text-right">
                  <span className="inline-block rounded-[9px] border border-[var(--rule)] bg-[var(--bg-surface)] px-3.5 py-2 font-mono-code text-[0.8rem] text-[var(--ink)]">
                    {step.artifact}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Section 4: Benchmark Results */}
        <BenchmarkSection />

        {/* Section 4b: Who uses Argus (Go-to-Market) */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-6">
              <h2 className="type-section-heading text-[var(--ink)]">
                Built for teams who sign off on contracts.
              </h2>
            </div>

            <div className="lg:col-span-5 lg:col-start-8 lg:text-right">
              <p className="type-lead max-w-[44ch] text-[var(--ink-muted)] lg:ml-auto">
                Every answer links straight to the clause and definition, so you can check it
                yourself.
              </p>
            </div>
          </div>

          <div className="mt-8 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
            <div className="grid grid-cols-1 gap-3 py-5 lg:grid-cols-12 lg:items-baseline">
              <div className="lg:col-span-5">
                <p className="type-row-label text-[var(--ink)]">In-house legal &amp; corp dev</p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7 lg:text-right">
                <p className="type-body text-[var(--ink-muted)]">
                  Check incoming NDAs against 17 standard points, with the clause behind each
                  answer.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 py-5 lg:grid-cols-12 lg:items-baseline">
              <div className="lg:col-span-5">
                <p className="type-row-label text-[var(--ink)]">M&amp;A associates</p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7 lg:text-right">
                <p className="type-body text-[var(--ink-muted)]">
                  See what an amendment changes, and which untouched clauses it affects, before
                  partner sign-off.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 py-5 lg:grid-cols-12 lg:items-baseline">
              <div className="lg:col-span-5">
                <p className="type-row-label text-[var(--ink)]">Private cloud ready</p>
              </div>
              <div className="lg:col-span-6 lg:col-start-7 lg:text-right">
                <p className="type-body text-[var(--ink-muted)]">
                  Runs on a 512 MB server with no GPU, so a firm can host it. Pair it with a private AI model
                  to keep contract text in-house.
                </p>
              </div>
            </div>
          </div>

          <div className="mt-5 flex justify-end">
            <a
              href={SITE_LINKS.goToMarket}
              target="_blank"
              rel="noreferrer"
              className="text-link-quiet"
            >
              <span>Read the go-to-market plan</span>
              <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
            </a>
          </div>
        </section>

        {/* Section 5: Lightweight single-server deploy */}
        <section className="section-gap page-gutter">
          <div className="grid grid-cols-1 gap-8 border-t border-[var(--rule)] pt-12 lg:grid-cols-12 lg:items-end">
            <div className="lg:col-span-6">
              <h2 className="type-section-heading text-[var(--ink)]">
                Runs on one 512 MB server.
              </h2>
            </div>

            <div className="flex flex-col gap-5 lg:col-span-5 lg:col-start-8 lg:items-end lg:text-right">
              <p className="type-lead max-w-[44ch] text-[var(--ink-muted)]">
                No GPU required. Database, AI search, and web app run together inside a single free
                512 MB server.
              </p>

              <div className="flex flex-wrap items-center gap-6">
                <a
                  href={SITE_LINKS.github}
                  target="_blank"
                  rel="noreferrer"
                  className="text-link-quiet"
                >
                  <span>Source on GitHub</span>
                  <ArrowUpRight className="h-4 w-4" aria-hidden="true" />
                </a>
                <a href={SITE_LINKS.playground} className="btn-primary">
                  <span>Open playground</span>
                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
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
