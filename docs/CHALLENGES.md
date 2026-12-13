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
