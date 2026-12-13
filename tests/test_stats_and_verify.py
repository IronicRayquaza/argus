from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from benchmark.contract_nli import (
    ContractNLIExample,
    assert_no_leak,
    enforce_test_lock,
    write_test_lock,
)
from benchmark.stats import (
    build_summary_report,
    exact_mcnemar_pvalue,
    mcnemar_discordant_counts,
    paired_bootstrap_ci,
)
from benchmark.verify import RESULTS_END, RESULTS_START, verify_results
from core.retrieve import RetrievedPassage


def test_paired_bootstrap_ci_deterministic_and_bounds() -> None:
    y_ours = [1, 1, 1, 0, 1, 1, 0, 1]
    y_base = [0, 0, 1, 0, 0, 1, 0, 0]
    delta1, low1, high1 = paired_bootstrap_ci(y_ours, y_base, n_resamples=2000, seed=7)
    delta2, low2, high2 = paired_bootstrap_ci(y_ours, y_base, n_resamples=2000, seed=7)

    assert math.isclose(delta1, 0.5, abs_tol=1e-9)
    assert low1 <= delta1 <= high1
    assert (delta1, low1, high1) == (delta2, low2, high2)

    with pytest.raises(ValueError, match="Length mismatch"):
        paired_bootstrap_ci([1, 0], [1])
    with pytest.raises(ValueError, match="empty"):
        paired_bootstrap_ci([], [])


def test_exact_mcnemar_pvalue_known_values() -> None:
    assert exact_mcnemar_pvalue([1, 0, 1], [1, 0, 1]) == 1.0
    assert exact_mcnemar_pvalue([1, 1, 1, 0, 0, 0], [0, 0, 0, 1, 1, 1]) == 1.0

    # b=10, c=0 -> 2 * (1 / 1024)
    p_ten_zero = exact_mcnemar_pvalue([1] * 10, [0] * 10)
    assert math.isclose(p_ten_zero, 2.0 / 1024.0, rel_tol=1e-9)

    # b=6, c=1 -> 2 * (C(7,0) + C(7,1)) / 128 = 16 / 128 = 0.125
    ours = [1, 1, 1, 1, 1, 1, 0, 1]
    base = [0, 0, 0, 0, 0, 0, 1, 1]
    assert mcnemar_discordant_counts(ours, base) == (6, 1)
    assert math.isclose(exact_mcnemar_pvalue(ours, base), 0.125, rel_tol=1e-9)


def test_assert_no_leak_checks_ids_and_cross_doc() -> None:
    ex = ContractNLIExample(
        example_id="42__nda-1",
        doc_id="42",
        hypothesis_id="nda-1",
        question="Does Receiving Party keep info confidential?",
        hypothesis="Receiving Party shall keep info confidential.",
        choices=["Entailment", "Contradiction", "NotMentioned"],
        gold_answer="Entailment",
        gold_text="Receiving Party agrees to hold Confidential Information in confidence.",
    )
    valid_ids = {"doc_42::sec_1", "doc_42::sec_2"}
    passages = [
        RetrievedPassage(
            source_id="doc_42::sec_1",
            section_num="1",
            text="Receiving Party agrees to hold Confidential Information in confidence.",
            score=0.9,
            origin="hybrid",
        )
    ]

    assert_no_leak(ex, "Clause: Receiving Party agrees...\nQuestion: ...", passages, valid_ids)

    with pytest.raises(AssertionError, match="example_id"):
        assert_no_leak(ex, "ID 42__nda-1 leaked in prompt", passages, valid_ids)

    bad_doc_passages = [
        RetrievedPassage(
            source_id="doc_99::sec_1",
            section_num="1",
            text="Other NDA clause.",
            score=0.8,
            origin="vector",
        )
    ]
    with pytest.raises(AssertionError, match="outside doc"):
        assert_no_leak(ex, "Clean prompt", bad_doc_passages, valid_ids)

    dup_passages = [passages[0], passages[0]]
    with pytest.raises(AssertionError, match="duplicate passage"):
        assert_no_leak(ex, "Clean prompt", dup_passages, valid_ids)


