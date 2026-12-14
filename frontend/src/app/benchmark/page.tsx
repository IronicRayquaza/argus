import { BenchmarkPageClient } from "@/components/BenchmarkPageClient";
import { Footer } from "@/components/Footer";
import { TopBar } from "@/components/TopBar";

export default function BenchmarkPage() {
  return (
    <div className="min-h-screen bg-[var(--bg-paper)] text-[var(--ink)]">
      <TopBar />
      <main>
        <BenchmarkPageClient />
      </main>
      <Footer />
    </div>
  );
}
