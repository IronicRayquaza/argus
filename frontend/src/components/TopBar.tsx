"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowUpRight } from "lucide-react";
import { SITE_LINKS } from "@/lib/links";

export function TopBar() {
  const pathname = usePathname() || "/";
  const onPlayground = pathname.startsWith("/playground");
  const onBenchmark = pathname.startsWith("/benchmark");

  return (
    <header className="w-full border-b border-[var(--rule)] bg-[var(--bg-paper)]">
      <div className="page-gutter flex h-16 items-center justify-between gap-6">
        <Link
          href={SITE_LINKS.home}
          aria-label="Argus home"
          className="inline-flex items-center py-1"
        >
          <img
            src="/argus-logo/argus-logo.svg"
            alt="Argus"
            className="h-6 w-auto sm:h-7"
          />
        </Link>

        <nav
          aria-label="Primary navigation"
          className="flex items-center gap-5 font-heading text-[0.9375rem] sm:gap-7"
        >
          <Link
            href={SITE_LINKS.playground}
            className={`py-1 transition-colors ${
              onPlayground
                ? "border-b-2 border-[var(--cobalt)] font-medium text-[var(--ink)]"
                : "text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            Playground
          </Link>
          <Link
            href={SITE_LINKS.benchmark}
            className={`py-1 transition-colors ${
              onBenchmark
                ? "border-b-2 border-[var(--cobalt)] font-medium text-[var(--ink)]"
                : "text-[var(--ink-muted)] hover:text-[var(--ink)]"
            }`}
          >
            Benchmark
          </Link>
          <a
            href={SITE_LINKS.github}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 py-1 text-[var(--ink-muted)] transition-colors hover:text-[var(--ink)]"
          >
            <span>GitHub</span>
            <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
          </a>
        </nav>
      </div>
    </header>
  );
}
