const state = {
  agreements: [],
  activeId: null,
  activeDetail: null,
  definitionsFilter: "",
};

const els = {
  hydradbPill: document.getElementById("hydradb-pill"),
  modelPill: document.getElementById("model-pill"),
  wakingBanner: document.getElementById("waking-banner"),
  agCount: document.getElementById("ag-count"),
  agreementList: document.getElementById("agreement-list"),
  activeTitle: document.getElementById("active-title"),
  activeMeta: document.getElementById("active-meta"),
  reportSummary: document.getElementById("report-summary"),
  reportTbody: document.getElementById("report-tbody"),
  btnRunCached: document.getElementById("btn-run-cached"),
  btnRunLive: document.getElementById("btn-run-live"),
  askForm: document.getElementById("ask-form"),
  askInput: document.getElementById("ask-input"),
  askLive: document.getElementById("ask-live"),
  askOutput: document.getElementById("ask-output"),
  uploadForm: document.getElementById("upload-form"),
  uploadTitle: document.getElementById("upload-title"),
  uploadFile: document.getElementById("upload-file"),
  uploadText: document.getElementById("upload-text"),
  uploadStatus: document.getElementById("upload-status"),
  btnFillSample: document.getElementById("btn-fill-sample"),
  defFilter: document.getElementById("def-filter"),
  defList: document.getElementById("def-list"),
  defDetail: document.getElementById("def-detail"),
  benchSubtitle: document.getElementById("bench-subtitle"),
  benchTbody: document.getElementById("bench-tbody"),
  benchSamples: document.getElementById("bench-samples"),
  btnVerifyParity: document.getElementById("btn-verify-parity"),
  verifyOutput: document.getElementById("verify-output"),
};

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function verdictPillClass(verdict) {
  if (verdict === "Entailment") return "pill pill-ok";
  if (verdict === "Contradiction") return "pill pill-bad";
  if (verdict === "NotMentioned") return "pill pill-warn";
  return "pill pill-muted";
}

async function apiJson(url, options = {}) {
  const res = await fetch(url, options);
  const text = await res.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!res.ok) {
    throw new Error(data.detail || `HTTP ${res.status}`);
  }
  return data;
}

function switchTab(tabName) {
  document.querySelectorAll(".tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  ["report", "ask", "upload", "benchmark"].forEach((name) => {
    document.getElementById(`panel-${name}`).classList.toggle("hidden", name !== tabName);
  });
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

async function loadHealth() {
  const slowTimer = setTimeout(() => {
    els.wakingBanner.classList.remove("hidden");
  }, 1200);
  try {
    const h = await apiJson("/healthz");
    clearTimeout(slowTimer);
    els.wakingBanner.classList.add("hidden");
    els.hydradbPill.textContent = h.hydradb
      ? `HydraDB: Live (${h.namespace})`
      : "HydraDB: Offline (Hybrid Fallback)";
    els.hydradbPill.className = h.hydradb ? "pill pill-ok" : "pill pill-warn";
    els.modelPill.textContent = `Model: ${h.model_id}`;
  } catch (err) {
    clearTimeout(slowTimer);
    els.wakingBanner.classList.remove("hidden");
    els.hydradbPill.textContent = `Backend Error: ${err.message}`;
    els.hydradbPill.className = "pill pill-bad";
  }
}

function renderAgreementList() {
  els.agCount.textContent = String(state.agreements.length);
  els.agreementList.innerHTML = "";
  for (const ag of state.agreements) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `ag-card ${ag.agreement_id === state.activeId ? "active" : ""}`;
    btn.innerHTML = `
      <div class="ag-card-title">${esc(ag.title)}</div>
      <div class="ag-card-meta">
        ${ag.section_count} sec · ${ag.clause_count} clauses · ${ag.defined_term_count} terms
        · ${esc(ag.source)}
      </div>
    `;
    btn.addEventListener("click", () => selectAgreement(ag.agreement_id));
    els.agreementList.appendChild(btn);
  }
}

