# Go-to-Market & Business Case — Argus

**Argus** answers two questions about a contract that has been amended: *what does it say today?* and *what else does this change affect?* Every answer links to the source clause.

---

## 1. The Problem

A signed contract rarely stays still. Amendments arrive as separate documents that say "Section 4 is amended by replacing...", and someone has to work out the current wording by hand. Ordinary document search stores the original and the amendment side by side and can return either one. It has no notion of which is in force.

Argus keeps a dated version of each section in HydraDB, so a question is answered from the wording in force on the chosen day. When a definition changes, it walks the graph backwards to list every clause that uses it, including clauses the amendment never mentions.

**What we can prove today:** this works in the live product and is covered by automated tests. **What we cannot claim:** that links make answers on single, unamended NDAs more accurate. On 50 held-out questions, Argus and a strong keyword + AI search both scored 76%.

---

## 2. Beachhead Wedge & Product Expansion

Argus starts with NDAs because they are frequent and short, then grows into contracts that are amended often:

| Phase | Workflow | What Changes Technically |
| --- | --- | --- |
| **Phase 1: Today (Wedge)** | **NDA review and amendments** — 17-point checklist, questions as of a date, change impact, PDF/TXT/HTML upload | Shipped on HydraDB `0.5.0` + SelfGraph `0.3.0` |
| **Phase 2: Next** | **M&A deal-point review** — 92-point ABA-style merger agreement extraction, fallback comparisons, and partner summary packets | Reuses the exact same `core/parser/` + `ArgusGraph` schema; adds multi-document portfolio comparison |
| **Phase 3: Platform** | **Firm Knowledge Management & CLM graphs** — cross-agreement "what's market" precedent indexing across thousands of executed deals | Extends `AG_ID -> HAS_SECTION -> CONTAINS -> Clause` across firm-wide HydraDB namespaces |

---

## 3. Target Buyer Segments

| Buyer Segment | Current Workflow | Core Pain Point | Argus Value Proposition |
| --- | --- | --- | --- |
| **In-House Legal & Corporate Development** | Triage dozens of counterparty NDAs per month before commercial/M&A talks | Slow turnaround delays sales/deal teams; hard to spot hidden carve-outs or survival extensions | A 17-point NDA check with clause citations, and the wording in force after each amendment |
| **M&A Associates at Law Firms** | Manual first-pass review of incoming NDAs and merger drafts for partner sign-off | High write-off risk on routine first-pass review; missed cross-references are costly | Lists the clauses each amendment affects, with the text to check |
| **Firm Knowledge Management (KM) Teams** | Analysts manually tag clauses across executed deals into precedent spreadsheets | Slow, incomplete indexing; definitions drift across templates | Automated **$0-LLM-cost** structural parsing (`Section`, `Clause`, `DefinedTerm`, `REFERS_TO`) directly into a queryable graph |
| **CLM & Deal-Terms Data Providers** | Pay attorneys to code market agreements line by line for benchmarks | High per-agreement labor cost and slow throughput | Automated, cited first pass ready for human verification |

---

## 4. Measured Unit Economics & Pricing Hypotheses

> **Note:** Infrastructure and inference costs below are measured directly from our benchmark and container telemetry. Pricing tiers are **commercial hypotheses to validate with design partners** post-hackathon, not yet proven willingness-to-pay.

### Measured Cost Structure
- **Graph construction & embeddings:** **$0.00 / agreement** (deterministic legal parser + SelfGraph `0.3.0` structural extraction + local CPU `minishlab/potion-base-8M` ONNX embeddings—zero extraction LLM calls, zero GPU required).
- **Inference cost (`openai/gpt-oss-120b`):** **$0.000124 / question** (`~$0.0021` for a full 17-point NDA review).
- **Hosting footprint:** **about 210 MiB RAM idle** inside a single `512 MB` container running HydraDB `0.5.0`, ONNX embeddings, FastAPI, and the static UI. Confidential use also needs a privately hosted model, because the public demo sends questions to a third-party AI provider.

### Pricing Hypotheses (Anchored to Legal AI Market Norms)
1. **Self-Serve / Boutique Legal Teams (SaaS):** **$149–$299 / seat / month** (benchmarked well below $400–$1,000+/seat/mo enterprise legal copilots, paying for itself if it saves a single associate 30 minutes per month).
2. **Mid-Size & AmLaw Firms (Private VPC License):** **Annual platform license** (`$1,500–$3,000 / month` base + per-seat tier) running inside the firm's own AWS/Azure VPC with customer-owned LLM endpoints so client NDA/M&A paper never touches third-party training logs.
3. **CLM & Deal-Data Vendors (Metered API):** **$0.50–$2.00 / agreement** for structured graph ingestion + checklist extraction at >95% gross margin over raw inference.

---

## 5. Distribution & Go-to-Market Motion

1. **Product-Led Wedge (Public Playground):** Let any lawyer upload a redacted/public NDA PDF and apply a real amendment, so they can judge the affected-clause list against their own reading.
2. **Design-Partner Pilots (Weeks 1–4):** Onboard 5–10 boutique M&A practices and high-velocity SaaS legal teams (`Series B–D` in-house counsel) reviewing 30+ third-party NDAs/month. Deploy inside their VPC in <15 minutes using our single-container Docker image.
3. **Workflow Embed (Months 2–4):** Meet lawyers inside **Microsoft Word** (side-pane redline + definition viewer) and **CLM inboxes** (Ironclad, DocuSign CLM, Google Workspace / Outlook intake) so Argus never requires switching to a separate portal.

---

## 6. Competitive Positioning

| Alternative | Strength | Where Argus Wins |
| --- | --- | --- |
| **Generic RAG / ChatGPT Upload** | Fast ad-hoc Q&A on short prompts | Cannot tell superseded wording from current wording; no list of clauses affected by a change |
| **Enterprise Legal Copilots (Harvey, CoCounsel)** | Broad legal workflows, brand trust | Heavy enterprise contracts, opaque retrieval context, slow multi-page re-reads to audit provenance |
| **Legacy Contract AI (Kira, Luminance)** | Mature M&A clause tagging | Expensive multi-month onboarding; taxonomy-bound rather than interactive cross-reference graph traversal + custom Q&A |

---

## 7. 30-Day Post-Hackathon Validation Plan

1. **Week 1–2 — Problem & Trust Interviews:** Run 10 structured walkthroughs with corporate counsel and M&A associates using their redacted NDA templates; log the top 5 false-negative clause patterns they catch manually today.
2. **Week 2–3 — 3 Single-Tenant VPC Pilots:** Deploy the `512 MB` container paired with each team's private Azure OpenAI / Bedrock endpoint on real NDA intake queues, tracking time-to-first-sign-off and lawyer edit rate.
3. **Week 4 — Pricing & Playbook Validation:** Convert pilot teams onto custom firm checklists (their own fallback positions for governing law, residuals, and non-solicit) and test **$199/seat/mo** vs **VPC team flat-rate** conversion.
