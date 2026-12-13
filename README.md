# Argus — Graph-Augmented Agreement Review on HydraDB & SelfGraph

**Argus** parses commercial agreements (NDAs and merger agreements) into sections, clauses, defined terms, and cross-references, stores that structure in **HydraDB** (`0.5.0`) through **SelfGraph** (`0.3.0`), and combines hybrid retrieval (BM25 + local ONNX embeddings) with anchored 1-hop graph walks so every clause verdict shows the exact graph path and source passages behind it.

Both the **live web product** (`app/`) and the **benchmark harness** (`benchmark/`) execute the exact same `core/` library.

## Verified Benchmark Results (`ContractNLI`)

All metrics below are generated directly from `benchmark/results/cnli_*_summary.json` via `python -m benchmark.verify --sync-readme` (paired 10,000-resample bootstrap 95% confidence intervals and exact two-sided McNemar p-values).

Current committed/cached run (`dev200_n30`, model `openai/gpt-oss-20b`, `LLM_REASONING_EFFORT=low`, retrieval `top_k=2`, `alpha=0.5`, `hops=1`, `passages_per_hop=2`, `token_budget=4000`); full 200-example `dev200` across all 5 systems is queued and running:

<!-- ARGUS_RESULTS_START -->
| System | N | Accuracy | Macro-F1 | Evid. Recall | Tokens | Ret+Graph p50 (ms) | Cost/Q ($) | Ours vs Base (95% CI) | McNemar p |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |
| `hybrid` | 30 | 56.67% | 0.4621 | 0.7389 | 338.2 | 0.5 | $0.000093 | +10.00 pp [+0.00, +20.00] | 0.2500 |
| `graph_off` | 30 | 56.67% | 0.4621 | 0.7389 | 338.2 | 0.6 | $0.000093 | +10.00 pp [+0.00, +20.00] | 0.2500 |
| `ours` | 30 | 66.67% | 0.5176 | 0.8379 | 550.0 | 20.3 | $0.000120 | baseline target | - |
<!-- ARGUS_RESULTS_END -->

See [benchmark/README.md](benchmark/README.md) for reproduction from a fresh clone (`$0` cache replay or `LIVE=1`), and [benchmark/PREREGISTRATION.md](benchmark/PREREGISTRATION.md) for the pre-registered rules and Hour-12 amendment.

## Architecture

```text
Agreement (.txt / EDGAR HTML)
   └─► core/parser/      Generic section, clause, "Term" means, & Section cross-ref parser ($0 LLM cost)
         ├─► core/graph/     SelfGraph extraction + HydraDB 0.5.0 (:Entity / :RELATES, indexed id seeks)
         ├─► core/retrieve/  Hybrid (BM25 + minishlab/potion-base-8M ONNX) + anchored HydraDB 1-hop walks
         ├─► core/answer/    Unified prompt template + OpenAI-compatible CachedLLMClient (JSONL audit log)
         ├─► benchmark/      ContractNLI (and legacy MAUD) harness, stats, leak guard, test_lock, verify
         └─► app/            FastAPI API + UI (Clause Report, Ask, Upload, Definition Explorer, /api/verify)
```

## Course Changes & Pre-registration Transparency

- **Hour-12 Kill Check (`MAUD` → `ContractNLI`)**: Under the pre-registered Hour-12 gate (`benchmark/PREREGISTRATION.md`), `ours` needed at least a `+5.0` percentage point accuracy lead over `hybrid` on MAUD `dev`. On `MAUD` `dev200_n50` (`openai/gpt-oss-20b`), `ours` scored `40.0%` vs `hybrid` `46.0%` (`-6.0 pp`), even though graph expansion improved evidence recall (`0.6364` vs `0.5317`). Per the pre-registered fallback rule, we switched to **ContractNLI** reusing the exact same `core/` parser, HydraDB graph builder, and retrieval engine, after adding a generic single-level NDA header fallback to `core/parser/agreement_parser.py`.
- **LLM Provider Switch**: Started with DeepSeek/Mistral config in `.env` and switched before Hour-12 freeze to Groq `openai/gpt-oss-20b` (`LLM_REASONING_EFFORT=low`) so every baseline and `ours` run uses identical model settings (`temperature=0.0`, `seed=42`, same prompt and 4,000-token context budget).
- Full engineering log: [docs/CHALLENGES.md](docs/CHALLENGES.md).

## Product & 512 MB Container Deployment

