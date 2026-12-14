import Link from "next/link";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { SITE_LINKS } from "@/lib/links";

export function Footer() {
  return (
    <footer className="section-gap border-t border-[#202633] bg-[#0E1116] text-[#F4F2EC]">
      <div className="page-gutter pt-14 sm:pt-16">
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-6">
            <h2 className="type-item-heading max-w-[26ch] text-[#F4F2EC]">
              See every clause an agreement depends on.
            </h2>
            <div className="mt-5">
              <Link
                href={SITE_LINKS.playground}
                className="inline-flex items-center gap-2 font-heading text-[0.95rem] font-medium text-[#7AA2FF] underline decoration-[#2D3852] underline-offset-4 transition-colors hover:text-[#F4F2EC] hover:decoration-[#F4F2EC]"
              >
                <span>Open playground</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            </div>
          </div>

          <nav
            aria-label="Footer navigation"
            className="flex flex-wrap gap-x-6 gap-y-2 font-heading text-[0.95rem] lg:col-span-6 lg:justify-end"
          >
            <Link
              href={SITE_LINKS.benchmark}
              className="text-[#F4F2EC] transition-colors hover:text-[#7AA2FF]"
            >
              Benchmark
            </Link>
            <a
              href={SITE_LINKS.github}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[#C5CDDC] transition-colors hover:text-[#F4F2EC]"
            >
              <span>GitHub</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
            <a
              href={SITE_LINKS.preregistration}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[#C5CDDC] transition-colors hover:text-[#F4F2EC]"
            >
              <span>Test rules</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
            <a
              href={SITE_LINKS.challenges}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[#C5CDDC] transition-colors hover:text-[#F4F2EC]"
            >
              <span>Build log</span>
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </nav>
        </div>

        <div className="mt-12 border-t border-[#202633] pt-8">
          <img
            src="/argus-logo/argus-logo-white.svg"
            alt="Argus"
            className="block h-[clamp(3.25rem,10vw,8.5rem)] w-auto select-none"
          />
        </div>

        <div className="mt-6 flex flex-wrap items-center justify-between gap-4 border-t border-[#202633] py-6 font-mono-code text-[0.78rem] text-[#8E98AC]">
          <span>HydraDB 0.5.0 · SelfGraph 0.3.0 · Apache-2.0</span>
          <span>Public hackathon demo — do not upload confidential agreements.</span>
        </div>
      </div>
    </footer>
  );
}
