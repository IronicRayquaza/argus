# Challenges and Fixes Log

Running log of engineering challenges encountered while building **Argus** and how each was solved (also serves as the outline for the technical walkthrough video).

## 1. SelfGraph 0.3.0 vs HydraDB 0.4.0 Version Mismatch & Plaintext Startup
- **Problem:** `selfgraph==0.3.0` enforces `_MIN_VERSION = (0, 5, 0)` in `selfgraph/stores/hydradb.py` and rejects HydraDB `0.4.0` with `unsupported_store_version`. Additionally, HydraDB `0.5.0` exits immediately on startup unless TLS certificates or `GRAPH_ALLOW_PLAINTEXT=true` plus node/cell/auth-token environment variables are provided.
- **Fix:** Switched the container image from `0.4.0` to `ghcr.io/hydra-db/hydradb:0.5.0` (which also resolves upstream issue #177 stack-overflow on writes) and configured local loopback startup with `GRAPH_ALLOW_PLAINTEXT=true`, `GRAPH_AUTH_TOKEN_FILE`, `GRAPH_NAMESPACE`, `GRAPH_ID`, `GRAPH_CELL_ID`, `GRAPH_CELLS`, `GRAPH_NODE_ID`, `GRAPH_ADVERTISED_BOLT_ADDR`, and `GRAPH_BOLT_NODE_ADDRESSES`. Verified `/readyz` HTTP 200 on port `9090`, `insert.text` + `insert.facts`, `retrieve`, and `run_cypher`.

## 2. HydraDB OpenCypher Label & Aggregation Constraints
- **Problem:** Calling `run_cypher("MATCH (n) RETURN count(n) AS cnt")` against HydraDB 0.5.0 fails because HydraDB requires labeled node patterns (`:Entity`) and `count(*)` rather than unlabeled `count(n)`. Also, SelfGraph `RelationInput` requires canonicalized `entity_id(type, name)` endpoints rather than raw display names.
- **Fix:** Use `selfgraph.entity_id(type, name)` for all `EntityInput`/`RelationInput` endpoints and write all Cypher queries with explicit node labels (`MATCH (n:Entity) ...`) and `count(*)`.

## 3. ContractNLI Fallback Archive Invalid Windows Path Entry
- **Problem:** `Expand-Archive` on Windows failed when extracting the fallback `contract-nli.zip` because one legacy raw entry contains a Windows drive colon (`contract-nli/raw/T:\proc_notices\...`).
- **Fix:** Extracted with Python `zipfile` sanitizing `:` in path segments (`613/613` files extracted, `0` skipped).

## 4. MAUD EDGAR Contract Formatting Artifacts
- **Problem:** Raw MAUD `.txt` merger agreements contain UTF-8 BOM (`\ufeff`), smart/curly quotes (`“` `”` `‘` `’`), inline page numbers, and multi-page Tables of Contents listing every Article/Section title before the body begins. Naive regexes either match TOC lines as empty sections or miss defined terms wrapped in curly quotes.
- **Fix:** Normalize BOM and smart quotes before scanning, detect and skip the Table of Contents block before segmenting body sections, and handle optional parentheticals (e.g. `"Term" (or "Terms") means`) in generic definition extraction.

## 5. HydraDB `AllVertexScan` on String `sid` & Bulk Corpus Ingest Speed
- **Problem:** Filtering Cypher queries on string `c.sid IN $seed_sids` triggered `AllVertexScan` (`full_scan: true`) in HydraDB `0.5.0` as the graph grew, and running `SelfGraph.insert.facts()` across multiple entity/relation batches took `28.14s` on `contract_0.txt` (`712` entities, `3,021` relations) while growing memory to `1.93 GiB` due to per-batch `_SgEntityKey`/`Evidence` resolution overhead. Also, HydraDB `UNWIND` rejects literal constants (`'Entity'`, `true`) inside `SET` (`UNWIND vertex SET values must read fields from the row map`).
- **Fix:** Switched all traversal queries in `core/graph/cypher.py` to seek on HydraDB's indexed integer surrogate key `n.id` (`_sk(ns, sid)`) instead of string `n.sid`, kept `insert.facts(..., resolver="exact", contradiction="off")` for live single-agreement parity, and added `ingest_agreement_bulk()` using `UNWIND` row maps matching the exact `:Entity`/`:RELATES` schema. Corpus ingestion dropped from `28.14s/contract` to `~1.9s/contract` (`152` contracts / `109,688` entities / `407,423` relations ingested in `297.6s`).

## 6. Local CPU Embedding Bottleneck & Render 512 MB RAM Constraint
- **Problem:** `BAAI/bge-small-en-v1.5` via `fastembed` at default `batch_size=256` spiked to `5.2 GB` RAM and took `~160s` for a single contract (`460` clauses), and even `batch_size=16, threads=8` took `8.40s` per `32` clauses (`~120s/contract`), which would blow past Render's `512 MB` RAM limit on live uploads.
- **Fix:** Switched `LocalEmbedder` to `minishlab/potion-base-8M` (`30 MB` footprint, `dim=256`, `0.09s` for all `460` clauses of `contract_0.txt` on CPU — ~1,700x faster and well inside Render's `512 MB` RAM cap), and keyed embedding `.npy` cache files by `{model_slug}__{agreement_id}.npy`.

## 7. MAUD Non-Unique `id` Column & Multi-Label `subquestion` Schema
- **Problem:** In `MAUD_dev.csv`, `id` is a question/spec identifier (`144` unique IDs across `6,753` rows) rather than a unique row key, and `10` multi-label questions encode binary `subquestion` + `label` (`0`/`1`) rows while storing raw comma-joined combinations (up to `74` unique strings) in `answer`.
- **Fix:** Keyed `dev_slice_200.json` by deterministic CSV row index (`dev_{idx}`), and aligned `benchmark/dataset.py` to use `["No", "Yes"]` + `label` (`1`/`0`) for rows with `subquestion != "<NONE>"`, reserving `answer` for the `82` single-choice `<NONE>` questions.

## 8. Hour-12 Kill-Check Pivot to ContractNLI & Generic NDA Parsing
- **Problem:** Even after anti-hub filtering and balanced `REFERS_TO` ranking (which lifted MAUD `dev200` evidence recall from `0.5317` to `0.6364`), `ours` trailed `hybrid` on MAUD accuracy (`40.0%` vs `46.0%` on `n=50`, `openai/gpt-oss-20b`), failing the pre-registered `+5.0` Hour-12 kill gate due to cryptic ABA shorthand question strings and distracting adjacent clauses on `abridged` rows. Additionally, NDAs frequently use single-level numbering (`1. Definitions.`, `Clause 2`) rather than two-level `1.1` numbering.
- **Fix:** Executed the pre-registered Hour-12 pivot to **ContractNLI** (`benchmark/contract_nli.py`), reusing the exact same `core/` pipeline, and generalized `core/parser/agreement_parser.py` with a single-level header fallback (only triggered when `< 5` two-level headers exist) plus `Clause`/`Paragraph` cross-references.

## 9. Live `/api/verify` Parity Catch on Hypothesis Query Formulation
- **Problem:** When first wiring `tests/test_app.py::test_live_hydradb_parity_and_ui_served`, live `GET /api/verify` returned HTTP `500` (`0/5` passage-ID matches) against `benchmark/results/cnli_dev200_n30_ours.json`. Inspecting the mismatch showed `benchmark/contract_nli.py` queries the retriever with raw `ex.hypothesis` while `app/service.py` initially passed the wrapped LLM question (`"Does the NDA entail this hypothesis (...)? Hypothesis: ..."`).
- **Fix:** Updated `app/service.py` (`run_report` and `verify_parity`) to pass `hyp["hypothesis"]` to retrieval and `format_hypothesis_question(...)` to `build_prompt(...)`. Live HydraDB parity immediately rose to `5/5` (`matched: 5, checked: 5`) and cached `$0` report lookups matched exact prompt SHA-256 keys.

## 10. Packaging HydraDB `0.5.0` + FastAPI Inside Render's 512 MB Free-Plan Limit
- **Problem:** Deploying on Render's free tier requires running both `graph-node` (HydraDB `0.5.0`) and Python/FastAPI/ONNX inside a single `512 MB` container whose ephemeral disk is wiped on every restart.
- **Fix:** Built `deploy/Dockerfile` on `ghcr.io/hydra-db/hydradb:0.5.0` (`Ubuntu 24.04`, Python `3.12`), pre-warmed `minishlab/potion-base-8M` into `/argus/.cache/fastembed` during Docker build, set `OMP_NUM_THREADS=1` and `MALLOC_ARENA_MAX=2`, bundled 5 public ContractNLI dev NDAs (`app/bundled_samples.json`), and launched a single `uvicorn` worker after `/readyz` succeeds in `deploy/start.sh`. Measured under `docker stats --memory=512m --cpus=1`: **`194.1 MiB / 512 MiB` (`37.91%`), `0.89%` CPU** with 5 library NDAs + 1 live upload + Q&A active.

## 11. The Graph Was Not Earning Its Place on Single NDAs
- **Problem:** Argus tied hybrid search on `test50` (76% each). A training-split study found no graph ranking that clearly beat hybrid when both read the same amount of text. Writes also bypassed SelfGraph through hand-written Cypher, so its schema, evidence, and time features went unused.
- **Fix:** We kept the result and stopped tuning. Every write now goes through `insert.facts` with a strict schema and clause evidence (0.3-0.5 s per NDA on average), and all 100 recorded passage lists still match. The graph now also does what an index does not: it keeps dated versions of each section and finds the clauses a change affects.

## 12. An Impact Report That Flagged Too Much
- **Problem:** The first version treated the whole Definitions section as changed, so redefining "Representatives" flagged every clause that used "Confidential Information".
- **Fix:** Compare each term's own definition paragraph and walk back only from terms that really changed. A test checks both the expected and the excluded sections.

## 13. Uploads Were Visible to Everyone
- **Problem:** Uploaded contracts appeared in every visitor's list, and one slow model call blocked all other requests.
- **Fix:** Uploads belong to a browser session, can be deleted, and expire. Requests run in a thread pool, and private contract text is never written to the answer cache.

## 14. `make verify` Failed After `make eval`
- **Problem:** The README table included latency, which changes on every run, and the dataset path in `.env` was read too late to have any effect.
- **Fix:** The table holds only repeatable numbers, `verify` recomputes accuracy from gold and predicted answers, and evaluation loads any missing agreements itself.

## 15. Keeping the Graph Alive in 512 MB
- **Problem:** Uploading several long contracts pushed memory close to the 512 MB limit. If HydraDB stopped, the site kept running without a graph.
- **Fix:** Bounded HydraDB's caches, capped live uploads at 20, and made the container exit when either process stops so the host restarts both.
