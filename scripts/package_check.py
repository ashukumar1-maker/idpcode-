r"""Builds the deployment package as `func publish` would (honouring .funcignore), then imports and calls the function
from that clean copy to prove it is self-contained and ships nothing it should not.

    .venv\Scripts\python.exe scripts/package_check.py
"""
from __future__ import annotations

import fnmatch
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from pdfgen import Page, barcode_matrix, build_pdf  # noqa: E402

CHILD = r'''
import json, os, sys
import azure.functions as func
root = os.getcwd()
sys.path.insert(0, root)      # the Azure worker puts the app folder on the path
import function_app
import barcode_detector
norm = lambda x: os.path.normcase(os.path.realpath(x))
assert norm(barcode_detector.__file__).startswith(norm(root)), "package imported from outside the deployment folder: " + barcode_detector.__file__
pdf = open(sys.argv[1], "rb").read()
text_pdf = open(sys.argv[2], "rb").read()
fn = lambda name: getattr(function_app, name)._function.get_user_function()
_fns = list(function_app.app.get_functions())   # may only be called once per process
route_fn = lambda route: next(f.get_user_function() for f in _fns if f.get_trigger().route == route)
r = fn("detect")(func.HttpRequest(method="POST", url="/api/detect", body=pdf, headers={"content-type": "application/pdf"}))
body = json.loads(r.get_body())
assert r.status_code == 200 and body["pages"][0]["detections"][0]["text"] == "PKG-CHECK", (r.status_code, body)
assert body["schema_version"] == "1.1" and body["pages"][0]["pii"] == {"status": "not_requested"}
assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Content-Type-Options"] == "nosniff"
h = fn("health")(func.HttpRequest(method="GET", url="/api/health", body=b""))
assert h.status_code == 200
levels = {f.get_function_name(): f.get_trigger().auth_level for f in _fns}
assert levels == {"detect": func.AuthLevel.FUNCTION, "health": func.AuthLevel.ANONYMOUS, "ui": func.AuthLevel.ANONYMOUS,
                  "storage_files": func.AuthLevel.FUNCTION, "storage_detect": func.AuthLevel.FUNCTION}, levels
assert {f.get_trigger().route for f in _fns} == {"api/detect", "api/health", "ui", "api/storage/files", "api/storage/detect"}, \
    "unexpected route set"
os.environ.pop("BD_STORAGE_CONNECTION_STRING", None)
st = fn("storage_files")(func.HttpRequest(method="GET", url="/api/storage/files", body=b""))
assert st.status_code == 404 and json.loads(st.get_body())["error"]["code"] == "storage_not_configured", st.status_code
import azure.storage.blob  # noqa: F401  (the storage SDK must be installable from requirements.txt)
refused = fn("detect")(func.HttpRequest(method="POST", url="/api/detect?pii=email", body=text_pdf, headers={"content-type": "application/pdf"}))
assert refused.status_code == 400 and json.loads(refused.get_body())["error"]["code"] == "pii_not_enabled"
os.environ["BD_ENABLE_PII"] = "1"
os.environ["BD_ISOLATE"] = "0"
on = fn("detect")(func.HttpRequest(method="POST", url="/api/detect?pii=email", body=text_pdf, headers={"content-type": "application/pdf"}))
pb = json.loads(on.get_body())
m = pb["pages"][0]["pii"]["matches"][0]
assert on.status_code == 200 and m["pii_type"] == "email" and "value" not in m and m["value_masked"].startswith("*"), (on.status_code,)
img = fn("detect")(func.HttpRequest(method="POST", url="/api/detect?output=image&page=1&dpi=60&pii=email", body=text_pdf, headers={"content-type": "application/pdf"}))
assert img.status_code == 200 and img.mimetype == "image/png" and img.get_body()[:8] == b"\x89PNG\r\n\x1a\n", (img.status_code, img.mimetype)
assert img.headers["Cache-Control"] == "no-store" and img.headers["X-BD-Page"] == "1" and img.headers["X-BD-Page-Count"] == "1"
bad_out = fn("detect")(func.HttpRequest(method="POST", url="/api/detect?output=bogus", body=text_pdf, headers={"content-type": "application/pdf"}))
assert bad_out.status_code == 400 and json.loads(bad_out.get_body())["error"]["code"] == "invalid_output"
import base64 as _b64
ipic = fn("detect")(func.HttpRequest(method="POST", url="/api/detect?images=true&dpi=60", body=text_pdf, headers={"content-type": "application/pdf"}))
ib = json.loads(ipic.get_body())
pim = ib["pages"][0]["image"]
assert ipic.status_code == 200 and pim["mime"] == "image/png" and _b64.b64decode(pim["data_b64"])[:8] == b"\x89PNG\r\n\x1a\n", ipic.status_code
bad_img = fn("detect")(func.HttpRequest(method="POST", url="/api/detect?images=true&output=image", body=text_pdf, headers={"content-type": "application/pdf"}))
assert bad_img.status_code == 400 and json.loads(bad_img.get_body())["error"]["code"] == "invalid_images"
del os.environ["BD_ENABLE_PII"], os.environ["BD_ISOLATE"]
import json as _j
jreq = lambda url, obj: func.HttpRequest(method="POST", url=url, body=_j.dumps(obj).encode(), headers={"content-type": "application/json"})
j_off = fn("detect")(jreq("/api/detect", {"url": "https://acct.blob.core.windows.net/c/b.pdf?sig=x"}))
assert j_off.status_code == 400 and json.loads(j_off.get_body())["error"]["code"] == "url_input_not_enabled", j_off.status_code
os.environ["BD_ENABLE_URL_INPUT"] = "1"      # a disallowed host is refused before any socket is opened
j_bad = fn("detect")(jreq("/api/detect", {"url": "https://example.com/x.pdf"}))
assert j_bad.status_code == 400 and json.loads(j_bad.get_body())["error"]["code"] == "url_host_not_allowed", j_bad.status_code
j_shape = fn("detect")(jreq("/api/detect", {"url": "https://x", "k": 1}))
assert j_shape.status_code == 400 and json.loads(j_shape.get_body())["error"]["code"] == "invalid_url"
del os.environ["BD_ENABLE_URL_INPUT"]
u = route_fn("ui")(func.HttpRequest(method="GET", url="http://localhost/ui", body=b"", headers={"host": "localhost"}))
assert u.status_code == 404, "UI must not be served unless BD_ENABLE_QA_PAGE=1 (got %s)" % u.status_code
os.environ["BD_ENABLE_UI"] = "1"           # the local-UI switch has no effect on the Function host any more
u2 = route_fn("ui")(func.HttpRequest(method="GET", url="http://localhost/ui", body=b"", headers={"host": "localhost"}))
assert u2.status_code == 404, "BD_ENABLE_UI must not serve a UI (got %s)" % u2.status_code
del os.environ["BD_ENABLE_UI"]
os.environ["BD_ENABLE_QA_PAGE"] = "1"
os.environ["BD_ENABLE_PII"] = "1"
q = route_fn("ui")(func.HttpRequest(method="GET", url="https://app.azurewebsites.net/ui", body=b"", headers={}))
assert q.status_code == 200 and b'id="key"' in q.get_body(), "QA page missing from the package (got %s)" % q.status_code
import html as _h, re as _re
cfg = json.loads(_h.unescape(_re.search(r'data-pii-config="([^"]*)"', q.get_body().decode()).group(1)))
assert cfg["enabled"] is True and len(cfg["types"]) == 14, "the PII type list must be embedded in the page"
js = route_fn("ui")(func.HttpRequest(method="GET", url="https://app.azurewebsites.net/ui?asset=qa.js", body=b"", headers={}))
assert js.status_code == 200 and js.headers["Content-Type"].startswith("text/javascript"), "qa.js missing from the package"
assert b'"images", "true"' in js.get_body(), "qa.js in the package does not request the page pictures"
print("OK routes/detect/health/storage-off/pii/image-output/page-images/url-input-off-and-guarded/ui-off/qa-page-with-embedded-types from", root)
'''


