"use strict";
// Local validation UI. No external requests. Decoded text is shown with textContent only and is never saved.
const TOKEN = document.querySelector('meta[name="bd-token"]').content;
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const TYPES = ["qr", "datamatrix", "pdf417", "code128", "code39", "code93", "ean13", "ean8", "upca", "itf", "aztec",
  "codabar", "microqr", "databar", "maxicode", "unknown", "other"];

// work[page] = items {type, polygon_pt, provenance, rejected, det?}; sel = {page, idx}
const S = { docId: null, result: null, work: {}, reviewed: {}, sel: null, adding: false, drag: null, hadLabels: false, file: null };

const status = (t) => { $("status").textContent = t || ""; };
function api(path, opts = {}) {
  opts.headers = Object.assign({ "X-BD-Token": TOKEN }, opts.headers || {});
  return fetch(path, opts).then(async (r) => {
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((j.error && j.error.message) || "Request failed (" + r.status + ")");
    return j;
  });
}
for (const t of TYPES) { const o = document.createElement("option"); o.value = t; o.textContent = t; $("typeSel").appendChild(o); }

// ------------------------------------------------------------------ choose + process
function chooseFile(f) {
  S.file = f || null;
  $("fileName").textContent = f ? f.name : "no file chosen";
  $("process").disabled = !f;
}
$("file").onchange = (e) => chooseFile(e.target.files[0]);
$("process").onclick = async () => {
  if (!S.file) return;
  $("process").disabled = true;
  const buf = await S.file.arrayBuffer();
  await run("/api/ui/detect", buf);
  $("process").disabled = false;
};
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("drop", (e) => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f && /pdf$/i.test(f.type || f.name)) chooseFile(f); });

async function run(url, body) {
  status("Processing\u2026 this takes a few seconds per page");
  $("stage").classList.add("busy");
  try {
    const res = await api(url, { method: "POST", body, headers: { "Content-Type": "application/pdf" } });
    S.docId = res.doc_id; S.result = res; S.sel = null; S.work = {}; S.reviewed = {}; S.adding = false; $("addMode").classList.remove("on");
    let labels = null;
    try { labels = (await api("/api/ui/labels?id=" + S.docId)).labels; } catch (e) { /* none */ }
    S.hadLabels = !!labels;
    for (const p of res.pages) {
      const gp = labels && labels.pages.find((x) => x.page === p.page);
      if (gp) { S.work[p.page] = gp.items.map((i) => ({ ...i, rejected: false })); S.reviewed[p.page] = gp.reviewed; }
      else { S.work[p.page] = p.detections.map((d) => ({ type: d.type, polygon_pt: d.polygon_pt, provenance: "proposed_confirmed", rejected: false, det: d })); S.reviewed[p.page] = false; }
    }
    buildPages(); summary(); renderItems(); renderDetail();
    status(`${res.page_count} page(s) \u00b7 ${res.complete ? "complete" : "INCOMPLETE"} \u00b7 ${res.elapsed_s}s` + (labels ? " \u00b7 saved labels loaded" : ""));
  } catch (e) { status(e.message); } finally { $("stage").classList.remove("busy"); }
}

// ------------------------------------------------------------------ pages and overlays
const bbox = (pts) => { const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]); const x = Math.min(...xs), y = Math.min(...ys); return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y }; };
const pageInfo = (n) => S.result.pages.find((p) => p.page === n);
const dims = (n) => { const p = pageInfo(n); return p && p.width_pt ? [p.width_pt, p.height_pt] : [522, 1008]; };
const zoom = () => parseFloat($("zoom").value);

function cls(it) {
  if (it.provenance === "operator_added") return "added";
  if (it.type === "other") return "other";
  return it.det ? (it.det.decoded ? "decoded" : "undecoded") : "decoded";
}

function buildPages() {
  const stage = $("stage"); stage.textContent = "";
  for (const p of S.result.pages) {
    const [W, H] = dims(p.page);
    const block = document.createElement("div"); block.className = "pg"; block.id = "pg" + p.page;
    const head = document.createElement("div"); head.className = "pghead";
    const title = document.createElement("strong"); title.textContent = `Page ${p.page}`;
    const info = document.createElement("span"); info.className = "muted"; info.id = "pginfo" + p.page;
    const lab = document.createElement("label"); const cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!S.reviewed[p.page];
    cb.onchange = () => { S.reviewed[p.page] = cb.checked; }; cb.id = "rev" + p.page; lab.append(cb, " reviewed");
    head.append(title, info, lab);
    block.appendChild(head);
    if (p.status !== "ok") { const m = document.createElement("div"); m.className = "muted pad"; m.textContent = `This page was not processed (${p.status}).`; block.appendChild(m); stage.appendChild(block); continue; }
    const wrap = document.createElement("div"); wrap.className = "wrap";
    const img = document.createElement("img"); img.alt = `page ${p.page}`; img.loading = "lazy"; img.dataset.page = p.page;
    const svg = document.createElementNS(NS, "svg"); svg.setAttribute("preserveAspectRatio", "none"); svg.id = "ov" + p.page; svg.dataset.page = p.page;
    svg.addEventListener("mousedown", (ev) => onDown(ev, p.page));
    svg.addEventListener("mousemove", (ev) => onMove(ev, p.page));
    wrap.append(img, svg); block.appendChild(wrap); stage.appendChild(block);
    sizePage(p.page);
    drawOverlay(p.page);
  }
}

