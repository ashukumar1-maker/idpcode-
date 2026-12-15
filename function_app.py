"""Azure Functions entry point (Python v2 model). Five functions:

  POST /api/detect   the raw PDF as the body, or JSON {"url": "<blob SAS url>"} (function key when deployed).
                     Optional query options: pii=<ids|all> and pii_raw=true (only where BD_ENABLE_PII=1); output=json|image
                     (default json = the coordinates; image = a PNG of one page with the detected areas drawn), page=<n>
                     and dpi=<40..200> for the picture.
  GET  /api/health   anonymous liveness probe.
  GET  /api/storage/files    function key; the PDFs in the Azure Storage container set by BD_STORAGE_* (404
                     storage_not_configured when BD_STORAGE_CONNECTION_STRING is unset).
  POST /api/storage/detect?name=<blob>  function key; reads that PDF from the container and answers exactly like
                     /api/detect (same query options).
  GET  /ui           anonymous; only when BD_ENABLE_QA_PAGE=1 (otherwise 404). A static test page (qa_ui/) that holds no
                     secret: the operator pastes the function key and the browser calls POST /api/detect. The page
                     embeds the PII type list server-side. Its two assets are served by this same route:
                     /ui?asset=qa.js and /ui?asset=qa.css (allow-list of exactly those names).

The local labelling/review tool is not part of this host: run_ui.cmd starts adapters/ui_server.py (BD_ENABLE_UI no
longer has any effect here).
"""
import html
import json
import logging
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import azure.functions as func

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))   # deployed package has src/ beside this file
from barcode_detector import SCHEMA_VERSION  # noqa: E402

from barcode_detector import pii  # noqa: E402
from barcode_detector.adapters import storage  # noqa: E402
from barcode_detector.adapters.handler import (ImageResponse, error_body, handle_detect, handle_detect_image,  # noqa: E402
                                               to_json)
from barcode_detector.config import BDError, Config  # noqa: E402

logging.getLogger("barcode_detector").setLevel(logging.INFO)

if os.environ.get("BD_PREWARM") == "1":   # start a spare detection worker now so the first request is fast
    from barcode_detector.isolation import prewarm
    prewarm()

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

# Responses that can carry PII values are never cached or sniffed (OD-9).
_NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _json_response(status: int, payload: dict) -> func.HttpResponse:
    try:
        body = to_json(payload)       # the one serialiser that reveals PII values; a stray Sensitive fails closed
    except Exception:
        status, body = 500, json.dumps(error_body("internal_error", "The document could not be processed."))
    return func.HttpResponse(body, status_code=status, mimetype="application/json", headers=dict(_NO_STORE))


def _image_response(image: ImageResponse) -> func.HttpResponse:
    return func.HttpResponse(image.png, status_code=200, mimetype="image/png", headers={
        **_NO_STORE, "X-BD-Page": str(image.page), "X-BD-Page-Count": str(image.page_count),
        "X-BD-Detections": str(image.detections)})          # counts only: never a value


@app.route(route="api/detect", methods=["POST"])
def detect(req: func.HttpRequest) -> func.HttpResponse:
    # req.params hides repeated names; the URL keeps them, so the options are read from there (DR-005).
    query = parse_qs(urlparse(req.url).query, keep_blank_values=True)
    return _detect_bytes(req.get_body(), req.headers.get("content-type"), query)


def _detect_bytes(body: bytes, content_type: str | None, query: dict) -> func.HttpResponse:
    if query.get("output") == ["image"]:    # anything else (including a bad or repeated output) is validated by handle_detect
        status, payload = handle_detect_image(body, content_type, query=query)
        if isinstance(payload, ImageResponse):
            return _image_response(payload)
        return _json_response(status, payload)
    status, payload = handle_detect(body, content_type, query=query)
    return _json_response(status, payload)


@app.route(route="api/storage/files", methods=["GET"])
def storage_files(req: func.HttpRequest) -> func.HttpResponse:
    try:
        return _json_response(200, storage.list_pdfs())
    except BDError as e:
        return _json_response(e.status, error_body(e.code, e.message))


@app.route(route="api/storage/detect", methods=["POST"])
def storage_detect(req: func.HttpRequest) -> func.HttpResponse:
    query = parse_qs(urlparse(req.url).query, keep_blank_values=True)
    try:
        names = query.get("name", [])
        if len(names) != 1:
            raise BDError("invalid_blob_name", "Give exactly one blob name as ?name=.", 400)
        data = storage.download(names[0], Config.from_env().max_bytes)
    except BDError as e:
        return _json_response(e.status, error_body(e.code, e.message))
    return _detect_bytes(data, "application/pdf", query)


@app.route(route="api/health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps({"status": "ok", "schema_version": SCHEMA_VERSION}), mimetype="application/json")


# ---------------------------------------------------------------- test page (opt-in)
_QA_DIR = Path(__file__).resolve().parent / "qa_ui"
_QA_ASSETS = {"qa.js": "text/javascript; charset=utf-8", "qa.css": "text/css; charset=utf-8"}   # the whole allow-list
_QA_HTML = "qa.html"
_QA_PLACEHOLDER = "__PII_CONFIG__"
_QA_CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
           "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
_PAGE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": _QA_CSP}


def _pii_config_attr(cfg: Config) -> str:
    """The PII configuration embedded in the page (so the checkboxes need no key and no extra request), HTML-escaped
    for use inside a double-quoted attribute."""
    payload = {"enabled": cfg.enable_pii, "limitations": pii.LIMITATIONS, "types": list(pii.list_types())}
    return html.escape(json.dumps(payload), quote=True)


@app.route(route="ui", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def ui(req: func.HttpRequest) -> func.HttpResponse:
    if os.environ.get("BD_ENABLE_QA_PAGE") != "1":
        return func.HttpResponse("Not found", status_code=404)
    asset = parse_qs(urlparse(req.url).query, keep_blank_values=True).get("asset", [])
    if len(asset) == 1 and asset[0] in _QA_ASSETS and (_QA_DIR / asset[0]).is_file():     # exact names only, never a path
        return func.HttpResponse((_QA_DIR / asset[0]).read_bytes(), status_code=200,
                                 headers={"Content-Type": _QA_ASSETS[asset[0]], **_PAGE_HEADERS})
    page = (_QA_DIR / _QA_HTML).read_text(encoding="utf-8").replace(_QA_PLACEHOLDER, _pii_config_attr(Config.from_env()))
    return func.HttpResponse(page.encode("utf-8"), status_code=200,
                             headers={"Content-Type": "text/html; charset=utf-8", **_PAGE_HEADERS})
