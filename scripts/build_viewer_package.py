"""Assemble the deployable viewer Function App into dist/viewer_app (and dist/viewer_app.zip).

    python scripts/build_viewer_package.py            # build + zip
    python scripts/build_viewer_package.py --check    # build, then call every route in-process and list the files

The package is self-contained: viewer_app/ (function_app.py, viewer_core.py, host.json, requirements.txt, static/) plus a
copy of src/barcode_detector, laid out as the function expects (src/ beside function_app.py). Nothing else ships.
"""
import argparse
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "viewer_app"
SRC = ROOT / "src" / "barcode_detector"
OUT = ROOT / "dist" / "viewer_app"
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pdf", "*.log", "local.settings.json", "*.example", ".venv", ".git*")


def build() -> Path:
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(APP, OUT, ignore=SKIP)
    shutil.copytree(SRC, OUT / "src" / "barcode_detector", ignore=SKIP)
    archive = OUT.with_suffix(".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in sorted(OUT.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(OUT))
    return archive


def check(sample: Path | None) -> None:
    sys.path.insert(0, str(OUT))
    import azure.functions as func
    import function_app as fa

    def call(fn, method, url, body=b"", headers=None):
        req = func.HttpRequest(method, url, body=body, headers=headers or {}, params={})
        return fn.build().get_user_function()(req)

    health = call(fa.health, "GET", "/api/health")
    page = call(fa.viewer, "GET", "/viewer")
    print("health", health.status_code, "| viewer page", page.status_code, len(page.get_body()), "bytes")
    assert health.status_code == 200 and page.status_code == 200 and b"__MAX_DPI__" not in page.get_body()
    bad = call(fa.process, "POST", "/api/process?dpi=9999", b"%PDF-1.4", {"content-type": "application/pdf"})
    print("dpi too high ->", bad.status_code, bad.get_body().decode()[:90])
    assert bad.status_code == 400
    import os
    if not os.environ.get("BD_STORAGE_CONNECTION_STRING"):
        st = call(fa.storage_files, "GET", "/api/storage/files")
        print("storage list (not configured) ->", st.status_code)
        assert st.status_code == 404 and b"storage_not_configured" in st.get_body()
    if sample:
        import json
        pdf = sample.read_bytes()
        hdr = {"content-type": "application/pdf"}
        r = call(fa.process, "POST", "/api/process?dpi=100", pdf, hdr)
        j = json.loads(r.get_body())
        print("process", r.status_code, j["page_count"], "pages,", sum(len(p["detections"]) for p in j["pages"]), "detections")
        assert r.status_code == 200
        r = call(fa.redact, "POST", "/api/redact?dpi=100", pdf, hdr)
        j = json.loads(r.get_body())
        print("redact", r.status_code, j["redacted_boxes"], "boxes,", len(j["pdf"]), "base64 chars")
        assert r.status_code == 200 and j["redacted_boxes"] > 0
    files = sorted(p.relative_to(OUT).as_posix() for p in OUT.rglob("*") if p.is_file())
    print(len(files), "files in the package")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="call the routes in-process after building")
    ap.add_argument("--sample", type=Path, help="a PDF to run through /api/process and /api/redact with --check")
    args = ap.parse_args()
    zip_path = build()
    print(f"built {OUT} and {zip_path} ({zip_path.stat().st_size // 1024} KB)")
    if args.check:
        check(args.sample)