function sizePage(n) {
  const [W, H] = dims(n), z = zoom();
  const img = document.querySelector(`#pg${n} img`), svg = $("ov" + n); if (!img) return;
  img.style.width = Math.round(W * z * 1.333) + "px";
  img.src = `/api/ui/page-image?id=${S.docId}&page=${n}&dpi=${Math.min(200, Math.max(60, Math.round(96 * z)))}&t=${encodeURIComponent(TOKEN)}`;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
}

function poly(pts, klass) {
  const el = document.createElementNS(NS, "polygon");
  el.setAttribute("points", pts.map((q) => q.join(",")).join(" ")); el.setAttribute("class", klass); return el;
}

function drawOverlay(n) {
  const svg = $("ov" + n); if (!svg) return;
  svg.textContent = ""; svg.classList.toggle("adding", S.adding);
  const p = pageInfo(n);
  (S.work[n] || []).forEach((it, idx) => {
    if (it.rejected) return;
    const sel = S.sel && S.sel.page === n && S.sel.idx === idx;
    const el = poly(it.polygon_pt, "poly " + cls(it) + (sel ? " sel" : ""));
    el.onclick = (e) => { e.stopPropagation(); if (!S.adding) select(n, idx, false); };
    svg.appendChild(el);
  });
  if (S.drag && S.drag.page === n) {
    const d = S.drag, r = document.createElementNS(NS, "rect");
    r.setAttribute("x", Math.min(d.x0, d.x1)); r.setAttribute("y", Math.min(d.y0, d.y1));
    r.setAttribute("width", Math.abs(d.x1 - d.x0)); r.setAttribute("height", Math.abs(d.y1 - d.y0)); r.setAttribute("class", "poly added");
    svg.appendChild(r);
  }
  const live = (S.work[n] || []).filter((i) => !i.rejected);
  const info = $("pginfo" + n);
  if (info) info.textContent = ` \u00b7 ${live.filter((i) => i.type !== "other").length} barcode(s), ${live.filter((i) => i.type === "other").length} other line(s)` + (p.other_lines === "not_available" ? " \u00b7 no text layer" : "");
}

function redrawAll() { for (const p of S.result.pages) drawOverlay(p.page); renderItems(); renderDetail(); summary(); }

function summary() {
  if (!S.result) return;
  let bar = 0, und = 0, oth = 0;
  for (const p of S.result.pages) for (const it of S.work[p.page] || []) { if (it.rejected) continue; if (it.type === "other") oth++; else { bar++; if (it.det && !it.det.decoded) und++; } }
  $("summary").textContent = `${bar} barcode(s) found (${bar - und} decoded, ${und} located but not decoded) and ${oth} other line(s) across ${S.result.page_count} page(s).`;
  $("summary").classList.remove("muted");
}

function renderItems() {
  const ul = $("items"); ul.textContent = "";
  if (!S.result) return;
  for (const p of S.result.pages) {
    const live = (S.work[p.page] || []).map((it, idx) => [it, idx]).filter(([it]) => !it.rejected);
    if (!live.length) continue;
    const h = document.createElement("li"); h.className = "gh"; h.textContent = `Page ${p.page}`; ul.appendChild(h);
    for (const [it, idx] of live) {
      const li = document.createElement("li"); const b = bbox(it.polygon_pt);
      if (S.sel && S.sel.page === p.page && S.sel.idx === idx) li.className = "sel";
      li.textContent = `${it.type}${it.det ? (it.det.decoded ? " \u2713" : " (not decoded)") : ""} \u00b7 ${b.w.toFixed(0)}\u00d7${b.h.toFixed(0)} pt @ (${b.x.toFixed(0)}, ${b.y.toFixed(0)})`;
      li.onclick = () => select(p.page, idx, true);
      ul.appendChild(li);
    }
  }
}

