import json
from types import SimpleNamespace

import pytest

from core.answer import CachedLLMClient, build_prompt, parse_llm_answer
from core.retrieve import RetrievedPassage


def test_build_prompt_and_parse_json_with_fences():
    passages = [
        RetrievedPassage(
            source_id="c0::sec:5.3::c0",
            section_num="5.3",
            text="The Company may accept a Superior Proposal.",
            score=0.9,
            origin="hybrid",
        ),
        RetrievedPassage(
            source_id="c0::sec:1.1::c0",
            section_num="1.1",
            text='"Superior Proposal" means a written offer for 100% of shares.',
            score=0.0,
            origin="graph",
            path="c0::sec:5.3::c0 -> USES_TERM(superior proposal) -> c0::sec:1.1::c0",
        ),
    ]
    choices = ["Yes", "No", "Not Mentioned"]
    prompt = build_prompt("Is a Superior Proposal fiduciary out allowed?", choices, passages)
    assert "Allowed Choices:" in prompt
    assert "- Yes" in prompt
    assert "Path: c0::sec:5.3::c0 -> USES_TERM(superior proposal) -> c0::sec:1.1::c0" in prompt

    raw = """```json
    {"answer": "yes", "cited_source_ids": ["c0::sec:5.3::c0"], "rationale": "Allowed in Sec 5.3."}
    ```"""
    ans, cited, rationale = parse_llm_answer(raw, choices)
    assert ans == "Yes"
    assert cited == ["c0::sec:5.3::c0"]
    assert "Sec 5.3" in rationale


def test_cached_llm_client_miss_and_hit_isolation(tmp_path):
    client = CachedLLMClient(
        model_id="test-model-a",
        api_key="dummy-key",
        cache_dir=tmp_path,
    )
    choices = ["All Cash", "All Stock"]
    with pytest.raises(RuntimeError, match="Cache miss with live=False"):
        client.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)

    # Inject a mock OpenAI client for live=True call, then verify reload from JSONL at $0 / cached=True
    calls = []

    class _MockCompletions:
        def create(self, **kwargs):
            calls.append(kwargs)
            msg = SimpleNamespace(
                content=json.dumps(
                    {
                        "answer": "All Cash",
                        "cited_source_ids": ["c0::sec:1.1::c0"],
                        "rationale": "Cash consideration.",
                    }
                )
            )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=msg)],
                usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20),
            )

    client._client = SimpleNamespace(chat=SimpleNamespace(completions=_MockCompletions()))
    resp1 = client.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=True)
    assert resp1.answer == "All Cash"
    assert resp1.cached is False
    assert len(calls) == 1

    # Fresh client instance with same model_id must hit JSONL cache with live=False
    client_reloaded = CachedLLMClient(model_id="test-model-a", cache_dir=tmp_path)
    resp2 = client_reloaded.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)
    assert resp2.answer == "All Cash"
    assert resp2.cached is True
    assert resp2.cost_usd == resp1.cost_usd

    # Different model_id must NOT collide in cache
    client_other = CachedLLMClient(model_id="test-model-b", cache_dir=tmp_path)
    with pytest.raises(RuntimeError, match="Cache miss with live=False"):
        client_other.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)
