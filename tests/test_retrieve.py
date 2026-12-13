import numpy as np

from core.graph.store import GraphExpansionResult, GraphPath
from core.parser import parse_agreement
from core.retrieve import AgreementIndex

SAMPLE_DOC = """AGREEMENT AND PLAN OF MERGER

Section 1.1. Definitions.
"Superior Proposal" means a written Acquisition Proposal for at least 80% of Company assets on terms more favorable financially.

Section 2.1. Closing Conditions.
Closing is conditioned upon compliance with Section 5.3 and regulatory clearance.

Section 5.3. No Solicitation.
The Company shall not solicit competing bids, except in response to an unsolicited Superior Proposal.

Section 8.1. Termination Fee.
The Company shall pay Parent a termination fee of $50 million upon accepting a Superior Proposal.
"""


class _StubEmbedder:
    """Fast deterministic bag-of-words projection embedder for unit tests."""

    _vocab = [
        "superior",
        "proposal",
        "solicitation",
        "solicit",
        "closing",
        "conditions",
        "termination",
        "fee",
        "written",
        "favorable",
    ]

    def _encode(self, text: str) -> np.ndarray:
        lower = text.lower()
        vec = np.array([float(lower.count(w)) for w in self._vocab], dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 1e-12 else vec

    def embed_passages(self, texts):
        return np.vstack([self._encode(t) for t in texts])

    def embed_query(self, query: str) -> np.ndarray:
        return self._encode(query)


class _StubGraph:
    def expand_seeds(self, seed_source_ids, hops=1, passages_per_hop=4, **_kwargs):
        target = "ret_0::sec:1.1::c0"
        return GraphExpansionResult(
            expanded_source_ids=[target],
            paths=[
                GraphPath(
                    seed_source_id=seed_source_ids[0],
                    target_source_id=target,
                    hop=1,
                    edge_chain=["USES_TERM", "DEFINES"],
                    label=f"{seed_source_ids[0]} -> USES_TERM(superior proposal) -> {target}",
                )
            ],
            elapsed_ms=1.5,
        )


def test_vector_hybrid_and_same_budget_retrieval():
    parsed = parse_agreement(SAMPLE_DOC, agreement_id="ret_0")
    index = AgreementIndex(parsed, embedder=_StubEmbedder())

    vec = index.retrieve_vector("termination fee", top_k=2)
    assert len(vec.passages) == 2
    assert vec.passages[0].origin == "vector"

    hyb = index.retrieve_hybrid("no solicitation", top_k=1, alpha=0.5)
    assert len(hyb.passages) == 1
    assert hyb.passages[0].section_num == "5.3"

    sb = index.retrieve_same_budget("no solicitation", top_k=1, alpha=0.5, extra_count=2)
    assert len(sb.passages) == 3
    assert any(p.origin == "neighbor" for p in sb.passages)


def test_token_budget_enforced_and_ours_includes_graph_paths():
    parsed = parse_agreement(SAMPLE_DOC, agreement_id="ret_0")
    index = AgreementIndex(parsed, embedder=_StubEmbedder())

    ours = index.retrieve_ours(
        "no solicitation",
        graph=_StubGraph(),
        top_k=1,
        alpha=0.5,
        hops=1,
        passages_per_hop=2,
        token_budget=4000,
    )
    assert any(p.origin == "graph" and p.section_num == "1.1" for p in ours.passages)
    assert any(p.path is not None and "USES_TERM" in p.path for p in ours.passages)
    assert ours.total_tokens <= 4000

    # Tight budget caps packed passages
    tight = index.retrieve_same_budget("termination", top_k=3, extra_count=2, token_budget=60)
    assert tight.total_tokens <= 60
