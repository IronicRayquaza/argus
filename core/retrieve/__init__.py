"""Dense ONNX embeddings, BM25, hybrid, and graph-expanded retrieval."""

from .embedder import EmbedderProtocol, LocalEmbedder, embed_agreement_clauses
from .retriever import (
    AgreementIndex,
    RetrievalOutput,
    RetrievedPassage,
    count_tokens,
    pack_to_budget,
)

__all__ = [
    "AgreementIndex",
    "EmbedderProtocol",
    "LocalEmbedder",
    "RetrievalOutput",
    "RetrievedPassage",
    "count_tokens",
    "embed_agreement_clauses",
    "pack_to_budget",
]
