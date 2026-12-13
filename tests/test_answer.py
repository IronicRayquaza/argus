import json
from types import SimpleNamespace

import httpx
import pytest
from openai import RateLimitError

from benchmark.dataset import format_maud_question, is_binary_subquestion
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
        base_url="https://api.deepseek.com",
        api_key="dummy-key",
        cache_dir=tmp_path,
        disable_thinking=True,
    )
    choices = ["All Cash", "All Stock"]
    with pytest.raises(RuntimeError, match="Cache miss with live=False"):
        client.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)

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
    assert calls[0]["extra_body"] == {"thinking": {"type": "disabled"}}

    # Fresh client instance with same model_id + disable_thinking hits JSONL cache at $0
    client_reloaded = CachedLLMClient(
        model_id="test-model-a",
        cache_dir=tmp_path,
        disable_thinking=True,
    )
    resp2 = client_reloaded.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)
    assert resp2.answer == "All Cash"
    assert resp2.cached is True
    assert resp2.cost_usd == resp1.cost_usd

    # Different thinking setting must NOT collide in cache
    client_think = CachedLLMClient(
        model_id="test-model-a",
        cache_dir=tmp_path,
        disable_thinking=False,
    )
    with pytest.raises(RuntimeError, match="Cache miss with live=False"):
        client_think.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)

    # Different model_id must NOT collide in cache
    client_other = CachedLLMClient(
        model_id="test-model-b",
        cache_dir=tmp_path,
        disable_thinking=True,
    )
    with pytest.raises(RuntimeError, match="Cache miss with live=False"):
        client_other.complete("Prompt 1", choices, ["c0::sec:1.1::c0"], live=False)


def test_retry_on_rate_limit(tmp_path, monkeypatch):
    sleeps = []
    monkeypatch.setattr("time.sleep", lambda secs: sleeps.append(secs))
    client = CachedLLMClient(
        model_id="openai/gpt-oss-120b",
        base_url="https://api.groq.com/openai/v1",
        api_key="dummy-key",
        cache_dir=tmp_path,
        disable_thinking=False,
        min_interval_sec=0.0,
        max_retries=3,
    )
    attempts = {"n": 0}
    seen_kwargs = []

    class _FlakyCompletions:
        def create(self, **kwargs):
            seen_kwargs.append(kwargs)
            attempts["n"] += 1
            if attempts["n"] == 1:
                req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
                resp = httpx.Response(429, headers={"retry-after": "5"}, request=req)
                raise RateLimitError("rate limit", response=resp, body=None)
            msg = SimpleNamespace(
                content=json.dumps(
                    {
                        "answer": "All Stock",
                        "cited_source_ids": [],
                        "rationale": "Stock only.",
                    }
                )
            )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=msg)],
                usage=SimpleNamespace(prompt_tokens=50, completion_tokens=10),
            )

    client._client = SimpleNamespace(chat=SimpleNamespace(completions=_FlakyCompletions()))
    res = client.complete("Prompt retry", ["All Cash", "All Stock"], [], live=True)
    assert attempts["n"] == 2
    assert sleeps == [6.0]
    assert seen_kwargs[0]["extra_body"] == {"reasoning_effort": "low"}
    assert res.answer == "All Stock"


def test_maud_binary_subquestion_formatting():
    assert not is_binary_subquestion("<NONE>")
    assert is_binary_subquestion("Approval")
    assert format_maud_question("Type of Consideration-Answer", "<NONE>") == (
        "Type of Consideration-Answer"
    )
    assert format_maud_question(
        "Accuracy of Fundamental Target R&Ws-Types of R&Ws",
        "Approval",
    ) == "Accuracy of Fundamental Target R&Ws-Types of R&Ws — Does 'Approval' apply?"

