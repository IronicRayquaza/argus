from __future__ import annotations

import socket
import uuid
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.samples import BUILTIN_SAMPLE_NDA, SAMPLE_AMENDMENT
from core.graph import ArgusGraph
from core.parser import (
    find_agreement_date,
    parse_agreement,
    parse_amendment,
    parse_uploaded_agreement,
    structure_warning,
)
from core.temporal import VersionedAgreement

from .test_app import _make_isolated_service


def _reachable() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 7687), timeout=1.0):
            return True
    except OSError:
        return False


def test_amendment_operations_and_dates() -> None:
    parsed = parse_amendment(SAMPLE_AMENDMENT)
    assert parsed.effective_date == date(2026, 6, 1)
    assert [(o.kind, o.section_num, o.subsection) for o in parsed.ops] == [
        ("replace", "1", "c"),
        ("substitute", "4", ""),
        ("delete", "2", "d"),
    ]
    assert parsed.unresolved == []
    assert find_agreement_date(BUILTIN_SAMPLE_NDA) == date(2026, 1, 15)


@pytest.mark.parametrize(
    "instruction",
    [
        "1. Section 3(b)(ii) is hereby deleted.",
        "1. The parties agree that Section 2 shall be waived for affiliates.",
        "1. Section 2 is hereby amended to reflect the parties' understanding.",
    ],
)
def test_unclear_instructions_are_reported_not_guessed(instruction: str) -> None:
    parsed = parse_amendment(f"Effective June 1, 2026.\n{instruction}\n")
    assert parsed.ops == []
    assert len(parsed.unresolved) == 1


def test_versions_rebuild_text_and_reject_out_of_order() -> None:
    base = parse_agreement(BUILTIN_SAMPLE_NDA, agreement_id="a")
    v = VersionedAgreement(base, date(2026, 1, 15))
    originals = {x.version_id for x in v.original_versions()}
    assert [c.source_id for c in v.view(originals).clauses] == [c.source_id for c in base.clauses]

    parsed = parse_amendment(SAMPLE_AMENDMENT)
    applied, created = v.apply(
        parsed, amendment_id="a1", title="First", text="", effective=date(2026, 6, 1)
    )
    assert applied.unresolved == []
    replaced = {x.section_id for x in created}
    now = {x for x in originals if v.versions[x].section_id not in replaced}
    text = " ".join(c.text for c in v.view(now | {x.version_id for x in created}).clauses)
    assert "five (5) years" in text and "three (3) years" not in text
    assert "employees and legal counsel only" in text
    assert "that discussions regarding" not in text

    with pytest.raises(ValueError, match="date order"):
        v.apply(parsed, amendment_id="a2", title="", text="", effective=date(2026, 3, 1))
    with pytest.raises(ValueError, match="before the agreement began"):
        v.apply(parsed, amendment_id="a2", title="", text="", effective=date(2025, 3, 1))


def test_add_section_and_wrong_words() -> None:
    v = VersionedAgreement(parse_agreement(BUILTIN_SAMPLE_NDA, agreement_id="a"), None)
    parsed = parse_amendment(
        "Effective June 1, 2026.\n"
        '1. A new Section 5 is added as follows: "Non-Solicitation. No hiring for one year."\n'
        '2. Section 4 is amended by replacing "nine years" with "ten years".\n'
    )
    applied, created = v.apply(
        parsed, amendment_id="a1", title="", text="", effective=date(2026, 6, 1)
    )
    assert [x.section_num for x in created] == ["5"]
    assert created[0].text.startswith("Section 5. Non-Solicitation.")
    assert len(applied.unresolved) == 1 and "do not appear" in applied.unresolved[0]


def test_layout_recovery_only_when_structure_improves() -> None:
    flat = (
        "Section 1. Definitions. \"Confidential Information\" means trade secrets. "
        "Section 2. Use. Recipient shall protect Confidential Information under \u00a7 1. "
        "Section 3. Term. This Agreement lasts two years."
    )
    parsed, recovered = parse_uploaded_agreement(flat, "flat")
    assert recovered and len(parsed.sections) >= 3 and parsed.cross_references
    clean, changed = parse_uploaded_agreement(BUILTIN_SAMPLE_NDA, "ok")
    assert not changed and clean == parse_agreement(BUILTIN_SAMPLE_NDA, agreement_id="ok")
    assert structure_warning(parse_agreement("Plain words only. " * 10, agreement_id="x"))