function renderDetail() {
  const dl = $("detail"); dl.textContent = "";
  const it = S.sel && (S.work[S.sel.page] || [])[S.sel.idx]; if (!it || it.rejected) return;
  const b = bbox(it.polygon_pt);
  const rows = [["page", String(S.sel.page)], ["type", it.type], ["provenance", it.provenance], ["x, y (pt)", `${b.x.toFixed(2)}, ${b.y.toFixed(2)}`], ["size (pt)", `${b.w.toFixed(2)} \u00d7 ${b.h.toFixed(2)}`]];
  if (it.det) { rows.push(["decoded", it.det.decoded ? "yes" : "no"], ["confidence", String(it.det.confidence)], ["source", it.det.source]);
    if (it.det.decoded && it.det.text != null) rows.push(["text (not saved)", it.det.text]); }
  for (const [k, v] of rows) { const dt = document.createElement("dt"), dd = document.createElement("dd"); dt.textContent = k; dd.textContent = v; dl.append(dt, dd); }
  $("typeSel").value = it.type;
}

function select(page, idx, scroll) {
  S.sel = { page, idx }; redrawAll();
  if (scroll) { const el = document.querySelector(`#ov${page} .sel`) || $("pg" + page); el.scrollIntoView({ block: "center", behavior: "smooth" }); }
}

// ------------------------------------------------------------------ editing
const toPt = (ev, n) => { const r = $("ov" + n).getBoundingClientRect(), [W, H] = dims(n); return [((ev.clientX - r.left) / r.width) * W, ((ev.clientY - r.top) / r.height) * H]; };
function onDown(ev, n) { if (!S.adding) { if (S.sel) { S.sel = null; redrawAll(); } return; } const [x, y] = toPt(ev, n); S.drag = { page: n, x0: x, y0: y, x1: x, y1: y }; }
function onMove(ev, n) { if (S.drag && S.drag.page === n) { [S.drag.x1, S.drag.y1] = toPt(ev, n); drawOverlay(n); } }
window.addEventListener("mouseup", () => {
  if (!S.drag) return; const d = S.drag; S.drag = null;
  const w = Math.abs(d.x1 - d.x0), h = Math.abs(d.y1 - d.y0);
  if (w > 2 && h > 2) {
    const x0 = Math.min(d.x0, d.x1), y0 = Math.min(d.y0, d.y1), r2 = (v) => Math.round(v * 100) / 100;
    (S.work[d.page] = S.work[d.page] || []).push({ type: $("typeSel").value, provenance: "operator_added", rejected: false,
      polygon_pt: [[x0, y0], [x0 + w, y0], [x0 + w, y0 + h], [x0, y0 + h]].map((q) => q.map(r2)) });
    S.sel = { page: d.page, idx: S.work[d.page].length - 1 };
  }
  redrawAll();
});
$("addMode").onclick = () => { S.adding = !S.adding; $("addMode").classList.toggle("on", S.adding); if (S.result) redrawAll(); };
$("delete").onclick = () => { const it = S.sel && (S.work[S.sel.page] || [])[S.sel.idx]; if (it) { it.rejected = true; S.sel = null; redrawAll(); } };
$("typeSel").onchange = () => { const it = S.sel && (S.work[S.sel.page] || [])[S.sel.idx]; if (it && !it.rejected && it.type !== $("typeSel").value) { it.type = $("typeSel").value; if (it.provenance === "proposed_confirmed") it.provenance = "proposed_corrected"; redrawAll(); } };
$("zoom").onchange = () => { if (S.result) { for (const p of S.result.pages) if (p.status === "ok") sizePage(p.page); } };
document.addEventListener("keydown", (e) => {
  if (["SELECT", "INPUT"].includes(e.target.tagName)) return;
  if (e.key === "a") $("addMode").click(); else if (e.key === "Delete") $("delete").click();
});

$("save").onclick = async () => {
  if (!S.result) { status("Process a PDF first."); return; }
  const pages = S.result.pages.filter((p) => p.status === "ok").map((p) => ({
    page: p.page, width_pt: p.width_pt, height_pt: p.height_pt, reviewed: !!S.reviewed[p.page],
    items: (S.work[p.page] || []).filter((i) => !i.rejected).map((i) => ({ type: i.type, polygon_pt: i.polygon_pt, provenance: i.provenance })),
  }));
  try {
    await api("/api/ui/labels", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ gt_schema_version: 1, doc_id: S.docId, pages, detector: { schema_version: S.result.schema_version } }) });
    S.hadLabels = true; status("Labels saved (coordinates only).");
  } catch (e) { status(e.message); }
};

