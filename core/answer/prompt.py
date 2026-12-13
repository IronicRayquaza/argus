from __future__ import annotations

import json
import re
from collections.abc import Sequence

from core.retrieve.retriever import RetrievedPassage

PROMPT_TEMPLATE = """\
You are an expert M&A corporate attorney reviewing a merger agreement.
Answer the deal-point question using ONLY the provided agreement excerpts and \
defined-term/cross-reference context.
Select the single exact option from the allowed choices below.

Question: {question}

Allowed Choices:
{choices_formatted}

Context Passages:
{context}

Respond with valid JSON only:
{{"answer": "<exact option string from Allowed Choices>", \
"cited_source_ids": ["<source_id>", ...], \
"rationale": "<one concise sentence citing the clause/definition>"}}"""


def format_passages_context(passages: Sequence[RetrievedPassage]) -> str:
    """Format retrieved/expanded passages with source_id and graph path metadata."""
    if not passages:
        return "(No passages retrieved)"
    blocks: list[str] = []
    for p in passages:
        header = f"[{p.source_id} | Section {p.section_num} | origin={p.origin}]"
        if p.path:
            header += f"\nPath: {p.path}"
        blocks.append(f"{header}\n{p.text}")
    return "\n\n".join(blocks)


def build_prompt(
    question: str,
    choices: Sequence[str],
    passages: Sequence[RetrievedPassage],
) -> str:
    """Render the pre-registered closed-set prompt template."""
    choices_formatted = "\n".join(f"- {c}" for c in choices)
    context = format_passages_context(passages)
    return PROMPT_TEMPLATE.format(
        question=question,
        choices_formatted=choices_formatted,
        context=context,
    )


def _match_choice(candidate: str, choices: Sequence[str]) -> str | None:
    cand_clean = re.sub(r"\s+", " ", candidate).strip()
    if cand_clean in choices:
        return cand_clean
    lower_map = {re.sub(r"\s+", " ", c).strip().lower(): c for c in choices}
    if cand_clean.lower() in lower_map:
        return lower_map[cand_clean.lower()]
    # Substring fallback when only one choice matches cleanly
    cand_lo = cand_clean.lower()
    matches = [c for c in choices if cand_lo in c.lower() or c.lower() in cand_lo]
    if len(matches) == 1:
        return matches[0]
    return None


def parse_llm_answer(
    raw_text: str,
    choices: Sequence[str],
) -> tuple[str | None, list[str], str]:
    """Parse JSON (including fenced markdown JSON) and align answer to allowed choices."""
    cleaned = raw_text.strip()
    fence_m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_m:
        cleaned = fence_m.group(1)
    else:
        brace_m = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace_m:
            cleaned = brace_m.group(0)

    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        # Fallback: check if raw text unambiguously contains one choice
        matched = _match_choice(raw_text, choices)
        return matched, [], ""

    if not isinstance(payload, dict):
        return None, [], ""

    raw_answer = str(payload.get("answer") or "")
    matched_answer = _match_choice(raw_answer, choices)
    cited_raw = payload.get("cited_source_ids") or []
    cited = [str(x) for x in cited_raw] if isinstance(cited_raw, list) else []
    rationale = str(payload.get("rationale") or "").strip()
    return matched_answer, cited, rationale
