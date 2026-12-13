from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .prompt import parse_llm_answer


@dataclass(slots=True)
class LLMResponse:
    """Structured response returned by CachedLLMClient."""

    answer: str | None
    cited_source_ids: list[str]
    rationale: str
    raw_response: str
    model_id: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    latency_ms: float
    cached: bool


def _cache_key(model_id: str, prompt: str) -> str:
    digest = hashlib.sha256(f"{model_id}\n{prompt}".encode()).hexdigest()
    return digest


def _safe_filename(model_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model_id).strip("_") or "model"


class CachedLLMClient:
    """OpenAI-compatible LLM client with auditable per-model JSONL prompt cache."""

    def __init__(
        self,
        model_id: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        cache_dir: Path | str = Path("benchmark/cache/llm"),
        input_cost_per_1m: float | None = None,
        output_cost_per_1m: float | None = None,
    ) -> None:
        self.model_id = model_id or os.environ.get("LLM_MODEL", "deepseek-chat")
        self.base_url = base_url or os.environ.get(
            "LLM_BASE_URL", "https://api.deepseek.com/v1"
        )
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.cache_dir = Path(cache_dir)
        self.input_cost_per_1m = (
            input_cost_per_1m
            if input_cost_per_1m is not None
            else float(os.environ.get("LLM_INPUT_COST_PER_1M", "0.14"))
        )
        self.output_cost_per_1m = (
            output_cost_per_1m
            if output_cost_per_1m is not None
            else float(os.environ.get("LLM_OUTPUT_COST_PER_1M", "0.28"))
        )
        self._cache: dict[str, dict[str, Any]] = {}
        self._client = None
        self._cache_path = self.cache_dir / f"{_safe_filename(self.model_id)}.jsonl"
        self._load_cache()

    def _load_cache(self) -> None:
        if not self._cache_path.exists():
            return
        with self._cache_path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    key = rec.get("cache_key")
                    if key:
                        self._cache[key] = rec
                except json.JSONDecodeError:
                    continue

    def _append_cache(self, record: dict[str, Any]) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with self._cache_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._cache[record["cache_key"]] = record

    def _get_openai_client(self):
        if self._client is None:
            if not self.api_key:
                raise RuntimeError(
                    "LLM_API_KEY is not set; set LLM_API_KEY in .env or environment for LIVE=1."
                )
            from openai import OpenAI

            self._client = OpenAI(api_key=self.api_key, base_url=self.base_url)
        return self._client

    def _compute_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (
            prompt_tokens * self.input_cost_per_1m
            + completion_tokens * self.output_cost_per_1m
        ) / 1_000_000.0

    def complete(
        self,
        prompt: str,
        choices: Sequence[str],
        passage_ids: Sequence[str],
        *,
        live: bool = False,
    ) -> LLMResponse:
        """Return cached response if present, otherwise call API only when live=True."""
        key = _cache_key(self.model_id, prompt)
        cached_rec = self._cache.get(key)
        if cached_rec is not None:
            raw_resp = str(cached_rec["raw_response"])
            ans, cited, rationale = parse_llm_answer(raw_resp, choices)
            return LLMResponse(
                answer=ans,
                cited_source_ids=cited,
                rationale=rationale,
                raw_response=raw_resp,
                model_id=self.model_id,
                prompt_tokens=int(cached_rec.get("prompt_tokens", 0)),
                completion_tokens=int(cached_rec.get("completion_tokens", 0)),
                cost_usd=float(cached_rec.get("cost_usd", 0.0)),
                latency_ms=0.0,
                cached=True,
            )

        if not live:
            raise RuntimeError(
                "Cache miss with live=False; set LIVE=1 and LLM_API_KEY to call API"
            )

        client = self._get_openai_client()
        t0 = time.perf_counter()
        completion = client.chat.completions.create(
            model=self.model_id,
            temperature=0.0,
            seed=42,
            messages=[{"role": "user", "content": prompt}],
        )
        latency_ms = (time.perf_counter() - t0) * 1000.0
        raw_resp = (completion.choices[0].message.content or "").strip()
        usage = completion.usage
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cost_usd = self._compute_cost(p_tok, c_tok)

        record = {
            "cache_key": key,
            "model_id": self.model_id,
            "prompt": prompt,
            "passage_ids": list(passage_ids),
            "raw_response": raw_resp,
            "prompt_tokens": p_tok,
            "completion_tokens": c_tok,
            "cost_usd": cost_usd,
        }
        self._append_cache(record)

        ans, cited, rationale = parse_llm_answer(raw_resp, choices)
        return LLMResponse(
            answer=ans,
            cited_source_ids=cited,
            rationale=rationale,
            raw_response=raw_resp,
            model_id=self.model_id,
            prompt_tokens=p_tok,
            completion_tokens=c_tok,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            cached=False,
        )
