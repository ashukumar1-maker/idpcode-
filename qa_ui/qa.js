"use strict";
// QA test page. Same-origin calls to POST /api/detect only. The PII type list is embedded in the page by the server (no
// key and no extra request needed). All document-derived text is displayed with textContent only. Nothing is persisted
// in the browser; the PII selection lives in the page for this tab only.
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const NOT_ENABLED = "PII detection is not enabled on this deployment.";
const NO_MATCH_NOTE = "No matches does not mean the document is free of personal information. Detection uses rules on the PDF text layer only; names and addresses have lower recall, and scanned pages (no text layer) are not covered.";
const RECALL_HINT = { higher: "Higher recall (structured identifiers)", medium: "Medium recall", lower: "Lower recall (names and addresses; expect misses)" };
const RECALL_ORDER = ["higher", "medium", "lower"];
let file = null, result = null, timer = null, blobName = "";
let types = [], limitations = "";

const keyRejected = (status) => "The function key was rejected (" + status + "). Check the key and try again.";

function sasValue() { return $("sasUrl").value.trim(); }
function clearSas() { $("sasUrl").value = ""; }
function refresh() { $("process").disabled = !(file || sasValue() || blobName); }
function setFile(f) {
  file = f || null;
  $("fileName").textContent = f ? f.name + "  (" + Math.max(1, Math.round(f.size / 1024)) + " KB)" : "No file chosen";
  if (f) setBlob("");
  refresh();
}
function setBlob(name) {
  blobName = name || "";
  $("blob").value = blobName;
  if (blobName) setFile(null);
  refresh();
}
$("file").onchange = (e) => setFile(e.target.files[0]);
$("blob").onchange = (e) => setBlob(e.target.value);
$("sasUrl").oninput = refresh;
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("drop", (e) => {
  e.preventDefault();
  const f = e.dataTransfer.files[0];
  if (f && (/pdf$/i.test(f.type) || /\.pdf$/i.test(f.name))) setFile(f);
});

// The query string carries images=true (page pictures), the ticked type ids (from the embedded list) and the raw flag; the key is a header only.
function buildQuery() {
  const q = new URLSearchParams();
  q.set("images", "true");                          // plain page pictures (base64 PNG) so the sheets show the real page
  const ids = selectedIds();
  if (ids.length) {
    q.set("pii", ids.join(","));
    if ($("piiRaw").checked && !$("piiRaw").disabled) q.set("pii_raw", "true");
  }
  return "?" + q.toString();
}

async function detect(body, query, ctype, path) {
  const headers = { "Content-Type": ctype || "application/pdf" };
  const key = $("key").value.trim();
  if (key) headers["x-functions-key"] = key;          // local hosts do not check keys; the header is sent only when a key is typed
  const r = await fetch((path || "/api/detect") + (query || ""), { method: "POST", body, headers });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401 || r.status === 403) throw new Error(keyRejected(r.status));
  if (!r.ok) {
    const code = j.error && j.error.code;
    const err = new Error(code === "pii_not_enabled" ? NOT_ENABLED : (j.error && j.error.message) || "The request failed (" + r.status + ").");
    err.code = code; throw err;
  }
  return j;
}

$("process").onclick = async () => {
  const url = sasValue();
  if (!file && !url && !blobName) return;
  const query = buildQuery();
  clearSas();                                   // a pasted SAS is used for this one request only, then gone
  busy(true); $("result").hidden = true;
  result = null;
  for (const t of ["piiTable", "table"]) { const el = $(t); if (el && el.tBodies[0]) el.tBodies[0].textContent = ""; }
  try {
    result = await (url ? detect(JSON.stringify({ url }), query, "application/json")
      : blobName ? detect(null, query + "&name=" + encodeURIComponent(blobName), null, "/api/storage/detect")
      : detect(await file.arrayBuffer(), query));
    show();
  } catch (e) {
    $("result").hidden = false;
    for (const el of document.querySelectorAll("#result > :not(#banner)")) el.hidden = true;
    $("banner").hidden = false;
    banner("err", "Could not process this file", e.message);
    if (e.code === "pii_not_enabled") { piiMsg(NOT_ENABLED); $("piiSection").hidden = true; }
  } finally { resetRaw(); clearSas(); busy(false); }
};

