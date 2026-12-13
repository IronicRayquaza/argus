from __future__ import annotations

import hashlib
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from selfgraph import (
    EntityInput,
    Extraction,
    HydraDBStore,
    RelationInput,
    SyncSelfGraph,
    entity_id,
)

from core.parser.models import ParsedAgreement

from .cypher import (
    CYPHER_BULK_CREATE_RELATIONS,
    CYPHER_BULK_MERGE_ENTITIES,
    CYPHER_CLAUSE_REFERS_TO,
    CYPHER_CLAUSE_USES_TERM,
    CYPHER_COUNT_ENTITIES,
    CYPHER_HAS_ENTITY,
    CYPHER_SECTION_CONTAINS,
    CYPHER_TERM_DEFINED_BY,
    CYPHER_TERM_USAGES,
)


@dataclass(slots=True)
class GraphPath:
    """An explainable graph walk path from a retrieved seed clause to an expanded clause."""

    seed_source_id: str
    target_source_id: str
    hop: int
    edge_chain: list[str]
    label: str


@dataclass(slots=True)
class GraphExpansionResult:
    """Result of expanding seed clause source_ids over HydraDB."""

    expanded_source_ids: list[str] = field(default_factory=list)
    paths: list[GraphPath] = field(default_factory=list)
    elapsed_ms: float = 0.0


def _sk(ns: str, sid: str) -> int:
    """Derive SelfGraph's non-negative integer surrogate key for HydraDB indexed seeks."""
    digest = hashlib.blake2b(f"{ns}\x00{sid}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") >> 1


def clause_eid(source_id: str) -> str:
    """Canonical SelfGraph entity ID for a clause source_id."""
    return entity_id("Clause", source_id)


def section_eid(section_id: str) -> str:
    """Canonical SelfGraph entity ID for a section_id."""
    return entity_id("Section", section_id)


def term_eid(term_id: str) -> str:
    """Canonical SelfGraph entity ID for an agreement-scoped defined term_id."""
    return entity_id("DefinedTerm", term_id)


def agreement_eid(agreement_id: str) -> str:
    """Canonical SelfGraph entity ID for an agreement."""
    return entity_id("Agreement", agreement_id)


def build_agreement_extraction(parsed: ParsedAgreement) -> Extraction:
    """Build deterministic SelfGraph entities and relations for a parsed agreement ($0 LLM cost)."""
    entities: list[EntityInput] = []
    relations: list[RelationInput] = []

    ag_id = agreement_eid(parsed.agreement_id)
    entities.append(
        EntityInput(
            id=ag_id,
            type="Agreement",
            name=parsed.agreement_id,
            aliases=[parsed.title] if parsed.title else [],
            properties={"agreement_id": parsed.agreement_id, "title": parsed.title},
        )
    )

    sec_eid_by_num: dict[str, str] = {}
    for sec in parsed.sections:
        s_eid = section_eid(sec.section_id)
        sec_eid_by_num[sec.section_num] = s_eid
        entities.append(
            EntityInput(
                id=s_eid,
                type="Section",
                name=sec.section_id,
                aliases=[f"Section {sec.section_num}", sec.title] if sec.title else [],
                properties={
                    "agreement_id": parsed.agreement_id,
                    "section_num": sec.section_num,
                    "title": sec.title,
                },
            )
        )
        relations.append(
            RelationInput(
                from_entity=ag_id,
                type="HAS_SECTION",
                to_entity=s_eid,
            )
        )

    clause_eid_by_sid: dict[str, str] = {}
    for clause in parsed.clauses:
        c_eid = clause_eid(clause.source_id)
        clause_eid_by_sid[clause.source_id] = c_eid
        entities.append(
            EntityInput(
                id=c_eid,
                type="Clause",
                name=clause.source_id,
                properties={
                    "agreement_id": parsed.agreement_id,
                    "section_num": clause.section_num,
                    "clause_index": clause.clause_index,
                    "source_id": clause.source_id,
                },
            )
        )
        parent_sec_eid = sec_eid_by_num.get(clause.section_num)
        if parent_sec_eid:
            relations.append(
                RelationInput(
                    from_entity=parent_sec_eid,
                    type="CONTAINS",
                    to_entity=c_eid,
                    properties={"order": clause.clause_index},
                )
            )

    term_eid_by_tid: dict[str, str] = {}
    for term in parsed.defined_terms:
        t_eid = term_eid(term.term_id)
        term_eid_by_tid[term.term_id] = t_eid
        aliases = list(dict.fromkeys([term.name, *term.aliases]))
        if term.name in parsed.party_aliases:
            party_full = parsed.party_aliases[term.name]
            if party_full not in aliases:
                aliases.append(party_full)
        entities.append(
            EntityInput(
                id=t_eid,
                type="DefinedTerm",
                name=term.term_id,
                aliases=aliases,
                properties={
                    "agreement_id": parsed.agreement_id,
                    "term_name": term.name,
                    "definition_kind": term.definition_kind,
                },
            )
        )
        def_c_eid = clause_eid_by_sid.get(term.definition_clause_id)
        if def_c_eid:
            relations.append(
                RelationInput(
                    from_entity=def_c_eid,
                    type="DEFINES",
                    to_entity=t_eid,
                    properties={"kind": term.definition_kind},
                )
            )

    seen_edges: set[tuple[str, str, str]] = set()
    for clause in parsed.clauses:
        c_eid = clause_eid_by_sid[clause.source_id]
        for tid in clause.defined_terms_used:
            t_eid = term_eid_by_tid.get(tid)
            if t_eid and (c_eid, "USES_TERM", t_eid) not in seen_edges:
                seen_edges.add((c_eid, "USES_TERM", t_eid))
                relations.append(
                    RelationInput(
                        from_entity=c_eid,
                        type="USES_TERM",
                        to_entity=t_eid,
                    )
                )
        for target_sec in clause.cross_references:
            s_eid = sec_eid_by_num.get(target_sec)
            if s_eid and (c_eid, "REFERS_TO", s_eid) not in seen_edges:
                seen_edges.add((c_eid, "REFERS_TO", s_eid))
                relations.append(
                    RelationInput(
                        from_entity=c_eid,
                        type="REFERS_TO",
                        to_entity=s_eid,
                    )
                )

    return Extraction(entities=entities, relations=relations)


