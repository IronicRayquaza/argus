from __future__ import annotations

import argparse
import json
import random
import statistics
import subprocess
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from core.answer import CachedLLMClient, build_prompt
from core.config import contract_nli_dir, load_dotenv
from core.graph import ArgusGraph
from core.parser import ParsedAgreement, parse_agreement
from core.retrieve import AgreementIndex, LocalEmbedder, RetrievalOutput, RetrievedPassage

from .dataset import compute_evidence_recall

load_dotenv()
DEFAULT_CNLI_DIR = contract_nli_dir()
CNLI_PARSED_CACHE_DIR = Path("benchmark/cache/cnli_parsed")
CNLI_EMBED_CACHE_DIR = Path("benchmark/cache/embeddings")
CNLI_DEV_SLICE_PATH = Path("benchmark/cnli_dev_slice_200.json")
CNLI_DEV50_SLICE_PATH = Path("benchmark/cnli_dev_slice_50.json")
CNLI_TEST50_SLICE_PATH = Path("benchmark/cnli_test_slice_50.json")
TEST_SPLITS = {"test", "test50"}
RESULTS_DIR = Path("benchmark/results")
CNLI_DEV_RUNS_LOG = RESULTS_DIR / "cnli_dev_runs.jsonl"
TEST_LOCK_PATH = Path("benchmark/test_lock.json")
CNLI_CHOICES = ["Entailment", "Contradiction", "NotMentioned"]


@dataclass(slots=True)
class ContractNLIExample:
    """Single ContractNLI hypothesis-document evaluation example."""

    example_id: str
    doc_id: str
    hypothesis_id: str
    question: str
    hypothesis: str
    choices: list[str]
    gold_answer: str
    gold_text: str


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