// ---- PII controls -------------------------------------------------------------------------------------------
function piiMsg(text) { const m = $("piiMsg"); m.textContent = text; m.hidden = !text; }
const boxes = () => Array.from(document.querySelectorAll("#piiTypes input[type=checkbox]"));
const selectedIds = () => boxes().filter((c) => c.checked).map((c) => c.value);

function updateRaw() { $("piiRaw").disabled = !selectedIds().length; if ($("piiRaw").disabled) $("piiRaw").checked = false; }
function resetRaw() { $("piiRaw").checked = false; $("piiRaw").disabled = true; }   // OD-8: every Process clears it
function setAll(on) { for (const c of boxes()) c.checked = on; updateRaw(); }
$("piiAll").onclick = () => setAll(true);
$("piiNone").onclick = () => setAll(false);

function renderTypes(list) {
  const host = $("piiTypes"); host.textContent = "";
  const rank = (r) => { const i = RECALL_ORDER.indexOf(r); return i < 0 ? 99 : i; };
  const groups = Array.from(new Set(list.map((t) => t.recall))).sort((a, b) => rank(a) - rank(b));
  for (const g of groups) {
    const box = document.createElement("div"); box.className = "pii-group";
    const h = document.createElement("h4"); h.textContent = RECALL_HINT[g] || String(g); box.appendChild(h);
    for (const t of list.filter((x) => x.recall === g)) {
      const lab = document.createElement("label");
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.value = String(t.id); cb.onchange = updateRaw;
      const span = document.createElement("span"); span.textContent = String(t.label) + (t.requires_keyword ? " (needs a label nearby)" : "");
      lab.append(cb, span); box.appendChild(lab);
    }
    host.appendChild(box);
  }
}

// Embedded by the server in the page: {enabled, limitations, types}. Rendered at once, no key and no request needed.
function loadConfig() {
  let cfg = { enabled: false, limitations: "", types: [] };
  try {
    const parsed = JSON.parse($("configCard").dataset.piiConfig || "{}");
    if (parsed && typeof parsed === "object") cfg = parsed;
  } catch (e) { cfg = { enabled: false, limitations: "", types: [] }; }
  if (cfg.enabled === true && Array.isArray(cfg.types) && cfg.types.length) {
    types = cfg.types; limitations = typeof cfg.limitations === "string" ? cfg.limitations : "";
    renderTypes(types); $("piiLimits").textContent = limitations; $("piiSection").hidden = false; piiMsg(""); updateRaw();
  } else {
    types = []; limitations = ""; renderTypes([]); $("piiSection").hidden = true; piiMsg(NOT_ENABLED);
  }
}
loadConfig();
$("showOther").checked = true;
$("showPii").checked = true;
$("showPii").onchange = () => document.body.classList.toggle("hide-pii", !$("showPii").checked);

const typeLabel = (id) => { const t = types.find((x) => x.id === id); return t ? String(t.label) : String(id); };
const piiOf = (p) => (p && p.pii && typeof p.pii === "object" ? p.pii : null);
const piiActive = () => !!(result && result.pii && Array.isArray(result.pii.requested_types) && result.pii.requested_types.length);

// A copy for the Raw JSON panel and the download: raw values are removed (OD-6); the table is the only place they show.
function withoutRaw(res) {
  const copy = JSON.parse(JSON.stringify(res));
  for (const p of copy.pages || []) {
    delete p.image;                                  // page pictures are large and not part of the value-free copy
    for (const m of (p.pii && p.pii.matches) || []) delete m.value;
    for (const d of p.detections || []) { if ("text" in d) d.text = null; delete d.text_b64; }
  }
  return copy;
}

