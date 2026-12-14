from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import threading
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


# The model behind the committed benchmark cache, so replay works without any configuration.
DEFAULT_MODEL = "openai/gpt-oss-120b"

_TRY_AGAIN_RE = re.compile(r"try again in\s+(?:(\d+)m)?(\d+(?:\.\d+)?)s", re.IGNORECASE)


def _cache_key(
    model_id: str,
    prompt: str,
    disable_thinking: bool,
    reasoning_effort: str | None = None,
) -> str:
    effort_tag = reasoning_effort or ""
    payload = f"{model_id}|nothink={int(disable_thinking)}|effort={effort_tag}\n{prompt}"
    return hashlib.sha256(payload.encode()).hexdigest()


def _safe_filename(model_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model_id).strip("_") or "model"


class CachedLLMClient:
    """Thread-safe OpenAI-compatible LLM client with rate limiting and JSONL cache."""

    def __init__(
        self,
        model_id: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        cache_dir: Path | str = Path("benchmark/cache/llm"),
        input_cost_per_1m: float | None = None,
        output_cost_per_1m: float | None = None,
        cache_hit_cost_per_1m: float | None = None,
        disable_thinking: bool | None = None,
        reasoning_effort: str | None = None,
        min_interval_sec: float | None = None,
        max_retries: int | None = None,
        max_retry_delay_sec: float | None = None,
    ) -> None:
        self.model_id = model_id or os.environ.get("LLM_MODEL", DEFAULT_MODEL)
        self.base_url = base_url or os.environ.get(
            "LLM_BASE_URL", "https://api.groq.com/openai/v1"
        )
        self.api_key = api_key if api_key is not None else os.environ.get("LLM_API_KEY", "")
        self.cache_dir = Path(cache_dir)
        self.input_cost_per_1m = (
            input_cost_per_1m
            if input_cost_per_1m is not None
            else float(os.environ.get("LLM_INPUT_COST_PER_1M", "0.15"))
        )
        self.output_cost_per_1m = (
            output_cost_per_1m
            if output_cost_per_1m is not None
            else float(os.environ.get("LLM_OUTPUT_COST_PER_1M", "0.60"))
        )
        self.cache_hit_cost_per_1m = (
            cache_hit_cost_per_1m
            if cache_hit_cost_per_1m is not None
            else float(os.environ.get("LLM_CACHE_HIT_COST_PER_1M", "0.15"))
        )
        self.disable_thinking = (
            disable_thinking
            if disable_thinking is not None
            else os.environ.get("LLM_DISABLE_THINKING", "0") == "1"
        )
        env_effort = os.environ.get("LLM_REASONING_EFFORT", "").strip()
        if reasoning_effort is not None:
            self.reasoning_effort: str | None = reasoning_effort or None
        elif env_effort:
            self.reasoning_effort = env_effort
        elif "gpt-oss" in self.model_id.lower():
            self.reasoning_effort = "low"
        else:
            self.reasoning_effort = None

        self.min_interval_sec = (
            min_interval_sec
            if min_interval_sec is not None
            else float(os.environ.get("LLM_MIN_INTERVAL_SEC", "0.0"))
        )
        env_retries = os.environ.get("LLM_MAX_RETRIES", "").strip()
        resolved_retries = (
            max_retries
            if max_retries is not None
            else int(env_retries)
            if env_retries
            else 5
        )
        self.max_retries = max(1, resolved_retries)
        env_max_delay = os.environ.get("LLM_MAX_RETRY_DELAY_SEC", "").strip()
        self.max_retry_delay_sec = (
            max_retry_delay_sec
            if max_retry_delay_sec is not None
            else float(env_max_delay)
            if env_max_delay
            else 65.0
        )
        self._lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._attempt = threading.local()
        self._last_call_ts: float = 0.0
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
        with self._lock:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            with self._cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
            self._cache[record["cache_key"]] = record

    def _get_openai_client(self):
        with self._lock:
            if self._client is None:
                if not self.api_key:
                    raise RuntimeError(
                        "LLM_API_KEY is not set; set LLM_API_KEY in .env for LIVE=1."
                    )
                from openai import OpenAI

                self._client = OpenAI(api_key=self.api_key, base_url=self.base_url)
            return self._client

    def _throttle(self) -> None:
        if self.min_interval_sec <= 0.0:
            return
        with self._rate_lock:
            now = time.monotonic()
            wait = self.min_interval_sec - (now - self._last_call_ts)
            if wait > 0:
                time.sleep(wait)
            self._last_call_ts = time.monotonic()

    @staticmethod
    def _retry_delay(exc: Exception, attempt: int, max_delay: float = 65.0) -> float:
        base = float(2**attempt)
        hinted = 0.0
        resp = getattr(exc, "response", None)
        headers = getattr(resp, "headers", None) if resp is not None else None
        if headers:
            raw_ra = headers.get("retry-after") or headers.get("Retry-After")
            if raw_ra is not None:
                with contextlib.suppress(ValueError):
                    hinted = max(hinted, float(raw_ra) + 1.0)
        match = _TRY_AGAIN_RE.search(str(exc))
        if match:
            mins = float(match.group(1) or 0.0)
            secs = float(match.group(2) or 0.0)
            hinted = max(hinted, mins * 60.0 + secs + 1.0)
        return min(max_delay, max(base, hinted))

    def _create_with_retry(self, client: Any, kwargs: dict[str, Any]) -> Any:
        from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError

        last_exc: Exception | None = None
        for attempt in range(self.max_retries):
            self._throttle()
            self._attempt.started = time.perf_counter()
            try:
                return client.chat.completions.create(**kwargs)
            except (RateLimitError, APIConnectionError, APITimeoutError) as exc:
                last_exc = exc
            except APIStatusError as exc:
                if exc.status_code != 429 and exc.status_code < 500:
                    raise
                last_exc = exc
            if attempt + 1 < self.max_retries:
                delay = self._retry_delay(last_exc, attempt, max_delay=self.max_retry_delay_sec)
                if delay >= 30.0:
                    print(
                        f"[llm] rate-limited, sleeping {delay:.1f}s "
                        f"(attempt {attempt + 1}/{self.max_retries})",
                        flush=True,
                    )
                time.sleep(delay)
        assert last_exc is not None
        raise last_exc

    def _compute_cost(
        self,
        prompt_tokens: int,
        completion_tokens: int,
        cached_prompt_tokens: int = 0,
    ) -> float:
        cached = min(max(cached_prompt_tokens, 0), prompt_tokens)
        uncached = max(prompt_tokens - cached, 0)
        return (
            uncached * self.input_cost_per_1m
            + cached * self.cache_hit_cost_per_1m
            + completion_tokens * self.output_cost_per_1m
        ) / 1_000_000.0

    def complete(
        self,
        prompt: str,
        choices: Sequence[str],
        passage_ids: Sequence[str],
        *,
        live: bool = False,
        store: bool = True,
    ) -> LLMResponse:
        """Return cached response if present, otherwise call API only when live=True."""
        key = _cache_key(self.model_id, prompt, self.disable_thinking, self.reasoning_effort)
        with self._lock:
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
                latency_ms=float(cached_rec.get("latency_ms", 0.0)),
                cached=True,
            )

        if not live:
            raise RuntimeError(
                "Cache miss with live=False; set LIVE=1 and LLM_API_KEY to call API"
            )

        client = self._get_openai_client()
        kwargs: dict[str, Any] = {
            "model": self.model_id,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": prompt}],
        }
        if "mistral.ai" in self.base_url.lower():
            kwargs["extra_body"] = {"random_seed": 42}
        else:
            kwargs["seed"] = 42
        if self.disable_thinking:
            extra = dict(kwargs.get("extra_body") or {})
            extra["thinking"] = {"type": "disabled"}
            kwargs["extra_body"] = extra
        if self.reasoning_effort:
            extra = dict(kwargs.get("extra_body") or {})
            extra["reasoning_effort"] = self.reasoning_effort
            kwargs["extra_body"] = extra

        completion = self._create_with_retry(client, kwargs)
        # Time of the successful attempt only; quota waits are not model latency.
        latency_ms = (time.perf_counter() - self._attempt.started) * 1000.0
        raw_resp = (completion.choices[0].message.content or "").strip()
        usage = completion.usage
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cached_tok = int(getattr(usage, "prompt_cache_hit_tokens", 0) or 0)
        if cached_tok == 0:
            details = getattr(usage, "prompt_tokens_details", None)
            if details is not None:
                cached_tok = int(getattr(details, "cached_tokens", 0) or 0)
        cost_usd = self._compute_cost(p_tok, c_tok, cached_prompt_tokens=cached_tok)

        record = {
            "cache_key": key,
            "model_id": self.model_id,
            "disable_thinking": self.disable_thinking,
            "reasoning_effort": self.reasoning_effort,
            "prompt": prompt,
            "passage_ids": list(passage_ids),
            "raw_response": raw_resp,
            "prompt_tokens": p_tok,
            "cached_prompt_tokens": cached_tok,
            "completion_tokens": c_tok,
            "cost_usd": cost_usd,
            "latency_ms": round(latency_ms, 1),
        }
        if store:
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

    def ask_freeform(self, prompt: str) -> tuple[str, float, int, int, float]:
        """Run an uncached live free-text completion using the configured provider."""
        client = self._get_openai_client()
        kwargs: dict[str, Any] = {
            "model": self.model_id,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": prompt}],
        }
        if "mistral.ai" in self.base_url.lower():
            kwargs["extra_body"] = {"random_seed": 42}
        else:
            kwargs["seed"] = 42
        if self.disable_thinking:
            extra = dict(kwargs.get("extra_body") or {})
            extra["thinking"] = {"type": "disabled"}
            kwargs["extra_body"] = extra
        if self.reasoning_effort:
            extra = dict(kwargs.get("extra_body") or {})
            extra["reasoning_effort"] = self.reasoning_effort
            kwargs["extra_body"] = extra

        completion = self._create_with_retry(client, kwargs)
        # Time of the successful attempt only; quota waits are not model latency.
        latency_ms = (time.perf_counter() - self._attempt.started) * 1000.0
        raw_resp = (completion.choices[0].message.content or "").strip()
        usage = completion.usage
        p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
        c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
        cached_tok = int(getattr(usage, "prompt_cache_hit_tokens", 0) or 0)
        cost_usd = self._compute_cost(p_tok, c_tok, cached_prompt_tokens=cached_tok)
        return raw_resp, cost_usd, p_tok, c_tok, latency_ms
