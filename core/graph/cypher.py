"""All HydraDB OpenCypher queries for Argus graph ingest, traversal, and inspection."""

# Count Entity nodes in a namespace (full label scan; avoid on large multi-agreement DBs).
CYPHER_COUNT_ENTITIES = (
    "MATCH (n:Entity) WHERE NOT n.ns <> $ns RETURN count(*) AS cnt"
)

# Indexed O(1) lookup for a single Agreement entity by surrogate integer id.
CYPHER_HAS_ENTITY = (
    "MATCH (n:Entity {id: $iid}) WHERE NOT n.ns <> $ns RETURN n.sid AS sid LIMIT 1"
)

# 1-hop: Seed Clause -> DefinedTerm via USES_TERM (seeking on indexed integer id).
CYPHER_CLAUSE_USES_TERM = (
    "MATCH (c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE c.id IN $seed_iids AND NOT c.ns <> $ns "
    "AND r.etype = 'USES_TERM' AND r.is_current = true "
    "RETURN c.id AS src_iid, c.sid AS src_sid, c.name AS src_name, "
    "t.id AS term_iid, t.sid AS term_sid, t.name AS term_name"
)

# 1-hop: Defining Clause -> DefinedTerm via DEFINES (seeking on indexed integer id).
CYPHER_TERM_DEFINED_BY = (
    "MATCH (def_c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE t.id IN $term_iids AND NOT t.ns <> $ns "
    "AND r.etype = 'DEFINES' AND r.is_current = true "
    "RETURN def_c.id AS def_iid, def_c.sid AS def_sid, def_c.name AS def_name, "
    "t.id AS term_iid, t.sid AS term_sid, t.name AS term_name"
)

# 1-hop: Seed Clause -> Target Section via REFERS_TO (seeking on indexed integer id).
CYPHER_CLAUSE_REFERS_TO = (
    "MATCH (c:Entity)-[r:RELATES]->(s:Entity) "
    "WHERE c.id IN $seed_iids AND NOT c.ns <> $ns "
    "AND r.etype = 'REFERS_TO' AND r.is_current = true "
    "RETURN c.id AS src_iid, c.sid AS src_sid, c.name AS src_name, "
    "s.id AS sec_iid, s.sid AS sec_sid, s.name AS sec_name"
)

# 1-hop: Section -> Contained Clause via CONTAINS (seeking on indexed integer id).
CYPHER_SECTION_CONTAINS = (
    "MATCH (s:Entity)-[r:RELATES]->(c:Entity) "
    "WHERE s.id IN $sec_iids AND NOT s.ns <> $ns "
    "AND r.etype = 'CONTAINS' AND r.is_current = true "
    "RETURN s.id AS sec_iid, s.sid AS sec_sid, s.name AS sec_name, "
    "c.id AS clause_iid, c.sid AS clause_sid, c.name AS clause_name"
)

# Definition Explorer: Find every clause using a specific DefinedTerm.
CYPHER_TERM_USAGES = (
    "MATCH (c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE t.id = $term_iid AND NOT t.ns <> $ns "
    "AND r.etype = 'USES_TERM' AND r.is_current = true "
    "RETURN c.sid AS clause_sid, c.name AS clause_name"
)

# Amendment impact: every clause that uses a term whose definition changed (reverse walk).
CYPHER_TERMS_USED_BY = (
    "MATCH (c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE t.id IN $term_iids AND NOT t.ns <> $ns "
    "AND r.etype = 'USES_TERM' AND r.is_current = true "
    "RETURN c.name AS clause_name, t.id AS term_iid, t.name AS term_name"
)

# Amendment impact: every clause that cites a changed section (reverse walk).
CYPHER_SECTION_REFERRERS = (
    "MATCH (c:Entity)-[r:RELATES]->(s:Entity) "
    "WHERE s.id IN $sec_iids AND NOT s.ns <> $ns "
    "AND r.etype = 'REFERS_TO' AND r.is_current = true "
    "RETURN c.name AS clause_name, s.name AS sec_name"
)
