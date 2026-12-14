from __future__ import annotations

import html
import io
import json
import re
from pathlib import Path

from core.config import contract_nli_dir, load_dotenv

CNLI_CHOICES = ["Entailment", "Contradiction", "NotMentioned"]

load_dotenv()
DEFAULT_CNLI_DIR = contract_nli_dir()
CNLI_DEV_SLICE_PATH = Path("benchmark/cnli_dev_slice_200.json")

NDA_HYPOTHESES: list[dict[str, str]] = [
    {
        "id": "nda-1",
        "short_desc": "Explicit identification",
        "hypothesis": (
            "All Confidential Information shall be expressly identified "
            "by the Disclosing Party."
        ),
    },
    {
        "id": "nda-2",
        "short_desc": "None-inclusion of non-technical information",
        "hypothesis": "Confidential Information shall only include technical information.",
    },
    {
        "id": "nda-3",
        "short_desc": "Inclusion of verbally conveyed information",
        "hypothesis": "Confidential Information may include verbally conveyed information.",
    },
    {
        "id": "nda-4",
        "short_desc": "Limited use",
        "hypothesis": (
            "Receiving Party shall not use any Confidential Information for any "
            "purpose other than the purposes stated in Agreement."
        ),
    },
    {
        "id": "nda-5",
        "short_desc": "Sharing with employees",
        "hypothesis": (
            "Receiving Party may share some Confidential Information with some "
            "of Receiving Party's employees."
        ),
    },
    {
        "id": "nda-7",
        "short_desc": "Sharing with third-parties",
        "hypothesis": (
            "Receiving Party may share some Confidential Information with some "
            "third-parties (including consultants, agents and professional advisors)."
        ),
    },
    {
        "id": "nda-8",
        "short_desc": "Notice on compelled disclosure",
        "hypothesis": (
            "Receiving Party shall notify Disclosing Party in case Receiving Party is "
            "required by law, regulation or judicial process to disclose any "
            "Confidential Information."
        ),
    },
    {
        "id": "nda-10",
        "short_desc": "Confidentiality of Agreement",
        "hypothesis": (
            "Receiving Party shall not disclose the fact that Agreement "
            "was agreed or negotiated."
        ),
    },
    {
        "id": "nda-11",
        "short_desc": "No reverse engineering",
        "hypothesis": (
            "Receiving Party shall not reverse engineer any objects which embody "
            "Disclosing Party's Confidential Information."
        ),
    },
    {
        "id": "nda-12",
        "short_desc": "Permissible development of similar information",
        "hypothesis": (
            "Receiving Party may independently develop information similar to "
            "Confidential Information."
        ),
    },
    {
        "id": "nda-13",
        "short_desc": "Permissible acquirement of similar information",
        "hypothesis": (
            "Receiving Party may acquire information similar to Confidential "
            "Information from a third party."
        ),
    },
    {
        "id": "nda-15",
        "short_desc": "No licensing",
        "hypothesis": (
            "Agreement shall not grant Receiving Party any right to "
            "Confidential Information."
        ),
    },
    {
        "id": "nda-16",
        "short_desc": "Return of confidential information",
        "hypothesis": (
            "Receiving Party shall destroy or return some Confidential Information "
            "upon the termination of Agreement."
        ),
    },
    {
        "id": "nda-17",
        "short_desc": "Permissible copy",
        "hypothesis": (
            "Receiving Party may create a copy of some Confidential Information "
            "in some circumstances."
        ),
    },
    {
        "id": "nda-18",
        "short_desc": "No solicitation",
        "hypothesis": (
            "Receiving Party shall not solicit some of Disclosing Party's "
            "representatives."
        ),
    },
    {
        "id": "nda-19",
        "short_desc": "Survival of obligations",
        "hypothesis": (
            "Some obligations of Agreement may survive termination of Agreement."
        ),
    },
    {
        "id": "nda-20",
        "short_desc": "Permissible post-agreement possession",
        "hypothesis": (
            "Receiving Party may retain some Confidential Information even after "
            "the return or destruction of Confidential Information."
        ),
    },
]

