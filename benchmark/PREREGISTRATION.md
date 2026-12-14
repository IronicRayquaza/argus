# Argus Benchmark Pre-Registration

Registered **before any dev evaluation run** (Hour 0–4) to enforce zero overtuning, fair baselines, and reproducible evaluation.

## 1. Benchmark, Splits, and Schedule

- **Primary Benchmark:** MAUD (Merger Agreement Understanding Dataset, Wang et al., 2023, CC BY 4.0) — expert-labelled deal-point questions from the ABA 2021 Public Target Deal Points Study across 152 real merger agreements.
- **Official Split Counts:**
  - `train`: `25,827` examples
  - `dev`: `6,753` examples (`3,471` `main`, `2,526` `abridged`, `756` `rare_answers`)
  - `test`: `6,651` examples (`3,896` `main`, `2,755` `abridged`, `6,651/6,651` mapped to full contract `.txt` files)
- **Dev Usage:** Iteration and grid selection use a fixed deterministic **200-question stratified dev slice** (`seed = 42`, stratified across deal-point category and `data_type` on real-contract rows). Every dev run is appended to `benchmark/results/dev_runs.jsonl`.
- **Hour-12 Kill Check:** On dev under pre-registered settings, **Ours (Argus)** must lead **Hybrid RAG** by at least **+5.0 accuracy points**. If not, we pivot the exact same parser, graph model, and evaluation harness to the same-industry fallback (**ContractNLI**) and document the switch and reason in `README.md`.
- **Hour-30 Freeze & Single Test Run:** All configuration and hyperparameters are frozen and committed before touching `MAUD_test.csv`. The official test split is evaluated **once**, recorded in `benchmark/test_lock.json` (git commit hash + timestamp). Any subsequent test run requires `--rerun-reason`, which is printed verbatim in `README.md`.

## 2. Systems Compared (5 Rows)

All five systems share the exact same agreement chunking, local embedding model, LLM, prompt template, decoding parameters, and context token budget.

| System | Description | Purpose |
| --- | --- | --- |
| **Vector RAG** | Dense retrieval over agreement clauses with local embeddings, top-k tuned on dev | Standard vector baseline |
| **Hybrid RAG** | BM25 + dense vector reciprocal/weighted fusion (`alpha` and `top_k` tuned on dev) | Strong non-graph baseline |
| **Ours (graph off)** | Full Argus pipeline with defined-term and cross-reference HydraDB expansion disabled | Isolates contribution of graph traversal |
| **Same-budget control** | Full Argus pipeline where the extra graph-expansion token budget is filled with neighboring/non-graph chunks | Controls for context length vs. graph structure |
| **Ours (Argus)** | Hybrid retrieval seeds followed by anchored 1-hop/2-hop Cypher expansion in HydraDB `0.5.0` / SelfGraph `0.3.0` (`Clause -[:USES_TERM]-> DefinedTerm <-[:DEFINES]- Clause` and `Clause -[:REFERS_TO]-> Section -[:CONTAINS]-> Clause`) | Submitted graph-augmented system |

## 3. Metrics and Statistical Tests

- **Primary Metric:** Exact-match accuracy on the official MAUD test split — overall, per ABA deal-point category, and per `data_type` (`main` vs `abridged`).
- **Secondary Metrics:**
  - Macro-F1 per question
  - Evidence recall (share of gold deal-point excerpt tokens/passages covered by retrieved/cited `source_id` passages)
  - Cost per question (USD, input tokens, output tokens logged per LLM call)
  - Latency per question (`p50` and `p95`, decomposed into retrieval, HydraDB graph walk, and LLM call time)
  - One-time graph build time and USD cost (`$0` LLM extraction cost; deterministic parser + `SelfGraph.insert.facts`)
- **Statistical Significance:**
  - Paired bootstrap 95% confidence intervals (`10,000` resamples, `seed = 42`)
  - Exact McNemar tests for **Ours (Argus)** vs. each baseline and ablation

## 4. Fixed Experimental Controls

- **Graph Engine & SDK:** HydraDB `0.5.0` (`ghcr.io/hydra-db/hydradb:0.5.0`) + SelfGraph `0.3.0`.
- **Context Token Budget:** `4,000` tokens per question across all 5 systems.
- **Decoding:** `temperature = 0.0`, `seed = 42`.
- **LLM Policy:** `mistral-small-2603` / `mistral-small-latest` (Mistral Small 4) via Mistral Experiment free tier (`$0` actual spend; equivalent commercial list price `$0.15` input / `$0.60` output per 1M tokens, 1 RPS throttle) using our OpenAI-compatible client (`LLM_BASE_URL=https://api.mistral.ai/v1`, `LLM_MODEL`, `LLM_API_KEY`). Switched from `deepseek-flash` before any dev LLM run so the entire benchmark and live demo run at `$0` API spend. Cache keys include `model_id` and `disable_thinking` so responses never mix. Any subsequent model switch requires a practical availability/pricing reason and disclosure in `README.md`.
- **Fixed Prompt Template:** Identical closed-set multiple-choice prompt used by all 5 systems:

