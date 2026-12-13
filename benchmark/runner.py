from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from core.answer import CachedLLMClient, build_prompt
from core.graph import ArgusGraph
from core.parser import ParsedAgreement, parse_agreement
from core.retrieve import AgreementIndex, LocalEmbedder, RetrievalOutput

from .dataset import (
    DEFAULT_MAUD_DIR,
    MaudExample,
    build_dev_slice_200,
    compute_evidence_recall,
    load_dev_slice,
    resolve_contract_path,
)

PARSED_CACHE_DIR = Path("benchmark/cache/parsed")
EMBED_CACHE_DIR = Path("benchmark/cache/embeddings")
DEV_SLICE_PATH = Path("benchmark/dev_slice_200.json")
DEV_RUNS_LOG = Path("benchmark/results/dev_runs.jsonl")


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _git_commit() -> str:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()
    except Exception:
        return "unknown"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return ordered[idx]


def _load_or_parse_agreement(data_dir: Path, contract_name: str) -> ParsedAgreement:
    PARSED_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    stem = contract_name.removesuffix(".txt")
    cache_path = PARSED_CACHE_DIR / f"{stem}.json"
    if cache_path.exists():
        return ParsedAgreement.from_dict(json.loads(cache_path.read_text(encoding="utf-8")))
    contract_path = resolve_contract_path(data_dir, contract_name)
    raw = contract_path.read_text(encoding="utf-8", errors="replace")
    parsed = parse_agreement(raw, agreement_id=stem)
    cache_path.write_text(json.dumps(parsed.to_dict()), encoding="utf-8")
    return parsed


def _contract_names_for_scope(data_dir: Path, scope: str) -> list[str]:
    if scope == "dev200":
        if not DEV_SLICE_PATH.exists():
            build_dev_slice_200(data_dir=data_dir, out_path=DEV_SLICE_PATH)
        examples = load_dev_slice(data_dir=data_dir, slice_path=DEV_SLICE_PATH)
        return sorted({ex.contract_name for ex in examples})
    if scope == "all":
        return sorted(p.name for p in (data_dir / "contracts").glob("*.txt"))
    raise ValueError(f"Unsupported contracts scope: {scope}")


def run_build_graph(data_dir: Path, scope: str, namespace: str) -> None:
    """Parse target contracts and ingest them into HydraDB via SelfGraph."""
    names = _contract_names_for_scope(data_dir, scope)
    graph = ArgusGraph(namespace=namespace)
    total_entities = 0
    total_relations = 0
    t0 = time.perf_counter()
    try:
        for idx, name in enumerate(names, 1):
            parsed = _load_or_parse_agreement(data_dir, name)
            stats = graph.ingest_agreement_bulk(parsed)
            total_entities += stats["entities"]
            total_relations += stats["relations"]
            if idx % 10 == 0 or idx == len(names):
                elapsed = time.perf_counter() - t0
                print(
                    f"[graph] {idx}/{len(names)} ingested ({elapsed:.1f}s) "
                    f"| entities={total_entities}, relations={total_relations}",
                    flush=True,
                )
        final_count = graph.count_entities()
        print(
            f"Graph build complete for {len(names)} contracts in "
            f"{time.perf_counter() - t0:.2f}s | namespace={namespace!r} entity_count={final_count}"
        )
    finally:
        graph.close()


def _retrieve_for_example(
    system: str,
    ex: MaudExample,
    index: AgreementIndex,
    graph: ArgusGraph | None,
    top_k: int,
    alpha: float,
    hops: int,
    passages_per_hop: int,
    token_budget: int,
) -> RetrievalOutput:
    if system == "vector":
        return index.retrieve_vector(ex.question, top_k=top_k, token_budget=token_budget)
    if system == "hybrid":
        return index.retrieve_hybrid(
            ex.question, top_k=top_k, alpha=alpha, token_budget=token_budget
        )
    if system == "graph_off":
        return index.retrieve_graph_off(
            ex.question, top_k=top_k, alpha=alpha, token_budget=token_budget
        )
    if system == "same_budget":
        return index.retrieve_same_budget(
            ex.question,
            top_k=top_k,
            alpha=alpha,
            extra_count=passages_per_hop,
            token_budget=token_budget,
        )
    if system == "ours":
        if graph is None:
            raise RuntimeError("ArgusGraph is required for system='ours'")
        return index.retrieve_ours(
            ex.question,
            graph=graph,
            top_k=top_k,
            alpha=alpha,
            hops=hops,
            passages_per_hop=passages_per_hop,
            token_budget=token_budget,
        )
    raise ValueError(f"Unknown system: {system}")


