"""Versioned agreements: apply amendments and rebuild the contract as it stood on any date.

SelfGraph decides which version of each section is in force. This module only holds version text
and turns a set of in-force version ids back into a searchable agreement.
"""

from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date

from core.parser.agreement_parser import (
    _extract_defined_terms,
    _link_usages_and_cross_refs,
    _split_section_clauses,
)
from core.parser.amendment_parser import AmendmentOp, ParsedAmendment
from core.parser.models import ParsedAgreement, Section

UNKNOWN_START = date(1900, 1, 1)


@dataclass(slots=True)
class SectionVersion:
    """Text of one section over one validity window."""

    version_id: str
    section_id: str
    section_num: str
    number: int
    title: str
    text: str
    effective: date
    source: str  # "original" or an amendment id
    deleted: bool = False


@dataclass(slots=True)
class AppliedAmendment:
    """An amendment after it was applied, including what could not be applied."""

    amendment_id: str
    title: str
    effective: date
    text: str
    changes: list[dict[str, object]] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    impact: list[dict[str, object]] = field(default_factory=list)


def _order_key(section_num: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", section_num)) or (0,)


def _flexible(text: str) -> re.Pattern[str]:
    words = re.split(r"\s+", text.strip())
    return re.compile(r"\s+".join(re.escape(w) for w in words), re.IGNORECASE)


# Clause text has no line breaks, so definitions are separated by their own wording.
_DEFINITION_START_RE = re.compile(
    r'(?=(?:\([a-z0-9]{1,3}\)\s*)?"[^"]{1,80}"\s+(?:means?\b|shall\s+mean|has\s+the\s+meaning))'
)


def definition_paragraphs(parsed: ParsedAgreement) -> dict[str, str]:
    """Map each term id to the paragraph that defines it, not the whole section around it."""
    clauses = {c.source_id: c.text for c in parsed.clauses}
    out: dict[str, str] = {}
    for term in parsed.defined_terms:
        text = clauses.get(term.definition_clause_id, term.definition_text)
        paragraphs = _DEFINITION_START_RE.split(text)
        quoted = f'"{term.name}"'
        home = next((x for x in paragraphs if quoted.lower() in x.lower()), text)
        out[term.term_id] = " ".join(home.split())
    return out


class VersionedAgreement:
    """All versions of every section in one agreement."""

    def __init__(self, base: ParsedAgreement, start: date | None) -> None:
        self.base = base
        self.start = start or UNKNOWN_START
        self.start_known = start is not None
        self.versions: dict[str, SectionVersion] = {}
        self.by_section: dict[str, list[str]] = {}
        self.order: list[str] = []
        self.amendments: list[AppliedAmendment] = []
        for sec in base.sections:
            self._add(sec.section_id, sec.section_num, sec.title, sec.text, self.start, "original")
            self.order.append(sec.section_id)

    def _add(
        self,
        section_id: str,
        section_num: str,
        title: str,
        text: str,
        effective: date,
        source: str,
        *,
        deleted: bool = False,
    ) -> SectionVersion:
        number = len(self.by_section.get(section_id, [])) + 1
        version = SectionVersion(
            version_id=f"{section_id} version {number}",
            section_id=section_id,
            section_num=section_num,
            number=number,
            title=title,
            text=text,
            effective=effective,
            source=source,
            deleted=deleted,
        )
        self.versions[version.version_id] = version
        self.by_section.setdefault(section_id, []).append(version.version_id)
        return version

    def original_versions(self) -> list[SectionVersion]:
        """Return the versions created from the signed agreement."""
        return [v for v in self.versions.values() if v.source == "original"]

    def apply(
        self, parsed: ParsedAmendment, *, amendment_id: str, title: str, text: str, effective: date
    ) -> tuple[AppliedAmendment, list[SectionVersion]]:
        """Apply an amendment all-or-nothing on ordering errors; collect unmatched instructions."""
        if effective < self.start:
            raise ValueError(
                f"The amendment takes effect on {effective}, before the agreement began on "
                f"{self.start}."
            )
        latest: dict[str, SectionVersion] = {
            sid: self.versions[vids[-1]] for sid, vids in self.by_section.items()
        }
        for op in parsed.ops:
            current = latest.get(self._section_id(op.section_num))
            if current is not None and current.source != "original" and (
                effective < current.effective
            ):
                raise ValueError(
                    f"Section {op.section_num} already has a later change effective "
                    f"{current.effective}. Add amendments in date order."
                )

        applied = AppliedAmendment(
            amendment_id, title, effective, text, unresolved=list(parsed.unresolved)
        )
        created: list[SectionVersion] = []
        for op in parsed.ops:
            version, reason = self._apply_op(op, effective, amendment_id)
            if version is None:
                applied.unresolved.append(f"{reason} Instruction: {op.instruction}")
                continue
            created.append(version)
            history = self.by_section[version.section_id]
            previous = self.versions[history[-2]] if len(history) > 1 else None
            applied.changes.append(
                {
                    "kind": op.kind,
                    "section_num": version.section_num,
                    "subsection": op.subsection,
                    "section_id": version.section_id,
                    "version_id": version.version_id,
                    "before": "" if previous is None or previous.deleted else previous.text,
                    "after": "" if version.deleted else version.text,
                }
            )
        if created:
            self.amendments.append(applied)
        return applied, created

    def _section_id(self, num: str) -> str:
        return f"{self.base.agreement_id}::sec:{num}"

    def _apply_op(
        self, op: AmendmentOp, effective: date, source: str
    ) -> tuple[SectionVersion | None, str]:
        sid = self._section_id(op.section_num)
        vids = self.by_section.get(sid)
        current = self.versions[vids[-1]] if vids else None
        if op.kind == "add":
            if current is not None and not current.deleted:
                return None, f"Section {op.section_num} already exists."
            if current is None:
                key = _order_key(op.section_num)
                pos = sum(1 for s in self.order if _order_key(s.split("::sec:")[-1]) <= key)
                self.order.insert(pos, sid)
            body = self._with_heading(op.text, op.section_num, "")
            return self._add(sid, op.section_num, self._title(body), body, effective, source), ""
        if current is None or current.deleted:
            return None, f"Section {op.section_num} was not found in the agreement."
        if op.subsection:
            body = self._edit_subsection(current.text, op)
            if body is None:
                return None, f"Section {op.section_num}({op.subsection}) could not be located."
            return self._add(sid, op.section_num, current.title, body, effective, source), ""
        if op.kind == "delete":
            return self._add(
                sid, op.section_num, current.title, "", effective, source, deleted=True
            ), ""
        if op.kind == "substitute":
            swapped = self._swap(current.text, op)
            if swapped is None:
                return None, f"The quoted words do not appear in Section {op.section_num}."
            body = swapped
        else:
            body = self._with_heading(op.text, op.section_num, current.title)
        return self._add(
            sid, op.section_num, self._title(body) or current.title, body, effective, source
        ), ""

    @staticmethod
    def _swap(text: str, op: AmendmentOp) -> str | None:
        for old, new in op.swaps:
            text, count = _flexible(old).subn(lambda _m, n=new: n, text)
            if count == 0:
                return None
        return text

    @classmethod
    def _edit_subsection(cls, text: str, op: AmendmentOp) -> str | None:
        """Change one lettered paragraph, or return None when it is not uniquely identifiable."""
        starts = list(re.finditer(r"(?m)^[ \t]*\(([a-z]{1,2})\)", text))
        hits = [i for i, m in enumerate(starts) if m.group(1) == op.subsection]
        if len(hits) != 1:
            return None
        begin = starts[hits[0]].start()
        end = starts[hits[0] + 1].start() if hits[0] + 1 < len(starts) else len(text)
        label = f"({op.subsection})"
        if op.kind == "delete":
            new = f"{label} [Deleted.]"
        elif op.kind == "substitute":
            swapped = cls._swap(text[begin:end], op)
            if swapped is None:
                return None
            new = swapped.rstrip()
        else:
            new = op.text if op.text.startswith(label) else f"{label} {op.text}"
        return (text[:begin] + new + "\n" + text[end:]).strip()

    @staticmethod
    def _with_heading(text: str, num: str, title: str) -> str:
        if re.match(rf"(?:Section|Clause|Article|Paragraph)?\s*{re.escape(num)}\b", text, re.I):
            return text.strip()
        return f"Section {num}. {title + '. ' if title else ''}{text.strip()}"

    @staticmethod
    def _title(text: str) -> str:
        m = re.match(r"(?:\w+\s+)?\d+(?:\.\d+)*\.?\s+([A-Z][^.\n]{1,80})\.", text)
        return m.group(1).strip() if m else ""

    def view(self, in_force: set[str]) -> ParsedAgreement:
        """Rebuild the agreement from in-force versions, relinking terms and cross-references."""
        base_clauses = {c.source_id: c for c in self.base.clauses}
        sections: list[Section] = []
        clauses = []
        for sid in self.order:
            vid = next((v for v in self.by_section[sid] if v in in_force), None)
            if vid is None or self.versions[vid].deleted:
                continue
            ver = self.versions[vid]
            section = Section(
                section_id=sid,
                agreement_id=self.base.agreement_id,
                article_num=None,
                section_num=ver.section_num,
                title=ver.title,
                text=ver.text,
                char_start=0,
                char_end=len(ver.text),
            )
            original = next((s for s in self.base.sections if s.section_id == sid), None)
            if ver.source == "original" and original is not None:
                section.article_num = original.article_num
                own = [deepcopy(base_clauses[cid]) for cid in original.clause_ids]
            else:
                own = _split_section_clauses(section)
                for c in own:
                    c.source_id = f"{sid}::v{ver.number}::c{c.clause_index}"
            for c in own:
                c.defined_terms_used, c.cross_references = [], []
            section.clause_ids = [c.source_id for c in own]
            sections.append(section)
            clauses.extend(own)
        terms, aliases = _extract_defined_terms(clauses, agreement_id=self.base.agreement_id)
        refs = _link_usages_and_cross_refs(clauses, sections, terms)
        return ParsedAgreement(
            agreement_id=self.base.agreement_id,
            title=self.base.title,
            sections=sections,
            clauses=clauses,
            defined_terms=terms,
            cross_references=refs,
            party_aliases=aliases,
        )
