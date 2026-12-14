"""Measure end-to-end latency per question with live, uncached calls.

Kept apart from the accuracy runs: those replay cached answers or wait on provider quotas, so their
timings do not describe what a user would experience. Accuracy is deliberately not reported here.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from core.answer import CachedLLMClient, build_prompt
from core.graph import ArgusGraph
from core.retrieve import AgreementIndex, LocalEmbedder

from .contract_nli import (
    CNLI_CHOICES,
    CNLI_EMBED_CACHE_DIR,
    DEFAULT_CNLI_DIR,
    _load_or_parse_nda,
    _percentile,
    _retrieve_for_example,
    load_cnli_examples,
)

SYSTEMS = ("vector", "hybrid", "same_budget", "ours")


def main() -> None:
    """Time retrieval and the model separately for each system on dev questions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=20)
    parser.add_argument("--namespace", default="argus-cnli")
    parser.add_argument("--out", default="benchmark/results/latency_dev50.json")
    args = parser.parse_args()

    docs, examples = load_cnli_examples(data_dir=DEFAULT_CNLI_DIR, split="dev50")
    examples = examples[: args.n]
    embedder = LocalEmbedder()
    indexes = {
        d: AgreementIndex(_load_or_parse_nda(docs[d]), embedder, cache_dir=CNLI_EMBED_CACHE_DIR)
        for d in {e.doc_id for e in examples}
    }
    llm = CachedLLMClient()
    graph = ArgusGraph(namespace=args.namespace)
    report: dict[str, object] = {"model_id": llm.model_id, "n": len(examples), "systems": {}}
    try:
        for index in indexes.values():
            if not graph.has_agreement(index.parsed.agreement_id):
                graph.ingest_agreement(index.parsed)
        for system in SYSTEMS:
            search, model = [], []
            for ex in examples:
                started = time.perf_counter()
                out = _retrieve_for_example(
                    system, ex, indexes[ex.doc_id], graph if system == "ours" else None,
                    top_k=2, alpha=0.5, hops=1, passages_per_hop=2, token_budget=4000,
                )
                search.append((time.perf_counter() - started) * 1000)
                prompt = build_prompt(ex.question, CNLI_CHOICES, out.passages)
                model.append(llm.ask_freeform(prompt)[4])
            total = [a + b for a, b in zip(search, model, strict=True)]
            report["systems"][system] = {
                "search_ms_p50": round(_percentile(search, 50), 1),
                "model_ms_p50": round(_percentile(model, 50), 1),
                "total_ms_p50": round(_percentile(total, 50), 1),
                "total_ms_p95": round(_percentile(total, 95), 1),
            }
            print(system, report["systems"][system], flush=True)
    finally:
        graph.close()
    Path(args.out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