function busy(on) {
  $("process").disabled = on || !(file || sasValue() || blobName);
  $("file").disabled = on;
  $("blob").disabled = on;
  clearInterval(timer);
  if (on) {
    const t0 = Date.now();
    const tick = () => { $("progress").textContent = ""; const s = document.createElement("span"); s.className = "spin"; $("progress").append(s, "Processing... " + Math.round((Date.now() - t0) / 1000) + " s (about 1-3 s per page)"); };
    tick(); timer = setInterval(tick, 1000);
  } else { $("progress").textContent = ""; }
}

function banner(kind, title, sub) {
  const b = $("banner"); b.className = "banner " + kind; b.textContent = "";
  b.append(title);
  if (sub) { const s = document.createElement("small"); s.textContent = sub; b.appendChild(s); }
}

const kindOf = (d) => (d.type === "other" ? "other" : d.decoded ? "decoded" : "undecoded");
const labelOf = (d) => (d.type === "other" ? "Numeric line" : d.decoded ? "Decoded" : "Not readable");
const fmt = (v) => (Math.round(v * 10) / 10).toString();

function show() {
  $("result").hidden = false;
  for (const el of document.querySelectorAll("#result > *")) el.hidden = false;
  const items = [];
  for (const p of result.pages) for (const d of p.detections) items.push({ n: items.length + 1, p, d });
  const barcodes = items.filter((i) => i.d.type !== "other"), others = items.length - barcodes.length;
  const decoded = barcodes.filter((i) => i.d.decoded).length;
  const pagesWith = new Set(barcodes.map((i) => i.p.page)).size;
  if (!barcodes.length) banner("none", "No barcodes found in this PDF.", others ? others + " numeric line(s) (OCR/MICR) found." : "Checked " + result.page_count + " page(s).");
  else banner("ok", "Found " + barcodes.length + " barcode" + (barcodes.length === 1 ? "" : "s") + " on " + pagesWith + " of " + result.page_count + " page" + (result.page_count === 1 ? "" : "s"),
    decoded + " decoded, " + (barcodes.length - decoded) + " found but not readable" + (others ? ", plus " + others + " numeric line(s)" : "") + " - processed in " + result.elapsed_s + " s");
  if (!result.complete) { const w = document.createElement("small"); w.textContent = "Some pages could not be processed (see the page list below)."; $("banner").appendChild(w); }

  const tb = $("table").tBodies[0]; tb.textContent = "";
  for (const { n, p, d } of items) {
    const tr = document.createElement("tr"); tr.dataset.n = n; tr.dataset.kind = kindOf(d);
    for (const c of [String(n), String(p.page), d.type]) { const td = document.createElement("td"); td.textContent = c; tr.appendChild(td); }
    const st = document.createElement("td"); const tag = document.createElement("span"); tag.className = "tag " + kindOf(d); tag.textContent = labelOf(d); st.appendChild(tag); tr.appendChild(st);
    const tx = document.createElement("td"); tx.className = "text"; tx.textContent = d.text != null ? d.text : (d.text_b64 ? "(binary data)" : "-"); tx.title = tx.textContent; tr.appendChild(tx);
    const b = d.bbox_pt;
    for (const c of [fmt(b.x) + ", " + fmt(b.y), fmt(b.width) + " x " + fmt(b.height)]) { const td = document.createElement("td"); td.textContent = c; tr.appendChild(td); }
    tr.onmouseenter = () => hot(n, true); tr.onmouseleave = () => hot(n, false);
    tr.onclick = () => { const el = document.querySelector('[data-box="' + n + '"]'); if (el) el.scrollIntoView({ block: "center", behavior: "smooth" }); };
    tb.appendChild(tr);
  }
  if (!items.length) { const tr = document.createElement("tr"); const td = document.createElement("td"); td.colSpan = 7; td.className = "empty"; td.textContent = "Nothing detected."; tr.appendChild(td); tb.appendChild(tr); }

  buildPages(items);
  showPii();
  $("raw").textContent = JSON.stringify(withoutRaw(result), null, 2);
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

const piiItems = () => {
  const out = [];
  for (const p of result.pages) for (const m of (piiOf(p) && piiOf(p).matches) || []) out.push({ n: "P" + (out.length + 1), p, m });
  return out;
};

function showPii() {
  const on = piiActive();
  $("piiResults").hidden = !on; $("piiLegend").hidden = !on;
  if (!on) return;
  const items = piiItems();
  const withRaw = !!(result.pii.raw_values && items.some((i) => typeof i.m.value === "string"));
  $("piiNote").textContent = (limitations ? limitations + " " : "") + NO_MATCH_NOTE;

  const counts = new Map();
  for (const { m } of items) counts.set(m.pii_type, (counts.get(m.pii_type) || 0) + 1);
  $("piiBanner").textContent = items.length
    ? "Found " + items.length + " PII match" + (items.length === 1 ? "" : "es") + ": " + Array.from(counts, ([id, c]) => typeLabel(id) + " " + c).join(", ") + "."
    : "No PII matches were found by the rules on the checked pages.";
  const bad = result.pages.filter((p) => piiOf(p) && piiOf(p).status === "error").length;
  if (bad) $("piiBanner").textContent += " " + bad + " page(s) had a PII error, so this PII result is incomplete.";

  const head = $("piiTable").tHead.rows[0]; head.textContent = "";
  const cols = ["#", "Page", "Type", "Masked value"].concat(withRaw ? ["Raw value"] : [], ["Position x, y (pt)", "Size w \u00d7 h (pt)", "Confidence"]);
  for (const c of cols) { const th = document.createElement("th"); th.textContent = c; head.appendChild(th); }
  const tb = $("piiTable").tBodies[0]; tb.textContent = "";
  for (const { n, p, m } of items) {
    const tr = document.createElement("tr"); tr.dataset.pn = n; tr.dataset.kind = "pii";
    const b = m.bbox_pt;
    const cells = [n, String(p.page), typeLabel(m.pii_type), String(m.value_masked)].concat(withRaw ? [typeof m.value === "string" ? m.value : "-"] : [],
      [fmt(b.x) + ", " + fmt(b.y), fmt(b.width) + " x " + fmt(b.height), (Math.round(m.confidence * 100) / 100).toFixed(2)]);
    cells.forEach((c, i) => {
      const td = document.createElement("td");
      if (i === 2) { const tag = document.createElement("span"); tag.className = "tag pii"; tag.textContent = c; td.appendChild(tag); } else td.textContent = c;
      tr.appendChild(td);
    });
    tr.onmouseenter = () => hotPii(n, true); tr.onmouseleave = () => hotPii(n, false);
    tr.onclick = () => { const el = document.querySelector('[data-pii-box="' + n + '"]'); if (el) el.scrollIntoView({ block: "center", behavior: "smooth" }); };
    tb.appendChild(tr);
  }
  if (!items.length) { const tr = document.createElement("tr"); const td = document.createElement("td"); td.colSpan = cols.length; td.className = "empty"; td.textContent = "No PII matches."; tr.appendChild(td); tb.appendChild(tr); }

  const ul = $("piiPageStatus"); ul.textContent = "";
  for (const p of result.pages) {
    const li = document.createElement("li"), s = piiOf(p);
    let t;
    if (!s) t = "not processed (" + String(p.status).replace("_", " ") + ")";
    else if (s.status === "checked") t = "checked (" + ((s.matches && s.matches.length) || 0) + " match" + ((s.matches || []).length === 1 ? "" : "es") + ")";
    else if (s.status === "not_available") t = "not available - scanned or no text layer";
    else if (s.status === "not_requested") t = "not requested";
    else t = "error (" + String(s.error_code || "pii_failed") + ") - result incomplete for this page";
    li.textContent = "Page " + p.page + ": " + t; ul.appendChild(li);
  }
}

function hotPii(n, on) {
  for (const el of document.querySelectorAll('[data-pii-box="' + n + '"]')) el.classList.toggle("hot", on);
  const tr = document.querySelector('tr[data-pn="' + n + '"]'); if (tr) tr.classList.toggle("hot", on);
}

function hot(n, on) {
  for (const el of document.querySelectorAll('[data-box="' + n + '"]')) el.classList.toggle("hot", on);
  const tr = document.querySelector('tr[data-n="' + n + '"]'); if (tr) tr.classList.toggle("hot", on);
}

function buildPages(items) {
  const host = $("pages"); host.textContent = "";
  for (const p of result.pages) {
    const sec = document.createElement("div"); sec.className = "pg";
    const h = document.createElement("h3"); h.textContent = "Page " + p.page + (p.status !== "ok" ? " (" + p.status.replace("_", " ") + ")" : ""); sec.appendChild(h);
    if (p.status !== "ok") { host.appendChild(sec); continue; }
    const W = p.width_pt, H = p.height_pt;
    const pic = p.image && typeof p.image.data_b64 === "string" && p.image.width_px > 0 && p.image.height_px > 0;
    const wrap = document.createElement("div"); wrap.className = pic ? "wrap" : "wrap blank"; wrap.dataset.w = W;
    wrap.style.aspectRatio = pic ? p.image.width_px + " / " + p.image.height_px : W + " / " + H;   // the sheet follows the picture
    if (!pic) {
      const note = document.createElement("div"); note.className = "blank-note";
      note.textContent = "No page picture for this page; showing a blank sheet with the boxes in place."; sec.appendChild(note);
    } else {
      const img = document.createElement("img"); img.alt = "Page " + p.page; img.src = "data:image/png;base64," + p.image.data_b64;
      wrap.appendChild(img);                       // the picture first; the SVG overlay (same page coordinates in points) goes on top
    }
    const svg = document.createElementNS(NS, "svg"); svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("preserveAspectRatio", "none");
    for (const it of items.filter((i) => i.p.page === p.page)) {
      const g = document.createElementNS(NS, "g"); g.dataset.box = it.n; g.dataset.kind = kindOf(it.d);
      const poly = document.createElementNS(NS, "polygon");
      poly.setAttribute("points", it.d.polygon_pt.map((q) => q.join(",")).join(" ")); poly.setAttribute("class", "box " + kindOf(it.d));
      poly.dataset.box = it.n;
      const t = document.createElementNS(NS, "title"); t.textContent = "#" + it.n + " " + it.d.type; poly.appendChild(t);
      poly.onmouseenter = () => hot(it.n, true); poly.onmouseleave = () => hot(it.n, false);
      const b = it.d.bbox_pt, lw = 8 + String(it.n).length * 7, lx = Math.min(Math.max(0, b.x), W - lw), ly = Math.max(0, b.y - 13);
      const lab = document.createElementNS(NS, "g"); lab.setAttribute("class", "lab");
      const r = document.createElementNS(NS, "rect"); r.setAttribute("x", lx); r.setAttribute("y", ly); r.setAttribute("width", lw); r.setAttribute("height", 12); r.setAttribute("rx", 2);
      const tx = document.createElementNS(NS, "text"); tx.setAttribute("x", lx + 4); tx.setAttribute("y", ly + 9.5); tx.textContent = String(it.n);
      lab.append(r, tx); g.append(poly, lab); svg.appendChild(g);
    }
    for (const it of piiItems().filter((i) => i.p.page === p.page)) {
      const g = document.createElementNS(NS, "g"); g.dataset.piiBox = it.n; g.dataset.kind = "pii";
      const poly = document.createElementNS(NS, "polygon");
      poly.setAttribute("points", it.m.polygon_pt.map((q) => q.join(",")).join(" ")); poly.setAttribute("class", "box pii");
      poly.dataset.piiBox = it.n;
      const t = document.createElementNS(NS, "title"); t.textContent = it.n + " " + typeLabel(it.m.pii_type); poly.appendChild(t);
      poly.onmouseenter = () => hotPii(it.n, true); poly.onmouseleave = () => hotPii(it.n, false);
      const b = it.m.bbox_pt, lw = 8 + it.n.length * 7, lx = Math.min(Math.max(0, b.x), W - lw), ly = Math.max(0, b.y - 13);
      const lab = document.createElementNS(NS, "g"); lab.setAttribute("class", "lab pii");
      const r = document.createElementNS(NS, "rect"); r.setAttribute("x", lx); r.setAttribute("y", ly); r.setAttribute("width", lw); r.setAttribute("height", 12); r.setAttribute("rx", 2);
      const tx = document.createElementNS(NS, "text"); tx.setAttribute("x", lx + 4); tx.setAttribute("y", ly + 9.5); tx.textContent = it.n;
      lab.append(r, tx); g.append(poly, lab); svg.appendChild(g);
    }
    wrap.appendChild(svg); sec.appendChild(wrap); host.appendChild(sec);
  }
  applyZoom();
}

function applyZoom() {
  const large = $("zoom").value === "large";
  for (const wrap of document.querySelectorAll(".wrap")) wrap.style.width = large ? "min(100%, 1100px)" : "min(100%, 760px)";
}
$("zoom").onchange = applyZoom;
$("showOther").onchange = () => document.body.classList.toggle("hide-other", !$("showOther").checked);

$("download").onclick = () => {
  if (!result) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(withoutRaw(result), null, 2)], { type: "application/json" }));
  a.download = "barcode-results.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};