class ArgusGraph:
    """Manages SelfGraph + HydraDB storage and anchored graph-walk expansion."""

    def __init__(
        self,
        uri: str | None = None,
        auth: str | None = None,
        namespace: str = "argus",
    ) -> None:
        self.uri = uri or os.environ.get("ARGUS_HYDRADB_URI", "bolt://127.0.0.1:7687")
        self.auth = auth or os.environ.get("ARGUS_HYDRADB_AUTH", "local-development-token-32-bytes")
        self.namespace = namespace
        self._store = HydraDBStore(self.uri, auth=self.auth)
        self._graph = SyncSelfGraph(self._store, namespace=self.namespace, schema_mode="off")

    def close(self) -> None:
        """Close the underlying HydraDB Bolt connection."""
        self._graph.close()

    def count_entities(self) -> int:
        """Return total Entity count in the configured namespace."""
        res = self._graph.run_cypher(CYPHER_COUNT_ENTITIES, {"ns": self.namespace})
        if not res.rows:
            return 0
        return int(res.rows[0].get("cnt", 0))

    def has_agreement(self, agreement_id: str) -> bool:
        """Check whether an Agreement node exists in O(1) via indexed id seek."""
        iid = _sk(self.namespace, agreement_eid(agreement_id))
        res = self._graph.run_cypher(
            CYPHER_HAS_ENTITY,
            {"iid": iid, "ns": self.namespace},
        )
        return bool(res.rows)

    def ingest_agreement(
        self,
        parsed: ParsedAgreement,
        entity_batch_size: int = 400,
        relation_batch_size: int = 500,
    ) -> dict[str, int]:
        """Ingest via native SelfGraph insert.facts (used for live upload & parity)."""
        extraction = build_agreement_extraction(parsed)
        entities = extraction.entities
        relations = extraction.relations

        for i in range(0, len(entities), entity_batch_size):
            batch_ent = entities[i : i + entity_batch_size]
            self._graph.insert.facts(
                Extraction(entities=batch_ent, relations=[]),
                source_id=f"{parsed.agreement_id}::entities::{i}",
                resolver="exact",
                contradiction="off",
            )

        for i in range(0, len(relations), relation_batch_size):
            batch_rel = relations[i : i + relation_batch_size]
            self._graph.insert.facts(
                Extraction(entities=[], relations=batch_rel),
                source_id=f"{parsed.agreement_id}::relations::{i}",
                resolver="exact",
                contradiction="off",
            )

        return {"entities": len(entities), "relations": len(relations)}

    def ingest_agreement_bulk(
        self,
        parsed: ParsedAgreement,
        batch_size: int = 500,
    ) -> dict[str, int]:
        """High-throughput UNWIND ingest writing SelfGraph's exact :Entity/:RELATES schema."""
        extraction = build_agreement_extraction(parsed)
        ns = self.namespace

        ent_rows = []
        for ent in extraction.entities:
            sid = ent.id or entity_id(ent.type, ent.name)
            ent_rows.append(
                {
                    "id": _sk(ns, sid),
                    "sid": sid,
                    "ns": ns,
                    "label": "Entity",
                    "type": ent.type,
                    "name": ent.name,
                }
            )

        rel_rows = []
        for rel in extraction.relations:
            fa = rel.from_entity
            tb = rel.to_entity
            rel_rows.append(
                {
                    "f": _sk(ns, fa),
                    "t": _sk(ns, tb),
                    "fa": fa,
                    "tb": tb,
                    "id": _sk(ns, f"{fa}|{rel.type}|{tb}"),
                    "ns": ns,
                    "etype": rel.type,
                    "is_current": True,
                }
            )

        for i in range(0, len(ent_rows), batch_size):
            self._graph.run_cypher(
                CYPHER_BULK_MERGE_ENTITIES,
                {"rows": ent_rows[i : i + batch_size]},
            )
        for i in range(0, len(rel_rows), batch_size):
            self._graph.run_cypher(
                CYPHER_BULK_CREATE_RELATIONS,
                {"rows": rel_rows[i : i + batch_size]},
            )

        return {"entities": len(ent_rows), "relations": len(rel_rows)}

    def expand_seeds(
        self,
        seed_source_ids: list[str],
        hops: int = 1,
        passages_per_hop: int = 4,
        term_degrees: dict[str, int] | None = None,
        max_hub_degree: int = 25,
        candidate_scorer: Callable[[str], float] | None = None,
    ) -> GraphExpansionResult:
        """Run anchored indexed-ID Cypher expansion with anti-hub & balanced ranking."""
        if not seed_source_ids or hops <= 0 or passages_per_hop <= 0:
            return GraphExpansionResult()

        t0 = time.perf_counter()
        seen_clauses: set[str] = set(seed_source_ids)
        frontier: list[str] = list(dict.fromkeys(seed_source_ids))
        expanded_ids: list[str] = []
        paths: list[GraphPath] = []
        ns = self.namespace

        for hop_idx in range(1, hops + 1):
            if not frontier:
                break
            frontier_iids = [_sk(ns, clause_eid(sid)) for sid in frontier]
            seed_rank_map = {sid: idx for idx, sid in enumerate(frontier)}

            # 1) Clause -[:USES_TERM]-> DefinedTerm <-[:DEFINES]- DefiningClause
            uses_rows = self._graph.run_cypher(
                CYPHER_CLAUSE_USES_TERM,
                {"seed_iids": frontier_iids, "ns": ns},
            ).rows

            term_to_seed: dict[int, tuple[str, str, int]] = {}
            term_iids: list[int] = []
            for row in uses_rows:
                t_name = str(row["term_name"])
                if term_degrees is not None and term_degrees.get(t_name, 0) > max_hub_degree:
                    continue
                t_iid = int(row["term_iid"])
                src_name = str(row["src_name"])
                s_rank = seed_rank_map.get(src_name, len(frontier))
                prev = term_to_seed.get(t_iid)
                if prev is None or s_rank < prev[2]:
                    term_to_seed[t_iid] = (src_name, t_name, s_rank)
                    if prev is None:
                        term_iids.append(t_iid)

            def_candidates: list[tuple[float, str, GraphPath]] = []
            if term_iids:
                def_rows = self._graph.run_cypher(
                    CYPHER_TERM_DEFINED_BY,
                    {"term_iids": term_iids, "ns": ns},
                ).rows
                best_def_by_target: dict[str, tuple[float, GraphPath]] = {}
                for row in def_rows:
                    target_sid = str(row["def_name"])
                    if target_sid in seen_clauses:
                        continue
                    seed_sid, term_name, s_rank = term_to_seed[int(row["term_iid"])]
                    deg = term_degrees.get(term_name, 1) if term_degrees is not None else 1
                    rel = candidate_scorer(target_sid) if candidate_scorer is not None else 0.0
                    score = rel + 0.5 / math.log2(2.0 + max(deg, 1)) - 0.03 * s_rank
                    display_term = term_name.split("::term:")[-1].replace("_", " ")
                    path = GraphPath(
                        seed_source_id=seed_sid,
                        target_source_id=target_sid,
                        hop=hop_idx,
                        edge_chain=["USES_TERM", "DEFINES"],
                        label=f"{seed_sid} -> USES_TERM({display_term}) -> {target_sid}",
                    )
                    existing = best_def_by_target.get(target_sid)
                    if existing is None or score > existing[0]:
                        best_def_by_target[target_sid] = (score, path)

                def_candidates = [
                    (sc, tid, gp) for tid, (sc, gp) in best_def_by_target.items()
                ]
                def_candidates.sort(key=lambda item: (-item[0], item[1]))

            # 2) Clause -[:REFERS_TO]-> Section -[:CONTAINS]-> Clause
            ref_rows = self._graph.run_cypher(
                CYPHER_CLAUSE_REFERS_TO,
                {"seed_iids": frontier_iids, "ns": ns},
            ).rows
            sec_to_seed: dict[int, tuple[str, str, int]] = {}
            sec_iids: list[int] = []
            for row in ref_rows:
                s_iid = int(row["sec_iid"])
                src_name = str(row["src_name"])
                s_rank = seed_rank_map.get(src_name, len(frontier))
                prev = sec_to_seed.get(s_iid)
                if prev is None or s_rank < prev[2]:
                    sec_to_seed[s_iid] = (src_name, str(row["sec_name"]), s_rank)
                    if prev is None:
                        sec_iids.append(s_iid)

            ref_candidates: list[tuple[float, str, GraphPath]] = []
            if sec_iids:
                cont_rows = self._graph.run_cypher(
                    CYPHER_SECTION_CONTAINS,
                    {"sec_iids": sec_iids, "ns": ns},
                ).rows
                best_clause_by_sec: dict[int, tuple[float, str, str]] = {}
                for row in cont_rows:
                    s_iid = int(row["sec_iid"])
                    target_sid = str(row["clause_name"])
                    if target_sid in seen_clauses:
                        continue
                    rel = candidate_scorer(target_sid) if candidate_scorer is not None else 0.0
                    prev_sec = best_clause_by_sec.get(s_iid)
                    if prev_sec is None or (rel, target_sid < prev_sec[1]) > (
                        prev_sec[0],
                        False,
                    ):
                        best_clause_by_sec[s_iid] = (rel, target_sid, target_sid)

                best_ref_by_target: dict[str, tuple[float, GraphPath]] = {}
                for s_iid, (rel, target_sid, _) in best_clause_by_sec.items():
                    seed_sid, sec_name, s_rank = sec_to_seed[s_iid]
                    score = rel + 0.25 - 0.03 * s_rank
                    sec_label = sec_name.split("::sec:")[-1]
                    path = GraphPath(
                        seed_source_id=seed_sid,
                        target_source_id=target_sid,
                        hop=hop_idx,
                        edge_chain=["REFERS_TO", "CONTAINS"],
                        label=f"{seed_sid} -> REFERS_TO(Sec {sec_label}) -> {target_sid}",
                    )
                    existing = best_ref_by_target.get(target_sid)
                    if existing is None or score > existing[0]:
                        best_ref_by_target[target_sid] = (score, path)

                ref_candidates = [
                    (sc, tid, gp) for tid, (sc, gp) in best_ref_by_target.items()
                ]
                ref_candidates.sort(key=lambda item: (-item[0], item[1]))

            # 3) Balanced allocation between definitions and cross-references
            ref_quota = max(1, passages_per_hop // 2) if passages_per_hop >= 2 else 0
            def_quota = passages_per_hop - ref_quota

            selected: list[tuple[float, str, GraphPath]] = []
            used_targets: set[str] = set()
            leftover_def: list[tuple[float, str, GraphPath]] = []
            leftover_ref: list[tuple[float, str, GraphPath]] = []

            for item in def_candidates:
                if len(selected) < def_quota and item[1] not in used_targets:
                    selected.append(item)
                    used_targets.add(item[1])
                else:
                    leftover_def.append(item)

            ref_taken = 0
            for item in ref_candidates:
                if ref_taken < ref_quota and item[1] not in used_targets:
                    selected.append(item)
                    used_targets.add(item[1])
                    ref_taken += 1
                else:
                    leftover_ref.append(item)

            if len(selected) < passages_per_hop:
                spill = sorted(
                    [*leftover_def, *leftover_ref],
                    key=lambda item: (-item[0], item[1]),
                )
                for item in spill:
                    if len(selected) >= passages_per_hop:
                        break
                    if item[1] not in used_targets:
                        selected.append(item)
                        used_targets.add(item[1])

            added_this_hop: list[str] = []
            for _, target_sid, gp in selected:
                seen_clauses.add(target_sid)
                added_this_hop.append(target_sid)
                expanded_ids.append(target_sid)
                paths.append(gp)

            frontier = added_this_hop

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return GraphExpansionResult(
            expanded_source_ids=expanded_ids,
            paths=paths,
            elapsed_ms=elapsed_ms,
        )

    def get_term_usages(self, term_id: str) -> list[str]:
        """Return clause source_ids that use the given agreement-scoped defined term_id."""
        res = self._graph.run_cypher(
            CYPHER_TERM_USAGES,
            {"term_iid": _sk(self.namespace, term_eid(term_id)), "ns": self.namespace},
        )
        return sorted({str(r["clause_name"]) for r in res.rows if r.get("clause_name")})