BUILTIN_SAMPLE_NDA = """MUTUAL NON-DISCLOSURE AGREEMENT

This Mutual Non-Disclosure Agreement (this "Agreement") is entered into as of January 15, 2026,
by and between Apex Technologies Inc. ("Disclosing Party") and Meridian Capital Partners LLC
("Receiving Party").

Section 1. Definitions.
(a) "Confidential Information" means all non-public technical, financial, business, commercial,
or strategic information disclosed by Disclosing Party to Receiving Party, whether in written,
electronic, graphic, or orally conveyed form, including trade secrets, source code, customer
lists, and product roadmaps, provided that verbally disclosed information is summarized in
writing within thirty (30) days of disclosure.
(b) "Permitted Purpose" means evaluating a potential strategic acquisition or commercial
partnership between the parties.
(c) "Representatives" means a party's employees, officers, directors, legal counsel,
accountants, and financial advisors who have a need to know for the Permitted Purpose.

Section 2. Confidentiality and Use Restrictions.
(a) Subject to Section 3 and Section 4, Receiving Party shall hold all Confidential Information
in strict confidence and shall not use any Confidential Information for any purpose other than
the Permitted Purpose.
(b) Receiving Party may share Confidential Information with its employees and third-party
Representatives who are bound by written confidentiality obligations at least as protective as
this Agreement.
(c) Receiving Party shall not reverse engineer, disassemble, or decompile any software,
prototypes, or hardware objects provided under this Agreement that embody Confidential
Information.
(d) Neither party shall disclose to any third party that this Agreement has been executed or
that discussions regarding the Permitted Purpose are taking place.

Section 3. Exclusions and Compelled Disclosure.
(a) Confidential Information does not include information that Receiving Party can demonstrate
was independently developed without reference to Disclosing Party's Confidential Information, or
was rightfully acquired from a third party without restriction.
(b) If Receiving Party is required by law, regulation, or judicial process to disclose any
Confidential Information, Receiving Party shall provide prompt prior written notice to
Disclosing Party so that Disclosing Party may seek a protective order.

Section 4. Ownership, Copies, Return, and Survival.
(a) Nothing in this Agreement grants Receiving Party any license or intellectual property right
in Disclosing Party's Confidential Information. Receiving Party may make copies only as
reasonably necessary for the Permitted Purpose.
(b) Upon termination of this Agreement or written request, Receiving Party shall promptly
return or destroy all Confidential Information, except that Receiving Party may retain one
archival copy for legal compliance or automated backup retention as permitted under Section 4(c).
(c) The obligations set forth in Section 2 and Section 4(b) shall survive termination of this
Agreement for a period of three (3) years.
"""

SAMPLE_AMENDMENT = """FIRST AMENDMENT TO MUTUAL NON-DISCLOSURE AGREEMENT

This First Amendment is effective as of June 1, 2026 and amends the Mutual Non-Disclosure
Agreement dated January 15, 2026 between Apex Technologies Inc. and Meridian Capital Partners LLC.

1. Section 1(c) of the Agreement is hereby amended and restated to read as follows:
"(c) "Representatives" means a party's employees and legal counsel only."

2. Section 4 of the Agreement is hereby amended by replacing "three (3) years" with
"five (5) years".

3. Section 2(d) of the Agreement is hereby deleted.

4. Except as amended above, all terms of the Agreement remain in full force.
"""

_TAG_BLOCK_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK_END_RE = re.compile(r"</(?:p|div|li|tr|h[1-6]|section|br\s*/?)>", re.IGNORECASE)
_ANY_TAG_RE = re.compile(r"<[^>]+>")


def format_hypothesis_question(short_desc: str, hypothesis: str) -> str:
    """Format an NDA hypothesis using the exact ContractNLI benchmark prompt schema."""
    return f"Does the NDA entail this hypothesis ({short_desc})? Hypothesis: {hypothesis}"


