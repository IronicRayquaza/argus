from __future__ import annotations

import contextlib
import json
import logging
import os
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from core.answer import CachedLLMClient, build_prompt
from core.config import load_dotenv
from core.graph import ArgusGraph
from core.parser import (
    ParsedAgreement,
    find_agreement_date,
    parse_agreement,
    parse_amendment,
    parse_date,
    parse_uploaded_agreement,
    structure_warning,
)
from core.retrieve import (
    AgreementIndex,
    EmbedderProtocol,
    LocalEmbedder,
    RetrievalOutput,
    RetrievedPassage,
)
from core.temporal import UNKNOWN_START, VersionedAgreement, definition_paragraphs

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
MAX_UPLOADS_PER_SESSION = 8
MAX_UPLOADS_TOTAL = 20  # sized for the 512 MB demo server
UPLOAD_TTL_SEC = 2 * 60 * 60
MAX_AMENDMENTS = 20
LOCAL_OWNER = "local"
LLM_UNAVAILABLE = "The AI model is busy or out of quota. Try again shortly."
logger = logging.getLogger("argus")


class PayloadTooLargeError(ValueError):
    """Raised when an uploaded agreement exceeds MAX_UPLOAD_BYTES."""


class RateLimitExceededError(PermissionError):
    """Raised when a client IP exceeds its per-minute live LLM quota."""


