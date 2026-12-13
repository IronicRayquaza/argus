from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(slots=True)
class DefinedTerm:
    """A defined term extracted from a merger agreement."""

    term_id: str
    name: str
    normalized_name: str
    definition_clause_id: str
    definition_text: str
    definition_kind: str  # "explicit_means" | "section_pointer" | "inline_parenthetical"
    aliases: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CrossReference:
    """A cross-reference from one clause to another section or article."""

    source_clause_id: str
    target_section_num: str
    raw_text: str


@dataclass(slots=True)
class Clause:
    """An individual clause passage inside a section with a deterministic source_id."""

    source_id: str
    agreement_id: str
    section_num: str
    clause_index: int
    text: str
    char_start: int
    char_end: int
    defined_terms_used: list[str] = field(default_factory=list)
    cross_references: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Section:
    """A structural section (or preamble) of a merger agreement."""

    section_id: str
    agreement_id: str
    article_num: str | None
    section_num: str
    title: str
    text: str
    char_start: int
    char_end: int
    clause_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ParsedAgreement:
    """Complete structured parse of a merger agreement."""

    agreement_id: str
    title: str
    sections: list[Section] = field(default_factory=list)
    clauses: list[Clause] = field(default_factory=list)
    defined_terms: list[DefinedTerm] = field(default_factory=list)
    cross_references: list[CrossReference] = field(default_factory=list)
    party_aliases: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the parsed agreement to a JSON-compatible dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ParsedAgreement:
        """Deserialize a parsed agreement from a dictionary."""
        return cls(
            agreement_id=data["agreement_id"],
            title=data["title"],
            sections=[Section(**s) for s in data.get("sections", [])],
            clauses=[Clause(**c) for c in data.get("clauses", [])],
            defined_terms=[DefinedTerm(**t) for t in data.get("defined_terms", [])],
            cross_references=[CrossReference(**r) for r in data.get("cross_references", [])],
            party_aliases=dict(data.get("party_aliases", {})),
        )
