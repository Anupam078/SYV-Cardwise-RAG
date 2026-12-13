/* FinMatch web client - vanilla JS, no build step. All logic lives in the API. */
const S = { products: [], session: null, multi: new Set(), compare: new Set() };
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const PART_COLORS = ["#1f5eff", "#12805c", "#f59e0b", "#8b5cf6", "#ef4444", "#06b6d4", "#64748b", "#ec4899"];
const SUGGEST = [
  "What is a co-payment in health insurance?", "How much life cover do I need?", "What is FOIR?",
  "Can I use a credit card on UPI?", "Compare Nova Marketplace Plus vs Lotus Grocery Bills",
  "What is the annual fee of Zenith Travel Elite?", "Which card is best for me?", "What is a restore benefit?",
];

async function api(path, body, method) {
  const res = await fetch(path, {
    method: method || (body ? "POST" : "GET"),
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.detail || data.error || res.statusText), { status: res.status });
  return data;
}

function go(view) {
  for (const v of ["home", "chat", "ask"]) $("view-" + v).classList.toggle("hidden", v !== view);
  document.querySelectorAll("nav button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  if (view === "chat" && !S.session) $("chat-title").textContent = "Pick a product on the Home page";
  window.scrollTo(0, 0);
}

/* ---------------- home ---------------- */
async function loadProducts() {
  S.products = await api("/api/products");
  $("tiles").innerHTML = S.products.map((p) => `
    <button class="tile" onclick="startFlow('${p.productType}')">
      <div class="ic">${p.icon}</div><h3>${esc(p.name)}</h3><p>${esc(p.tagline)}</p>
      <small>${p.catalogSize} products &middot; ${p.questions} questions</small>
    </button>`).join("");
  $("suggest").innerHTML = SUGGEST.map((q) => `<button class="opt" onclick="askQ('${esc(q)}')">${esc(q)}</button>`).join("");
}

async function smartRoute(e) {
  e.preventDefault();
  const text = $("smart-input").value.trim();
  if (!text) return;
  const r = await api("/api/route", { text });
  $("route-msg").textContent = r.reply;
  if (r.productType) setTimeout(() => startFlow(r.productType), 500);
}

/* ---------------- guided chat ---------------- */
async function startFlow(pt) {
  go("chat");
  $("msgs").innerHTML = "";
  S.compare.clear(); updateCompareBar();
  const p = S.products.find((x) => x.productType === pt);
  $("chat-title").textContent = `${p ? p.icon + " " + p.title : "Advisor"}`;
  render(await api("/api/sessions", { productType: pt }));
}

function addMsg(role, text, kind, extra) {
  const div = document.createElement("div");
  div.className = `msg ${role} ${kind || ""}`;
  div.innerHTML = esc(text) + (extra || "");
  $("msgs").appendChild(div);
  $("msgs").scrollTop = $("msgs").scrollHeight;
}

function render(r) {
  S.session = r;
  S.multi = new Set();
  for (const m of r.messages || []) {
    let extra = "";
    if (m.answer && m.answer.sources && m.answer.sources.length)
      extra = `<div class="src">Sources: ${m.answer.sources.slice(0, 3).map((s) => esc(s.title)).join(" &middot; ")} &middot; ${esc(m.answer.mode)}</div>`;
    if (m.answer && m.answer.table) extra += tableHtml(m.answer.table);
    addMsg("bot", m.text, m.kind, extra);
  }
  const pr = r.progress;
  $("progress-bar").style.width = `${pr.total ? (100 * pr.answered) / pr.total : 0}%`;
  $("progress-label").textContent = r.question ? `Question ${pr.answered + 1} of ${pr.total}` : `All ${pr.total} questions answered`;
  const q = r.question;
  if (q) {
    addMsg("bot", q.text, "q");
    $("question").innerHTML = `
      <div class="qtext">${esc(q.text)}</div>
      ${q.help ? `<div class="qhelp">${esc(q.help)}</div>` : ""}
      <div class="opts">${q.options.map((o) => `<button class="opt" data-v="${esc(o.value)}" onclick="pick('${esc(o.value)}', this)">${esc(o.label)}</button>`).join("")}</div>
      ${q.type === "multi" ? `<button class="btn small" onclick="submitMulti()">Continue${q.maxSelect ? ` (up to ${q.maxSelect})` : ""}</button>` : ""}`;
  } else {
    $("question").innerHTML = `<div class="qhelp">Done! Ask a follow-up question below, or compare and apply on the right.</div>`;
  }
  renderSide(r);
}

async function pick(value, el) {
  const q = S.session.question;
  if (q.type === "multi") {
    if (S.multi.has(value)) S.multi.delete(value);
    else {
      if (q.maxSelect && S.multi.size >= q.maxSelect) return;
      S.multi.add(value);
    }
    el.classList.toggle("sel", S.multi.has(value));
    return;
  }
  addMsg("user", el.textContent);
  render(await api(`/api/sessions/${S.session.sessionId}/answer`, { questionId: q.id, value }));
}

async function submitMulti() {
  if (!S.multi.size) return;
  const q = S.session.question;
  const labels = q.options.filter((o) => S.multi.has(o.value)).map((o) => o.label).join(", ");
  addMsg("user", labels);
  render(await api(`/api/sessions/${S.session.sessionId}/answer`, { questionId: q.id, value: [...S.multi] }));
}

async function sendText(e) {
  e.preventDefault();
  const text = $("composer").value.trim();
  if (!text || !S.session) return;
  $("composer").value = "";
  addMsg("user", text);
  addMsg("bot", "", "typing", '<span class="spinner"></span>');
  try {
    const r = await api(`/api/sessions/${S.session.sessionId}/message`, { text });
    document.querySelector(".msg.typing")?.remove();
    render(r);
  } catch (err) {
    document.querySelector(".msg.typing")?.remove();
    addMsg("bot", err.status === 404 ? "Your session expired - please start again." : "Something went wrong. Please try again.", "error");
  }
}

async function goBack() { if (S.session) render(await api(`/api/sessions/${S.session.sessionId}/back`, {})); }
async function restart() { if (S.session) startFlow(S.session.productType); }

/* ---------------- results ---------------- */
function renderSide(r) {
  const chips = (r.answerSummary || []).map((a) => `<span class="chip" title="${esc(a.question)}">${esc(a.answer)}</span>`).join("");
  if (!r.results) {
    $("side").innerHTML = (chips ? `<div class="summary">${chips}</div>` : "") +
      `<div class="empty"><div class="ic">🧭</div><p>${r.progress.answered} of ${r.progress.total} answered. Your ranking appears here as soon as you finish.</p></div>`;
    return;
  }
  const res = r.results;
  $("side").innerHTML = `
    <div class="summary">${chips}</div>
    <div class="results-head"><h2>${res.length ? `Your top ${res.length} matches` : "No matches yet"}</h2>
      <span class="badge blue">engine v${esc(r.engineVersion)} &middot; ${r.excludedCount} filtered out</span></div>
    ${r.closestMatches ? `<div class="notice">Fewer products fully matched your preferences, so we added the closest matches (marked).</div>` : ""}
    ${r.resultMessage ? `<div class="notice">${esc(r.resultMessage)}</div>` : ""}
    <div class="rcards">${res.map(cardHtml).join("")}</div>`;
}

function cardHtml(x) {
  const parts = Object.entries(x.scoreParts);
  return `<div class="rcard ${x.rank === 1 ? "top" : ""}" id="card-${esc(x.productId)}">
    <div class="rtop">
      <div class="rank">${x.rank}</div>
      <div class="rname"><h3>${esc(x.name)} ${x.relaxed ? '<span class="badge">closest match</span>' : ""}</h3>
        <small>${esc(x.provider)} &middot; confidence: ${esc(x.confidence)}</small></div>
      <div class="score" style="--p:${Math.min(100, x.score)}"><span>${x.score.toFixed(0)}<small>/100</small></span></div>
    </div>
    <div class="metrics">${x.metrics.map((m) => `<div class="metric ${m.emphasis ? "em" : ""}"><small>${esc(m.label)}</small><b>${esc(m.value)}</b></div>`).join("")}</div>
    <ul class="reasons">${x.reasons.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
    ${x.highlights.length ? `<div class="hl">${x.highlights.map((h) => `<span class="chip">${esc(h)}</span>`).join("")}</div>` : ""}
    <details><summary>Score breakdown &amp; caveats</summary>
      <div class="parts">${parts.map(([k, v], i) => `<div title="${esc(k)}: ${v}" style="width:${v}%;background:${PART_COLORS[i % 8]}"></div>`).join("")}</div>
      <div class="legend">${parts.map(([k, v], i) => `<span><i style="background:${PART_COLORS[i % 8]}"></i>${esc(k)} ${v}</span>`).join("")}</div>
      <ul class="caveats">${x.caveats.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
    </details>
    <div class="explain hidden" id="exp-${esc(x.productId)}"></div>
    <div class="ractions">
      <a class="btn small" href="${esc(x.applyUrl)}" target="_blank" rel="noopener">Apply on provider site</a>
      <button class="btn ghost small" onclick="explain('${esc(x.productId)}')">Why this for me?</button>
      <button class="btn ghost small" onclick="feedback('${esc(x.productId)}', true, this)">👍</button>
      <button class="btn ghost small" onclick="feedback('${esc(x.productId)}', false, this)">👎</button>
      <label><input type="checkbox" ${S.compare.has(x.productId) ? "checked" : ""} onchange="toggleCompare('${esc(x.productId)}', this.checked)" /> Compare</label>
    </div></div>`;
}

async function explain(pid) {
  const box = $("exp-" + pid);
  box.classList.remove("hidden");
  box.innerHTML = '<span class="spinner"></span> Thinking...';
  const r = await api("/api/explain", { productType: S.session.productType, answers: S.session.answers, productId: pid });
  box.innerHTML = `${esc(r.text)} <div class="src" style="font-size:12px;color:var(--muted);margin-top:4px">${r.mode === "llm" ? "AI-written, numbers verified against engine facts" : "Generated from engine facts (template)"}</div>`;
}

async function feedback(pid, helpful, el) {
  await api("/api/feedback", { sessionId: S.session?.sessionId, productId: pid, helpful });
  el.textContent = helpful ? "👍 Thanks" : "👎 Noted";
  el.disabled = true;
}

function toggleCompare(pid, on) { on ? S.compare.add(pid) : S.compare.delete(pid); updateCompareBar(); }
function updateCompareBar() {
  $("compare-bar").classList.toggle("show", S.compare.size >= 2);
  $("compare-count").textContent = `${S.compare.size} selected`;
}
async function openCompare() {
  const r = await api("/api/compare", { productIds: [...S.compare] });
  $("modal-title").textContent = "Side-by-side comparison";
  $("modal-body").innerHTML = r.table ? tableHtml(r.table) : esc(r.answer);
  $("modal").classList.add("open");
}
function closeModal() { $("modal").classList.remove("open"); }

function fmt(v) {
  if (v === true) return "Yes"; if (v === false) return "No"; if (v === null || v === undefined) return "-";
  if (typeof v === "number") return v.toLocaleString("en-IN");
  return v;
}
function tableHtml(t) {
  return `<div class="scroll-x"><table class="cmp"><thead><tr><th></th>${t.products.map((p) => `<th>${esc(p)}</th>`).join("")}</tr></thead>
    <tbody>${t.rows.map((r) => `<tr><td>${esc(r.label)}</td>${r.values.map((v) => `<td>${esc(fmt(v))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

/* ---------------- ask ---------------- */
function askQ(q) { go("ask"); $("ask-input").value = q; ask(); }
async function ask(e) {
  if (e) e.preventDefault();
  const question = $("ask-input").value.trim();
  if (question.length < 2) return;
  $("ask-out").innerHTML = '<div class="panel answer-card"><span class="spinner"></span> Searching the knowledge base...</div>';
  const r = await api("/api/ask", { question });
  const modeLabel = { llm: "AI answer (verified)", extractive: "Extractive answer", comparison: "Catalog comparison", route: "Guided advisor", none: "No answer" }[r.mode] || r.mode;
  let action = "";
  if (r.route === "recommend") {
    action = r.productType
      ? `<div style="margin-top:14px"><button class="btn" onclick="startFlow('${r.productType}')">Start the questionnaire</button></div>`
      : `<div class="suggest">${S.products.map((p) => `<button class="opt" onclick="startFlow('${p.productType}')">${p.icon} ${esc(p.name)}</button>`).join("")}</div>`;
  }
  $("ask-out").innerHTML = `<div class="panel answer-card">
    <div class="meta"><span class="badge blue">${esc(modeLabel)}</span>${r.grounding ? `<span class="badge ok">${esc(r.grounding)}</span>` : ""}${r.productType ? `<span class="chip">${esc(r.productType)}</span>` : ""}</div>
    <div class="text">${esc(r.answer)}</div>
    ${r.table ? tableHtml(r.table) : ""}${action}
    ${r.sources?.length ? `<div class="sources"><b style="font-size:13px">Sources (hybrid retrieval)</b>${r.sources.map((s) => `
      <div class="source"><b>${esc(s.title)}</b>${esc(s.text)}
      <div class="sig">id=${esc(s.id)} &middot; rrf=${s.score} &middot; relevance=${s.relevance} &middot; ${Object.entries(s.signals).map(([k, v]) => `${k}=${v}`).join(" ")}</div></div>`).join("")}</div>` : ""}
  </div>`;
}

loadProducts().catch((e) => { $("tiles").innerHTML = `<div class="notice">Could not reach the API: ${esc(e.message)}</div>`; });