class SpendCapExceededError(PermissionError):
    """Raised when daily live LLM spend reaches the configured cap."""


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

    def check_and_record(self, client_ip: str, cost: int = 1) -> None:
        """Record `cost` requests for client_ip or raise RateLimitExceededError."""
        now = self._time_fn()
        with self._lock:
            cutoff = now - self.window_sec
            for key in [k for k, hits in self._hits.items() if not hits or hits[-1] <= cutoff]:
                del self._hits[key]
            bucket = self._hits.setdefault(client_ip, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) + cost > self.max_per_min:
                raise RateLimitExceededError(
                    f"Rate limit exceeded ({self.max_per_min} requests/min). Try again soon."
                )
            bucket.extend([now] * cost)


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
    """In-memory handle for a parsed and indexed agreement."""

    agreement_id: str
    doc_id: str
    title: str
    source: str
    parsed: ParsedAgreement
    index: AgreementIndex
    graph_ingested: bool
    owner: str | None = None  # None means a shared library agreement
    recovered_layout: bool = False
    last_used: float = field(default_factory=time.monotonic)
    versioned: VersionedAgreement | None = None
    views: dict[frozenset[str], tuple[ParsedAgreement, AgreementIndex]] = field(
        default_factory=dict
    )
    archive_index: AgreementIndex | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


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
        load_dotenv()
        self.namespace = namespace or os.environ.get("ARGUS_NAMESPACE", "argus-cnli")
        self.results_dir = Path(results_dir)
        self.data_dir = data_dir
        self._ingest_lock = threading.Lock()
        self.embedder: EmbedderProtocol = embedder or LocalEmbedder()
        # A visitor should get the extractive fallback quickly, not wait out a provider quota.
        self.llm: CachedLLMClient = llm or CachedLLMClient(max_retries=2, max_retry_delay_sec=4.0)
        self.hypotheses = load_nda_hypotheses(data_dir)
        self.rate_limiter = RateLimiter(max_per_min=max_requests_per_min)
        self.upload_limiter = RateLimiter(max_per_min=20)
        cap = (
            daily_spend_cap_usd
            if daily_spend_cap_usd is not None
            else float(os.environ.get("ARGUS_DAILY_SPEND_CAP_USD", "2.0"))
        )
        self.spend_guard = SpendGuard(daily_cap_usd=cap)
        self.agreements: dict[str, LoadedAgreement] = {}
        self.graph_error: str | None = None
        self.graph: Any = None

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
            logger.warning("HydraDB is unavailable: %s", exc)
            self.graph = None
            self.graph_error = type(exc).__name__

    def close(self) -> None:
        """Remove uploads from HydraDB, then close the connection."""
        for item in list(self.agreements.values()):
            if item.owner is not None:
                self._drop(item)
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
        owner: str | None = None,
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
            recovered = False
            if source == "library":
                parsed = self._load_or_parse(agreement_id, cleaned, use_cache=True)
            else:
                parsed, recovered = parse_uploaded_agreement(cleaned, agreement_id)
            index = AgreementIndex(parsed, embedder=self.embedder, cache_dir=cache_dir)
            ingested = False
            if ingest_graph and self.graph is not None:
                try:
                    already = False
                    if hasattr(self.graph, "has_agreement"):
                        already = bool(self.graph.has_agreement(parsed.agreement_id))
                    if not already:
                        self.graph.ingest_agreement(parsed)
                    ingested = True
                except Exception as exc:
                    logger.exception("HydraDB ingestion failed for %s", agreement_id)
                    self.graph_error = type(exc).__name__

            display_title = title.strip() or parsed.title or agreement_id
            record = LoadedAgreement(
                agreement_id=parsed.agreement_id,
                doc_id=doc_id or parsed.agreement_id,
                title=display_title,
                source=source,
                parsed=parsed,
                index=index,
                graph_ingested=ingested,
                owner=owner,
                recovered_layout=recovered,
            )
            self.agreements[parsed.agreement_id] = record
        return self._summarize_loaded(record)

    def _get(self, agreement_id: str, owner: str) -> LoadedAgreement:
        """Return an agreement visible to `owner`; other people's uploads look nonexistent."""
        item = self.agreements.get(agreement_id)
        if item is None or (item.owner is not None and item.owner != owner):
            raise KeyError(f"Unknown agreement_id: {agreement_id}")
        item.last_used = time.monotonic()
        return item

    def _drop(self, item: LoadedAgreement) -> None:
        self.agreements.pop(item.agreement_id, None)
        if self.graph is None or not hasattr(self.graph, "delete_agreement"):
            return
        try:
            self.graph.delete_agreement(
                [item.parsed, *(parsed for parsed, _ in item.views.values())], item.versioned
            )
        except Exception:
            logger.exception("Could not remove %s from HydraDB", item.agreement_id)

    def _make_room(self, owner: str) -> None:
        uploads = sorted(
            (a for a in list(self.agreements.values()) if a.owner is not None),
            key=lambda a: a.last_used,
        )
        now = time.monotonic()
        expired = [a for a in uploads if now - a.last_used > UPLOAD_TTL_SEC]
        live = uploads[len(expired) :]
        mine = [a for a in live if a.owner == owner]
        extra = mine[: max(0, len(mine) - MAX_UPLOADS_PER_SESSION + 1)]
        rest = [a for a in live if all(a is not e for e in extra)]
        extra += rest[: max(0, len(rest) - MAX_UPLOADS_TOTAL + 1)]
        for item in [*expired, *extra]:
            self._drop(item)

    def upload_agreement(
        self, title: str, raw_text: str, *, owner: str = LOCAL_OWNER, client_ip: str = "local"
    ) -> dict[str, Any]:
        """Register an upload that only its owner can list, read, query or delete."""
        self.upload_limiter.check_and_record(client_ip)
        self._make_room(owner)
        clean_title = title.strip() or "Uploaded agreement"
        ag_id = f"upload_{secrets.token_hex(5)}"
        return self.register_agreement(
            agreement_id=ag_id,
            title=clean_title,
            text=raw_text,
            source="upload",
            ingest_graph=True,
            owner=owner,
        )

    def delete_agreement(self, agreement_id: str, *, owner: str = LOCAL_OWNER) -> None:
        """Delete one of the owner's uploads from memory and HydraDB."""
        item = self._get(agreement_id, owner)
        if item.owner is None:
            raise ValueError("Library agreements are shared and cannot be deleted.")
        with item.lock:
            self._drop(item)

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
            "structure_warning": structure_warning(item.parsed),
            "recovered_layout": item.recovered_layout,
            "amendment_count": len(item.versioned.amendments) if item.versioned else 0,
        }

    def list_agreements(self, *, owner: str = LOCAL_OWNER) -> list[dict[str, Any]]:
        """Return the shared library plus the caller's own uploads."""
        visible = [
            item
            for item in list(self.agreements.values())
            if item.owner is None or item.owner == owner
        ]
        visible.sort(key=lambda item: item.owner is None)  # the caller's own uploads first
        return [self._summarize_loaded(item) for item in visible]

    def _view(
        self, item: LoadedAgreement, as_of: date | None = None
    ) -> tuple[ParsedAgreement, AgreementIndex]:
        """Return the agreement as in force on `as_of` (today by default).

        SelfGraph answers which section versions are in force; unamended agreements skip the lookup.
        """
        if item.versioned is None:
            return item.parsed, item.index
        day = as_of or datetime.now(UTC).date()
        if day < item.versioned.start:
            raise ValueError(f"This agreement begins on {item.versioned.start}.")
        in_force = frozenset(self.graph.in_force(item.agreement_id, day))
        if in_force not in item.views:
            parsed = item.versioned.view(set(in_force))
            item.views[in_force] = (parsed, AgreementIndex(parsed, embedder=self.embedder))
        return item.views[in_force]

    def add_amendment(
        self,
        agreement_id: str,
        text: str,
        *,
        title: str = "",
        effective_date: str | None = None,
        owner: str = LOCAL_OWNER,
        client_ip: str = "local",
    ) -> dict[str, Any]:
        """Apply an amendment to an upload and report what else it affects."""
        item = self._get(agreement_id, owner)
        if item.owner is None:
            raise ValueError("Upload your own copy of the agreement to amend it.")
        if self.graph is None or not item.graph_ingested:
            raise ValueError("Amendments need HydraDB, which is not available right now.")
        if len(text.encode("utf-8")) > MAX_UPLOAD_BYTES:
            raise PayloadTooLargeError("Amendment is too large.")
        self.upload_limiter.check_and_record(client_ip)

        cleaned = strip_html_to_text(text)
        parsed = parse_amendment(cleaned)
        effective = parse_date(effective_date) if effective_date else parsed.effective_date
        if effective_date and effective is None:
            raise ValueError("Effective date must look like 2026-06-01.")
        if effective is None:
            raise ValueError("No effective date was found in the amendment. Enter one.")

        with item.lock:
            # Work on a copy so a failed graph write leaves the agreement unchanged.
            versioned = (
                VersionedAgreement(item.parsed, find_agreement_date(self._opening(item.parsed)))
                if item.versioned is None
                else deepcopy(item.versioned)
            )
            number = len(versioned.amendments) + 1
            if number > MAX_AMENDMENTS:
                raise ValueError(f"An agreement can hold {MAX_AMENDMENTS} amendments.")
            amendment_id = f"{item.agreement_id}::amendment:{number}"
            clean_title = title.strip()[:120] or f"Amendment {number}"
            applied, created = versioned.apply(
                parsed,
                amendment_id=amendment_id,
                title=clean_title,
                text=cleaned,
                effective=effective,
            )
            if not created:
                details = " ".join(applied.unresolved[:3])
                raise ValueError(f"No section change could be applied. {details}".strip())

            if item.versioned is None:
                self.graph.record_versions(item.agreement_id, versioned.original_versions())
            before = versioned.view(self.graph.in_force(item.agreement_id, effective))
            self.graph.record_versions(
                item.agreement_id,
                created,
                sequence=number,
                amendment=(amendment_id, clean_title),
            )
            after = versioned.view(self.graph.in_force(item.agreement_id, effective))
            before_ids = {c.source_id for c in before.clauses}
            after_ids = {c.source_id for c in after.clauses}
            old_terms = definition_paragraphs(before)
            new_terms = definition_paragraphs(after)
            changed_terms = sorted(
                t
                for t in old_terms.keys() | new_terms.keys()
                if old_terms.get(t) != new_terms.get(t)
            )
            self.graph.ingest_amended_clauses(
                after, after_ids - before_ids, changed_terms, effective=effective
            )
            applied.impact = self.graph.impact(
                section_ids=[str(c["section_id"]) for c in applied.changes],
                changed_term_ids=changed_terms,
                in_force_clause_ids=after_ids,
            )
            clause_by_id = {c.source_id: c for c in after.clauses}
            term_names = {t.term_id: t.name for t in [*before.defined_terms, *after.defined_terms]}
            for hit in applied.impact:
                clause = clause_by_id[str(hit["source_id"])]
                hit["section_num"] = clause.section_num
                hit["text"] = clause.text
                hit["label"] = term_names.get(str(hit["label"]), hit["label"])
            item.versioned = versioned
            item.archive_index = None
        return self.get_timeline(agreement_id, owner=owner)

    @staticmethod
    def _opening(parsed: ParsedAgreement) -> str:
        """The agreement date is stated up front; later dates belong to other events."""
        return "\n".join(s.text for s in parsed.sections[:1])[:3000]

    def get_timeline(self, agreement_id: str, *, owner: str = LOCAL_OWNER) -> dict[str, Any]:
        """Return amendments, section version windows, and the impact of each change."""
        item = self._get(agreement_id, owner)
        versioned = item.versioned
        if versioned is None:
            return {"agreement_id": agreement_id, "start": None, "amendments": [], "sections": []}
        sections = []
        for sid in versioned.order:
            versions = [versioned.versions[v] for v in versioned.by_section[sid]]
            sections.append(
                {
                    "section_num": versions[0].section_num,
                    "title": versions[-1].title or versions[0].title,
                    "versions": [
                        {
                            "number": v.number,
                            "from": None if v.effective == UNKNOWN_START else str(v.effective),
                            "until": str(versions[i + 1].effective)
                            if i + 1 < len(versions)
                            else None,
                            "deleted": v.deleted,
                            "text": v.text,
                            "source": v.source,
                        }
                        for i, v in enumerate(versions)
                    ],
                }
            )
        return {
            "agreement_id": agreement_id,
            "start": str(versioned.start) if versioned.start_known else None,
            "amendments": [
                {
                    "amendment_id": a.amendment_id,
                    "title": a.title,
                    "effective": str(a.effective),
                    "changes": a.changes,
                    "unresolved": a.unresolved,
                    "impact": a.impact,
                }
                for a in versioned.amendments
            ],
            "sections": sections,
        }

    def _archive(self, item: LoadedAgreement) -> AgreementIndex:
        """Index the original plus every amendment as plain text, as ordinary RAG would."""
        assert item.versioned is not None
        if item.archive_index is None:
            everything = deepcopy(item.parsed)
            for a in item.versioned.amendments:
                extra = parse_agreement(a.text, agreement_id=a.amendment_id)
                everything.sections.extend(extra.sections)
                everything.clauses.extend(extra.clauses)
            item.archive_index = AgreementIndex(everything, embedder=self.embedder)
        return item.archive_index

    def get_agreement_detail(
        self, agreement_id: str, *, owner: str = LOCAL_OWNER, as_of: date | None = None
    ) -> dict[str, Any]:
        """Return metadata, sections, and Definition Explorer graph edges for one agreement."""
        item = self._get(agreement_id, owner)
        parsed, _ = self._view(item, as_of)
        clauses_by_id = {c.source_id: c for c in parsed.clauses}
        definitions: list[dict[str, Any]] = []
        for term in parsed.defined_terms:
            def_clause = clauses_by_id.get(term.definition_clause_id)
            usage_clauses = [
                {
                    "source_id": c.source_id,
                    "section_num": c.section_num,
                    "text": c.text[:260] + ("..." if len(c.text) > 260 else ""),
                }
                for c in parsed.clauses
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
            for s in parsed.sections
        ]
        summary = self._summarize_loaded(item)
        summary["sections"] = sections
        summary["definitions"] = definitions
        summary["party_aliases"] = parsed.party_aliases
        return summary

    def _retrieve(
        self, item: LoadedAgreement, query: str, as_of: date | None = None
    ) -> RetrievalOutput:
        _, index = self._view(item, as_of)
        if self.graph is not None and item.graph_ingested:
            return index.retrieve_ours(
                query,
                graph=self.graph,
                top_k=2,
                alpha=0.5,
                hops=1,
                passages_per_hop=2,
                token_budget=4000,
                only_in_force=item.versioned is not None,
            )
        return index.retrieve_hybrid(query, top_k=2, alpha=0.5, token_budget=4000)

    def _graph_status(self, item: LoadedAgreement, ret: RetrievalOutput) -> str:
        if self.graph is None or not item.graph_ingested:
            return "offline"
        return "expanded" if any(p.origin == "graph" for p in ret.passages) else "no_links"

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
            resp = self.llm.complete(
                prompt,
                choices=CNLI_CHOICES,
                passage_ids=pids,
                live=live,
                store=item.owner is None,  # never write private contract text to disk
            )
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
                logger.warning("LLM call failed: %s", exc)
                rationale = LLM_UNAVAILABLE
        except Exception as exc:
            logger.warning("LLM call failed: %s", exc)
            rationale = LLM_UNAVAILABLE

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
            "graph_status": self._graph_status(item, ret),
            "graph_paths": [p.path for p in ret.passages if p.path],
            "passages": [_serialize_passage(p) for p in ret.passages],
        }

    def run_report(
        self,
        agreement_id: str,
        *,
        live: bool = False,
        client_ip: str = "local",
        owner: str = LOCAL_OWNER,
    ) -> dict[str, Any]:
        """Run the 17-point NDA review using graph retrieval and cached/live LLM answers."""
        item = self._get(agreement_id, owner)

        if live:
            self.rate_limiter.check_and_record(client_ip, cost=len(self.hypotheses))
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
        owner: str = LOCAL_OWNER,
    ) -> dict[str, Any]:
        """Evaluate a single hypothesis row for progressive UI scoring."""
        item = self._get(agreement_id, owner)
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
                logger.warning("LLM call failed: %s", exc)
                return (
                    _build_extractive_answer(clean_q, ret.passages, LLM_UNAVAILABLE),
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
        owner: str = LOCAL_OWNER,
        as_of: date | None = None,
    ) -> dict[str, Any]:
        """Answer a free-text question on a loaded agreement with graph paths and citations."""
        item = self._get(agreement_id, owner)
        clean_q = question.strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        ret = self._retrieve(item, clean_q, as_of)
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
            "graph_status": self._graph_status(item, ret),
            "as_of": str(as_of) if as_of else None,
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
        owner: str = LOCAL_OWNER,
        as_of: date | None = None,
    ) -> dict[str, Any]:
        """Compare flat Vector RAG vs Argus HydraDB retrieval side-by-side on one question."""
        item = self._get(agreement_id, owner)
        clean_q = question.strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        in_force_ids = {c.source_id for c in self._view(item, as_of)[0].clauses}
        vec_index = self._archive(item) if item.versioned is not None else item.index
        vec_ret = vec_index.retrieve_vector(clean_q, top_k=2, token_budget=4000)
        ours_ret = self._retrieve(item, clean_q, as_of)
        # Keyword search also finds clauses vector search misses; only graph hits count as graph.
        added_by_graph_ids = [p.source_id for p in ours_ret.passages if p.origin == "graph"]
        superseded_ids = [
            p.source_id
            for p in vec_ret.passages
            if p.source_id not in in_force_ids and "::amendment:" not in p.source_id
        ]

        if live and self.llm.api_key:
            self.rate_limiter.check_and_record(client_ip, cost=2)
        vec_ans, vec_mode, vec_cost = self._answer_from_retrieval(clean_q, vec_ret, live=live)
        ours_ans, ours_mode, ours_cost = self._answer_from_retrieval(clean_q, ours_ret, live=live)
        active_mode = "llm" if "llm" in {vec_mode, ours_mode} else "extractive"

        return {
            "agreement_id": item.agreement_id,
            "question": clean_q,
            "mode": active_mode,
            "model_id": self.llm.model_id if active_mode == "llm" else "extractive",
            "graph_active": bool(self.graph is not None and item.graph_ingested),
            "graph_status": self._graph_status(item, ours_ret),
            "as_of": str(as_of) if as_of else None,
            "added_by_graph_ids": added_by_graph_ids,
            "superseded_ids": superseded_ids,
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

    def _checkable_split(self) -> str | None:
        """First recorded split covering loaded agreements (test NDAs are not bundled)."""
        order = ("test", "test50", "dev200", "dev", "dev50", "dev200_n30")
        files = self.results_dir.glob("cnli_*_ours.json")
        names = [p.stem[len("cnli_") : -len("_ours")] for p in files]
        for split in sorted(names, key=lambda n: (order.index(n) if n in order else len(order), n)):
            path = self.results_dir / f"cnli_{split}_ours.json"
            for pred in json.loads(path.read_text(encoding="utf-8")).get("predictions", []):
                doc = str(pred.get("doc_id", ""))
                if doc in self.agreements or f"cnli_{doc}" in self.agreements:
                    return split
        return None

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
        split = self._checkable_split()
        if split is None:
            return {
                "status": "skipped",
                "reason": "No recorded predictions match the loaded library agreements.",
                "checked": 0,
            }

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
                logger.warning("HydraDB health probe failed: %s", exc)
                self.graph_error = type(exc).__name__

        return {
            "status": "ok",
            "hydradb": hydradb_ok,
            "hydradb_error": None if hydradb_ok else self.graph_error,
            "namespace": self.namespace,
            "agreements_loaded": sum(a.owner is None for a in list(self.agreements.values())),
            "model_id": self.llm.model_id,
            "live_llm_configured": bool(self.llm.api_key),
            "daily_spend_usd": round(self.spend_guard.spent_usd, 6),
            "daily_spend_cap_usd": self.spend_guard.daily_cap_usd,
        }