def ignored(rel: str, name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(rel, p) or rel.split("/")[0] == p.rstrip("/") for p in patterns)


def main() -> int:
    patterns = [l.strip() for l in (ROOT / ".funcignore").read_text().splitlines() if l.strip() and not l.startswith("#")]
    out = Path(tempfile.mkdtemp(prefix="bd-package-"))
    try:
        shipped = []
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT).as_posix()
            if any(ignored("/".join(rel.split("/")[: i + 1]), rel.split("/")[i], patterns) for i in range(len(rel.split("/")))):
                continue
            if p.is_file():
                (out / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, out / rel)
                shipped.append(rel)
        print(f"package contains {len(shipped)} files:", ", ".join(shipped[:40]), "..." if len(shipped) > 40 else "")
        bad = [f for f in shipped if f.lower().endswith((".pdf", ".json")) and f not in ("host.json",)] + \
              [f for f in shipped if f.startswith(("tests/", "docs/", "Sample data/", "ground-truth/", "spikes/", ".venv/", "ui/", "schemas/"))] + \
              [f for f in shipped if f in ("local.settings.json", ".env")]
        if bad:
            print("FAIL: package contains files that must not ship:", bad)
            return 1
        required = ["function_app.py", "host.json", "requirements.txt", "src/barcode_detector/pipeline.py",
                    "qa_ui/qa.html", "qa_ui/qa.js", "qa_ui/qa.css", "src/barcode_detector/textlayer.py",
                    "src/barcode_detector/sensitive.py", "src/barcode_detector/adapters/handler.py",
                    "src/barcode_detector/adapters/fetch_url.py", "src/barcode_detector/adapters/storage.py", "src/barcode_detector/control_strip.py",
                    "src/barcode_detector/overlay.py",
                    "src/barcode_detector/output.py"] + \
                   [f"src/barcode_detector/pii/{n}.py" for n in ("__init__", "request", "registry", "validators",
                                                                  "engine", "masking", "locate", "errors")]
        missing = [f for f in required if f not in shipped]
        if missing:
            print("FAIL: package is missing:", missing)
            return 1
        pg = Page()
        pg.image(barcode_matrix("QRCode", "PKG-CHECK"), 100, 300, 90, 90)
        sample = out.parent / (out.name + ".pdf")
        sample.write_bytes(build_pdf([pg]))
        tp = Page()
        tp.text(72, 100, 12, "Email: pkg.check@example.test and some statement text")
        text_sample = out.parent / (out.name + "-text.pdf")
        text_sample.write_bytes(build_pdf([tp]))
        env = {k: v for k, v in __import__("os").environ.items() if not k.startswith(("BD_", "PYTHON"))}
        res = subprocess.run([sys.executable, "-I", "-c", CHILD, str(sample), str(text_sample)], cwd=out, env=env,
                             capture_output=True, text=True, timeout=300)
        print(res.stdout.strip() or res.stderr.strip()[-800:])
        sample.unlink(missing_ok=True)
        text_sample.unlink(missing_ok=True)
        return res.returncode
    finally:
        shutil.rmtree(out, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
