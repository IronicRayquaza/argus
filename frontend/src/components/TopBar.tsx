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
          className="flex items-center gap-3 font-heading text-[1.0625rem] font-medium tracking-[-0.02em] text-[var(--ink)]"
        >
          <svg
            width="28"
            height="14"
            viewBox="0 0 28 14"
            fill="none"
            aria-hidden="true"
            className="shrink-0"
          >
            <rect
              x="0.75"
              y="4.75"
              width="4.5"
              height="4.5"
              rx="1"
              stroke="#0E1116"
              strokeWidth="1.2"
            />
            <path
              d="M5.5 7C10.5 7 11.5 2.5 14.5 2.5C17.5 2.5 18 11.5 21 11.5C22.8 11.5 23.2 7 24.5 7"
              stroke="#1E40AF"
              strokeWidth="1.4"
              strokeLinecap="round"
            />
            <rect x="23" y="4.75" width="4.5" height="4.5" rx="1" fill="#1E40AF" />
          </svg>
          <span>Argus</span>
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
