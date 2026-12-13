# Argus Benchmark Suite (`benchmark/`)

Self-contained evaluation harness comparing flat RAG baselines against HydraDB + SelfGraph clause-graph retrieval under identical prompts, model settings, and token budgets.

## Five Evaluated Systems

| System | Retrieval Method | Purpose |
| --- | --- | --- |
| `vector` | Dense cosine similarity (`minishlab/potion-base-8M`, 256-dim ONNX) | Standard RAG baseline |
| `hybrid` | Normalized BM25 + dense score mix (`alpha=0.5`, `top_k=2`) | Strong lexical + semantic baseline |
| `graph_off` | Our pipeline with HydraDB walk disabled | Measures direct contribution of graph edges |
| `same_budget` | Hybrid seeds + equal extra count from adjacent clauses in the same section | Controls for extra context tokens vs graph edges |
| `ours` | Hybrid seeds (`top_k=2`) + anchored 1-hop HydraDB traversal (`USES_TERM -> DEFINED_BY`, `REFERS_TO -> CONTAINS`, anti-hub filtered, `passages_per_hop=2`) | Submitted Argus system |

## Frozen Hyperparameters

- Dataset: **ContractNLI** (`CONTRACTNLI_DATA_DIR`, default `D:\argus-data\contract-nli\extracted\contract-nli`)
- Retrieval: `top_k=2`, `alpha=0.5`, `hops=1`, `passages_per_hop=2`, `token_budget=4000` (`cl100k_base`)
- LLM: `openai/gpt-oss-20b`, `temperature=0.0`, `seed=42`, `LLM_REASONING_EFFORT=low`
- Prompt: Single shared `core/answer/prompt.py` template with `["Entailment", "Contradiction", "NotMentioned"]`

## Reproduce From a Fresh Clone (`$0` Cache Replay)

1. Install dependencies:
   ```bash
   uv sync --extra dev
   ```
2. Start HydraDB `0.5.0` and ingest ContractNLI `dev` agreements into namespace `argus-cnli` (or `all` for `dev` + `test`):
   ```bash
   make -C benchmark setup-db
   make -C benchmark graph-dev
   ```
3. Run cached evaluation (`$0` API cost — reads `benchmark/cache/llm/*.jsonl` using exact `(model_id, disable_thinking, reasoning_effort, prompt)` SHA-256 keys):
   ```bash
   # Replay all 5 systems + compute stats
   make -C benchmark eval SPLIT=dev200
   # Or replay the committed 30-question slice
   .venv/Scripts/python.exe -m benchmark.contract_nli --eval --split dev200 --limit 30 --system hybrid
   .venv/Scripts/python.exe -m benchmark.contract_nli --eval --split dev200 --limit 30 --system graph_off
   .venv/Scripts/python.exe -m benchmark.contract_nli --eval --split dev200 --limit 30 --system ours
   .venv/Scripts/python.exe -m benchmark.stats --split dev200_n30
   ```
4. Verify zero drift between `benchmark/results/*.json` and `README.md`:
   ```bash
   make -C benchmark verify SPLIT=dev200 LIMIT=30
   ```

To bypass the LLM cache and hit a live OpenAI-compatible endpoint configured in `.env`, pass `LIVE=1`:
```bash
make -C benchmark eval SPLIT=dev200 LIVE=1
```

## Statistical Rigor & Anti-Tampering Guards

- **Paired Bootstrap 95% CIs (`benchmark/stats.py`)**: `10,000` paired resamples (`seed=42`) aligned by `example_id`.
- **Exact McNemar Test (`benchmark/stats.py`)**: Two-sided exact binomial test (`math.comb`) over `(ours_only, base_only)` discordant pairs.
- **Leak Check (`assert_no_leak` in `benchmark/contract_nli.py`)**: Fails immediately if `example_id` leaks into a prompt, if duplicate passage IDs appear, or if any retrieved passage `source_id` originates outside the target NDA (`valid_source_ids`).
- **Single-Run Test Lock (`benchmark/test_lock.json`)**: `enforce_test_lock` blocks repeated `--split test --live` evaluations per system unless an explicit `--rerun-reason "<reason>"` is supplied.
- **Cross-File Verification (`benchmark/verify.py`)**: Fails CI if `cnli_*_summary.json`, per-system `cnli_*_<system>.json` prediction files, or the root `README.md` table disagree.