async function selectAgreement(agreementId) {
  state.activeId = agreementId;
  renderAgreementList();
  const detail = await apiJson(`/api/agreements/${encodeURIComponent(agreementId)}`);
  state.activeDetail = detail;
  els.activeTitle.textContent = detail.title;
  els.activeMeta.textContent =
    `ID: ${detail.agreement_id} · ${detail.section_count} sections · ` +
    `${detail.clause_count} clauses · ${detail.defined_term_count} defined terms · ` +
    `${detail.cross_ref_count} cross-refs · HydraDB graph: ${detail.graph_ingested ? "active" : "offline"}`;
  els.reportSummary.classList.add("hidden");
  els.reportTbody.innerHTML = `
    <tr><td colspan="5" class="empty-cell">
      Click "Run Report ($0 Cache)" to inspect cached verdicts and live HydraDB paths.
    </td></tr>
  `;
  els.askOutput.classList.add("hidden");
  renderDefinitions();
}

async function loadAgreements(preferId = null) {
  const data = await apiJson("/api/agreements");
  state.agreements = data.agreements || [];
  if (preferId && state.agreements.some((a) => a.agreement_id === preferId)) {
    await selectAgreement(preferId);
  } else if (state.agreements.length > 0 && !state.activeId) {
    await selectAgreement(state.agreements[0].agreement_id);
  } else {
    renderAgreementList();
  }
}

function renderPassagesHtml(passages, graphPaths) {
  const pathsHtml = (graphPaths || []).length
    ? `<div><strong>HydraDB Graph Walk:</strong> ${(graphPaths || [])
        .map((p) => `<span class="path-badge">${esc(p)}</span>`)
        .join("")}</div>`
    : `<div class="hint">No multi-hop graph expansion triggered; primary hybrid seeds covered context.</div>`;

  const blocks = (passages || [])
    .map(
      (p) => `
      <div class="passage-box">
        <div class="passage-head">
          <span><code>${esc(p.source_id)}</code> · Section ${esc(p.section_num)}</span>
          <span class="pill pill-muted">${esc(p.origin)} (${Number(p.score).toFixed(3)})</span>
        </div>
        <div>${esc(p.text)}</div>
      </div>
    `
    )
    .join("");
  return `${pathsHtml}${blocks}`;
}

async function runReport(live) {
  if (!state.activeId) return;
  els.btnRunCached.disabled = true;
  els.btnRunLive.disabled = true;
  els.reportTbody.innerHTML = `<tr><td colspan="5" class="empty-cell">Running 17-point review...</td></tr>`;
  try {
    const data = await apiJson(
      `/api/agreements/${encodeURIComponent(state.activeId)}/report`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ live }),
      }
    );
    els.reportSummary.classList.remove("hidden");
    els.reportSummary.innerHTML = `
      <span><strong>Hypotheses:</strong> ${data.hypotheses_count}</span>
      <span><strong>Cache Hits:</strong> ${data.cached_hits}</span>
      <span><strong>Live Cost:</strong> $${Number(data.live_cost_usd).toFixed(6)}</span>
      <span><strong>HydraDB Graph:</strong> ${data.graph_active ? "Active" : "Fallback"}</span>
    `;
    els.reportTbody.innerHTML = "";
    data.items.forEach((row, idx) => {
      const tr = document.createElement("tr");
      const lat = (Number(row.retrieval_ms) + Number(row.graph_ms)).toFixed(1);
      tr.innerHTML = `
        <td><strong>${esc(row.short_desc)}</strong><div class="hint">${esc(row.hypothesis)}</div></td>
        <td><span class="${verdictPillClass(row.answer)}">${esc(row.answer)}</span></td>
        <td>${lat} ms</td>
        <td>${(row.graph_paths || []).length}</td>
        <td><button class="btn btn-secondary btn-toggle" data-idx="${idx}">Inspect</button></td>
      `;
      const drawer = document.createElement("tr");
      drawer.className = "drawer-row hidden";
      drawer.id = `drawer-${idx}`;
      drawer.innerHTML = `
        <td colspan="5">
          <div><strong>Rationale:</strong> ${esc(row.rationale)}</div>
          ${renderPassagesHtml(row.passages, row.graph_paths)}
        </td>
      `;
      tr.querySelector(".btn-toggle").addEventListener("click", () => {
        drawer.classList.toggle("hidden");
      });
      els.reportTbody.appendChild(tr);
      els.reportTbody.appendChild(drawer);
    });
  } catch (err) {
    els.reportTbody.innerHTML = `<tr><td colspan="5" class="empty-cell">Error: ${esc(err.message)}</td></tr>`;
  } finally {
    els.btnRunCached.disabled = false;
    els.btnRunLive.disabled = false;
  }
}