// ---- Azure Storage: the server lists the configured container; re-listed every refresh_s seconds (default 5 min) and on Refresh.
let refreshS = 300, nextAt = 0, listing = false, storageText = "Not loaded yet.";
function storageStatus() {
  const left = nextAt ? Math.max(0, Math.round((nextAt - Date.now()) / 1000)) : 0;
  $("storageStatus").textContent = storageText + (nextAt ? "  Next refresh in " + Math.floor(left / 60) + ":" + String(left % 60).padStart(2, "0") + "." : "");
}
async function listStorage() {
  if (listing) return;
  listing = true; $("blobRefresh").disabled = true; storageText = "Refreshing..."; storageStatus();
  try {
    const headers = {};
    const key = $("key").value.trim();
    if (key) headers["x-functions-key"] = key;
    const r = await fetch("/api/storage/files", { headers });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 || r.status === 403) throw new Error(keyRejected(r.status));
    if (!r.ok) throw new Error((j.error && j.error.message) || "The request failed (" + r.status + ").");
    refreshS = j.refresh_s || 300;
    const keep = blobName;
    const sel = $("blob");
    while (sel.options.length > 1) sel.remove(1);
    for (const f of j.files) sel.add(new Option(f.name + (f.size ? "  (" + Math.max(1, Math.round(f.size / 1024)) + " KB)" : ""), f.name));
    setBlob(j.files.some((f) => f.name === keep) ? keep : "");
    storageText = j.files.length + " PDF(s) in " + j.container + (j.prefix ? "/" + j.prefix : "") + (j.truncated ? " (list truncated)" : "") +
      ", last refreshed " + new Date().toLocaleTimeString() + ".";
  } catch (e) {
    storageText = "Could not list Azure Storage: " + e.message;
  } finally {
    listing = false; $("blobRefresh").disabled = false;
    nextAt = Date.now() + refreshS * 1000;
    storageStatus();
  }
}
$("blobRefresh").onclick = listStorage;
$("key").addEventListener("change", listStorage);
setInterval(() => { if (nextAt && Date.now() >= nextAt) listStorage(); else storageStatus(); }, 1000);
listStorage();