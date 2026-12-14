from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import tiktoken
from rank_bm25 import BM25Okapi

from core.parser.models import Clause, ParsedAgreement

from .embedder import EmbedderProtocol, embed_agreement_clauses

if TYPE_CHECKING:
    from core.graph.store import ArgusGraph, GraphPath

_TOKENIZER = tiktoken.get_encoding("cl100k_base")
_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass(slots=True)
class RetrievedPassage:
    """A retrieved or graph-expanded clause passage."""

    source_id: str
    section_num: str
    text: str
    score: float
    origin: str  # "vector" | "hybrid" | "graph" | "neighbor"
    path: str | None = None


@dataclass(slots=True)
class RetrievalOutput:
    """Output of a retrieval pass, packed within the token budget."""

    passages: list[RetrievedPassage] = field(default_factory=list)
    retrieval_ms: float = 0.0
    graph_ms: float = 0.0
    total_tokens: int = 0


def count_tokens(text: str) -> int:
    """Count tokens using cl100k_base."""
    return len(_TOKENIZER.encode(text))


def pack_to_budget(
    passages: list[RetrievedPassage],
    token_budget: int = 4000,
) -> tuple[list[RetrievedPassage], int]:
    """Keep passages in order without exceeding token_budget."""
    packed: list[RetrievedPassage] = []
    used_tokens = 0
    for passage in passages:
        header = f"[{passage.source_id} | Section {passage.section_num}] "
        cost = count_tokens(header + passage.text) + 4
        if packed and used_tokens + cost > token_budget:
            break
        if not packed and cost > token_budget:
            # Truncate single oversized passage defensively so budget is strictly respected.
            tokens = _TOKENIZER.encode(passage.text)[: max(token_budget - 32, 64)]
            trimmed = RetrievedPassage(
                source_id=passage.source_id,
                section_num=passage.section_num,
                text=_TOKENIZER.decode(tokens),
                score=passage.score,
                origin=passage.origin,
                path=passage.path,
            )
            packed.append(trimmed)
            used_tokens = count_tokens(header + trimmed.text) + 4
            break
        packed.append(passage)
        used_tokens += cost
    return packed, used_tokens


