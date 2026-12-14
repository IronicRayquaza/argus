import { Footer } from "@/components/Footer";
import { PlaygroundClient } from "@/components/PlaygroundClient";
import { TopBar } from "@/components/TopBar";

export default function PlaygroundPage() {
  return (
    <div className="min-h-screen bg-[var(--bg-paper)] text-[var(--ink)]">
      <TopBar />
      <main>
        <PlaygroundClient />
      </main>
      <Footer />
    </div>
  );
}