def load_nda_hypotheses(data_dir: Path | None = None) -> list[dict[str, str]]:
    """Load the 17 standard NDA hypotheses from dev.json if present, else fallback."""
    target_dir = data_dir or DEFAULT_CNLI_DIR
    dev_file = target_dir / "dev.json"
    if not dev_file.exists():
        return [dict(item) for item in NDA_HYPOTHESES]

    data = json.loads(dev_file.read_text(encoding="utf-8"))
    labels = data.get("labels", {})
    if not labels:
        return [dict(item) for item in NDA_HYPOTHESES]

    def _sort_key(hid: str) -> tuple[int, str]:
        parts = hid.split("-", 1)
        if len(parts) == 2 and parts[1].isdigit():
            return int(parts[1]), hid
        return 999, hid

    out: list[dict[str, str]] = []
    for hid in sorted(labels, key=_sort_key):
        entry = labels[hid]
        out.append(
            {
                "id": hid,
                "short_desc": str(entry.get("short_description", hid)).strip(),
                "hypothesis": str(entry.get("hypothesis", "")).strip(),
            }
        )
    return out


def extract_pdf_text(raw_bytes: bytes) -> str:
    """Extract text from a digital PDF upload using pypdf."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise ValueError(f"Could not parse PDF file: {exc}") from exc

    pages: list[str] = []
    for page in reader.pages:
        page_text = (page.extract_text() or "").strip()
        if page_text:
            pages.append(page_text)
    combined = "\n\n".join(pages).strip()
    if not combined:
        raise ValueError(
            "Uploaded PDF contains no extractable text (scanned PDFs require OCR)."
        )
    return combined


def strip_html_to_text(raw: str) -> str:
    """Convert raw plain text or EDGAR HTML into normalized plain agreement text."""
    text = raw.strip()
    if "<" not in text or ">" not in text:
        return text
    if not re.search(r"<(?:html|body|div|p|span|table|section|br|h[1-6])\b", text, re.IGNORECASE):
        return text
    cleaned = _TAG_BLOCK_RE.sub("\n", text)
    cleaned = _BLOCK_END_RE.sub("\n", cleaned)
    cleaned = _ANY_TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line)


def _first_title_line(text: str, default_title: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if len(stripped) >= 6:
            return stripped[:96]
    return default_title


def load_library_agreements(
    data_dir: Path | None = None,
    *,
    limit: int = 8,
    slice_path: Path = CNLI_DEV_SLICE_PATH,
) -> list[dict[str, str]]:
    """Load pre-seeded dev agreements (prioritizing dev200 slice IDs) or built-in sample."""
    target_dir = data_dir or DEFAULT_CNLI_DIR
    dev_file = target_dir / "dev.json"
    if not dev_file.exists():
        bundled_file = Path(__file__).resolve().parent / "bundled_samples.json"
        if data_dir is None and bundled_file.exists():
            bundled = json.loads(bundled_file.read_text(encoding="utf-8"))
            return [dict(item) for item in bundled[: max(1, limit)]]
        return [
            {
                "agreement_id": "sample_mutual_nda",
                "title": "Sample Mutual NDA (Apex / Meridian)",
                "text": BUILTIN_SAMPLE_NDA,
                "doc_id": "sample_mutual_nda",
            }
        ]

    data = json.loads(dev_file.read_text(encoding="utf-8"))
    docs_by_id = {str(doc["id"]): doc for doc in data.get("documents", [])}

    preferred_doc_ids: list[str] = []
    if slice_path.exists():
        slice_data = json.loads(slice_path.read_text(encoding="utf-8"))
        for ex_id in slice_data.get("example_ids", []):
            if str(ex_id).startswith("cnli_") and "__" in str(ex_id):
                did = str(ex_id)[5:].split("__", 1)[0]
                if did in docs_by_id and did not in preferred_doc_ids:
                    preferred_doc_ids.append(did)
    for did in docs_by_id:
        if did not in preferred_doc_ids:
            preferred_doc_ids.append(did)

    items: list[dict[str, str]] = []
    for did in preferred_doc_ids[: max(1, limit)]:
        doc = docs_by_id[did]
        raw_text = str(doc["text"])
        raw_name = str(doc.get("file_name") or f"NDA #{did}").strip()
        title = Path(raw_name).stem.replace("_", " ").strip() or _first_title_line(
            raw_text, f"NDA #{did}"
        )
        items.append(
            {
                "agreement_id": f"cnli_{did}",
                "doc_id": did,
                "title": title[:96],
                "text": raw_text,
            }
        )
    return items