def _load_split_json(data_dir: Path, split: str) -> dict:
    path = data_dir / f"{split}.json"
    if not path.exists():
        raise SystemExit(
            f"ContractNLI file not found: {path}\nDownload the dataset from "
            "https://stanfordnlp.github.io/contract-nli/ and set CONTRACTNLI_DATA_DIR in .env."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _extract_gold_text(doc: dict, span_indices: list[int]) -> str:
    text = doc["text"]
    spans = doc.get("spans", [])
    parts = [text[spans[i][0] : spans[i][1]] for i in span_indices if 0 <= i < len(spans)]
    return "\n".join(parts)


def _doc_to_examples(doc: dict, labels: dict) -> list[ContractNLIExample]:
    doc_id = str(doc["id"])
    annotations = doc["annotation_sets"][0]["annotations"]
    out: list[ContractNLIExample] = []
    for hid in sorted(annotations):
        ann = annotations[hid]
        hyp = labels[hid]["hypothesis"].strip()
        short_desc = labels[hid].get("short_description", hid).strip()
        out.append(
            ContractNLIExample(
                example_id=f"cnli_{doc_id}__{hid}",
                doc_id=doc_id,
                hypothesis_id=hid,
                question=f"Does the NDA entail this hypothesis ({short_desc})? Hypothesis: {hyp}",
                hypothesis=hyp,
                choices=list(CNLI_CHOICES),
                gold_answer=str(ann["choice"]).strip(),
                gold_text=_extract_gold_text(doc, ann.get("spans", [])),
            )
        )
    return out


def build_cnli_slice(
    data_dir: Path = DEFAULT_CNLI_DIR,
    *,
    raw_split: str = "dev",
    out_path: Path = CNLI_DEV_SLICE_PATH,
    seed: int = 42,
    target_size: int = 200,
) -> list[str]:
    """Create a deterministic stratified slice from ContractNLI dev.json or test.json."""
    rng = random.Random(seed)
    data = _load_split_json(data_dir, raw_split)
    labels = data["labels"]
    strata: dict[tuple[str, str], list[str]] = defaultdict(list)

    for doc in data["documents"]:
        for ex in _doc_to_examples(doc, labels):
            strata[(ex.gold_answer, ex.hypothesis_id)].append(ex.example_id)

    total = sum(len(v) for v in strata.values())
    selected: list[str] = []
    remainders: list[tuple[float, tuple[str, str], list[str]]] = []

    for key in sorted(strata):
        ids = sorted(strata[key])
        rng.shuffle(ids)
        exact_quota = (len(ids) / total) * target_size
        take = int(exact_quota)
        selected.extend(ids[:take])
        remainders.append((exact_quota - take, key, ids[take:]))

    remainders.sort(key=lambda item: item[0], reverse=True)
    needed = target_size - len(selected)
    for _, _, pool in remainders:
        if needed <= 0:
            break
        if pool:
            selected.append(pool[0])
            needed -= 1

    rng.shuffle(selected)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "seed": seed,
        "raw_split": raw_split,
        "target_size": target_size,
        "count": len(selected),
        "example_ids": selected,
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return selected


def build_cnli_dev_slice(
    data_dir: Path = DEFAULT_CNLI_DIR,
    out_path: Path = CNLI_DEV_SLICE_PATH,
    seed: int = 42,
    target_size: int = 200,
) -> list[str]:
    """Backwards-compatible wrapper for dev slice creation."""
    return build_cnli_slice(
        data_dir=data_dir,
        raw_split="dev",
        out_path=out_path,
        seed=seed,
        target_size=target_size,
    )


def load_cnli_examples(
    data_dir: Path = DEFAULT_CNLI_DIR,
    split: str = "dev200",
    slice_path: Path | None = None,
) -> tuple[dict[str, dict], list[ContractNLIExample]]:
    """Load ContractNLI documents and examples for dev50, dev200, dev, test50, or test."""
    raw_split = "test" if split == "test50" else ("dev" if split in {"dev50", "dev200"} else split)
    data = _load_split_json(data_dir, raw_split)
    labels = data["labels"]
    docs_by_id = {str(doc["id"]): doc for doc in data["documents"]}
    all_examples: list[ContractNLIExample] = []
    for doc in data["documents"]:
        all_examples.extend(_doc_to_examples(doc, labels))

    if split not in {"dev50", "dev200", "test50"}:
        return docs_by_id, all_examples

    if slice_path is None:
        if split == "test50":
            slice_path = CNLI_TEST50_SLICE_PATH
        elif split == "dev50":
            slice_path = CNLI_DEV50_SLICE_PATH
        else:
            slice_path = CNLI_DEV_SLICE_PATH
    target_size = 50 if split in {"dev50", "test50"} else 200
    if not slice_path.exists():
        build_cnli_slice(
            data_dir=data_dir,
            raw_split=raw_split,
            out_path=slice_path,
            target_size=target_size,
        )
    payload = json.loads(slice_path.read_text(encoding="utf-8"))
    order_map = {eid: idx for idx, eid in enumerate(payload["example_ids"])}
    filtered = [ex for ex in all_examples if ex.example_id in order_map]
    filtered.sort(key=lambda ex: order_map[ex.example_id])
    return docs_by_id, filtered


def _load_or_parse_nda(doc: dict) -> ParsedAgreement:
    CNLI_PARSED_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ag_id = f"cnli_{doc['id']}"
    cache_path = CNLI_PARSED_CACHE_DIR / f"{ag_id}.json"
    if cache_path.exists():
        return ParsedAgreement.from_dict(json.loads(cache_path.read_text(encoding="utf-8")))
    parsed = parse_agreement(doc["text"], agreement_id=ag_id)
    cache_path.write_text(json.dumps(parsed.to_dict()), encoding="utf-8")
    return parsed


def run_build_graph(data_dir: Path, split: str, namespace: str) -> None:
    """Parse ContractNLI NDAs and insert them into HydraDB through SelfGraph."""
    if split == "all":
        for part in ("dev", "test"):
            run_build_graph(data_dir, part, namespace)
        return
    raw_split = "test" if split in TEST_SPLITS else "dev"
    data = _load_split_json(data_dir, raw_split)
    docs = data["documents"]
    graph = ArgusGraph(namespace=namespace)
    total_entities = 0
    total_relations = 0
    t0 = time.perf_counter()
    try:
        for idx, doc in enumerate(docs, 1):
            parsed = _load_or_parse_nda(doc)
            stats = graph.ingest_agreement(parsed)
            total_entities += stats["entities"]
            total_relations += stats["relations"]
            if idx % 20 == 0 or idx == len(docs):
                elapsed = time.perf_counter() - t0
                print(
                    f"[cnli-graph:{raw_split}] {idx}/{len(docs)} ingested ({elapsed:.1f}s) "
                    f"| entities={total_entities}, relations={total_relations}",
                    flush=True,
                )
    finally:
        graph.close()


def _retrieve_for_example(
    system: str,
    ex: ContractNLIExample,
    index: AgreementIndex,
    graph: ArgusGraph | None,
    top_k: int,
    alpha: float,
    hops: int,
    passages_per_hop: int,
    token_budget: int,
) -> RetrievalOutput:
    query = ex.hypothesis
    if system == "vector":
        return index.retrieve_vector(query, top_k=top_k, token_budget=token_budget)
    if system == "hybrid":
        return index.retrieve_hybrid(query, top_k=top_k, alpha=alpha, token_budget=token_budget)
    if system == "graph_off":
        return index.retrieve_graph_off(
            query, top_k=top_k, alpha=alpha, token_budget=token_budget
        )
    if system == "same_budget":
        return index.retrieve_same_budget(
            query,
            top_k=top_k,
            alpha=alpha,
            extra_count=passages_per_hop,
            token_budget=token_budget,
        )
    if system == "ours":
        if graph is None:
            raise RuntimeError("ArgusGraph is required for system='ours'")
        return index.retrieve_ours(
            query,
            graph=graph,
            top_k=top_k,
            alpha=alpha,
            hops=hops,
            passages_per_hop=passages_per_hop,
            token_budget=token_budget,
        )
    raise ValueError(f"Unknown system: {system}")


def compute_macro_f1(y_true: list[str], y_pred: list[str | None]) -> tuple[float, float]:
    """Compute 3-class Macro-F1 and NotMentioned F1."""
    f1s: dict[str, float] = {}
    for cls in CNLI_CHOICES:
        tp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == cls and yp == cls)
        fp = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt != cls and yp == cls)
        fn = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == cls and yp != cls)
        denom = 2 * tp + fp + fn
        f1s[cls] = (2 * tp / denom) if denom > 0 else 0.0
    macro = sum(f1s.values()) / len(CNLI_CHOICES)
    return macro, f1s["NotMentioned"]


