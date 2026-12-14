from __future__ import annotations

import hashlib
import io
import json
import socket
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.main import create_app
from app.samples import BUILTIN_SAMPLE_NDA, NDA_HYPOTHESES
from app.service import MAX_UPLOAD_BYTES, ArgusService, RateLimiter, RateLimitExceededError
from core.answer import CachedLLMClient
from core.graph.store import GraphExpansionResult, GraphPath


class _StubEmbedder:
    model_name = "stub-hash-32"

    @staticmethod
    def _vec(text: str) -> np.ndarray:
        vec = np.zeros(32, dtype=np.float32)
        for tok in text.lower().split():
            bucket = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=2).digest(), "big")
            vec[bucket % 32] += 1.0
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 1e-12 else vec

    def embed_passages(self, texts):
        return np.vstack([self._vec(t) for t in texts])

    def embed_query(self, query: str) -> np.ndarray:
        return self._vec(query)


class _DummyGraph:
    def __init__(self) -> None:
        self.ingested_ids: list[str] = []

    def has_agreement(self, agreement_id: str) -> bool:
        return agreement_id in self.ingested_ids

    def ingest_agreement_bulk(self, parsed) -> dict[str, int]:
        self.ingested_ids.append(parsed.agreement_id)
        return {"entities": len(parsed.clauses), "relations": len(parsed.cross_references)}

    def expand_seeds(
        self,
        seed_source_ids: list[str],
        *,
        hops: int = 1,
        **kwargs,
    ) -> GraphExpansionResult:
        _ = (hops, kwargs)
        return GraphExpansionResult(
            expanded_source_ids=[],
            paths=[
                GraphPath(
                    seed_source_id=seed_source_ids[0],
                    target_source_id=seed_source_ids[0],
                    hop=1,
                    edge_chain=["USES_TERM"],
                    label="dummy",
                )
            ]
            if seed_source_ids
            else [],
            elapsed_ms=1.5,
        )


def _make_isolated_service(
    tmp_path: Path,
    *,
    graph=None,
) -> ArgusService:
    results_dir = tmp_path / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    missing_data_dir = tmp_path / "no_cnli_data"
    llm = CachedLLMClient(
        model_id="test-model",
        api_key="",
        cache_dir=tmp_path / "llm_cache",
    )
    return ArgusService(
        namespace="test-ns",
        results_dir=results_dir,
        data_dir=missing_data_dir,
        graph=graph,
        embedder=_StubEmbedder(),
        llm=llm,
        load_samples=True,
        sample_limit=2,
    )


