import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { SITE_LINKS } from "@/lib/links";

export function Footer() {
  return (
    <footer className="section-gap border-t border-[var(--rule)] bg-[var(--bg-paper-soft)]">
      <div className="page-gutter pt-6">
        <svg
          viewBox="0 0 1200 28"
          className="h-7 w-full overflow-visible"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <path
            d="M 0 14 L 420 14 C 455 14, 465 3, 500 3 C 535 3, 545 25, 580 25 C 615 25, 625 14, 660 14 L 1200 14"
            fill="none"
            stroke="#1E40AF"
            strokeWidth="1.5"
          />
          <circle cx="500" cy="3" r="3" fill="#1E40AF" />
          <circle cx="580" cy="25" r="3" fill="#1E40AF" />
        </svg>
      </div>

      <div className="page-gutter grid grid-cols-1 gap-8 py-12 lg:grid-cols-12 lg:items-start">
        <div className="lg:col-span-6">
          <p className="type-item-heading text-[var(--ink)]">Argus</p>
          <p className="type-body mt-2 max-w-[46ch] text-[var(--ink-muted)]">
            Graph-augmented agreement review on HydraDB 0.5.0 and SelfGraph 0.3.0. Apache-2.0.
          </p>
          <p className="type-small mt-6 text-[var(--ink-muted)]">
            Public hackathon prototype. Do not upload confidential agreements.
          </p>
        </div>

        <div className="flex flex-wrap gap-x-6 gap-y-3 font-heading text-[0.9375rem] lg:col-span-6 lg:justify-end">
          <Link href={SITE_LINKS.playground} className="text-[var(--ink)] hover:text-[var(--cobalt)]">
            Playground
          </Link>
          <Link href={SITE_LINKS.benchmark} className="text-[var(--ink)] hover:text-[var(--cobalt)]">
            Benchmark
          </Link>
          <a
            href={SITE_LINKS.github}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-[var(--ink)] hover:text-[var(--cobalt)]"
          >
            <span>GitHub</span>
            <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
          <a
            href={SITE_LINKS.preregistration}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-[var(--ink)] hover:text-[var(--cobalt)]"
          >
            <span>Pre-registration</span>
            <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
          <a
            href={SITE_LINKS.challenges}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-[var(--ink)] hover:text-[var(--cobalt)]"
          >
            <span>Challenges</span>
            <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
        </div>
      </div>
    </footer>
  );
}
