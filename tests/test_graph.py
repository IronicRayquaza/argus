import socket

import pytest

from core.graph import ArgusGraph, build_agreement_extraction
from core.parser import parse_agreement

SAMPLE_FOR_GRAPH = """AGREEMENT AND PLAN OF MERGER

This AGREEMENT AND PLAN OF MERGER is entered into by and among Alpha Corp., a Delaware corporation ("Parent"), and Beta Inc., a Delaware corporation (the "Company").

Section 1.1. Definitions.
"Superior Proposal" means any bona fide written offer to acquire 100% of the Company on terms more favorable to stockholders.

Section 2.1. Conditions.
Parent obligations are subject to satisfaction of the covenants set forth in Section 5.3.

Section 5.3. No Solicitation.
The Company shall not solicit competing bids, except in response to a Superior Proposal.
"""


def _hydradb_reachable(host: str = "127.0.0.1", port: int = 7687) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1.0):
            return True
    except OSError:
        return False


def test_build_agreement_extraction_structure():
    parsed = parse_agreement(SAMPLE_FOR_GRAPH, agreement_id="graph_unit_0")
    extraction = build_agreement_extraction(parsed)
    entity_types = {e.type for e in extraction.entities}
    rel_types = {r.type for r in extraction.relations}
    assert {"Agreement", "Section", "Clause", "DefinedTerm"}.issubset(entity_types)
    assert {"HAS_SECTION", "CONTAINS", "DEFINES", "USES_TERM", "REFERS_TO"}.issubset(rel_types)

    # Verify Beta Inc. party alias is attached to Company DefinedTerm
    company_terms = [
        e for e in extraction.entities if e.type == "DefinedTerm" and "Company" in e.aliases
    ]
    assert company_terms
    assert "Beta Inc." in company_terms[0].aliases


@pytest.mark.skipif(
    not _hydradb_reachable(),
    reason="Local HydraDB node not running on 127.0.0.1:7687",
)
def test_hydradb_ingest_and_expand_seeds():
    parsed = parse_agreement(SAMPLE_FOR_GRAPH, agreement_id="graph_live_0")
    graph = ArgusGraph(namespace="argus-test-graph")
    try:
        stats = graph.ingest_agreement(parsed)
        assert stats["entities"] > 0
        assert stats["relations"] > 0
        assert graph.has_agreement("graph_live_0")

        # Seed: Section 5.3 clause uses "Superior Proposal" -> expands to Section 1.1 definition clause
        sec53_clause = next(c for c in parsed.clauses if c.section_num == "5.3")
        sec11_clause = next(
            c for c in parsed.clauses if c.section_num == "1.1" and "Superior Proposal" in c.text
        )
        res = graph.expand_seeds([sec53_clause.source_id], hops=1, passages_per_hop=4)
        assert sec11_clause.source_id in res.expanded_source_ids
        assert any("USES_TERM" in p.edge_chain for p in res.paths)

        # Seed: Section 2.1 refers to Section 5.3 -> expands to Section 5.3 clause
        sec21_clause = next(c for c in parsed.clauses if c.section_num == "2.1")
        res_ref = graph.expand_seeds([sec21_clause.source_id], hops=1, passages_per_hop=4)
        assert sec53_clause.source_id in res_ref.expanded_source_ids
        assert any("REFERS_TO" in p.edge_chain for p in res_ref.paths)

        # Verify hub skipping filters high-degree terms while keeping low-degree terms
        sup_term_id = next(t.term_id for t in parsed.defined_terms if t.name == "Superior Proposal")
        co_term_id = next(t.term_id for t in parsed.defined_terms if t.name == "Company")
        res_antihub = graph.expand_seeds(
            [sec53_clause.source_id],
            hops=1,
            passages_per_hop=4,
            term_degrees={sup_term_id: 2, co_term_id: 400},
            max_hub_degree=25,
        )
        assert sec11_clause.source_id in res_antihub.expanded_source_ids
        assert not any("USES_TERM(company)" in p.label for p in res_antihub.paths)
    finally:
        graph.close()


@pytest.mark.skipif(
    not _hydradb_reachable(),
    reason="Local HydraDB node not running on 127.0.0.1:7687",
)
def test_selfgraph_schema_evidence_and_cleanup():
    from selfgraph import Extraction, RelationInput, entity_id

    from core.graph.store import clause_eid

    parsed = parse_agreement(SAMPLE_FOR_GRAPH, agreement_id="graph_schema_0")
    graph = ArgusGraph(namespace="argus-test-schema")
    try:
        graph.ingest_agreement(parsed)
        sg = graph._graph
        clause = next(c for c in parsed.clauses if c.section_num == "5.3")
        uses = sg.relations.list(from_entity=clause_eid(clause.source_id), type="USES_TERM")
        assert uses.items
        quotes = [e.quote for e in sg.relations.evidence(uses.items[0].id).items]
        assert any(q and q in clause.text for q in quotes)

        # The ontology is enforced: a term cannot contain a clause.
        term = entity_id("DefinedTerm", parsed.defined_terms[0].term_id)
        bad = RelationInput(
            from_entity=term, type="CONTAINS", to_entity=clause_eid(clause.source_id)
        )
        with pytest.raises(Exception, match="(?i)schema|CONTAINS|type"):
            sg.insert.facts(Extraction(relations=[bad]), source_id="bad")

        graph.delete_agreement([parsed], None)
        assert not graph.has_agreement("graph_schema_0")
    finally:
        graph.close()