def _tokenize_bm25(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _minmax(scores: np.ndarray) -> np.ndarray:
    if scores.size == 0:
        return scores
    lo = float(scores.min())
    hi = float(scores.max())
    if hi - lo < 1e-9:
        return np.zeros_like(scores, dtype=np.float32)
    return ((scores - lo) / (hi - lo)).astype(np.float32)


class AgreementIndex:
    """Per-agreement dense + BM25 index shared across all five compared systems."""

    def __init__(
        self,
        parsed: ParsedAgreement,
        embedder: EmbedderProtocol,
        cache_dir: Path | None = None,
    ) -> None:
        self.parsed = parsed
        self.embedder = embedder
        self.clauses: list[Clause] = parsed.clauses
        self.clause_by_sid: dict[str, Clause] = {c.source_id: c for c in self.clauses}
        self.idx_by_sid: dict[str, int] = {
            c.source_id: idx for idx, c in enumerate(self.clauses)
        }
        term_degrees: dict[str, int] = {}
        for c in self.clauses:
            for tid in c.defined_terms_used:
                term_degrees[tid] = term_degrees.get(tid, 0) + 1
        self.term_degrees = term_degrees
        self.embeddings = embed_agreement_clauses(parsed, embedder, cache_dir=cache_dir)
        tokenized = [_tokenize_bm25(c.text) or ["empty"] for c in self.clauses]
        self.bm25 = BM25Okapi(tokenized) if tokenized else None

    def _dense_scores(self, query: str) -> np.ndarray:
        if not self.clauses:
            return np.zeros(0, dtype=np.float32)
        q_vec = self.embedder.embed_query(query)
        return (self.embeddings @ q_vec).astype(np.float32)

    def _bm25_scores(self, query: str) -> np.ndarray:
        if not self.clauses or self.bm25 is None:
            return np.zeros(0, dtype=np.float32)
        q_tokens = _tokenize_bm25(query)
        if not q_tokens:
            return np.zeros(len(self.clauses), dtype=np.float32)
        return np.asarray(self.bm25.get_scores(q_tokens), dtype=np.float32)

    def _hybrid_rank(self, query: str, alpha: float) -> tuple[np.ndarray, np.ndarray]:
        dense = _minmax(self._dense_scores(query))
        sparse = _minmax(self._bm25_scores(query))
        combined = alpha * dense + (1.0 - alpha) * sparse
        order = np.argsort(-combined, kind="mergesort")
        return order, combined

    def retrieve_vector(
        self,
        query: str,
        top_k: int = 6,
        token_budget: int = 4000,
    ) -> RetrievalOutput:
        """Vector-only retrieval baseline."""
        t0 = time.perf_counter()
        scores = self._dense_scores(query)
        order = np.argsort(-scores, kind="mergesort")[:top_k]
        candidates = [
            RetrievedPassage(
                source_id=self.clauses[i].source_id,
                section_num=self.clauses[i].section_num,
                text=self.clauses[i].text,
                score=float(scores[i]),
                origin="vector",
            )
            for i in order
        ]
        packed, total_tokens = pack_to_budget(candidates, token_budget=token_budget)
        retrieval_ms = (time.perf_counter() - t0) * 1000.0
        return RetrievalOutput(
            passages=packed,
            retrieval_ms=retrieval_ms,
            graph_ms=0.0,
            total_tokens=total_tokens,
        )

    def retrieve_hybrid(
        self,
        query: str,
        top_k: int = 6,
        alpha: float = 0.5,
        token_budget: int = 4000,
    ) -> RetrievalOutput:
        """Hybrid BM25 + dense vector retrieval baseline."""
        t0 = time.perf_counter()
        order, combined = self._hybrid_rank(query, alpha=alpha)
        candidates = [
            RetrievedPassage(
                source_id=self.clauses[i].source_id,
                section_num=self.clauses[i].section_num,
                text=self.clauses[i].text,
                score=float(combined[i]),
                origin="hybrid",
            )
            for i in order[:top_k]
        ]
        packed, total_tokens = pack_to_budget(candidates, token_budget=token_budget)
        retrieval_ms = (time.perf_counter() - t0) * 1000.0
        return RetrievalOutput(
            passages=packed,
            retrieval_ms=retrieval_ms,
            graph_ms=0.0,
            total_tokens=total_tokens,
        )

    def retrieve_graph_off(
        self,
        query: str,
        top_k: int = 6,
        alpha: float = 0.5,
        token_budget: int = 4000,
    ) -> RetrievalOutput:
        """Argus ablation with HydraDB graph expansion disabled."""
        return self.retrieve_hybrid(
            query=query,
            top_k=top_k,
            alpha=alpha,
            token_budget=token_budget,
        )

    def retrieve_same_budget(
        self,
        query: str,
        top_k: int = 6,
        alpha: float = 0.5,
        extra_count: int = 4,
        token_budget: int = 4000,
    ) -> RetrievalOutput:
        """Non-graph control: adjacent clauses (in any section), then next-ranked ones."""
        t0 = time.perf_counter()
        order, combined = self._hybrid_rank(query, alpha=alpha)
        seed_indices = [int(i) for i in order[:top_k]]
        seen = set(seed_indices)

        candidates: list[RetrievedPassage] = [
            RetrievedPassage(
                source_id=self.clauses[i].source_id,
                section_num=self.clauses[i].section_num,
                text=self.clauses[i].text,
                score=float(combined[i]),
                origin="hybrid",
            )
            for i in seed_indices
        ]

        # Fill up to extra_count slots using adjacent clause neighbors first, then next-ranked.
        extra_indices: list[int] = []
        for idx in seed_indices:
            for delta in (1, -1):
                nb = idx + delta
                if 0 <= nb < len(self.clauses) and nb not in seen:
                    seen.add(nb)
                    extra_indices.append(nb)
                    if len(extra_indices) >= extra_count:
                        break
            if len(extra_indices) >= extra_count:
                break

        if len(extra_indices) < extra_count:
            for idx in order[top_k:]:
                idx_int = int(idx)
                if idx_int not in seen:
                    seen.add(idx_int)
                    extra_indices.append(idx_int)
                    if len(extra_indices) >= extra_count:
                        break

        for idx in extra_indices:
            candidates.append(
                RetrievedPassage(
                    source_id=self.clauses[idx].source_id,
                    section_num=self.clauses[idx].section_num,
                    text=self.clauses[idx].text,
                    score=float(combined[idx]),
                    origin="neighbor",
                )
            )

        packed, total_tokens = pack_to_budget(candidates, token_budget=token_budget)
        retrieval_ms = (time.perf_counter() - t0) * 1000.0
        return RetrievalOutput(
            passages=packed,
            retrieval_ms=retrieval_ms,
            graph_ms=0.0,
            total_tokens=total_tokens,
        )

    def retrieve_ours(
        self,
        query: str,
        graph: ArgusGraph,
        top_k: int = 6,
        alpha: float = 0.5,
        hops: int = 1,
        passages_per_hop: int = 4,
        token_budget: int = 4000,
        only_in_force: bool = False,
    ) -> RetrievalOutput:
        """Argus retrieval: hybrid seeds + anchored HydraDB graph expansion."""
        t0 = time.perf_counter()
        order, combined = self._hybrid_rank(query, alpha=alpha)
        seed_indices = [int(i) for i in order[:top_k]]
        seed_sids = [self.clauses[i].source_id for i in seed_indices]
        retrieval_ms = (time.perf_counter() - t0) * 1000.0

        def _candidate_score(sid: str) -> float:
            idx = self.idx_by_sid.get(sid)
            return float(combined[idx]) if idx is not None else 0.0

        max_hub_degree = max(25, int(0.08 * len(self.clauses)))
        expansion = graph.expand_seeds(
            seed_source_ids=seed_sids,
            hops=hops,
            passages_per_hop=passages_per_hop,
            term_degrees=self.term_degrees,
            max_hub_degree=max_hub_degree,
            candidate_scorer=_candidate_score,
            **({"allowed_source_ids": set(self.clause_by_sid)} if only_in_force else {}),
        )

        path_by_target: dict[str, GraphPath] = {
            p.target_source_id: p for p in expansion.paths
        }

        candidates: list[RetrievedPassage] = [
            RetrievedPassage(
                source_id=self.clauses[i].source_id,
                section_num=self.clauses[i].section_num,
                text=self.clauses[i].text,
                score=float(combined[i]),
                origin="hybrid",
            )
            for i in seed_indices
        ]
        for target_sid in expansion.expanded_source_ids:
            clause = self.clause_by_sid.get(target_sid)
            if clause is None:
                continue
            gp = path_by_target.get(target_sid)
            candidates.append(
                RetrievedPassage(
                    source_id=clause.source_id,
                    section_num=clause.section_num,
                    text=clause.text,
                    score=0.0,
                    origin="graph",
                    path=gp.label if gp else None,
                )
            )

        packed, total_tokens = pack_to_budget(candidates, token_budget=token_budget)
        return RetrievalOutput(
            passages=packed,
            retrieval_ms=retrieval_ms,
            graph_ms=expansion.elapsed_ms,
            total_tokens=total_tokens,
        )