els.btnRunCached.addEventListener("click", () => runReport(false));
els.btnRunLive.addEventListener("click", () => runReport(true));

document.querySelectorAll("#question-chips .chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    els.askInput.value = chip.textContent.trim();
  });
});

els.askForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!state.activeId) return;
  const question = els.askInput.value.trim();
  if (!question) return;
  els.askOutput.classList.remove("hidden");
  els.askOutput.innerHTML = `<p class="hint">Running HydraDB graph walk and answering...</p>`;
  try {
    const data = await apiJson(
      `/api/agreements/${encodeURIComponent(state.activeId)}/ask`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, live: els.askLive.checked }),
      }
    );
    els.askOutput.innerHTML = `
      <div class="summary-strip">
        <span><strong>Mode:</strong> ${esc(data.mode)} (${esc(data.model_id)})</span>
        <span><strong>Retrieval:</strong> ${data.retrieval_ms} ms</span>
        <span><strong>HydraDB Walk:</strong> ${data.graph_ms} ms</span>
        <span><strong>Context Tokens:</strong> ${data.total_tokens}</span>
      </div>
      <div class="answer-card">${esc(data.answer)}</div>
      <div style="margin-top:0.75rem">${renderPassagesHtml(data.passages, data.graph_paths)}</div>
    `;
  } catch (err) {
    els.askOutput.innerHTML = `<div class="status-note">Error: ${esc(err.message)}</div>`;
  }
});

els.btnFillSample.addEventListener("click", () => {
  els.uploadTitle.value = "Acme / Meridian Sample NDA";
  els.uploadText.value = `MUTUAL NON-DISCLOSURE AGREEMENT

Section 1. Definitions.
(a) "Confidential Information" means non-public technical and business information disclosed by Disclosing Party, including orally conveyed information summarized within 30 days.
(b) "Permitted Purpose" means evaluating a strategic partnership.

Section 2. Obligations.
Subject to Section 3, Receiving Party shall use Confidential Information solely for the Permitted Purpose and shall not reverse engineer any prototypes.

Section 3. Compelled Disclosure and Survival.
If required by law or judicial process, Receiving Party shall provide prompt prior written notice to Disclosing Party. Confidentiality obligations survive termination for three (3) years.`;
});

els.uploadForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  els.uploadStatus.classList.remove("hidden");
  els.uploadStatus.textContent = "Parsing and ingesting into HydraDB...";
  try {
    let payload;
    const file = els.uploadFile.files?.[0];
    if (file) {
      const form = new FormData();
      form.append("title", els.uploadTitle.value.trim());
      form.append("file", file);
      payload = await apiJson("/api/agreements/upload", { method: "POST", body: form });
    } else {
      payload = await apiJson("/api/agreements/upload", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: els.uploadTitle.value.trim(),
          text: els.uploadText.value,
        }),
      });
    }
    const ag = payload.agreement;
    els.uploadStatus.textContent =
      `Ingested "${ag.title}": ${ag.section_count} sections, ${ag.clause_count} clauses, ` +
      `${ag.defined_term_count} defined terms (HydraDB=${ag.graph_ingested}).`;
    await loadAgreements(ag.agreement_id);
    switchTab("report");
  } catch (err) {
    els.uploadStatus.textContent = `Upload failed: ${err.message}`;
  }
});

