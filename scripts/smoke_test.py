"""Post-deployment smoke test: health, auth, a known synthetic barcode, a bad-input check, the output=image picture, the
images=true page pictures, the removed routes, and PII on/off checks.

    python scripts/smoke_test.py --url https://<app>.azurewebsites.net --key <function key> [--qa-page] [--pii] [--sas-url <SAS>] [--storage]

The app exposes POST /api/detect, GET /api/health, GET /ui (only with BD_ENABLE_QA_PAGE=1) and the Azure Storage routes
GET /api/storage/files and POST /api/storage/detect (404 storage_not_configured unless BD_STORAGE_* is set; checked
with `--storage`).
`--qa-page` says the app has BD_ENABLE_QA_PAGE=1, so /ui and its two assets are expected; without it /ui must be 404.
`--pii` says the app has BD_ENABLE_PII=1; without it the checks expect the PII feature to be off (400
`pii_not_enabled`). `--sas-url` (a read-only, short-lived SAS of a SYNTHETIC PDF blob) says the app has
BD_ENABLE_URL_INPUT=1 and runs the URL-input checks; without it the checks expect URL input to be off (400
`url_input_not_enabled`, or 415 on an app that predates the feature). Uses generated synthetic PDFs only (no real documents). Output lists check names and status codes
only: never response bodies, values or the key. Run it from the project virtual environment.
Note: Core Tools does not enforce function keys locally, so the "refused without a key" checks are meaningful only
against Azure. Prefer a short-lived key; a key on a command line can appear in process listings.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from pdfgen import Page, barcode_matrix, build_pdf  # noqa: E402

SYNTH_EMAIL = "smoke.user@example.test"      # synthetic, reserved test domain
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
REMOVED_ROUTES = ("/api/pii-types", "/review", "/api/ui/detect", "/api/ui/labels", "/api/ui/page-image", "/static/qa.js")


def call(url, data=None, key=None, ctype="application/pdf"):
    """(status, parsed JSON body). A picture is reported as facts only: {"_content_type": ..., "_png": <is a PNG>}."""
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": ctype, **({"x-functions-key": key} if key else {})})
    try:
        with urllib.request.urlopen(req, timeout=240) as r:
            raw = r.read() or b"{}"
            kind = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if kind == "image/png":
                return r.status, {"_content_type": kind, "_png": raw[:8] == PNG_SIGNATURE}
            try:
                return r.status, json.loads(raw)
            except ValueError:   # an HTML page such as the QA page
                return r.status, {}
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _code(body) -> str:
    return (body.get("error") or {}).get("code", "") if isinstance(body, dict) else ""


def _is_png(body) -> bool:
    return isinstance(body, dict) and body.get("_content_type") == "image/png" and body.get("_png") is True


def _image_ok(im) -> bool:
    """A pages[i].image object holding a decodable PNG whose size matches width_px/height_px (facts only, never printed)."""
    import base64
    import struct
    try:
        raw = base64.b64decode(im["data_b64"], validate=True)
        w, h = struct.unpack(">II", raw[16:24])
        return (raw[:8] == PNG_SIGNATURE and im.get("mime") == "image/png" and (w, h) == (im["width_px"], im["height_px"])
                and w > 0 and h > 0 and im.get("dpi", 0) > 0)
    except Exception:
        return False


def pii_pdf() -> bytes:
    """Page 1: a QR plus a synthetic e-mail in the text layer. Page 2: a QR only (no text layer)."""
    p1 = Page()
    p1.image(barcode_matrix("QRCode", "SMOKE-QR"), 100, 300, 90, 90)
    p1.text(72, 100, 12, "Contact: " + SYNTH_EMAIL + " for the statement")
    p2 = Page()
    p2.image(barcode_matrix("QRCode", "SMOKE-QR-2"), 100, 300, 90, 90)
    return build_pdf([p1, p2])


def run_checks(base: str, key: str, qa_page: bool = False, pii: bool = False, call=call, out=print,
               sas_url: str | None = None, storage: bool = False) -> list[str]:
    """Run every check, print `PASS/FAIL name` lines, return the list of failed check names.

    `sas_url` (optional, a read-only short-lived SAS for a SYNTHETIC blob) says the app has BD_ENABLE_URL_INPUT=1 and turns
    on the URL-input checks. Without it the checks expect URL input to be off. The URL is never printed."""
    base, failures = base.rstrip("/"), []

    def check(name, ok, detail=""):
        out(("PASS " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))
        if not ok:
            failures.append(name)

    s, b = call(base + "/api/health")
    check("health is anonymous and ok", s == 200 and b.get("status") == "ok", str(s))
    s, _ = call(base + "/api/detect", b"%PDF-1.4")
    check("detect without a key is refused", s in (401, 403), str(s))
    pg = Page()
    pg.image(barcode_matrix("QRCode", "SMOKE-QR"), 100, 300, 90, 90)
    s, b = call(base + "/api/detect", build_pdf([pg]), key)
    det = (b.get("pages") or [{}])[0].get("detections") or [{}]
    check("known QR is found and decoded", s == 200 and det[0].get("text") == "SMOKE-QR", str(s))
    bx = det[0].get("bbox_pt", {})
    check("box is tight", abs(bx.get("x", 0) - 100) < 3 and abs(bx.get("y", 0) - 300) < 3 and abs(bx.get("width", 0) - 90) < 3)
    check("response schema is 1.1 and PII is not requested by default",
          b.get("schema_version") == "1.1" and (b.get("pages") or [{}])[0].get("pii") == {"status": "not_requested"})
    s, b = call(base + "/api/detect", b"not a pdf", key)
    check("bad input gives a clean 422", s == 422 and _code(b) == "invalid_pdf", str(s))

    # ---- SAS URL input (FR-26) ----
    def post_json(obj, query=""):
        return call(base + "/api/detect" + query, json.dumps(obj).encode(), key, "application/json")
    if sas_url:
        s, b = post_json({"url": "https://example.com/smoke.pdf"})
        check("url input: a host outside the allow-list is refused", s == 400 and _code(b) == "url_host_not_allowed", str(s))
        s, b = post_json({"url": sas_url, "extra": 1})
        check("url input: a malformed body is refused", s == 400 and _code(b) == "invalid_url", str(s))
        s, b = post_json({"url": sas_url})
        det = (b.get("pages") or [{}])[0].get("detections") or []
        check("url input: the SAS URL is fetched and processed",
              s == 200 and b.get("schema_version") == "1.1" and (b.get("page_count") or 0) >= 1 and isinstance(det, list), str(s))
        check("url input: the SAS URL is not echoed", sas_url.split("?")[0] not in json.dumps(b) and "sig=" not in json.dumps(b))
        s, b = post_json({"url": sas_url.split("?")[0].replace("https://", "http://")})
        check("url input: a plain http URL is refused", s == 400 and _code(b) == "url_host_not_allowed", str(s))
        s, b = post_json({"url": sas_url}, "?output=image&page=1&dpi=60")
        check("url input: output=image returns a PNG picture", s == 200 and _is_png(b), str(s))
        s, b = post_json({"url": sas_url}, "?images=true&dpi=60")
        ok_pages = [p for p in b.get("pages") or [] if p.get("status") == "ok"]
        check("url input: images=true embeds a decodable PNG per ok page",
              s == 200 and bool(ok_pages) and all(_image_ok(p.get("image")) for p in ok_pages), str(s))
    else:
        s, b = post_json({"url": "https://example.com/smoke.pdf"})
        check("url input is off by default (JSON url refused)",
              s == 415 or (s == 400 and _code(b) == "url_input_not_enabled"), str(s))

    # ---- output=image (the picture of one page with the detected areas) ----
    doc = pii_pdf()
    s, b = call(base + "/api/detect?output=image&page=1&dpi=60", doc, key)
    check("output=image returns a PNG picture", s == 200 and _is_png(b), str(s))
    s, b = call(base + "/api/detect?output=bogus", doc, key)
    check("output=bogus gives 400 invalid_output", s == 400 and _code(b) == "invalid_output", str(s))
    s, b = call(base + "/api/detect?output=image&dpi=5", doc, key)
    check("dpi out of range gives 400 invalid_dpi", s == 400 and _code(b) == "invalid_dpi", str(s))
    s, b = call(base + "/api/detect?output=image&page=9", doc, key)
    check("a page beyond the document gives 400 invalid_page", s == 400 and _code(b) == "invalid_page", str(s))

    # ---- images=true (plain page pictures embedded in the JSON, used by the QA page) ----
    s, b = call(base + "/api/detect?images=true&dpi=60", doc, key)
    pages = b.get("pages") or []
    ok_pages = [p for p in pages if p.get("status") == "ok"]
    check("images=true: every ok page carries a decodable PNG",
          s == 200 and len(ok_pages) == 2 and all(_image_ok(p.get("image")) for p in ok_pages), str(s))
    s, b = call(base + "/api/detect", doc, key)
    check("images are absent by default", s == 200 and not any("image" in p for p in b.get("pages") or []), str(s))
    s, b = call(base + "/api/detect?images=maybe", doc, key)
    check("images=maybe gives 400 invalid_images", s == 400 and _code(b) == "invalid_images", str(s))
    s, b = call(base + "/api/detect?images=true&output=image", doc, key)
    check("images=true with output=image gives 400 invalid_images", s == 400 and _code(b) == "invalid_images", str(s))

    # ---- PII ----
    if pii:
        s, b = call(base + "/api/detect?pii=email", doc, key)
        pages = b.get("pages") or [{}, {}]
        p1 = (pages[0].get("pii") or {})
        m = (p1.get("matches") or [{}])[0]
        check("a synthetic text page gives a masked match and no raw value",
              s == 200 and p1.get("status") == "checked" and m.get("pii_type") == "email" and bool(m.get("value_masked"))
              and "value" not in m and SYNTH_EMAIL not in json.dumps(b), str(s))
        check("QR is still decoded when PII is on",
              (pages[0].get("detections") or [{}])[0].get("text") == "SMOKE-QR", str(s))
        check("an image-only page reports pii not_available", len(pages) > 1 and (pages[1].get("pii") or {}).get("status") == "not_available", str(s))
        check("top-level pii block reports the request", (b.get("pii") or {}).get("requested_types") == ["email"] and (b.get("pii") or {}).get("raw_values") is False)
        s, b = call(base + "/api/detect?pii=email&pii_raw=true", doc, key)
        m = (((b.get("pages") or [{}])[0].get("pii") or {}).get("matches") or [{}])[0]
        check("pii_raw=true returns the value", s == 200 and m.get("value") == SYNTH_EMAIL, str(s))
        s, b = call(base + "/api/detect?pii=email&output=image&page=1&dpi=60", doc, key)
        check("output=image with pii=email returns a PNG picture", s == 200 and _is_png(b), str(s))
        s, b = call(base + "/api/detect?pii=bogus_type", doc, key)
        check("an unknown type gives 400 invalid_pii_type", s == 400 and _code(b) == "invalid_pii_type", str(s))
        s, b = call(base + "/api/detect?pii_raw=true", doc, key)
        check("pii_raw alone gives 400 pii_raw_requires_type", s == 400 and _code(b) == "pii_raw_requires_type", str(s))
        s, b = call(base + "/api/detect?pii=", doc, key)
        check("an empty pii option gives 400 invalid_pii_option", s == 400 and _code(b) == "invalid_pii_option", str(s))
    else:
        s, b = call(base + "/api/detect?pii=email", doc, key)
        check("a PII request is refused with 400 pii_not_enabled when PII is off", s == 400 and _code(b) == "pii_not_enabled", str(s))

    # ---- routes: exactly /api/detect, /api/health and /ui ----
    s, _ = call(base + "/ui")
    check("QA page is served at /ui" if qa_page else "no UI is served by the deployed app", s == (200 if qa_page else 404), str(s))
    if qa_page:
        for asset in ("qa.js", "qa.css"):
            s, _ = call(base + "/ui?asset=" + asset)
            check(f"/ui?asset={asset} is served", s == 200, str(s))
    for path in REMOVED_ROUTES:
        s, _ = call(base + path)
        check(f"removed route {path} is not served", s == 404, str(s))

    # ---- Azure Storage source (only with --storage: BD_STORAGE_CONNECTION_STRING / BD_STORAGE_CONTAINER are set) ----
    if storage:
        s, _ = call(base + "/api/storage/files")
        check("storage list is refused without a key", s in (401, 403), str(s))
        s, b = call(base + "/api/storage/files", key=key)
        files = b.get("files") if isinstance(b, dict) else None
        check("storage list returns the PDFs of the container", s == 200 and isinstance(files, list), str(s))
        s, b = call(base + "/api/storage/detect?name=..%2Fx.pdf", b"", key)
        check("a bad blob name gives 400 invalid_blob_name", s == 400 and _code(b) == "invalid_blob_name", str(s))
        if files:
            from urllib.parse import quote
            s, b = call(base + "/api/storage/detect?name=" + quote(files[0]["name"], safe=""), b"", key)
            check("the newest blob is processed via /api/storage/detect", s == 200 and "pages" in b, str(s))
    out("\nALL CHECKS PASSED" if not failures else f"\n{len(failures)} CHECK(S) FAILED: {failures}")
    return failures


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--qa-page", action="store_true", help="the app has BD_ENABLE_QA_PAGE=1, so expect the QA page at /ui")
    ap.add_argument("--pii", action="store_true", help="the app has BD_ENABLE_PII=1, so expect PII detection to work")
    ap.add_argument("--sas-url", default=None, help="a read-only, short-lived SAS URL of a SYNTHETIC PDF blob; the app has "
                    "BD_ENABLE_URL_INPUT=1 and the URL-input checks run (never printed; visible in process listings)")
    ap.add_argument("--storage", action="store_true", help="the app has BD_STORAGE_* set; check /api/storage/files and "
                    "/api/storage/detect (processes the newest PDF of the container; use synthetic files on QA)")
    a = ap.parse_args()
    return 1 if run_checks(a.url, a.key, a.qa_page, a.pii, sas_url=a.sas_url, storage=a.storage) else 0


if __name__ == "__main__":
    sys.exit(main())
