"""All HydraDB OpenCypher queries for Argus graph traversal and inspection."""

# Count Entity nodes in a namespace.
CYPHER_COUNT_ENTITIES = (
    "MATCH (n:Entity) WHERE NOT n.ns <> $ns RETURN count(*) AS cnt"
)

# 1-hop: Seed Clause -> DefinedTerm via USES_TERM.
CYPHER_CLAUSE_USES_TERM = (
    "MATCH (c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE c.sid IN $seed_sids AND NOT c.ns <> $ns "
    "AND r.etype = 'USES_TERM' AND r.is_current = true "
    "RETURN c.sid AS src_sid, c.name AS src_name, t.sid AS term_sid, t.name AS term_name"
)

# 1-hop: Defining Clause -> DefinedTerm via DEFINES.
CYPHER_TERM_DEFINED_BY = (
    "MATCH (def_c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE t.sid IN $term_sids AND NOT t.ns <> $ns "
    "AND r.etype = 'DEFINES' AND r.is_current = true "
    "RETURN def_c.sid AS def_sid, def_c.name AS def_name, t.sid AS term_sid, t.name AS term_name"
)

# 1-hop: Seed Clause -> Target Section via REFERS_TO.
CYPHER_CLAUSE_REFERS_TO = (
    "MATCH (c:Entity)-[r:RELATES]->(s:Entity) "
    "WHERE c.sid IN $seed_sids AND NOT c.ns <> $ns "
    "AND r.etype = 'REFERS_TO' AND r.is_current = true "
    "RETURN c.sid AS src_sid, c.name AS src_name, s.sid AS sec_sid, s.name AS sec_name"
)

# 1-hop: Section -> Contained Clause via CONTAINS.
CYPHER_SECTION_CONTAINS = (
    "MATCH (s:Entity)-[r:RELATES]->(c:Entity) "
    "WHERE s.sid IN $sec_sids AND NOT s.ns <> $ns "
    "AND r.etype = 'CONTAINS' AND r.is_current = true "
    "RETURN s.sid AS sec_sid, s.name AS sec_name, c.sid AS clause_sid, c.name AS clause_name"
)

# Definition Explorer: Find every clause using a specific DefinedTerm.
CYPHER_TERM_USAGES = (
    "MATCH (c:Entity)-[r:RELATES]->(t:Entity) "
    "WHERE t.sid = $term_sid AND NOT t.ns <> $ns "
    "AND r.etype = 'USES_TERM' AND r.is_current = true "
    "RETURN c.sid AS clause_sid, c.name AS clause_name"
)
