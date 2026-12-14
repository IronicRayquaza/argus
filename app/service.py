from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.answer import CachedLLMClient, build_prompt
from core.graph import ArgusGraph
from core.parser import ParsedAgreement, parse_agreement
from core.retrieve import (
    AgreementIndex,
    EmbedderProtocol,
    LocalEmbedder,
    RetrievalOutput,
    RetrievedPassage,
)

from .samples import (
    CNLI_CHOICES,
    format_hypothesis_question,
    load_library_agreements,
    load_nda_hypotheses,
    strip_html_to_text,
)

MAX_UPLOAD_BYTES = 512_000
PARSED_CACHE_DIR = Path("benchmark/cache/cnli_parsed")
EMBED_CACHE_DIR = Path("benchmark/cache/embeddings")
_UNSET = object()


class PayloadTooLargeError(ValueError):
    """Raised when an uploaded agreement exceeds MAX_UPLOAD_BYTES."""


class RateLimitExceededError(PermissionError):
    """Raised when a client IP exceeds its per-minute live LLM quota."""


class SpendCapExceededError(PermissionError):
    """Raised when daily live LLM spend reaches the configured cap."""


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class RateLimiter:
    """Sliding-window per-IP rate limiter for live LLM endpoints."""

    def __init__(
        self,
        max_per_min: int = 20,
        window_sec: float = 60.0,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        self.max_per_min = max_per_min
        self.window_sec = window_sec
        self._time_fn = time_fn or time.monotonic
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check_and_record(self, client_ip: str) -> None:
        """Record a request for client_ip or raise RateLimitExceededError."""
        now = self._time_fn()
        with self._lock:
            bucket = self._hits.setdefault(client_ip, deque())
            cutoff = now - self.window_sec
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_per_min:
                raise RateLimitExceededError(
                    f"Rate limit exceeded ({self.max_per_min} live requests/min). Try again soon."
                )
            bucket.append(now)


class SpendGuard:
    """Thread-safe UTC-daily spend cap tracker for live LLM calls."""

    def __init__(self, daily_cap_usd: float = 2.0) -> None:
        self.daily_cap_usd = daily_cap_usd
        self._day = datetime.now(UTC).date()
        self._spent_usd = 0.0
        self._lock = threading.Lock()

    def _roll_day_locked(self) -> None:
        today = datetime.now(UTC).date()
        if today != self._day:
            self._day = today
            self._spent_usd = 0.0

    def check_budget(self) -> None:
        """Raise SpendCapExceededError if today's spend has reached the cap."""
        with self._lock:
            self._roll_day_locked()
            if self._spent_usd >= self.daily_cap_usd:
                raise SpendCapExceededError(
                    f"Daily live spend cap (${self.daily_cap_usd:.2f}) reached."
                )

    def record(self, cost_usd: float) -> float:
        """Add cost_usd to today's spend total and return updated total."""
        with self._lock:
            self._roll_day_locked()
            self._spent_usd += max(0.0, float(cost_usd))
            return self._spent_usd

    @property
    def spent_usd(self) -> float:
        with self._lock:
            self._roll_day_locked()
            return self._spent_usd


@dataclass(slots=True)
class LoadedAgreement:
    """In-memory handle for a parsed and indexed NDA."""

    agreement_id: str
    doc_id: str
    title: str
    source: str
    parsed: ParsedAgreement
    index: AgreementIndex
    graph_ingested: bool


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")
    return slug[:36] or "uploaded_agreement"


def _serialize_passage(p: RetrievedPassage) -> dict[str, Any]:
    return {
        "source_id": p.source_id,
        "section_num": p.section_num,
        "text": p.text,
        "score": round(float(p.score), 4),
        "origin": p.origin,
        "path": p.path,
    }


def _build_extractive_answer(question: str, passages: list[RetrievedPassage], note: str) -> str:
    if not passages:
        return f"No relevant clauses were retrieved for: {question}"
    snippets = []
    for p in passages[:3]:
        excerpt = " ".join(p.text.split())
        if len(excerpt) > 320:
            excerpt = excerpt[:317].rstrip() + "..."
        snippets.append(f"[{p.source_id}] (Section {p.section_num}): {excerpt}")
    body = "\n\n".join(snippets)
    return f"Extractive clauses grounded from agreement retrieval ({note}):\n\n{body}"


class ArgusService:
    """Unified product service backed by core parser, HydraDB graph, retriever, and LLM cache."""

    def __init__(
        self,
        *,
        namespace: str | None = None,
        results_dir: Path = Path("benchmark/results"),
        data_dir: Path | None = None,
        graph: Any = _UNSET,
        embedder: EmbedderProtocol | None = None,
        llm: CachedLLMClient | None = None,
        load_samples: bool = True,
        sample_limit: int = 8,
        max_requests_per_min: int = 20,
        daily_spend_cap_usd: float | None = None,
    ) -> None:
        _load_dotenv()
        self.namespace = namespace or os.environ.get("ARGUS_NAMESPACE", "argus-cnli")
        self.results_dir = Path(results_dir)
        self.data_dir = data_dir
        self._ingest_lock = threading.Lock()
        self.embedder: EmbedderProtocol = embedder or LocalEmbedder()
        self.llm: CachedLLMClient = llm or CachedLLMClient()
        self.hypotheses = load_nda_hypotheses(data_dir)
        self.rate_limiter = RateLimiter(max_per_min=max_requests_per_min)
        cap = (
            daily_spend_cap_usd
            if daily_spend_cap_usd is not None
            else float(os.environ.get("ARGUS_DAILY_SPEND_CAP_USD", "2.0"))
        )
        self.spend_guard = SpendGuard(daily_cap_usd=cap)
        self.agreements: dict[str, LoadedAgreement] = {}
        self.graph_error: str | None = None
        self.graph: Any = None
        self._upload_seq = 0

        if graph is _UNSET:
            self._init_hydradb()
        else:
            self.graph = graph

        if load_samples:
            self._preload_library(limit=sample_limit)

    def _init_hydradb(self) -> None:
        try:
            candidate = ArgusGraph(namespace=self.namespace)
            candidate.has_agreement("__health_probe__")
            self.graph = candidate
            self.graph_error = None
        except Exception as exc:
            self.graph = None
            self.graph_error = str(exc)

    def close(self) -> None:
        """Close underlying HydraDB connection if initialized."""
        if self.graph is not None and hasattr(self.graph, "close"):
            with contextlib.suppress(Exception):
                self.graph.close()

    def _preload_library(self, *, limit: int) -> None:
        samples = load_library_agreements(self.data_dir, limit=limit)
        for item in samples:
            self.register_agreement(
                agreement_id=item["agreement_id"],
                doc_id=item.get("doc_id") or item["agreement_id"],
                title=item["title"],
                text=item["text"],
                source="library",
                ingest_graph=True,
            )

    def _load_or_parse(self, agreement_id: str, text: str, *, use_cache: bool) -> ParsedAgreement:
        if use_cache and PARSED_CACHE_DIR.exists():
            cache_file = PARSED_CACHE_DIR / f"{agreement_id}.json"
            if cache_file.exists():
                return ParsedAgreement.from_dict(
                    json.loads(cache_file.read_text(encoding="utf-8"))
                )
        return parse_agreement(text, agreement_id=agreement_id)

    def register_agreement(
        self,
        agreement_id: str,
        title: str,
        text: str,
        *,
        doc_id: str | None = None,
        source: str = "library",
        ingest_graph: bool = True,
    ) -> dict[str, Any]:
        """Parse, index, and optionally ingest an agreement into HydraDB."""
        raw_bytes = len(text.encode("utf-8"))
        if raw_bytes > MAX_UPLOAD_BYTES:
            raise PayloadTooLargeError(
                f"Agreement size ({raw_bytes} bytes) exceeds limit ({MAX_UPLOAD_BYTES} bytes)."
            )

        cleaned = strip_html_to_text(text) if source == "upload" else text
        if len(cleaned.strip()) < 40:
            raise ValueError("Agreement text is too short (minimum 40 characters).")

        cache_dir = EMBED_CACHE_DIR if source == "library" and EMBED_CACHE_DIR.exists() else None

        with self._ingest_lock:
            parsed = self._load_or_parse(
                agreement_id, cleaned, use_cache=(source == "library")
            )
            index = AgreementIndex(parsed, embedder=self.embedder, cache_dir=cache_dir)
            ingested = False
            if ingest_graph and self.graph is not None:
                try:
                    already = False
                    if hasattr(self.graph, "has_agreement"):
                        already = bool(self.graph.has_agreement(parsed.agreement_id))
                    if not already:
                        self.graph.ingest_agreement_bulk(parsed)
                    ingested = True
                except Exception as exc:
                    self.graph_error = str(exc)

            display_title = title.strip() or parsed.title or agreement_id
            record = LoadedAgreement(
                agreement_id=parsed.agreement_id,
                doc_id=doc_id or parsed.agreement_id,
                title=display_title,
                source=source,
                parsed=parsed,
                index=index,
                graph_ingested=ingested,
            )
            self.agreements[parsed.agreement_id] = record
        return self._summarize_loaded(record)

    def upload_agreement(self, title: str, raw_text: str) -> dict[str, Any]:
        """Handle a user-uploaded agreement, generating a unique agreement_id."""
        with self._ingest_lock:
            self._upload_seq += 1
            seq = self._upload_seq
        clean_title = title.strip() or f"Uploaded NDA #{seq}"
        ag_id = f"upload_{seq}_{_slugify(clean_title)}"
        return self.register_agreement(
            agreement_id=ag_id,
            title=clean_title,
            text=raw_text,
            source="upload",
            ingest_graph=True,
        )

    @staticmethod
    def _summarize_loaded(item: LoadedAgreement) -> dict[str, Any]:
        return {
            "agreement_id": item.agreement_id,
            "doc_id": item.doc_id,
            "title": item.title,
            "source": item.source,
            "section_count": len(item.parsed.sections),
            "clause_count": len(item.parsed.clauses),
            "defined_term_count": len(item.parsed.defined_terms),
            "cross_ref_count": len(item.parsed.cross_references),
            "graph_ingested": item.graph_ingested,
        }

    def list_agreements(self) -> list[dict[str, Any]]:
        """Return metadata summaries for all loaded library and uploaded agreements."""
        return [self._summarize_loaded(item) for item in self.agreements.values()]

    def get_agreement_detail(self, agreement_id: str) -> dict[str, Any]:
        """Return metadata, sections, and Definition Explorer graph edges for one agreement."""
        item = self.agreements.get(agreement_id)
        if item is None:
            raise KeyError(f"Unknown agreement_id: {agreement_id}")

        clauses_by_id = {c.source_id: c for c in item.parsed.clauses}
        definitions: list[dict[str, Any]] = []
        for term in item.parsed.defined_terms:
            def_clause = clauses_by_id.get(term.definition_clause_id)
            usage_clauses = [
                {
                    "source_id": c.source_id,
                    "section_num": c.section_num,
                    "text": c.text[:260] + ("..." if len(c.text) > 260 else ""),
                }
                for c in item.parsed.clauses
                if term.term_id in c.defined_terms_used
            ]
            definitions.append(
                {
                    "term_id": term.term_id,
                    "name": term.name,
                    "definition_kind": term.definition_kind,
                    "definition_clause_id": term.definition_clause_id,
                    "definition_section": def_clause.section_num if def_clause else "",
                    "definition_text": term.definition_text,
                    "usage_count": len(usage_clauses),
                    "usages": usage_clauses,
                }
            )

        sections = [
            {
                "section_id": s.section_id,
                "section_num": s.section_num,
                "title": s.title,
                "clause_count": len(s.clause_ids),
                "clauses": [
                    {
                        "source_id": c.source_id,
                        "clause_index": c.clause_index,
                        "text": c.text,
                    }
                    for cid in s.clause_ids
                    if (c := clauses_by_id.get(cid)) is not None
                ],
            }
            for s in item.parsed.sections
        ]
        summary = self._summarize_loaded(item)
        summary["sections"] = sections
        summary["definitions"] = definitions
        summary["party_aliases"] = item.parsed.party_aliases
        return summary

    def _retrieve(self, item: LoadedAgreement, query: str) -> RetrievalOutput:
        if self.graph is not None and item.graph_ingested:
            return item.index.retrieve_ours(
                query,
                graph=self.graph,
                top_k=2,
                alpha=0.5,
                hops=1,
                passages_per_hop=2,
                token_budget=4000,
            )
        return item.index.retrieve_hybrid(query, top_k=2, alpha=0.5, token_budget=4000)

    def _evaluate_hypothesis(
        self,
        item: LoadedAgreement,
        hyp: dict[str, str],
        *,
        live: bool,
    ) -> dict[str, Any]:
        question = format_hypothesis_question(hyp["short_desc"], hyp["hypothesis"])
        ret = self._retrieve(item, hyp["hypothesis"])
        prompt = build_prompt(question, CNLI_CHOICES, ret.passages)
        pids = [p.source_id for p in ret.passages]

        answer = "Uncached"
        rationale = "No cached verdict for this prompt; score live to evaluate via LLM."
        cited: list[str] = []
        cached = False
        cost_usd = 0.0
        try:
            if live:
                self.spend_guard.check_budget()
            resp = self.llm.complete(prompt, choices=CNLI_CHOICES, passage_ids=pids, live=live)
            answer = resp.answer or "Unparsed"
            rationale = resp.rationale
            cited = resp.cited_source_ids
            cached = resp.cached
            cost_usd = resp.cost_usd
            if not resp.cached:
                self.spend_guard.record(cost_usd)
        except SpendCapExceededError:
            raise
        except RuntimeError as exc:
            if "Cache miss" not in str(exc):
                rationale = f"LLM error: {exc}"
        except Exception as exc:
            rationale = f"LLM error: {exc}"

        return {
            "hypothesis_id": hyp["id"],
            "short_desc": hyp["short_desc"],
            "hypothesis": hyp["hypothesis"],
            "answer": answer,
            "rationale": rationale,
            "cited_source_ids": cited,
            "cached": cached,
            "cost_usd": round(cost_usd, 6),
            "retrieval_ms": round(ret.retrieval_ms, 2),
            "graph_ms": round(ret.graph_ms, 2),
            "graph_paths": [p.path for p in ret.passages if p.path],
            "passages": [_serialize_passage(p) for p in ret.passages],
        }

    def run_report(
        self,
        agreement_id: str,
        *,
        live: bool = False,
        client_ip: str = "local",
    ) -> dict[str, Any]:
        """Run the 17-point NDA review using graph retrieval and cached/live LLM answers."""
        item = self.agreements.get(agreement_id)
        if item is None:
            raise KeyError(f"Unknown agreement_id: {agreement_id}")

        if live:
            self.rate_limiter.check_and_record(client_ip)
            self.spend_guard.check_budget()

        rows = [
            self._evaluate_hypothesis(item, hyp, live=live) for hyp in self.hypotheses
        ]
        cached_hits = sum(1 for row in rows if row["cached"])
        total_cost = sum(float(row["cost_usd"]) for row in rows if not row["cached"])

        return {
            "agreement_id": item.agreement_id,
            "title": item.title,
            "model_id": self.llm.model_id,
            "hypotheses_count": len(rows),
            "cached_hits": cached_hits,
            "live_cost_usd": round(total_cost, 6),
            "graph_active": bool(self.graph is not None and item.graph_ingested),
            "items": rows,
        }

    def run_report_item(
        self,
        agreement_id: str,
        hypothesis_id: str,
        *,
        live: bool = True,
        client_ip: str = "local",
    ) -> dict[str, Any]:
        """Evaluate a single hypothesis row for progressive UI scoring."""
        item = self.agreements.get(agreement_id)
        if item is None:
            raise KeyError(f"Unknown agreement_id: {agreement_id}")
        hyp = next((h for h in self.hypotheses if h["id"] == hypothesis_id), None)
        if hyp is None:
            raise KeyError(f"Unknown hypothesis_id: {hypothesis_id}")

        if live:
            self.rate_limiter.check_and_record(client_ip)
            self.spend_guard.check_budget()

        return self._evaluate_hypothesis(item, hyp, live=live)

    def _answer_from_retrieval(
        self,
        clean_q: str,
        ret: RetrievalOutput,
        *,
        live: bool,
    ) -> tuple[str, str, float]:
        if live and self.llm.api_key:
            self.spend_guard.check_budget()
            ctx_blocks = "\n\n".join(
                f"[{p.source_id}] (Section {p.section_num}, {p.origin}): {p.text}"
                for p in ret.passages
            )
            qa_prompt = (
                "Answer the legal review question using ONLY the contract clauses below. "
                "Cite supporting clause IDs in square brackets like [clause_id]. "
                "If the clauses do not address the question, state that clearly.\n\n"
                f"CLAUSES:\n{ctx_blocks}\n\nQUESTION: {clean_q}\nANSWER:"
            )
            try:
                answer_text, cost_usd, _, _, _ = self.llm.ask_freeform(qa_prompt)
                self.spend_guard.record(cost_usd)
                return answer_text, "llm", cost_usd
            except Exception as exc:
                return (
                    _build_extractive_answer(clean_q, ret.passages, f"LLM unavailable: {exc}"),
                    "extractive",
                    0.0,
                )
        note = "live=false" if not live else "LLM_API_KEY not configured"
        return _build_extractive_answer(clean_q, ret.passages, note), "extractive", 0.0

    def ask_question(
        self,
        agreement_id: str,
        question: str,
        *,
        live: bool = True,
        client_ip: str = "local",
    ) -> dict[str, Any]:
        """Answer a free-text question on a loaded agreement with graph paths and citations."""
        item = self.agreements.get(agreement_id)
        if item is None:
            raise KeyError(f"Unknown agreement_id: {agreement_id}")
        clean_q = question.strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        ret = self._retrieve(item, clean_q)
        if live and self.llm.api_key:
            self.rate_limiter.check_and_record(client_ip)
        answer_text, mode, cost_usd = self._answer_from_retrieval(clean_q, ret, live=live)

        return {
            "agreement_id": item.agreement_id,
            "question": clean_q,
            "answer": answer_text,
            "mode": mode,
            "model_id": self.llm.model_id if mode == "llm" else "extractive",
            "cost_usd": round(cost_usd, 6),
            "retrieval_ms": round(ret.retrieval_ms, 2),
            "graph_ms": round(ret.graph_ms, 2),
            "total_tokens": ret.total_tokens,
            "graph_paths": [p.path for p in ret.passages if p.path],
            "passages": [_serialize_passage(p) for p in ret.passages],
        }

    def compare_question(
        self,
        agreement_id: str,
        question: str,
        *,
        live: bool = False,
        client_ip: str = "local",
    ) -> dict[str, Any]:
        """Compare flat Vector RAG vs Argus HydraDB retrieval side-by-side on one question."""
        item = self.agreements.get(agreement_id)
        if item is None:
            raise KeyError(f"Unknown agreement_id: {agreement_id}")
        clean_q = question.strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        vec_ret = item.index.retrieve_vector(clean_q, top_k=2, token_budget=4000)
        ours_ret = self._retrieve(item, clean_q)
        vector_ids = {p.source_id for p in vec_ret.passages}
        added_by_graph_ids = [
            p.source_id for p in ours_ret.passages if p.source_id not in vector_ids
        ]

        if live and self.llm.api_key:
            self.rate_limiter.check_and_record(client_ip)
        vec_ans, vec_mode, vec_cost = self._answer_from_retrieval(clean_q, vec_ret, live=live)
        ours_ans, ours_mode, ours_cost = self._answer_from_retrieval(clean_q, ours_ret, live=live)
        active_mode = "llm" if "llm" in {vec_mode, ours_mode} else "extractive"

        return {
            "agreement_id": item.agreement_id,
            "question": clean_q,
            "mode": active_mode,
            "model_id": self.llm.model_id if active_mode == "llm" else "extractive",
            "graph_active": bool(self.graph is not None and item.graph_ingested),
            "added_by_graph_ids": added_by_graph_ids,
            "vector": {
                "answer": vec_ans,
                "mode": vec_mode,
                "cost_usd": round(vec_cost, 6),
                "retrieval_ms": round(vec_ret.retrieval_ms, 2),
                "graph_ms": 0.0,
                "total_tokens": vec_ret.total_tokens,
                "passages": [_serialize_passage(p) for p in vec_ret.passages],
            },
            "ours": {
                "answer": ours_ans,
                "mode": ours_mode,
                "cost_usd": round(ours_cost, 6),
                "retrieval_ms": round(ours_ret.retrieval_ms, 2),
                "graph_ms": round(ours_ret.graph_ms, 2),
                "total_tokens": ours_ret.total_tokens,
                "graph_paths": [p.path for p in ours_ret.passages if p.path],
                "passages": [_serialize_passage(p) for p in ours_ret.passages],
            },
        }

    def _find_summary_path(self) -> tuple[str, Path] | tuple[None, None]:
        if not self.results_dir.exists():
            return None, None
        for split in ("test", "test50", "dev200", "dev", "dev50", "dev200_n30"):
            candidate = self.results_dir / f"cnli_{split}_summary.json"
            if candidate.exists():
                return split, candidate
        for path in sorted(self.results_dir.glob("cnli_*_summary.json")):
            stem = path.stem
            split = stem[len("cnli_") : -len("_summary")]
            return split, path
        return None, None

    def get_benchmark_results(self) -> dict[str, Any]:
        """Load committed benchmark summary and stratified sample predictions (wins & losses)."""
        split, summary_path = self._find_summary_path()
        if summary_path is None or split is None:
            return {"available": False, "split": None, "systems": {}, "samples": []}

        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        ours_path = self.results_dir / f"cnli_{split}_ours.json"
        samples: list[dict[str, Any]] = []
        if ours_path.exists():
            preds = json.loads(ours_path.read_text(encoding="utf-8")).get("predictions", [])
            wins = [p for p in preds if p.get("correct")][:6]
            losses = [p for p in preds if not p.get("correct")][:6]
            for i in range(max(len(wins), len(losses))):
                if i < len(wins):
                    samples.append(wins[i])
                if i < len(losses):
                    samples.append(losses[i])

        return {
            "available": True,
            "split": split,
            "summary": summary,
            "samples": samples,
        }

    def verify_parity(self, sample_count: int = 5) -> dict[str, Any]:
        """Re-run live HydraDB retrieval for recorded test/dev samples and compare passage IDs."""
        split, summary_path = self._find_summary_path()
        if summary_path is None or split is None:
            return {"status": "skipped", "reason": "No benchmark summary JSON found.", "checked": 0}

        if self.graph is None:
            return {
                "status": "skipped",
                "split": split,
                "reason": self.graph_error or "HydraDB connection is not active.",
                "checked": 0,
            }

        ours_path = self.results_dir / f"cnli_{split}_ours.json"
        if not ours_path.exists():
            return {
                "status": "skipped",
                "split": split,
                "reason": f"Missing {ours_path.name}.",
                "checked": 0,
            }

        preds = json.loads(ours_path.read_text(encoding="utf-8")).get("predictions", [])
        hyp_by_id = {h["id"]: h for h in self.hypotheses}
        checked = 0
        matched = 0
        mismatches: list[dict[str, Any]] = []

        for pred in preds:
            raw_doc = str(pred.get("doc_id", ""))
            ag_id = raw_doc if raw_doc in self.agreements else f"cnli_{raw_doc}"
            item = self.agreements.get(ag_id)
            hyp = hyp_by_id.get(str(pred.get("hypothesis_id", "")))
            if item is None or hyp is None:
                continue

            ret = item.index.retrieve_ours(
                hyp["hypothesis"],
                graph=self.graph,
                top_k=2,
                alpha=0.5,
                hops=1,
                passages_per_hop=2,
                token_budget=4000,
            )
            live_pids = [p.source_id for p in ret.passages]
            recorded_pids = list(pred.get("passage_ids", []))
            checked += 1
            if live_pids == recorded_pids:
                matched += 1
            else:
                mismatches.append(
                    {
                        "example_id": pred.get("example_id"),
                        "recorded": recorded_pids,
                        "live": live_pids,
                    }
                )
            if checked >= sample_count:
                break

        if checked == 0:
            return {
                "status": "skipped",
                "split": split,
                "reason": "None of the recorded predictions match loaded library agreements.",
                "checked": 0,
            }

        status = "pass" if not mismatches else "fail"
        return {
            "status": status,
            "split": split,
            "checked": checked,
            "matched": matched,
            "mismatches": mismatches,
        }

    def health_status(self) -> dict[str, Any]:
        """Return live service health, HydraDB status, and safe config metadata."""
        hydradb_ok = False
        if self.graph is not None:
            try:
                self.graph.has_agreement("__health_probe__")
                hydradb_ok = True
            except Exception as exc:
                self.graph_error = str(exc)

        return {
            "status": "ok",
            "hydradb": hydradb_ok,
            "hydradb_error": None if hydradb_ok else self.graph_error,
            "namespace": self.namespace,
            "agreements_loaded": len(self.agreements),
            "model_id": self.llm.model_id,
            "live_llm_configured": bool(self.llm.api_key),
            "daily_spend_usd": round(self.spend_guard.spent_usd, 6),
            "daily_spend_cap_usd": self.spend_guard.daily_cap_usd,
        }
