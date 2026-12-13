"""Generic merger agreement parser extracting sections, clauses, defined terms, and cross-references."""

from .agreement_parser import parse_agreement
from .models import Clause, CrossReference, DefinedTerm, ParsedAgreement, Section

__all__ = [
    "Clause",
    "CrossReference",
    "DefinedTerm",
    "ParsedAgreement",
    "Section",
    "parse_agreement",
]