function renderDefinitions() {
  const defs = state.activeDetail?.definitions || [];
  const q = state.definitionsFilter.toLowerCase();
  const filtered = defs.filter((d) => d.name.toLowerCase().includes(q));
  els.defList.innerHTML = "";
  if (!filtered.length) {
    els.defList.innerHTML = `<p class="hint">No defined terms match.</p>`;
    els.defDetail.innerHTML = `<p class="hint">No defined term selected.</p>`;
    return;
  }
  const showDetail = (term) => {
    const usagesHtml = (term.usages || []).length
      ? term.usages
          .map(
            (u) => `
          <div class="passage-box">
            <div class="passage-head"><code>${esc(u.source_id)}</code><span>Section ${esc(u.section_num)}</span></div>
            <div>${esc(u.text)}</div>
          </div>`
          )
          .join("")
      : `<p class="hint">No secondary clause usages recorded.</p>`;

    els.defDetail.innerHTML = `
      <h4>${esc(term.name)}</h4>
      <p class="hint">Kind: <code>${esc(term.definition_kind)}</code> · Defined in <code>${esc(term.definition_clause_id)}</code> (Section ${esc(term.definition_section || "-")})</p>
      <div class="passage-box">${esc(term.definition_text)}</div>
      <h4 class="subhead">Used In (${term.usage_count} clauses)</h4>
      ${usagesHtml}
    `;
  };

  filtered.forEach((term, idx) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `def-btn ${idx === 0 ? "active" : ""}`;
    btn.innerHTML = `<strong>${esc(term.name)}</strong> <span class="hint">(${term.usage_count})</span>`;
    btn.addEventListener("click", () => {
      els.defList.querySelectorAll(".def-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      showDetail(term);
    });
    els.defList.appendChild(btn);
  });
  showDetail(filtered[0]);
}

els.defFilter.addEventListener("input", () => {
  state.definitionsFilter = els.defFilter.value;
  renderDefinitions();
});

async function loadBenchmark() {
  const data = await apiJson("/api/benchmark");
  if (!data.available) {
    els.benchSubtitle.textContent = "No benchmark summary JSON found yet.";
    return;
  }
  const summary = data.summary;
  els.benchSubtitle.textContent = `ContractNLI (${data.split}) — loaded directly from benchmark/results/cnli_${data.split}_summary.json`;
  const systems = summary.systems || {};
  const comps = summary.comparisons_vs_ours || {};
  const order = ["vector", "hybrid", "graph_off", "same_budget", "ours"];
  const keys = order.filter((k) => k in systems).concat(Object.keys(systems).filter((k) => !order.includes(k)));

  els.benchTbody.innerHTML = keys
    .map((sys) => {
      const r = systems[sys];
      const c = comps[sys];
      const ci = sys === "ours" ? "target" : c ? `${c.delta_pp >= 0 ? "+" : ""}${c.delta_pp.toFixed(2)} pp [${c.ci95_low_pp.toFixed(2)}, ${c.ci95_high_pp.toFixed(2)}]` : "-";
      const pval = sys === "ours" ? "-" : c ? Number(c.mcnemar_p).toFixed(4) : "-";
      return `
        <tr>
          <td><code>${esc(sys)}</code></td>
          <td>${r.n}</td>
          <td>${(Number(r.accuracy) * 100).toFixed(2)}%</td>
          <td>${Number(r.macro_f1).toFixed(4)}</td>
          <td>${Number(r.evidence_recall_mean).toFixed(4)}</td>
          <td>${Number(r.mean_context_tokens).toFixed(1)}</td>
          <td>${esc(ci)}</td>
          <td>${esc(pval)}</td>
        </tr>
      `;
    })
    .join("");

  els.benchSamples.innerHTML = (data.samples || [])
    .map(
      (s) => `
      <div class="sample-card">
        <div class="passage-head">
          <code>${esc(s.example_id)}</code>
          <span class="pill ${s.correct ? "pill-ok" : "pill-bad"}">${s.correct ? "WIN" : "MISS"}</span>
        </div>
        <div>Gold: <strong>${esc(s.gold_answer)}</strong> · Pred: <strong>${esc(s.pred_answer)}</strong></div>
        <div class="hint">Paths: ${(s.graph_paths || []).length} · Passages: ${(s.passage_ids || []).length}</div>
      </div>
    `
    )
    .join("");
}

els.btnVerifyParity.addEventListener("click", async () => {
  els.verifyOutput.classList.remove("hidden");
  els.verifyOutput.textContent = "Running live HydraDB passage parity check...";
  try {
    const res = await fetch("/api/verify");
    const data = await res.json();
    els.verifyOutput.textContent =
      `Status: ${String(data.status).toUpperCase()} (${data.matched || 0}/${data.checked || 0} matched on split ${data.split || "-"})` +
      (data.reason ? ` — ${data.reason}` : "");
  } catch (err) {
    els.verifyOutput.textContent = `Verify failed: ${err.message}`;
  }
});

async function boot() {
  await Promise.all([loadHealth(), loadAgreements(), loadBenchmark()]);
}

boot();