The FastAPI server (`app/main.py`) runs in a single container (`deploy/Dockerfile`) alongside HydraDB `0.5.0` (`graph-node`), pre-seeded with public ContractNLI dev NDAs (`app/bundled_samples.json`):

1. **Clause Report**: 17-point NDA checklist with `Entailment` / `Contradiction` / `NotMentioned` verdicts, expandable HydraDB walk paths (`Clause -> USES_TERM -> Term -> DEFINED_BY -> Clause`), and `$0` cache replay or live evaluation.
2. **Ask a Question**: Free-text questions over any loaded or uploaded agreement, citing `[source_id]` passages (`$0` extractive fallback when `live=false` or no `LLM_API_KEY` is configured).
3. **Upload Agreement**: Paste plain text/EDGAR HTML or upload `.txt`/`.html` (up to `512 KB`), serialized through a single-upload ingest lock into HydraDB.
4. **Definition Explorer & Live Parity**: Browse extracted `DefinedTerm` usages across clauses, inspect committed benchmark wins and misses, and run `GET /api/verify` to compare live HydraDB retrieval passage IDs against recorded benchmark outputs.

### Local Quickstart

```bash
uv sync --extra dev
.venv/Scripts/pytest.exe -v          # Windows (or pytest -v on Linux/macOS)
make demo                            # Builds and runs the 512 MB HydraDB+FastAPI container on :8080
```

Measured locally with `docker stats --no-stream` under `--memory=512m --cpus=1`: **`194.1 MiB / 512 MiB` (`37.91%`), `0.89%` CPU** with 5 pre-loaded agreements plus a live uploaded NDA.

### Render Blueprint Deployment

- [render.yaml](render.yaml) configures a free Docker web service (`healthCheckPath: /healthz`, `ARGUS_NAMESPACE=argus-cnli`, `ARGUS_DAILY_SPEND_CAP_USD=2.0`). Set `LLM_API_KEY` in the Render dashboard when creating the Blueprint.
- First load on Render's free tier may take ~45–60 seconds while HydraDB initializes if the service has slept. Setting GitHub repository variable `RENDER_DEMO_URL` activates [.github/workflows/keep-awake.yml](.github/workflows/keep-awake.yml) (`*/10 * * * *`).

## Go-to-Market & Business Case (Hypotheses)

Target buyers for contract review where defined-term and cross-reference provenance matter:

| Segment | Current Workflow | Argus Value Proposition |
| --- | --- | --- |
| M&A Associates (Law Firms) | Manual first-pass read of new NDAs and merger drafts | Instant 17-point (or custom checklist) scan with clause paths and cited source text |
| Firm Knowledge Management | Manual curation of internal precedent databases | Automated clause/definition indexing into a queryable knowledge graph |
| Corporate Development & In-House Legal | Comparing counterparty paper against fallback positions | Interactive Q&A and cross-reference traversal in seconds |
| Deal-Terms Data Providers | Analyst coding of market agreements | High-recall clause extraction for human verification |

**Pricing hypotheses to validate post-hackathon** (not yet tested with paying customers): per-seat monthly SaaS for legal teams, or per-agreement metered API pricing for data providers.

## Limitations

- **Evaluation scope**: Current committed summary covers `dev200_n30` (`n=30`, 3 systems: `hybrid`, `graph_off`, `ours`); full 200-example `dev200` (`5` systems) is running under Groq free-tier rate limits (`16s/request`), and the ContractNLI `test` split (`2,091` examples) has not been touched (`test_lock.json` remains clean until freeze).
- **Document formats**: Supports plain text and EDGAR HTML; scanned PDFs requiring OCR are out of scope.
- **Public demo confidentiality**: Do **not** upload confidential agreements to the hosted demo; third-party free-tier inference providers may log API requests under their terms.
- **Render free-tier disk**: Container restarts wipe `/tmp/hydradb/store`, so uploaded agreements are ephemeral while the bundled library reloads on boot.

## Dataset Attribution & License

- **Code License**: [Apache-2.0](LICENSE)
- **ContractNLI**: Stanford NLP ([paper](https://arxiv.org/abs/2110.01799), CC-BY-4.0)
- **MAUD**: The Atticus Project ([paper](https://arxiv.org/abs/2301.00876), CC-BY-4.0)
- **Graph Stack**: [HydraDB](https://github.com/hydra-db/hydradb) (`0.5.0`) & [SelfGraph](https://github.com/hydra-db/selfgraph) (`0.3.0`)