def run_eval(args: argparse.Namespace) -> None:
    """Evaluate a system on dev200 (retrieval-only or full LLM)."""
    _load_dotenv()
    data_dir = Path(args.data_dir)
    if not DEV_SLICE_PATH.exists():
        build_dev_slice_200(data_dir=data_dir, out_path=DEV_SLICE_PATH)
    examples = load_dev_slice(data_dir=data_dir, slice_path=DEV_SLICE_PATH)
    if args.limit > 0:
        examples = examples[: args.limit]

    embedder = LocalEmbedder()
    by_contract: dict[str, list[MaudExample]] = defaultdict(list)
    for ex in examples:
        by_contract[ex.contract_name].append(ex)

    indexes: dict[str, AgreementIndex] = {}
    t_idx = time.perf_counter()
    for cname in sorted(by_contract):
        parsed = _load_or_parse_agreement(data_dir, cname)
        indexes[cname] = AgreementIndex(parsed, embedder=embedder, cache_dir=EMBED_CACHE_DIR)
    print(
        f"Prepared {len(indexes)} agreement indexes ({len(examples)} examples) "
        f"in {time.perf_counter() - t_idx:.2f}s"
    )

    graph = ArgusGraph(namespace=args.namespace) if args.system == "ours" else None
    llm = None if args.retrieval_only else CachedLLMClient()

    recalls: list[float] = []
    retrieval_times: list[float] = []
    graph_times: list[float] = []
    llm_times: list[float] = []
    passage_counts: list[int] = []
    token_counts: list[int] = []
    correct_flags: list[int] = []
    unparsed_count = 0
    costs: list[float] = []
    in_tokens: list[int] = []
    out_tokens: list[int] = []
    pending_llm: list[tuple[MaudExample, str, list[str]]] = []

    try:
        for ex in examples:
            ret = _retrieve_for_example(
                system=args.system,
                ex=ex,
                index=indexes[ex.contract_name],
                graph=graph,
                top_k=args.top_k,
                alpha=args.alpha,
                hops=args.hops,
                passages_per_hop=args.passages_per_hop,
                token_budget=args.token_budget,
            )
            recalls.append(compute_evidence_recall(ex.gold_text, ret.passages))
            retrieval_times.append(ret.retrieval_ms)
            graph_times.append(ret.graph_ms)
            passage_counts.append(len(ret.passages))
            token_counts.append(ret.total_tokens)

            if llm is not None:
                prompt = build_prompt(ex.question, ex.choices, ret.passages)
                assert ex.example_id not in prompt
                passage_ids = [p.source_id for p in ret.passages]
                pending_llm.append((ex, prompt, passage_ids))
    finally:
        if graph is not None:
            graph.close()

    if llm is not None and pending_llm:
        done_count = 0
        total_count = len(pending_llm)
        t_eval_start = time.perf_counter()

        def _call_one(item: tuple[MaudExample, str, list[str]]):
            ex_item, prompt_text, pids = item
            return ex_item, llm.complete(
                prompt_text,
                choices=ex_item.choices,
                passage_ids=pids,
                live=args.live,
            )

        workers = max(1, args.workers) if args.live else 1
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for ex_item, resp in pool.map(_call_one, pending_llm):
                done_count += 1
                if resp.answer is None:
                    unparsed_count += 1
                correct_flags.append(1 if resp.answer == ex_item.gold_answer else 0)
                costs.append(resp.cost_usd)
                in_tokens.append(resp.prompt_tokens)
                out_tokens.append(resp.completion_tokens)
                llm_times.append(resp.latency_ms)
                progress_step = 10 if total_count <= 100 else 25
                if done_count % progress_step == 0 or done_count == total_count:
                    acc_so_far = statistics.mean(correct_flags)
                    elapsed_s = time.perf_counter() - t_eval_start
                    print(
                        f"[eval:{args.system}] {done_count}/{total_count} "
                        f"acc={acc_so_far:.3f} unparsed={unparsed_count} "
                        f"({elapsed_s:.1f}s)",
                        flush=True,
                    )

    split_label = f"{args.split}_n{len(examples)}" if args.limit > 0 else args.split
    summary: dict[str, object] = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": _git_commit(),
        "split": split_label,
        "system": args.system,
        "retrieval_only": args.retrieval_only,
        "n": len(examples),
        "config": {
            "top_k": args.top_k,
            "alpha": args.alpha,
            "hops": args.hops,
            "passages_per_hop": args.passages_per_hop,
            "token_budget": args.token_budget,
        },
        "evidence_recall_mean": round(statistics.mean(recalls), 4),
        "mean_passages": round(statistics.mean(passage_counts), 2),
        "mean_context_tokens": round(statistics.mean(token_counts), 1),
        "retrieval_ms_p50": round(_percentile(retrieval_times, 50), 2),
        "retrieval_ms_p95": round(_percentile(retrieval_times, 95), 2),
        "graph_ms_p50": round(_percentile(graph_times, 50), 2),
        "graph_ms_p95": round(_percentile(graph_times, 95), 2),
    }
    if not args.retrieval_only and correct_flags:
        summary["model_id"] = llm.model_id if llm else ""
        summary["accuracy"] = round(statistics.mean(correct_flags), 4)
        summary["unparsed_count"] = unparsed_count
        summary["cost_per_q_usd"] = round(statistics.mean(costs), 6)
        summary["total_cost_usd"] = round(sum(costs), 4)
        summary["mean_prompt_tokens"] = round(statistics.mean(in_tokens), 1)
        summary["mean_completion_tokens"] = round(statistics.mean(out_tokens), 1)
        summary["llm_ms_p50"] = round(_percentile(llm_times, 50), 2)
        summary["llm_ms_p95"] = round(_percentile(llm_times, 95), 2)

        DEV_RUNS_LOG.parent.mkdir(parents=True, exist_ok=True)
        with DEV_RUNS_LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(summary) + "\n")

    print(json.dumps(summary, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Argus MAUD benchmark runner")
    parser.add_argument("--data-dir", default=str(DEFAULT_MAUD_DIR))
    parser.add_argument("--namespace", default="argus")
    parser.add_argument("--build-slice", action="store_true")
    parser.add_argument("--build-graph", action="store_true")
    parser.add_argument("--contracts", choices=["dev200", "all"], default="dev200")
    parser.add_argument("--eval", action="store_true")
    parser.add_argument("--split", choices=["dev200"], default="dev200")
    parser.add_argument(
        "--system",
        choices=["vector", "hybrid", "graph_off", "same_budget", "ours"],
        default="ours",
    )
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--top-k", type=int, default=6)
    parser.add_argument("--alpha", type=float, default=0.5)
    parser.add_argument("--hops", type=int, default=1)
    parser.add_argument("--passages-per-hop", type=int, default=4)
    parser.add_argument("--token-budget", type=int, default=4000)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--limit", type=int, default=0)

    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    if args.build_slice:
        ids = build_dev_slice_200(data_dir=data_dir, out_path=DEV_SLICE_PATH)
        print(f"Wrote {len(ids)} stratified dev example IDs to {DEV_SLICE_PATH}")
    if args.build_graph:
        run_build_graph(data_dir=data_dir, scope=args.contracts, namespace=args.namespace)
    if args.eval:
        run_eval(args)


if __name__ == "__main__":
    main()
