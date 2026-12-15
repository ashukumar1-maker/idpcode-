"""Azure Functions entry point (Python v2 model) for the side-by-side viewer and redaction app.

  GET  /viewer        anonymous; the static page. It holds no secret: you paste the function key into the page.
  POST /api/process   function key; the raw PDF as the body, ?dpi=<72..BD_VIEWER_MAX_DPI>. Returns detections and, per
                      page, the original and the boxed picture (base64 PNG).
  POST /api/redact    function key; the raw PDF as the body, same dpi. Returns a redacted PDF (flattened pages with black
                      boxes over every detection, or over exactly the boxes in the optional X-BD-Boxes header
                      'page,x,y,w,h;...' in points as edited in the viewer), a preview picture per page and the box count.
  GET  /api/storage/files  function key; the PDFs in the configured Azure Storage container (the page re-lists them
                      every BD_STORAGE_REFRESH_S seconds, default 300, and has a Refresh button).
  /api/process and /api/redact also take ?blob=<name> with an empty body: the PDF is then read from that container.
  GET  /api/health    anonymous liveness probe.

Bodies are never stored or logged. Settings (all optional): BD_VIEWER_MAX_DPI (default 300), BD_VIEWER_DEFAULT_DPI
(default 150), the BD_STORAGE_* settings (see barcode_detector.adapters.storage) and the BD_* detection settings of the
barcode_detector package (BD_MAX_PAGES, BD_MAX_BYTES, ...).
"""
import json
import logging
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import azure.functions as func

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))   # deployed package has src/ beside this file
sys.path.insert(0, str(Path(__file__).resolve().parent))
from barcode_detector.adapters import storage  # noqa: E402
from barcode_detector.adapters.handler import error_body  # noqa: E402
from barcode_detector.config import BDError, Config  # noqa: E402

import viewer_core  # noqa: E402

logging.getLogger("barcode_detector").setLevel(logging.INFO)

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

MAX_DPI = int(os.environ.get("BD_VIEWER_MAX_DPI", "300"))
DEFAULT_DPI = min(int(os.environ.get("BD_VIEWER_DEFAULT_DPI", "150")), MAX_DPI)
_PAGE = Path(__file__).resolve().parent / "static" / "viewer.html"
_NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
_PAGE_HEADERS = {**_NO_STORE, "Referrer-Policy": "no-referrer",
                 "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                             "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
                                             "base-uri 'none'; form-action 'none'")}


def _json(status: int, payload: dict) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(payload), status_code=status, mimetype="application/json", headers=dict(_NO_STORE))


def _dpi(req: func.HttpRequest) -> float:
    raw = parse_qs(urlparse(req.url).query).get("dpi", [str(DEFAULT_DPI)])
    try:
        value = float(raw[0])
    except ValueError:
        raise BDError("invalid_dpi", f"dpi must be a number from 72 to {MAX_DPI}.", 400) from None
    if not 72 <= value <= MAX_DPI:
        raise BDError("invalid_dpi", f"dpi must be a number from 72 to {MAX_DPI}.", 400)
    return value


def _run(req: func.HttpRequest, work) -> func.HttpResponse:
    try:
        body = req.get_body()
        cfg = Config.from_env()
        blob = parse_qs(urlparse(req.url).query).get("blob")
        if blob:
            if body:
                raise BDError("ambiguous_input", "Send either the PDF body or ?blob=, not both.", 400)
            if len(blob) != 1:
                raise BDError("invalid_blob_name", "Give exactly one blob name.", 400)
            dpi = _dpi(req)
            return _json(200, work(storage.download(blob[0], cfg.max_bytes), dpi, cfg))
        if not body:
            raise BDError("empty_body", "Send the PDF as the raw request body.", 400)
        if len(body) > cfg.max_bytes:
            raise BDError("too_large", f"The PDF is larger than {cfg.max_bytes // (1024 * 1024)} MB.", 413)
        ctype = (req.headers.get("content-type") or "").lower()
        if ctype and not any(t in ctype for t in ("pdf", "octet-stream")):
            raise BDError("unsupported_media_type", "Send the PDF as the raw request body (application/pdf).", 415)
        return _json(200, work(body, _dpi(req), cfg))
    except BDError as e:
        logging.getLogger("barcode_detector").warning("request rejected code=%s", e.code)
        return _json(e.status, error_body(e.code, e.message))
    except Exception:
        logging.getLogger("barcode_detector").error("request failed code=internal_error")   # never surface exception text
        return _json(500, error_body("internal_error", "The document could not be processed."))


@app.route(route="api/process", methods=["POST"])
def process(req: func.HttpRequest) -> func.HttpResponse:
    return _run(req, viewer_core.process)


@app.route(route="api/redact", methods=["POST"])
def redact(req: func.HttpRequest) -> func.HttpResponse:
    # Optional X-BD-Boxes header: the boxes as edited in the viewer ('page,x,y,w,h;...', points); absent = detections.
    return _run(req, lambda data, dpi, cfg: viewer_core.redact(
        data, dpi, cfg, boxes=viewer_core.parse_boxes(req.headers.get("x-bd-boxes"))))


@app.route(route="api/storage/files", methods=["GET"])
def storage_files(req: func.HttpRequest) -> func.HttpResponse:
    try:
        return _json(200, storage.list_pdfs())
    except BDError as e:
        return _json(e.status, error_body(e.code, e.message))


@app.route(route="api/health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(json.dumps({"status": "ok", "max_dpi": MAX_DPI, "default_dpi": DEFAULT_DPI,
                                         "storage": storage.is_enabled()}), mimetype="application/json")


@app.route(route="viewer", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def viewer(req: func.HttpRequest) -> func.HttpResponse:
    page = _PAGE.read_text(encoding="utf-8").replace("__MAX_DPI__", str(MAX_DPI)).replace("__DEFAULT_DPI__", str(DEFAULT_DPI))
    return func.HttpResponse(page.encode("utf-8"), status_code=200,
                             headers={"Content-Type": "text/html; charset=utf-8", **_PAGE_HEADERS})