def test_uploads_are_private_to_the_browser_session(tmp_path: Path) -> None:
    app = create_app(_make_isolated_service(tmp_path))
    alice, bob = TestClient(app), TestClient(app)
    upload = alice.post(
        "/api/agreements/upload", json={"title": "Alice NDA", "text": BUILTIN_SAMPLE_NDA}
    )
    ag_id = upload.json()["agreement"]["agreement_id"]
    assert any(a["agreement_id"] == ag_id for a in alice.get("/api/agreements").json()["agreements"])
    assert all(a["agreement_id"] != ag_id for a in bob.get("/api/agreements").json()["agreements"])
    assert bob.get(f"/api/agreements/{ag_id}").status_code == 404
    ask = {"question": "How long?", "live": False}
    assert bob.post(f"/api/agreements/{ag_id}/ask", json=ask).status_code == 404
    assert bob.post(f"/api/agreements/{ag_id}/compare", json=ask).status_code == 404
    assert bob.post(f"/api/agreements/{ag_id}/report", json={"live": False}).status_code == 404
    assert bob.delete(f"/api/agreements/{ag_id}").status_code == 404
    assert alice.delete(f"/api/agreements/{ag_id}").status_code == 200
    assert alice.get(f"/api/agreements/{ag_id}").status_code == 404


def test_upload_cap_evicts_oldest(tmp_path: Path) -> None:
    from app.service import MAX_UPLOADS_PER_SESSION

    svc = _make_isolated_service(tmp_path)
    svc.upload_limiter.max_per_min = 100
    ids = [
        svc.upload_agreement(f"n{i}", BUILTIN_SAMPLE_NDA, owner="me")["agreement_id"]
        for i in range(MAX_UPLOADS_PER_SESSION + 2)
    ]
    mine = [a["agreement_id"] for a in svc.list_agreements(owner="me") if a["source"] == "upload"]
    assert mine == ids[2:]


@pytest.mark.skipif(not _reachable(), reason="HydraDB not running on 127.0.0.1:7687")
def test_amended_agreement_end_to_end(tmp_path: Path) -> None:
    graph = ArgusGraph(namespace=f"argus-test-{uuid.uuid4().hex[:8]}")
    svc = _make_isolated_service(tmp_path, graph=graph)
    client = TestClient(create_app(svc))
    try:
        library_id = client.get("/api/agreements").json()["agreements"][0]["agreement_id"]
        refused = client.post(
            f"/api/agreements/{library_id}/amendments", json={"text": SAMPLE_AMENDMENT}
        )
        assert refused.status_code == 400

        ag_id = client.post(
            "/api/agreements/upload", json={"title": "NDA", "text": BUILTIN_SAMPLE_NDA}
        ).json()["agreement"]["agreement_id"]
        url = f"/api/agreements/{ag_id}"
        timeline = client.post(f"{url}/amendments", json={"text": SAMPLE_AMENDMENT}).json()
        amendment = timeline["amendments"][0]
        assert len(amendment["changes"]) == 3 and amendment["unresolved"] == []
        # Only "Representatives" was redefined. Section 2 uses it, Section 4 cites Section 2;
        # Section 3 uses other Section 1 terms, so it must not be flagged.
        assert [(h["section_num"], h["label"]) for h in amendment["impact"]] == [
            ("2", "Representatives"),
            ("4", "Section 2"),
        ]
        assert '(c) "Representatives" means' in amendment["changes"][0]["after"]
        assert '"(c)' not in amendment["changes"][0]["after"]

        def text_on(day: str) -> str:
            detail = client.get(url, params={"as_of": day}).json()
            return " ".join(c["text"] for s in detail["sections"] for c in s["clauses"])

        assert "three (3) years" in text_on("2026-05-31")
        assert "three (3) years" not in text_on("2026-06-01")
        assert "five (5) years" in text_on("2026-06-01")
        assert client.get(url, params={"as_of": "2025-01-01"}).status_code == 400

        body = {"question": "How many years do obligations survive termination?", "live": False}
        for day, want, stale in (
            ("2026-03-01", "three (3) years", "five (5) years"),
            ("2026-07-01", "five (5) years", "three (3) years"),
        ):
            got = client.post(f"{url}/ask", json={**body, "as_of": day}).json()
            found = " ".join(" ".join(p["text"].split()) for p in got["passages"])
            assert want in found and stale not in found

        assert client.delete(url).status_code == 200
        assert not graph.has_agreement(ag_id)
    finally:
        svc.close()