```text
You are an expert M&A corporate attorney reviewing a merger agreement.
Answer the deal-point question using ONLY the provided agreement excerpts and defined-term/cross-reference context.
Select the single exact option from the allowed choices below.

Question: {question}

Allowed Choices:
{choices_formatted}

Context Passages:
{context}

Respond with valid JSON only:
{"answer": "<exact option string from Allowed Choices>", "cited_source_ids": ["<source_id>", ...], "rationale": "<one concise sentence citing the clause/definition>"}
```

## 5. Pre-Registered Tuning Grid

Only the following bounded grid is evaluated on the 200-question dev slice; each system's best dev configuration is selected automatically by the evaluation script. No other parameters are tuned.

- `top_k`: `[4, 6, 8]`
- `hybrid_alpha`: `[0.3, 0.5, 0.7]` (Hybrid RAG, Ours, and controls)
- `graph_hops`: `[1, 2]` (Ours only)
- `passages_per_hop`: `[2, 4]` (Ours only)

## 6. Integrity and Anti-Leakage Rules

1. **Zero Test Peek:** Individual test questions, answers, and gold excerpts are never inspected before the Hour-30 freeze.
2. **Generic Parser Only:** `core/parser/` uses only generic legal structure rules (`"X" means`, `shall mean`, `has the meaning`, inline `(the "X")`, `Section N.N`, `Article IV`). No MAUD-question-specific rules, keywords, or few-shot examples from dev/test are permitted.
3. **Automated Leak Check:** `make eval` asserts that no gold excerpt text or gold answer metadata leaks into retrieval prompts unless organically retrieved from the full agreement text.
4. **Full Reproducibility:** Every LLM prompt/response is cached in `benchmark/cache/llm/`, and `make verify` asserts every number in `README.md` and the live product matches `benchmark/results/*.json`.

## 7. Hour-12 Kill-Check Amendment (Pivot to ContractNLI)

- **Observed MAUD Dev Results:** Under pre-registered settings before the Hour-12 gate, `ours` trailed `hybrid` on accuracy across two models (`openai/gpt-oss-120b` `n=13`: `38.5%` vs `46.2%`; `openai/gpt-oss-20b` `n=50`: `40.0%` vs `46.0%`), failing the `+5.0` accuracy-point kill gate.
- **Pre-Registered Fallback Activated:** As specified in Section 1, we pivot the identical `core/parser`, `core/graph`, `core/retrieve`, and `core/answer` pipeline to **ContractNLI** (Koreeda & Manning, EMNLP 2021, CC BY 4.0):
  - Splits: `train` (`423` NDAs / `7,191` pairs), `dev` (`61` NDAs / `1,037` pairs, using a stratified `dev200` slice `seed=42`), `test` (`123` NDAs / `2,091` pairs).
  - Choices: `["Entailment", "Contradiction", "NotMentioned"]`.
  - Metrics: Exact-match accuracy, 3-class Macro-F1, `NotMentioned` F1 (abstention), and Evidence Recall against gold spans.
  - Pre-registered NDA grid: `top_k in {2, 3, 4}`, `hybrid_alpha in {0.3, 0.5, 0.7}`, `graph_hops in {1, 2}`, `passages_per_hop in {2, 3}`.

## 8. Model Alignment Note (`dev50` Free-Tier Slice)

- **Model Switch (`openai/gpt-oss-20b` → `openai/gpt-oss-120b`):** After hitting Groq free tier's 200,000 tokens/day cap on `openai/gpt-oss-20b` (`Used: 199,339 / 200,000` during `dev200`), we switched `LLM_MODEL` to `openai/gpt-oss-120b` (`LLM_REASONING_EFFORT=low`) and added a stratified 50-example slice (`benchmark/cnli_dev_slice_50.json`, `dev50`, `seed=42`) covering all 3 label classes so all 5 systems (`vector`, `hybrid`, `graph_off`, `same_budget`, `ours`) complete identically on the same model within Groq free tier's daily token cap.

## 9. Corrections (2026-12-14)

Nothing above was rewritten. These notes correct or add to it.

- **MAUD on `gpt-oss-120b` (Section 7):** `results/dev_runs.jsonl` records `n=20`, not `n=13`. See that file for the scores. The outcome, Argus behind hybrid, is unchanged.
- **Training-split check:** On 4,371 training questions with gold evidence, with text length held equal (350 to 800 tokens), graph rankings improved evidence recall over hybrid by at most about 0.3 points, and many variants were worse. We therefore stopped tuning retrieval, and the frozen settings did not change.
- **Amendment support** was added after `test50` started. It does not touch benchmark retrieval: all 100 recorded `ours` passage lists on `dev50` and `test50` are reproduced exactly by the new SelfGraph ingestion.
