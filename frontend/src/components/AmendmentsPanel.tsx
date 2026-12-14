"use client";

import { useCallback, useEffect, useState } from "react";
import { fetchJson } from "@/lib/api";

interface AmendmentChange {
  kind: string;
  section_num: string;
  subsection: string;
  version_id: string;
  before: string;
  after: string;
}

interface ImpactHit {
  source_id: string;
  section_num: string;
  text: string;
  via: string;
  label: string;
}

interface Amendment {
  amendment_id: string;
  title: string;
  effective: string;
  changes: AmendmentChange[];
  unresolved: string[];
  impact: ImpactHit[];
}

export interface Timeline {
  start: string | null;
  amendments: Amendment[];
}

interface Props {
  agreementId: string;
  isUpload: boolean;
  onChanged: () => void;
  onExample: () => Promise<void>;
  onUpload: () => void;
  onJump: (sourceId: string) => void;
}

const KIND_LABELS: Record<string, string> = {
  replace: "replaced",
  substitute: "wording changed",
  delete: "deleted",
  add: "added",
};

/** Show only the words around the first and last difference, so a one-word edit is easy to spot. */
function trimToDifference(before: string, after: string): [string, string] {
  const a = before.split(/\s+/).filter(Boolean);
  const b = after.split(/\s+/).filter(Boolean);
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start += 1;
  let end = 0;
  while (
    end < a.length - start &&
    end < b.length - start &&
    a[a.length - 1 - end] === b[b.length - 1 - end]
  ) {
    end += 1;
  }
  const from = Math.max(0, start - 8);
  const cut = (words: string[]) => {
    const to = Math.min(words.length, words.length - end + 8);
    const body = words.slice(from, to).join(" ");
    return `${from > 0 ? "… " : ""}${body}${to < words.length ? " …" : ""}`;
  };
  return [cut(a), cut(b)];
}

export function AmendmentsPanel({
  agreementId,
  isUpload,
  onChanged,
  onExample,
  onUpload,
  onJump,
}: Props) {
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [text, setText] = useState("");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const url = `/api/agreements/${encodeURIComponent(agreementId)}`;

  const load = useCallback(async () => {
    try {
      setTimeline(await fetchJson<Timeline>(`${url}/timeline`));
    } catch {
      setTimeline(null);
    }
  }, [url]);

  useEffect(() => {
    load();
  }, [load]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    run(async () => {
      const next = await fetchJson<Timeline>(`${url}/amendments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, effective_date: date || null }),
      });
      setTimeline(next);
      setText("");
      setDate("");
      onChanged();
    });
  }

  const errorBox = error && (
    <p
      role="alert"
      className="rounded-[9px] border border-[var(--rule)] bg-[var(--bg-paper-soft)] p-3 text-[0.88rem] text-[var(--ink)]"
    >
      {error}
    </p>
  );

  if (!isUpload) {
    return (
      <div className="mt-6 space-y-5">
        <p className="type-body max-w-[62ch] text-[var(--ink-muted)]">
          Add an amendment to a contract and see which clauses are in force on any date, and which
          other clauses the change affects.
        </p>
        <div className="flex flex-wrap items-center gap-5">
          <button
            type="button"
            disabled={busy}
            onClick={() => run(onExample)}
            className="btn-primary"
          >
            {busy ? "Loading example..." : "Open a worked example"}
          </button>
          <button type="button" onClick={onUpload} className="text-link-quiet cursor-pointer">
            Upload your own contract
          </button>
        </div>
        {errorBox}
      </div>
    );
  }

  return (
    <div className="mt-6 space-y-8">
      {(timeline?.amendments || []).map((a) => (
        <section key={a.amendment_id} className="space-y-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[var(--rule)] pb-2">
            <h3 className="font-heading text-[1rem] font-medium text-[var(--ink)]">{a.title}</h3>
            <span className="text-[0.84rem] text-[var(--ink-muted)]">In effect from {a.effective}</span>
          </div>

          {a.changes.map((c) => {
            const [before, after] = trimToDifference(c.before, c.after);
            return (
              <div key={c.version_id} className="text-[0.88rem]">
                <p className="font-medium text-[var(--ink)]">
                  Section {c.section_num}
                  {c.subsection && `(${c.subsection})`} {KIND_LABELS[c.kind] || c.kind}
                </p>
                <div className="mt-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div className="rounded-[8px] border border-[var(--rule)] bg-[var(--bg-paper-soft)] p-3 text-[var(--ink-muted)]">
                    <p className="mb-1 text-[0.78rem]">Before</p>
                    {before || "Nothing"}
                  </div>
                  <div className="rounded-[8px] border border-[var(--cobalt)] bg-[var(--bg-surface)] p-3 text-[var(--ink)]">
                    <p className="mb-1 text-[0.78rem] text-[var(--cobalt)]">Now</p>
                    {after || "Nothing"}
                  </div>
                </div>
              </div>
            );
          })}

          {a.impact.length > 0 && (
            <div>
              <p className="text-[0.88rem] font-medium text-[var(--ink)]">
                Clauses affected by this change ({a.impact.length})
              </p>
              <ul className="mt-2 divide-y divide-[var(--rule)] border-y border-[var(--rule)]">
                {a.impact.map((hit) => (
                  <li key={hit.source_id} className="py-3 text-[0.86rem]">
                    <button
                      type="button"
                      onClick={() => onJump(hit.source_id)}
                      className="cursor-pointer text-left text-[var(--cobalt)] underline decoration-[var(--rule)] underline-offset-4 hover:decoration-[var(--cobalt)]"
                    >
                      Section {hit.section_num}
                    </button>{" "}
                    <span className="text-[var(--ink)]">
                      {hit.via === "reference"
                        ? `refers to ${hit.label}`
                        : `uses “${hit.label}”, which was redefined`}
                    </span>
                    <p className="mt-1 line-clamp-2 text-[var(--ink-muted)]">{hit.text}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {a.unresolved.length > 0 && (
            <div className="rounded-[9px] border border-[var(--rule)] bg-[var(--bg-paper-soft)] p-3 text-[0.86rem]">
              <p className="font-medium text-[var(--ink)]">Not applied. Please check by hand</p>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-[var(--ink-muted)]">
                {a.unresolved.map((u) => (
                  <li key={u}>{u}</li>
                ))}
              </ul>
            </div>
          )}
        </section>
      ))}

      <form onSubmit={handleSubmit} className="space-y-3">
        <label
          htmlFor="amendment-text"
          className="font-heading block text-[0.95rem] font-medium text-[var(--ink)]"
        >
          Add an amendment
        </label>
        <textarea
          id="amendment-text"
          rows={6}
          required
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder='Section 4 is hereby amended by replacing "three (3) years" with "five (5) years".'
          className="w-full rounded-[10px] border border-[var(--rule)] bg-[var(--bg-surface)] p-3.5 text-[0.9rem] text-[var(--ink)]"
        />
        <div className="flex flex-wrap items-end justify-between gap-4">
          <label className="text-[0.84rem] text-[var(--ink-muted)]">
            <span className="block">Effective date, if the text doesn&apos;t state one</span>
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="mt-1 rounded-[8px] border border-[var(--rule)] bg-[var(--bg-paper)] px-3 py-2 text-[0.88rem] text-[var(--ink)]"
            />
          </label>
          <button type="submit" disabled={busy} className="btn-primary">
            {busy ? "Applying..." : "Apply amendment"}
          </button>
        </div>
        {errorBox}
      </form>
    </div>
  );
}