def assert_no_leak(
    ex: ContractNLIExample,
    prompt: str,
    passages: list[RetrievedPassage],
    valid_source_ids: set[str],
) -> None:
    """Assert zero example-ID or cross-document/cross-split passage leakage."""
    if ex.example_id and ex.example_id in prompt:
        raise AssertionError(
            f"Leak check failed: example_id {ex.example_id!r} present in prompt"
        )
    seen_ids: set[str] = set()
    for p in passages:
        if p.source_id not in valid_source_ids:
            raise AssertionError(
                f"Leak check failed: passage {p.source_id!r} outside doc {ex.doc_id!r}"
            )
        if p.source_id in seen_ids:
            raise AssertionError(
                f"Leak check failed: duplicate passage {p.source_id!r} for {ex.example_id!r}"
            )
        seen_ids.add(p.source_id)


def enforce_test_lock(
    *,
    split: str,
    system: str,
    live: bool,
    rerun_reason: str | None,
    test_lock_path: Path = TEST_LOCK_PATH,
) -> None:
    """Block repeated live test evaluations unless --rerun-reason is supplied."""
    if split not in TEST_SPLITS or not live or not test_lock_path.exists():
        return
    data = json.loads(test_lock_path.read_text(encoding="utf-8"))
    systems = data.get("systems")
    is_locked = (
        system in systems
        if isinstance(systems, dict)
        else bool(data.get("locked", True))
    )
    if is_locked and not (rerun_reason and rerun_reason.strip()):
        raise RuntimeError(
            f"Test split is locked for system '{system}' in {test_lock_path}. "
            "Pass --rerun-reason '<reason>' to re-run test."
        )