def test_lock_blocks_and_rerun_reason_unlocks(tmp_path: Path) -> None:
    lock_path = tmp_path / "test_lock.json"

    enforce_test_lock(
        split="test",
        system="ours",
        live=True,
        rerun_reason=None,
        test_lock_path=lock_path,
    )
    write_test_lock(
        system="ours",
        model_id="openai/gpt-oss-20b",
        split="test",
        n=678,
        rerun_reason=None,
        test_lock_path=lock_path,
    )
    assert lock_path.exists()

    with pytest.raises(RuntimeError, match="locked"):
        enforce_test_lock(
            split="test",
            system="ours",
            live=True,
            rerun_reason=None,
            test_lock_path=lock_path,
        )

    # Another system can still run its first test evaluation.
    enforce_test_lock(
        split="test",
        system="hybrid",
        live=True,
        rerun_reason=None,
        test_lock_path=lock_path,
    )

    # Explicit rerun reason unlocks, as do cached replays and dev runs.
    enforce_test_lock(
        split="test",
        system="ours",
        live=True,
        rerun_reason="fixed parser bug",
        test_lock_path=lock_path,
    )
    enforce_test_lock(
        split="test",
        system="ours",
        live=False,
        rerun_reason=None,
        test_lock_path=lock_path,
    )
    enforce_test_lock(
        split="dev200",
        system="ours",
        live=True,
        rerun_reason=None,
        test_lock_path=lock_path,
    )


def _write_mock_system_result(
    results_dir: Path,
    *,
    split_label: str,
    system: str,
    correct_flags: list[bool],
) -> None:
    acc = round(sum(correct_flags) / len(correct_flags), 4)
    summary = {
        "timestamp": "2026-12-13T12:00:00Z",
        "commit": "abc1234",
        "benchmark": "ContractNLI",
        "split": split_label,
        "system": system,
        "retrieval_only": False,
        "n": len(correct_flags),
        "evidence_recall_mean": 0.85 if system == "ours" else 0.75,
        "mean_context_tokens": 500.0,
        "retrieval_ms_p50": 5.0,
        "graph_ms_p50": 45.0 if system == "ours" else 0.0,
        "llm_ms_p50": 600.0,
        "accuracy": acc,
        "macro_f1": 0.65,
        "not_mentioned_f1": 0.5,
        "unparsed_count": 0,
        "cost_per_q_usd": 0.0,
        "total_cost_usd": 0.0,
        "model_id": "openai/gpt-oss-20b",
    }
    preds = [
        {
            "example_id": f"ex_{i}",
            "doc_id": "1",
            "hypothesis_id": f"nda-{i}",
            "gold_answer": "Entailment",
            "pred_answer": "Entailment" if ok else "Contradiction",
            "correct": ok,
            "passage_ids": ["doc_1::sec_1"],
            "graph_paths": ["doc_1::sec_1 -> doc_1::term_ci"] if system == "ours" else [],
            "evidence_recall": 1.0,
        }
        for i, ok in enumerate(correct_flags)
    ]
    path = results_dir / f"cnli_{split_label}_{system}.json"
    path.write_text(json.dumps({"summary": summary, "predictions": preds}), encoding="utf-8")


def test_build_summary_and_verify_tamper_detection(tmp_path: Path) -> None:
    _write_mock_system_result(
        tmp_path,
        split_label="dev200_n10",
        system="hybrid",
        correct_flags=[True, True, False, False, False, False, True, False, True, False],
    )
    _write_mock_system_result(
        tmp_path,
        split_label="dev200_n10",
        system="ours",
        correct_flags=[True, True, True, True, True, False, True, False, True, False],
    )

    summary = build_summary_report(tmp_path, "dev200_n10", n_resamples=1000, seed=42)
    comp = summary["comparisons_vs_ours"]["hybrid"]
    assert comp["delta_pp"] == 30.0
    assert comp["ours_only"] == 3
    assert comp["base_only"] == 0

    readme = tmp_path / "README.md"
    readme.write_text(
        f"# Argus\n\n{RESULTS_START}\nplaceholder\n{RESULTS_END}\n",
        encoding="utf-8",
    )
    verify_results(tmp_path, "dev200_n10", readme_path=readme, sync_readme=True)
    verify_results(tmp_path, "dev200_n10", readme_path=readme, sync_readme=False)

    # Tampering summary triggers failure.
    summary_path = tmp_path / "cnli_dev200_n10_summary.json"
    original_summary = summary_path.read_text(encoding="utf-8")
    tampered = json.loads(original_summary)
    tampered["systems"]["ours"]["accuracy"] = 0.99
    summary_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(AssertionError, match="Mismatch for ours.accuracy"):
        verify_results(tmp_path, "dev200_n10", readme_path=readme)

    # Restoring summary and tampering README triggers failure.
    summary_path.write_text(original_summary, encoding="utf-8")
    readme.write_text(
        f"# Argus\n\n{RESULTS_START}\n| fake | 99% |\n{RESULTS_END}\n",
        encoding="utf-8",
    )
    with pytest.raises(AssertionError, match="README results block"):
        verify_results(tmp_path, "dev200_n10", readme_path=readme)
