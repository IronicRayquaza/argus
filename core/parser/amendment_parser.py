"""Deterministic parser for contract amendments ($0 LLM cost).

Only explicit, generic drafting formulas are applied. Anything that mentions changing a section but
does not match one is returned in `unresolved`, so a reviewer sees it instead of a silent guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

from .agreement_parser import _normalize_text

_SEC = r"(?:Section|Clause|Paragraph|Article)\s+(?P<num>\d+(?:\.\d+)*)"
_MID = r"(?P<mid>[^\n.;:]{0,160}?)"
_ADV = r"(?:(?:hereby|further)\s+)*"
_ITEM = r"(?:^|\n)[ \t]*(?:(?:\d{1,2}|[a-zA-Z])[.)]|\([a-z0-9]{1,3}\))?[ \t]*"

_INSTRUCTION_RE = re.compile(
    rf"{_ITEM}(?:"
    rf"{_SEC}{_MID}\s+(?:is|are|shall\s+be)\s+{_ADV}(?P<verb>amended|deleted|replaced|modified)\b"
    r"|(?:A|The\s+following)\s+new\s+(?:Section|Clause|Paragraph)\s+(?P<new>\d+(?:\.\d+)*)\b"
    r")",
    re.IGNORECASE,
)
_READ_AS_RE = re.compile(
    r"(?:to\s+read(?:\s+in\s+(?:its|their)\s+entirety)?(?:\s+as\s+follows)?|as\s+follows"
    r"|with\s+the\s+following|reading\s+as\s+follows)\s*:",
    re.IGNORECASE,
)
_SWAP_RES = (
    re.compile(
        r'replac(?:ing|e)\s+(?:the\s+(?:words?|phrase|term|reference\s+to)\s+)?"(?P<old>[^"]+)"\s+'
        r'(?:with|by)\s+(?:the\s+(?:words?|phrase|term)\s+)?"(?P<new>[^"]+)"',
        re.IGNORECASE,
    ),
    re.compile(
        r'delet(?:ing|e)\s+(?:the\s+(?:words?|phrase|term)\s+)?"(?P<old>[^"]+)"\s+and\s+'
        r'(?:substituting|inserting|replacing\s+(?:it|them)\s+with)\s+'
        r'(?:the\s+(?:words?|phrase|term)\s+)?"(?P<new>[^"]+)"',
        re.IGNORECASE,
    ),
)
_END_RE = re.compile(
    r"\n\s*(?:\d{1,2}[.)]\s*)?(?:Except\s+as\s+(?:expressly\s+)?(?:amended|modified|set\s+forth)"
    r"|All\s+other\s+(?:terms|provisions)|IN\s+WITNESS\s+WHEREOF|No\s+Other\s+(?:Changes|Amendments))",
    re.IGNORECASE,
)
_MENTION_RE = re.compile(
    rf"{_SEC}[^\n]{{0,200}}?\b(?:amend|delet|replac|modif|waiv|suspend)\w*", re.IGNORECASE
)
_MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|November|December"
)
_DATE = (
    rf"(?:{_MONTHS})\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+(?:{_MONTHS})\s+\d{{4}}"
    r"|\d{4}-\d{2}-\d{2}"
)
_EFFECTIVE_RE = re.compile(
    rf"(?:effective(?:\s+date)?(?:\s+(?:as\s+of|on|from|is))?|with\s+effect\s+from)[\s:,]+"
    rf"(?P<date>{_DATE})",
    re.IGNORECASE,
)
_DATED_RE = re.compile(
    rf"(?:dated(?:\s+as\s+of)?|made(?:\s+and\s+entered\s+into)?\s+(?:as\s+of|on)|entered\s+into\s+"
    rf"(?:as\s+of|on))\s+(?P<date>{_DATE})",
    re.IGNORECASE,
)


@dataclass(slots=True)
class AmendmentOp:
    """One change to one section."""

    kind: str  # "replace" | "delete" | "add" | "substitute"
    section_num: str
    text: str = ""
    subsection: str = ""  # "d" for Section 2(d); empty means the whole section
    swaps: list[tuple[str, str]] = field(default_factory=list)
    instruction: str = ""


@dataclass(slots=True)
class ParsedAmendment:
    """Operations found in an amendment, plus instructions that need a human."""

    ops: list[AmendmentOp]
    unresolved: list[str]
    effective_date: date | None


def parse_date(raw: str) -> date | None:
    """Parse an ISO or long-form English date."""
    cleaned = re.sub(r"\s+", " ", raw.replace(",", " ")).strip()
    for fmt in ("%Y-%m-%d", "%B %d %Y", "%d %B %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def find_agreement_date(text: str) -> date | None:
    """Return a stated effective date, else the date the document says it was made."""
    normalized = _normalize_text(text)
    for pattern in (_EFFECTIVE_RE, _DATED_RE):
        match = pattern.search(normalized)
        if match:
            return parse_date(match.group("date"))
    return None


def find_effective_date(text: str) -> date | None:
    """Return an amendment's own effective date.

    A bare "dated ..." is ignored: amendments also recite the date of the agreement they amend.
    """
    match = _EFFECTIVE_RE.search(_normalize_text(text))
    return parse_date(match.group("date")) if match else None


def _strip_quotes(body: str) -> str:
    body = body.strip()
    if len(body) > 1 and body[0] == '"' and body.rstrip(".").endswith('"') and body.count('"') == 2:
        return body.strip('".').strip() + "."
    # A quoted block that itself contains quoted terms has an odd wrapper pair at both ends.
    if re.match(r'"\s*(?:(?:Section\s+)?\d|\([a-z]{1,2}\)|")', body) and body.endswith('"'):
        return body[1:-1].strip()
    return body


def parse_amendment(raw_text: str) -> ParsedAmendment:
    """Extract section operations from an amendment."""
    text = _normalize_text(raw_text)
    end = _END_RE.search(text)
    body = text[: end.start()] if end else text
    matches = list(_INSTRUCTION_RE.finditer(body))
    ops: list[AmendmentOp] = []
    unresolved: list[str] = []

    for idx, match in enumerate(matches):
        stop = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        chunk = body[match.start() : stop].strip()
        instruction = re.sub(r"\s+", " ", chunk)[:400]
        read_as = _READ_AS_RE.search(chunk)
        if match.group("new") and not read_as:
            read_as = re.search(r":\s*(?=\S)", chunk)
        new_text = _strip_quotes(chunk[read_as.end() :]) if read_as else ""

        if match.group("new"):
            if new_text:
                ops.append(
                    AmendmentOp("add", match.group("new"), text=new_text, instruction=instruction)
                )
            else:
                unresolved.append(instruction)
            continue

        num = match.group("num")
        mid = match.group("mid") or ""
        sub = re.match(r"\s?\(([a-z]{1,2})\)(?!\s*\()", mid)
        subsection = sub.group(1) if sub else ""
        # "Section 3(b)(ii)" or "the first sentence of" is finer than we can apply safely.
        too_fine = (re.match(r"\s*\(", mid) and not sub) or re.search(
            r"\b(?:sentence|clause\s+\(|sub-?paragraph)", mid, re.IGNORECASE
        )
        swaps = [(m.group("old"), m.group("new")) for rx in _SWAP_RES for m in rx.finditer(chunk)]
        if too_fine:
            unresolved.append(instruction)
        elif swaps:
            ops.append(
                AmendmentOp(
                    "substitute", num, subsection=subsection, swaps=swaps, instruction=instruction
                )
            )
        elif new_text:
            ops.append(
                AmendmentOp(
                    "replace", num, text=new_text, subsection=subsection, instruction=instruction
                )
            )
        elif match.group("verb").lower() == "deleted" and not re.search(
            r"\b(?:replac|substitut|insert)", chunk, re.IGNORECASE
        ):
            ops.append(
                AmendmentOp("delete", num, subsection=subsection, instruction=instruction)
            )
        else:
            unresolved.append(instruction)

    spans = [
        (m.start(), matches[i + 1].start() if i + 1 < len(matches) else len(body))
        for i, m in enumerate(matches)
    ]
    for mention in _MENTION_RE.finditer(body):
        if not any(start <= mention.start() < stop for start, stop in spans):
            unresolved.append(re.sub(r"\s+", " ", mention.group(0))[:400])

    return ParsedAmendment(ops=ops, unresolved=unresolved, effective_date=find_effective_date(text))