def write_test_lock(
    *,
    system: str,
    model_id: str,
    split: str,
    n: int,
    rerun_reason: str | None,
    test_lock_path: Path = TEST_LOCK_PATH,
) -> None:
    """Record a completed live test evaluation in test_lock.json."""
    existing: dict[str, object] = {}
    if test_lock_path.exists():
        existing = json.loads(test_lock_path.read_text(encoding="utf-8"))
    systems = existing.get("systems")
    if not isinstance(systems, dict):
        systems = {}
    systems[system] = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": _git_commit(),
        "model_id": model_id,
        "split": split,
        "n": n,
        "rerun_reason": rerun_reason.strip() if rerun_reason else None,
    }
    payload = {
        "locked": True,
        "split": split,
        "systems": systems,
    }
    test_lock_path.parent.mkdir(parents=True, exist_ok=True)
    test_lock_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def run_eval(
    args: argparse.Namespace,
    *,
    results_dir: Path = RESULTS_DIR,
    test_lock_path: Path = TEST_LOCK_PATH,
) -> None:
    """Evaluate a system on ContractNLI dev200 / dev / test."""
    rerun_reason = getattr(args, "rerun_reason", None)
    enforce_test_lock(
        split=args.split,
        system=args.system,
        live=bool(args.live),
        rerun_reason=rerun_reason,
        test_lock_path=test_lock_path,
    )

    data_dir = Path(args.data_dir)
    docs_by_id, examples = load_cnli_examples(data_dir=data_dir, split=args.split)
    if args.limit > 0:
        examples = examples[: args.limit]

    embedder = LocalEmbedder()
    doc_ids = sorted({ex.doc_id for ex in examples})
    indexes: dict[str, AgreementIndex] = {}
    valid_ids_by_doc: dict[str, set[str]] = {}
    t_idx = time.perf_counter()
    for did in doc_ids:
        parsed = _load_or_parse_nda(docs_by_id[did])
        indexes[did] = AgreementIndex(parsed, embedder=embedder, cache_dir=CNLI_EMBED_CACHE_DIR)
        valid_ids_by_doc[did] = {c.source_id for c in parsed.clauses}
    print(
        f"Prepared {len(indexes)} ContractNLI indexes ({len(examples)} examples) "
        f"in {time.perf_counter() - t_idx:.2f}s"
    )

    graph = ArgusGraph(namespace=args.namespace) if args.system == "ours" else None
    if graph is not None:
        # A fresh database needs no separate build step for the slice under evaluation.
        missing = [
            did for did in doc_ids if not graph.has_agreement(indexes[did].parsed.agreement_id)
        ]
        for did in missing:
            graph.ingest_agreement(indexes[did].parsed)
        if missing:
            print(f"Inserted {len(missing)} agreements into HydraDB through SelfGraph", flush=True)
    llm = None if args.retrieval_only else CachedLLMClient()

    recalls: list[float] = []
    recalls_by_id: dict[str, float] = {}
    paths_by_id: dict[str, list[str]] = {}
    retrieval_times: list[float] = []
    graph_times: list[float] = []
    llm_times: list[float] = []
    passage_counts: list[int] = []
    token_counts: list[int] = []
    y_true: list[str] = []
    y_pred: list[str | None] = []
    costs: list[float] = []
    in_tokens: list[int] = []
    out_tokens: list[int] = []
    pending_llm: list[tuple[ContractNLIExample, str, list[str]]] = []
    predictions: list[dict[str, object]] = []

    try:
        for ex in examples:
            ret = _retrieve_for_example(
                system=args.system,
                ex=ex,
                index=indexes[ex.doc_id],
                graph=graph,
                top_k=args.top_k,
                alpha=args.alpha,
                hops=args.hops,
                passages_per_hop=args.passages_per_hop,
                token_budget=args.token_budget,
            )
            if ex.gold_text:
                rec = compute_evidence_recall(ex.gold_text, ret.passages)
                recalls.append(rec)
                recalls_by_id[ex.example_id] = rec
            paths_by_id[ex.example_id] = [p.path for p in ret.passages if p.path]
            retrieval_times.append(ret.retrieval_ms)
            graph_times.append(ret.graph_ms)
            passage_counts.append(len(ret.passages))
            token_counts.append(ret.total_tokens)

            if llm is not None:
                prompt = build_prompt(ex.question, ex.choices, ret.passages)
                assert_no_leak(ex, prompt, ret.passages, valid_ids_by_doc[ex.doc_id])
                pending_llm.append((ex, prompt, [p.source_id for p in ret.passages]))
    finally:
        if graph is not None:
            graph.close()

    unparsed_count = 0
    if llm is not None and pending_llm:
        done_count = 0
        total_count = len(pending_llm)
        t_eval = time.perf_counter()

        def _call_one(item: tuple[ContractNLIExample, str, list[str]]):
            ex_item, prompt_text, pids = item
            return (
                ex_item,
                pids,
                llm.complete(
                    prompt_text,
                    choices=ex_item.choices,
                    passage_ids=pids,
                    live=args.live,
                ),
            )

        workers = max(1, args.workers) if args.live else 1
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for ex_item, pids, resp in pool.map(_call_one, pending_llm):
                done_count += 1
                if resp.answer is None:
                    unparsed_count += 1
                y_true.append(ex_item.gold_answer)
                y_pred.append(resp.answer)
                costs.append(resp.cost_usd)
                in_tokens.append(resp.prompt_tokens)
                out_tokens.append(resp.completion_tokens)
                if resp.latency_ms > 0:
                    llm_times.append(resp.latency_ms)
                predictions.append(
                    {
                        "example_id": ex_item.example_id,
                        "doc_id": ex_item.doc_id,
                        "hypothesis_id": ex_item.hypothesis_id,
                        "gold_answer": ex_item.gold_answer,
                        "pred_answer": resp.answer,
                        "correct": bool(resp.answer == ex_item.gold_answer),
                        "passage_ids": pids,
                        "graph_paths": paths_by_id.get(ex_item.example_id, []),
                        "evidence_recall": (
                            round(recalls_by_id[ex_item.example_id], 4)
                            if ex_item.example_id in recalls_by_id
                            else None
                        ),
                    }
                )
                step = 10 if total_count <= 100 else 25
                if done_count % step == 0 or done_count == total_count:
                    acc_so_far = sum(
                        1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == yp
                    ) / len(y_true)
                    print(
                        f"[cnli:{args.system}] {done_count}/{total_count} "
                        f"acc={acc_so_far:.3f} unparsed={unparsed_count} "
                        f"({time.perf_counter() - t_eval:.1f}s)",
                        flush=True,
                    )

    split_label = f"{args.split}_n{len(examples)}" if args.limit > 0 else args.split
    summary: dict[str, object] = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "commit": _git_commit(),
        "benchmark": "ContractNLI",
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
        "evidence_recall_mean": round(statistics.mean(recalls), 4) if recalls else 0.0,
        "mean_passages": round(statistics.mean(passage_counts), 2),
        "mean_context_tokens": round(statistics.mean(token_counts), 1),
        "retrieval_ms_p50": round(_percentile(retrieval_times, 50), 2),
        "retrieval_ms_p95": round(_percentile(retrieval_times, 95), 2),
        "graph_ms_p50": round(_percentile(graph_times, 50), 2),
        "graph_ms_p95": round(_percentile(graph_times, 95), 2),
    }

    if not args.retrieval_only and y_true:
        acc = sum(1 for yt, yp in zip(y_true, y_pred, strict=True) if yt == yp) / len(y_true)
        macro_f1, not_mentioned_f1 = compute_macro_f1(y_true, y_pred)
        summary["model_id"] = llm.model_id if llm else ""
        summary["accuracy"] = round(acc, 4)
        summary["macro_f1"] = round(macro_f1, 4)
        summary["not_mentioned_f1"] = round(not_mentioned_f1, 4)
        summary["unparsed_count"] = unparsed_count
        summary["cost_per_q_usd"] = round(statistics.mean(costs), 6)
        summary["total_cost_usd"] = round(sum(costs), 4)
        summary["mean_prompt_tokens"] = round(statistics.mean(in_tokens), 1)
        summary["mean_completion_tokens"] = round(statistics.mean(out_tokens), 1)
        summary["llm_ms_measured"] = len(llm_times)
        summary["llm_ms_p50"] = round(_percentile(llm_times, 50), 2) if llm_times else None
        summary["llm_ms_p95"] = round(_percentile(llm_times, 95), 2) if llm_times else None

        results_dir.mkdir(parents=True, exist_ok=True)
        log_name = "cnli_test_runs.jsonl" if args.split in TEST_SPLITS else CNLI_DEV_RUNS_LOG.name
        run_log_path = results_dir / log_name
        with run_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(summary) + "\n")

        out_file = results_dir / f"cnli_{split_label}_{args.system}.json"
        out_payload = {"summary": summary, "predictions": predictions}
        out_file.write_text(json.dumps(out_payload, indent=2) + "\n", encoding="utf-8")

        if args.split in TEST_SPLITS and args.live:
            write_test_lock(
                system=args.system,
                model_id=llm.model_id if llm else "",
                split=args.split,
                n=len(examples),
                rerun_reason=rerun_reason,
                test_lock_path=test_lock_path,
            )

    print(json.dumps(summary, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Argus ContractNLI benchmark runner")
    parser.add_argument("--data-dir", default=str(DEFAULT_CNLI_DIR))
    parser.add_argument("--namespace", default="argus-cnli")
    parser.add_argument("--build-slice", action="store_true")
    parser.add_argument("--build-graph", action="store_true")
    parser.add_argument("--eval", action="store_true")
    parser.add_argument(
        "--split",
        choices=["dev50", "dev200", "dev", "test50", "test", "all"],
        default="dev50",
    )
    parser.add_argument(
        "--system",
        choices=["vector", "hybrid", "graph_off", "same_budget", "ours"],
        default="ours",
    )
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--top-k", type=int, default=2)
    parser.add_argument("--alpha", type=float, default=0.5)
    parser.add_argument("--hops", type=int, default=1)
    parser.add_argument("--passages-per-hop", type=int, default=2)
    parser.add_argument("--token-budget", type=int, default=4000)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--rerun-reason", default=None)

    args = parser.parse_args()
    data_dir = Path(args.data_dir)
    if args.build_slice:
        if args.split == "test50":
            target_slice, raw_split, target_size = CNLI_TEST50_SLICE_PATH, "test", 50
        elif args.split == "dev50":
            target_slice, raw_split, target_size = CNLI_DEV50_SLICE_PATH, "dev", 50
        else:
            target_slice, raw_split, target_size = CNLI_DEV_SLICE_PATH, "dev", 200
        ids = build_cnli_slice(
            data_dir=data_dir,
            raw_split=raw_split,
            out_path=target_slice,
            target_size=target_size,
        )
        print(f"Wrote {len(ids)} stratified ContractNLI {raw_split} IDs to {target_slice}")
    if args.build_graph:
        run_build_graph(data_dir=data_dir, split=args.split, namespace=args.namespace)
    if args.eval:
        if args.split == "all":
            parser.error("--split all is only valid with --build-graph")
        run_eval(args)


if __name__ == "__main__":
    main()
