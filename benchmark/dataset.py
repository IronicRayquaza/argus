from __future__ import annotations

import csv
import json
import os
import random
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from core.retrieve.retriever import RetrievedPassage

csv.field_size_limit(10 * 1024 * 1024)

DEFAULT_MAUD_DIR = Path(
    os.environ.get("MAUD_DATA_DIR", r"D:\argus-data\maud\extracted\data")
)
_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "shall",
        "that",
        "the",
        "this",
        "to",
        "with",
        "omitted",
    }
)


@dataclass(slots=True)
class MaudExample:
    """Single MAUD evaluation example mapped to its full contract."""

    example_id: str
    contract_name: str
    question: str
    subquestion: str
    category: str
    data_type: str
    choices: list[str]
    gold_answer: str
    gold_text: str


def is_binary_subquestion(subquestion: str) -> bool:
    """Return True when row belongs to one of MAUD's 10 multi-label binary subquestions."""
    sq = subquestion.strip()
    return bool(sq and sq != "<NONE>")


def format_maud_question(question: str, subquestion: str) -> str:
    """Format MAUD question + subquestion for single-choice or binary evaluation."""
    q = question.strip()
    sq = subquestion.strip()
    if is_binary_subquestion(sq):
        return f"{q} — Does '{sq}' apply?"
    return q


def resolve_contract_path(data_dir: Path, contract_name: str) -> Path:
    """Resolve a MAUD contract_name to its .txt file under data_dir/contracts."""
    contracts_dir = data_dir / "contracts"
    name = contract_name.strip()
    direct = contracts_dir / name
    if direct.exists():
        return direct
    with_ext = contracts_dir / f"{name}.txt"
    if with_ext.exists():
        return with_ext
    raise FileNotFoundError(f"Contract file not found for {contract_name!r} in {contracts_dir}")


def load_question_choices(
    data_dir: Path = DEFAULT_MAUD_DIR,
) -> dict[tuple[str, str], list[str]]:
    """Collect allowed choices per (question, subquestion) from train + dev (never test)."""
    choices_by_pair: dict[tuple[str, str], set[str]] = defaultdict(set)
    for split in ("train", "dev"):
        csv_path = data_dir / f"MAUD_{split}.csv"
        with csv_path.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                q = row["question"].strip()
                sq = (row.get("subquestion") or "<NONE>").strip() or "<NONE>"
                if is_binary_subquestion(sq):
                    choices_by_pair[(q, sq)].update({"No", "Yes"})
                else:
                    ans = row["answer"].strip()
                    if q and ans:
                        choices_by_pair[(q, sq)].add(ans)
    return {
        pair: (["No", "Yes"] if is_binary_subquestion(pair[1]) else sorted(vals))
        for pair, vals in choices_by_pair.items()
    }


def _load_real_contract_dev_rows(data_dir: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    dev_csv = data_dir / "MAUD_dev.csv"
    with dev_csv.open("r", encoding="utf-8") as f:
        for idx, row in enumerate(csv.DictReader(f)):
            if row.get("data_type") in ("main", "abridged"):
                row["_example_id"] = f"dev_{idx}"
                rows.append(row)
    return rows


def build_dev_slice_200(
    data_dir: Path = DEFAULT_MAUD_DIR,
    out_path: Path = Path("benchmark/dev_slice_200.json"),
    seed: int = 42,
    target_size: int = 200,
) -> list[str]:
    """Create a deterministic stratified 200-question dev slice by (category, data_type)."""
    rng = random.Random(seed)
    rows = _load_real_contract_dev_rows(data_dir)
    strata: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in rows:
        key = (row["category"].strip(), row["data_type"].strip())
        strata[key].append(row["_example_id"])

    total = len(rows)
    selected: list[str] = []
    remainders: list[tuple[float, tuple[str, str], list[str]]] = []

    for key in sorted(strata):
        ids = sorted(strata[key])
        rng.shuffle(ids)
        exact_quota = (len(ids) / total) * target_size
        take = int(exact_quota)
        selected.extend(ids[:take])
        remainders.append((exact_quota - take, key, ids[take:]))

    remainders.sort(key=lambda item: item[0], reverse=True)
    needed = target_size - len(selected)
    for _, _, pool in remainders:
        if needed <= 0:
            break
        if pool:
            selected.append(pool[0])
            needed -= 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "seed": seed,
        "target_size": target_size,
        "count": len(selected),
        "example_ids": selected,
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return selected


def load_dev_slice(
    data_dir: Path = DEFAULT_MAUD_DIR,
    slice_path: Path = Path("benchmark/dev_slice_200.json"),
) -> list[MaudExample]:
    """Load the pre-registered 200-question dev slice using official MAUD labels."""
    payload = json.loads(slice_path.read_text(encoding="utf-8"))
    wanted_ids = set(payload["example_ids"])
    order_map = {eid: idx for idx, eid in enumerate(payload["example_ids"])}
    choices_by_pair = load_question_choices(data_dir)

    examples: list[MaudExample] = []
    for row in _load_real_contract_dev_rows(data_dir):
        eid = row["_example_id"]
        if eid not in wanted_ids:
            continue
        raw_q = row["question"].strip()
        sq = (row.get("subquestion") or "<NONE>").strip() or "<NONE>"
        prompt_q = format_maud_question(raw_q, sq)
        if is_binary_subquestion(sq):
            choices = ["No", "Yes"]
            gold = "Yes" if row["label"].strip() == "1" else "No"
        else:
            gold = row["answer"].strip()
            choices = choices_by_pair.get((raw_q, sq), [gold])
        examples.append(
            MaudExample(
                example_id=eid,
                contract_name=row["contract_name"].strip(),
                question=prompt_q,
                subquestion=sq,
                category=row["category"].strip(),
                data_type=row["data_type"].strip(),
                choices=choices,
                gold_answer=gold,
                gold_text=row["text"],
            )
        )
    examples.sort(key=lambda ex: order_map[ex.example_id])
    return examples


def _content_tokens(text: str) -> set[str]:
    cleaned = text.replace("<omitted>", " ")
    return {t for t in _WORD_RE.findall(cleaned.lower()) if len(t) > 2 and t not in _STOPWORDS}


def compute_evidence_recall(gold_text: str, passages: Sequence[RetrievedPassage]) -> float:
    """Compute share of unique gold-excerpt content tokens covered by retrieved passages."""
    gold_tokens = _content_tokens(gold_text)
    if not gold_tokens:
        return 1.0
    retrieved_tokens: set[str] = set()
    for p in passages:
        retrieved_tokens.update(_content_tokens(p.text))
    return len(gold_tokens & retrieved_tokens) / len(gold_tokens)
