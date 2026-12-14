# Argus Benchmark Suite (`benchmark/`)

Self-contained evaluation harness comparing flat RAG baselines against HydraDB + SelfGraph clause-graph retrieval under identical prompts, model settings, and token budgets.

## Five Evaluated Systems

| System | Retrieval Method | Purpose |
| --- | --- | --- |
| `vector` | Dense cosine similarity (`minishlab/potion-base-8M`, 256-dim ONNX) | Standard RAG baseline |
| `hybrid` | Normalized BM25 + dense score mix (`alpha=0.5`, `top_k=2`) | Strong lexical + semantic baseline |
| `graph_off` | Our pipeline with the HydraDB walk disabled (identical to `hybrid` by construction) | Measures direct contribution of graph edges |
| `same_budget` | Hybrid seeds + up to the same number of extra adjacent clauses, in any section | Controls for extra context tokens vs graph edges |
| `ours` | Hybrid seeds (`top_k=2`) + anchored 1-hop HydraDB traversal (`USES_TERM -> DEFINED_BY`, `REFERS_TO -> CONTAINS`, anti-hub filtered, `passages_per_hop=2`) | Submitted Argus system |

## Frozen Hyperparameters

- Dataset: **ContractNLI** (`CONTRACTNLI_DATA_DIR`, pointing to the extracted ContractNLI dataset directory containing `dev.json` and `test.json`)
- Retrieval: `top_k=2`, `alpha=0.5`, `hops=1`, `passages_per_hop=2`, `token_budget=4000` (`cl100k_base`)
- LLM: `openai/gpt-oss-120b`, `temperature=0.0`, `seed=42`, `LLM_REASONING_EFFORT=low`
- Prompt: Single shared `core/answer/prompt.py` template with `["Entailment", "Contradiction", "NotMentioned"]`

## Reproduce From a Fresh Clone (`$0` Cache Replay)

1. Install dependencies:
   ```bash
   uv sync --extra dev
   ```
2. Start HydraDB `0.5.0`. Evaluation loads the agreements it needs; `make -C benchmark graph` loads all of `dev` and `test` up front:
   ```bash
   make -C benchmark setup-db
   ```
3. Run cached evaluation at `$0` API cost (reads `benchmark/cache/llm/*.jsonl` using exact `(model_id, disable_thinking, reasoning_effort, prompt)` SHA-256 keys):
   ```bash
   # From the repository root (replays all 5 systems on dev50 + computes stats):
   make eval
   # Or specify a split / run from benchmark/:
   make -C benchmark eval SPLIT=dev50
   ```
4. Verify zero drift between `benchmark/results/*.json` and `README.md`:
   ```bash
   make verify
   # Or: make -C benchmark verify SPLIT=dev50
   ```

To bypass the LLM cache and hit a live OpenAI-compatible endpoint configured in `.env`, pass `LIVE=1`:
```bash
make eval LIVE=1
```

## Statistical Rigor & Anti-Tampering Guards

- **Paired Bootstrap 95% CIs (`benchmark/stats.py`)**: `10,000` paired resamples (`seed=42`) aligned by `example_id`.
- **Exact McNemar Test (`benchmark/stats.py`)**: Two-sided exact binomial test (`math.comb`) over `(ours_only, base_only)` discordant pairs.
- **Leak Check (`assert_no_leak` in `benchmark/contract_nli.py`)**: Fails immediately if `example_id` leaks into a prompt, if duplicate passage IDs appear, or if any retrieved passage `source_id` originates outside the target NDA (`valid_source_ids`).
- **Single-Run Test Lock (`benchmark/test_lock.json`)**: `enforce_test_lock` blocks repeated `--split test --live` evaluations per system unless an explicit `--rerun-reason "<reason>"` is supplied.
- **Cross-File Verification (`benchmark/verify.py`)**: Fails CI if `cnli_*_summary.json`, per-system `cnli_*_<system>.json` prediction files, or the root `README.md` table disagree.

## Latency

`python -m benchmark.latency` makes live, uncached calls on 20 dev questions per system and writes `results/latency_dev50.json`. Waiting for a provider's rate limit is excluded. The `llm_ms` values in the `test50` result files were recorded before that fix and include rate-limit waits, so they are not model latency.
