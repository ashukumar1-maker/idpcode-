"use strict";
// Simple test page. No external requests. Decoded text is displayed with textContent only.
const TOKEN = document.querySelector('meta[name="bd-token"]').content;
const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
let file = null, result = null, timer = null;

function api(path, opts = {}) {
  opts.headers = Object.assign({ "X-BD-Token": TOKEN }, opts.headers || {});
  return fetch(path, opts).then(async (r) => {
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((j.error && j.error.message) || "The request failed (" + r.status + ").");
    return j;
  });
}

function setFile(f) {
  file = f || null;
  $("fileName").textContent = f ? f.name + "  (" + Math.max(1, Math.round(f.size / 1024)) + " KB)" : "No file chosen";
  $("process").disabled = !f;
}
$("file").onchange = (e) => setFile(e.target.files[0]);
document.addEventListener("dragover", (e) => e.preventDefault());
document.addEventListener("drop", (e) => {
  e.preventDefault();
  const f = e.dataTransfer.files[0];
  if (f && (/pdf$/i.test(f.type) || /\.pdf$/i.test(f.name))) setFile(f);
});

$("process").onclick = async () => { if (file) run("/api/ui/detect", await file.arrayBuffer()); };

function busy(on) {
  $("process").disabled = on || !file;
  $("file").disabled = on;
  clearInterval(timer);
  if (on) {
    const t0 = Date.now();
    const tick = () => { $("progress").textContent = ""; const s = document.createElement("span"); s.className = "spin"; $("progress").append(s, "Processing... " + Math.round((Date.now() - t0) / 1000) + " s (about 1-3 s per page)"); };
    tick(); timer = setInterval(tick, 1000);
  } else { $("progress").textContent = ""; }
}

async function run(url, body) {
  busy(true); $("result").hidden = true;
  try {
    result = await api(url, { method: "POST", body, headers: { "Content-Type": "application/pdf" } });
    show();
  } catch (e) {
    $("result").hidden = false;
    for (const el of document.querySelectorAll("#result > :not(#banner)")) el.hidden = true;
    $("banner").hidden = false;
    banner("err", "Could not process this file", e.message);
  } finally { busy(false); }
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
  $("table").parentElement.hidden = false;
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
    const cells = [String(n), String(p.page), d.type];
    for (const c of cells) { const td = document.createElement("td"); td.textContent = c; tr.appendChild(td); }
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
  $("raw").textContent = JSON.stringify(result, null, 2);
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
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
    const wrap = document.createElement("div"); wrap.className = "wrap"; wrap.dataset.page = p.page;
    const img = document.createElement("img"); img.alt = "Page " + p.page;
    img.src = "/api/ui/page-image?id=" + result.doc_id + "&page=" + p.page + "&dpi=130&t=" + encodeURIComponent(TOKEN);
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
    wrap.append(img, svg); sec.appendChild(wrap); host.appendChild(sec);
    wrap.dataset.w = W;
  }
  applyZoom();
}

function applyZoom() {
  const mode = $("zoom").value;
  for (const wrap of document.querySelectorAll(".wrap")) {
    const W = parseFloat(wrap.dataset.w);
    wrap.style.width = mode === "fit" ? "min(100%, 760px)" : mode === "large" ? "min(100%, 1100px)" : Math.round(W * 1.333) + "px";
  }
}
$("zoom").onchange = applyZoom;
$("showOther").onchange = () => document.body.classList.toggle("hide-other", !$("showOther").checked);

$("download").onclick = () => {
  if (!result) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
  a.download = "barcode-results.json"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
};
