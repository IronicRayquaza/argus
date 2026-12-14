"""SelfGraph ontology for contracts. SelfGraph validates every Argus write against it."""

from __future__ import annotations

from selfgraph import Schema

# IN_FORCE carries the temporal model: a Section points at exactly one SectionVersion at a time.
# With contradiction="supersede", inserting a newer version retires the older one but keeps its
# validity window, so any past date can still be read with `as_of`.
CONTRACT_SCHEMA = Schema.model_validate(
    {
        "entities": [
            {"name": "Agreement", "synonyms": ["contract", "nda"]},
            {"name": "Section", "synonyms": ["provision", "article"]},
            {"name": "SectionVersion", "description": "Text of a section over one validity window"},
            {"name": "Clause", "description": "A citable passage"},
            {"name": "DefinedTerm", "synonyms": ["definition"]},
            {"name": "Amendment", "synonyms": ["addendum", "side letter"]},
        ],
        "relations": [
            {"type": "HAS_SECTION", "from": {"types": ["Agreement"]}, "to": {"types": ["Section"]}},
            {"type": "CONTAINS", "from": {"types": ["Section"]}, "to": {"types": ["Clause"]}},
            {"type": "DEFINES", "from": {"types": ["Clause"]}, "to": {"types": ["DefinedTerm"]}},
            {"type": "USES_TERM", "from": {"types": ["Clause"]}, "to": {"types": ["DefinedTerm"]}},
            {"type": "REFERS_TO", "from": {"types": ["Clause"]}, "to": {"types": ["Section"]}},
            {
                "type": "IN_FORCE",
                "from": {"types": ["Section"], "max_count": 1},
                "to": {"types": ["SectionVersion"]},
            },
            {"type": "AMENDS", "from": {"types": ["Amendment"]}, "to": {"types": ["Section"]}},
        ],
    }
)
