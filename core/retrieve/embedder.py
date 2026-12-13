from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

import numpy as np

from core.parser.models import ParsedAgreement


class EmbedderProtocol(Protocol):
    """Minimal embedding interface shared by LocalEmbedder and unit-test stubs."""

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        """Encode passage texts into L2-normalized float32 vectors of shape (N, D)."""
        ...

    def embed_query(self, query: str) -> np.ndarray:
        """Encode a single query into an L2-normalized float32 vector of shape (D,)."""
        ...


def _l2_normalize(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr, dtype=np.float32)
    if arr.ndim == 1:
        norm = float(np.linalg.norm(arr))
        return arr / norm if norm > 1e-12 else arr
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms > 1e-12, norms, 1.0)
    return (arr / norms).astype(np.float32)


class LocalEmbedder:
    """CPU ONNX local embedder backed by fastembed (no PyTorch dependency)."""

    def __init__(self, model_name: str = "minishlab/potion-base-8M") -> None:
        self.model_name = model_name
        self._model = None

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        """Encode passages in batches into L2-normalized float32 embeddings."""
        if not texts:
            return np.zeros((0, 256), dtype=np.float32)
        model = self._get_model()
        vecs = np.vstack([np.asarray(v, dtype=np.float32) for v in model.embed(list(texts))])
        return _l2_normalize(vecs)

    def embed_query(self, query: str) -> np.ndarray:
        """Encode a single query into an L2-normalized float32 vector."""
        model = self._get_model()
        if hasattr(model, "query_embed"):
            vec = next(iter(model.query_embed([query])))
        else:
            vec = next(iter(model.embed([query])))
        return _l2_normalize(np.asarray(vec, dtype=np.float32))


def _model_slug(embedder: EmbedderProtocol) -> str:
    name = getattr(embedder, "model_name", "custom")
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(name)).strip("_") or "model"


def embed_agreement_clauses(
    parsed: ParsedAgreement,
    embedder: EmbedderProtocol,
    cache_dir: Path | None = None,
) -> np.ndarray:
    """Embed all clauses of an agreement, caching by model slug + agreement_id."""
    cache_path: Path | None = None
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        slug = _model_slug(embedder)
        cache_path = cache_dir / f"{slug}__{parsed.agreement_id}.npy"
        if cache_path.exists():
            cached = np.load(cache_path)
            if cached.shape[0] == len(parsed.clauses):
                return cached.astype(np.float32)

    texts = [c.text for c in parsed.clauses]
    matrix = embedder.embed_passages(texts)
    if cache_path is not None:
        np.save(cache_path, matrix)
    return matrix
