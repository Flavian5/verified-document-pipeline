const state = {
  payload: null,
  documentsById: new Map(),
  busy: false,
};

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function setRunStatus(message) {
  $("#run-status").textContent = message;
}

function setBusy(busy) {
  state.busy = busy;
  const button = $("#run-button");
  button.disabled = busy;
  button.firstChild.textContent = busy ? "Running the review " : "Run the review ";
}

function renderMetrics(payload) {
  const documents = payload.documents || [];
  const annotations = payload.result?.annotations || [];
  const summary = payload.summary || {};
  $("#metric-targets").textContent = documents.filter((document) => document.kind === "target").length;
  $("#metric-sources").textContent = documents.filter((document) => document.kind === "reference").length;
  $("#metric-proposed").textContent = summary.proposed ?? annotations.length;
  $("#metric-published").textContent = summary.publishable ?? 0;
  $("#metric-rejected").textContent = summary.rejected ?? 0;
}

function renderTarget(payload) {
  const result = payload.result || {};
  const target = state.documentsById.get(result.target_id);
  $("#target-title").textContent = target?.title || result.target_id || "Target document";
  $("#target-version").textContent = target ? `v${target.version}` : "";
  $("#target-premise").textContent = result.premise?.text || "No premise extracted.";
  const facts = result.premise?.facts || [];
  $("#facts").innerHTML = facts.length
    ? facts
        .map(
          (fact) => `
          <div class="fact">
            <span class="fact-label">${escapeHtml(fact.label)}</span>
            <span class="fact-value">${escapeHtml(fact.value)}</span>
          </div>`,
        )
        .join("")
    : '<p class="premise">No material facts extracted.</p>';
}

function renderSources(payload) {
  const sources = (payload.documents || []).filter((document) => document.kind === "reference");
  $("#sources-count").textContent = `${sources.length} docs`;
  $("#sources").innerHTML = sources
    .map(
      (source) => `
      <button class="source" type="button" data-source="${escapeHtml(source.doc_id)}">
        <span class="source-title">${escapeHtml(source.title)}</span>
        <span class="source-meta">${escapeHtml(source.doc_id)} · v${escapeHtml(source.version)}</span>
      </button>`,
    )
    .join("");
}

function sourceLabel(annotation) {
  const source = state.documentsById.get(annotation.ref_doc_id);
  return source?.title || annotation.ref_doc_id || "No source named";
}

function renderFinding(annotation) {
  const publishable = Boolean(annotation.publishable);
  const quoteState = annotation.quote_state || "unchecked";
  const checkLabel =
    quoteState === "verbatim" ? "quote verbatim" : quoteState === "no" ? "quote not found" : "unchecked";
  const [rawLabel, ...rest] = String(annotation.claim || "").split(":");
  const label = rawLabel.trim() || annotation.kind;
  const claim = rest.join(":").trim();
  const quote = annotation.quote || "No quote supplied.";
  const source = annotation.ref_doc_id
    ? `<button class="view-source" type="button" data-source="${escapeHtml(annotation.ref_doc_id)}">view source ↗</button>`
    : "";
  return `
    <article class="finding ${publishable ? "publish" : "reject"}">
      <div class="finding-header">
        <span class="status ${publishable ? "" : "reject"}">${publishable ? "Publish" : "Reject"}</span>
        <span class="kind">${escapeHtml(annotation.kind)}</span>
        <span class="check ${quoteState === "verbatim" ? "" : "no"}">${escapeHtml(checkLabel)}</span>
      </div>
      <h3>${escapeHtml(label)}</h3>
      <p class="finding-claim">${escapeHtml(claim)}</p>
      <div class="evidence">
        <div class="evidence-head">
          <span class="evidence-label">Source</span>
          <span class="evidence-source">${escapeHtml(sourceLabel(annotation))}</span>
          ${source}
        </div>
        <blockquote>${escapeHtml(quote)}</blockquote>
      </div>
      <p class="detail">${escapeHtml(annotation.detail || "")}</p>
    </article>`;
}

function renderFindings(payload) {
  const annotations = payload.result?.annotations || [];
  const summary = payload.summary || {};
  $("#findings-count").textContent = `${summary.publishable ?? 0} publish · ${summary.rejected ?? 0} reject`;
  $("#findings").innerHTML = annotations.length
    ? annotations.map(renderFinding).join("")
    : '<div class="finding"><p class="finding-claim">No findings were proposed.</p></div>';
}

function render(payload) {
  state.payload = payload;
  state.documentsById = new Map((payload.documents || []).map((document) => [document.doc_id, document]));
  renderMetrics(payload);
  renderTarget(payload);
  renderSources(payload);
  renderFindings(payload);
}

async function runReview() {
  if (state.busy) return;
  setBusy(true);
  setRunStatus("Running premise, retrieval, annotation, and quote check…");
  try {
    const response = await fetch("/api/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ negative_control: true }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Run failed (${response.status})`);
    render(payload);
    const summary = payload.summary || {};
    setRunStatus(
      `Ran in ${payload.elapsed_ms} ms · ${summary.publishable} publishable · ${summary.rejected} rejected`,
    );
  } catch (error) {
    setRunStatus(`Could not run the review: ${error.message}`);
  } finally {
    setBusy(false);
  }
}

function openSource(docId) {
  const document = state.documentsById.get(docId);
  if (!document) return;
  $("#dialog-title").textContent = document.title;
  $("#dialog-meta").textContent = `${document.doc_id} · version ${document.version}`;
  $("#dialog-text").textContent = document.text;
  $("#source-dialog").showModal();
}

function init() {
  $("#run-button").addEventListener("click", runReview);
  $("#sources").addEventListener("click", (event) => {
    const button = event.target.closest("[data-source]");
    if (button) openSource(button.dataset.source);
  });
  $("#findings").addEventListener("click", (event) => {
    const button = event.target.closest("[data-source]");
    if (button) openSource(button.dataset.source);
  });
  $("#dialog-close").addEventListener("click", () => $("#source-dialog").close());
  $("#source-dialog").addEventListener("click", (event) => {
    if (event.target === $("#source-dialog")) $("#source-dialog").close();
  });
  runReview();
}

document.addEventListener("DOMContentLoaded", init);