def test_healthz_and_sample_agreements_and_definitions(tmp_path: Path) -> None:
    svc = _make_isolated_service(tmp_path)
    client = TestClient(create_app(svc))

    health = client.get("/healthz")
    assert health.status_code == 200
    payload = health.json()
    assert payload["status"] == "ok"
    assert payload["hydradb"] is False
    assert payload["agreements_loaded"] == 1
    assert payload["model_id"] == "test-model"

    listing = client.get("/api/agreements")
    assert listing.status_code == 200
    ags = listing.json()["agreements"]
    assert len(ags) == 1
    ag_id = ags[0]["agreement_id"]
    assert ags[0]["defined_term_count"] >= 3

    detail = client.get(f"/api/agreements/{ag_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert len(detail_json["sections"]) >= 4
    assert all(len(s["clauses"]) >= 1 for s in detail_json["sections"])
    term_names = {d["name"] for d in detail_json["definitions"]}
    assert "Confidential Information" in term_names
    ci_term = next(d for d in detail_json["definitions"] if d["name"] == "Confidential Information")
    assert ci_term["usage_count"] >= 1


def test_upload_plain_html_and_size_limit(tmp_path: Path) -> None:
    svc = _make_isolated_service(tmp_path)
    client = TestClient(create_app(svc))

    html_nda = (
        "<html><body><script>ignore()</script><h1>NON-DISCLOSURE AGREEMENT</h1>"
        "<p>Section 1. Definitions. &ldquo;Confidential Information&rdquo; means trade secrets.</p>"
        "<p>Section 2. Use. Receiving Party shall keep Confidential Information secret.</p>"
        "</body></html>"
    )
    res_html = client.post(
        "/api/agreements/upload",
        json={"title": "EDGAR HTML NDA", "text": html_nda},
    )
    assert res_html.status_code == 200
    ag = res_html.json()["agreement"]
    assert ag["source"] == "upload"
    assert ag["defined_term_count"] >= 1

    # Multipart upload
    res_mp = client.post(
        "/api/agreements/upload",
        data={"title": "Multipart NDA"},
        files={"file": ("nda.txt", BUILTIN_SAMPLE_NDA.encode("utf-8"), "text/plain")},
    )
    assert res_mp.status_code == 200
    assert res_mp.json()["agreement"]["title"] == "Multipart NDA"

    # Oversized upload rejected with 413
    oversized = "A" * (MAX_UPLOAD_BYTES + 10)
    res_big = client.post(
        "/api/agreements/upload",
        json={"title": "Too Big", "text": oversized},
    )
    assert res_big.status_code == 413


def test_ask_and_report_endpoints(tmp_path: Path) -> None:
    svc = _make_isolated_service(tmp_path)
    client = TestClient(create_app(svc))
    ag_id = svc.list_agreements()[0]["agreement_id"]

    ask_res = client.post(
        f"/api/agreements/{ag_id}/ask",
        json={"question": "May Receiving Party retain one archival copy?", "live": False},
    )
    assert ask_res.status_code == 200
    ask_json = ask_res.json()
    assert ask_json["mode"] == "extractive"
    assert len(ask_json["passages"]) >= 1
    assert "archival copy" in ask_json["answer"].lower() or len(ask_json["passages"]) > 0

    rep_res = client.post(f"/api/agreements/{ag_id}/report", json={"live": False})
    assert rep_res.status_code == 200
    rep_json = rep_res.json()
    assert rep_json["hypotheses_count"] == len(NDA_HYPOTHESES)
    assert len(rep_json["items"]) == 17
    assert all(len(item["passages"]) >= 1 for item in rep_json["items"])


def test_benchmark_and_verify_parity_pass_and_fail(tmp_path: Path) -> None:
    dummy_graph = _DummyGraph()
    svc = _make_isolated_service(tmp_path, graph=dummy_graph)
    ag = svc.list_agreements()[0]
    ag_id = ag["agreement_id"]
    hyp = NDA_HYPOTHESES[0]
    live_ret = svc.agreements[ag_id].index.retrieve_ours(
        hyp["hypothesis"],
        graph=dummy_graph,
        top_k=2,
        alpha=0.5,
        hops=1,
        passages_per_hop=2,
        token_budget=4000,
    )
    recorded_pids = [p.source_id for p in live_ret.passages]

    results_dir = svc.results_dir
    summary_payload = {
        "benchmark": "ContractNLI",
        "split": "dev200_n2",
        "systems": {
            "hybrid": {"n": 2, "accuracy": 0.5, "macro_f1": 0.5, "evidence_recall_mean": 0.5, "mean_context_tokens": 100.0},
            "ours": {"n": 2, "accuracy": 0.5, "macro_f1": 0.5, "evidence_recall_mean": 0.8, "mean_context_tokens": 100.0},
        },
        "comparisons_vs_ours": {},
    }
    (results_dir / "cnli_dev200_n2_summary.json").write_text(
        json.dumps(summary_payload), encoding="utf-8"
    )
    ours_payload = {
        "summary": summary_payload["systems"]["ours"],
        "predictions": [
            {
                "example_id": "ex_win",
                "doc_id": ag_id,
                "hypothesis_id": hyp["id"],
                "gold_answer": "Entailment",
                "pred_answer": "Entailment",
                "correct": True,
                "passage_ids": recorded_pids,
                "graph_paths": [],
            },
            {
                "example_id": "ex_loss",
                "doc_id": ag_id,
                "hypothesis_id": hyp["id"],
                "gold_answer": "Contradiction",
                "pred_answer": "Entailment",
                "correct": False,
                "passage_ids": recorded_pids,
                "graph_paths": [],
            },
        ],
    }
    ours_file = results_dir / "cnli_dev200_n2_ours.json"
    ours_file.write_text(json.dumps(ours_payload), encoding="utf-8")

    client = TestClient(create_app(svc))
    bench = client.get("/api/benchmark")
    assert bench.status_code == 200
    bench_json = bench.json()
    assert bench_json["available"] is True
    flags = [s["correct"] for s in bench_json["samples"]]
    assert True in flags and False in flags

    ok_verify = client.get("/api/verify")
    assert ok_verify.status_code == 200
    assert ok_verify.json()["status"] == "pass"
    assert ok_verify.json()["matched"] == 2

    # Tamper recorded passage IDs -> /api/verify fails cleanly
    ours_payload["predictions"][0]["passage_ids"] = ["tampered::id"]
    ours_file.write_text(json.dumps(ours_payload), encoding="utf-8")
    bad_verify = client.get("/api/verify")
    assert bad_verify.status_code == 500
    assert bad_verify.json()["status"] == "fail"


def test_compare_endpoint_returns_vector_and_ours_delta(tmp_path: Path) -> None:
    svc = _make_isolated_service(tmp_path)
    client = TestClient(create_app(svc))
    ag_id = svc.list_agreements()[0]["agreement_id"]

    res = client.post(
        f"/api/agreements/{ag_id}/compare",
        json={"question": "May Receiving Party retain one archival copy?", "live": False},
    )
    assert res.status_code == 200
    payload = res.json()
    assert payload["mode"] == "extractive"
    assert len(payload["vector"]["passages"]) >= 1
    assert len(payload["ours"]["passages"]) >= 1
    assert isinstance(payload["added_by_graph_ids"], list)
    vec_ids = {p["source_id"] for p in payload["vector"]["passages"]}
    expected_added = [
        p["source_id"] for p in payload["ours"]["passages"] if p["source_id"] not in vec_ids
    ]
    assert payload["added_by_graph_ids"] == expected_added


def _make_sample_pdf_bytes(text: str) -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 11 Tf 72 720 Td ({safe_text}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pdf_upload_and_single_hypothesis_report_endpoint(tmp_path: Path) -> None:
    svc = _make_isolated_service(tmp_path)
    client = TestClient(create_app(svc))

    pdf_bytes = _make_sample_pdf_bytes(
        "Section 1. Definitions. Confidential Information means technical data and source code."
    )
    res_pdf = client.post(
        "/api/agreements/upload",
        data={"title": "Uploaded PDF NDA"},
        files={"file": ("sample_nda.pdf", pdf_bytes, "application/pdf")},
    )
    assert res_pdf.status_code == 200
    ag_id = res_pdf.json()["agreement"]["agreement_id"]

    item_res = client.post(
        f"/api/agreements/{ag_id}/report/{NDA_HYPOTHESES[0]['id']}",
        json={"live": False},
    )
    assert item_res.status_code == 200
    item_json = item_res.json()
    assert item_json["hypothesis_id"] == NDA_HYPOTHESES[0]["id"]
    assert item_json["answer"] == "Uncached"
    assert len(item_json["passages"]) >= 1

    bad_item = client.post(
        f"/api/agreements/{ag_id}/report/nda-999",
        json={"live": False},
    )
    assert bad_item.status_code == 404


def test_rate_limiter_enforces_window() -> None:
    clock = [100.0]
    limiter = RateLimiter(max_per_min=2, window_sec=60.0, time_fn=lambda: clock[0])
    limiter.check_and_record("1.2.3.4")
    limiter.check_and_record("1.2.3.4")
    with pytest.raises(RateLimitExceededError):
        limiter.check_and_record("1.2.3.4")

    # Different IP is unaffected; sliding window resets after 60s.
    limiter.check_and_record("5.6.7.8")
    clock[0] = 161.0
    limiter.check_and_record("1.2.3.4")


def _hydradb_reachable() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 7687), timeout=1.0):
            return True
    except OSError:
        return False


@pytest.mark.skipif(not _hydradb_reachable(), reason="HydraDB not running on 127.0.0.1:7687")
def test_live_hydradb_parity_and_ui_served() -> None:
    results_dir = Path("benchmark/results")
    if not (results_dir / "cnli_dev200_n30_summary.json").exists():
        pytest.skip("cnli_dev200_n30_summary.json not present")

    svc = ArgusService(sample_limit=5)
    try:
        client = TestClient(create_app(svc))
        home = client.get("/")
        assert home.status_code == 200
        assert "Argus" in home.text

        health = client.get("/healthz").json()
        assert health["hydradb"] is True

        verify = client.get("/api/verify")
        assert verify.status_code == 200
        vjson = verify.json()
        assert vjson["status"] == "pass"
        assert vjson["checked"] >= 1
    finally:
        svc.close()
