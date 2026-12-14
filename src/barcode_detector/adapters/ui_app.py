"""Validation UI logic, independent of the web server (used by the Azure Function host and by ui_server).

Local use only. Loopback Host allow-list, Origin check and a per-launch token protect it from other web pages on
this machine. PDFs live in memory only; the only thing written to disk is coordinate-only Ground Truth.
Detection uses the same handler as the Azure endpoint.
"""
from __future__ import annotations

import hmac
import json
import secrets
import threading
import urllib.error
import urllib.request
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlparse

import pypdfium2 as pdfium

from .. import groundtruth as gtm
from ..config import Config
from ..render import render_png
from .handler import error_body, handle_detect

UI_DIR = Path(__file__).resolve().parents[3] / "ui"
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
MAX_BODY = 25 * 1024 * 1024
LOOPBACK = {"localhost", "127.0.0.1", "[::1]", "::1"}
STATIC = {"simple.js": "text/javascript; charset=utf-8", "simple.css": "text/css; charset=utf-8",
          "review.js": "text/javascript; charset=utf-8", "review.css": "text/css; charset=utf-8"}


def _hostname(value: str) -> str:
    value = value.strip()
    if value.startswith("["):
        return value.split("]")[0] + "]"
    return value.split(":")[0]


class UiApp:
    def __init__(self, gt_dir="ground-truth", cfg: Config | None = None, upstream: str | None = None):
        self.gt_dir = Path(gt_dir)
        self.cfg = cfg or Config.from_env()
        self.upstream = upstream
        self.port = 0
        self.token = secrets.token_urlsafe(18)
        self.docs: "OrderedDict[str, bytes]" = OrderedDict()   # in memory only, newest last
        self.lock = threading.Lock()                           # one detection at a time

    # ------------------------------------------------------------------ plumbing
    def _resp(self, status: int, body: bytes, ctype: str):
        headers = [("Content-Type", ctype), ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                   ("X-Content-Type-Options", "nosniff"), ("Content-Security-Policy", CSP)]
        return status, headers, body

    def _json(self, status: int, obj):
        return self._resp(status, json.dumps(obj).encode(), "application/json")

    def _deny(self, status=403, code="forbidden"):
        return self._json(status, error_body(code, "Request refused."))

    def remember(self, did: str, data: bytes) -> None:
        self.docs[did] = data
        self.docs.move_to_end(did)
        while len(self.docs) > 6:
            self.docs.popitem(last=False)

    def _detect(self, data: bytes):
        if not self.upstream:
            return handle_detect(data, "application/pdf", self.cfg)
        req = urllib.request.Request(self.upstream, data=data, method="POST", headers={"Content-Type": "application/pdf"})
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.deadline_s + 30) as r:   # loopback only
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read())
            except Exception:
                return e.code, error_body("upstream_error", "The detection endpoint refused the request.")
        except Exception:
            return 502, error_body("upstream_unreachable", "The detection endpoint could not be reached.")

    # ------------------------------------------------------------------ the one entry point
    def handle(self, method: str, path: str, query: dict, headers: dict, body: bytes):
        """Returns (status, [(header, value)], body bytes). `query` maps name -> first value."""
        h = {k.lower(): v for k, v in headers.items()}
        if _hostname(h.get("host", "")) not in LOOPBACK:                       # DNS-rebinding guard
            return self._deny(403, "bad_host")
        if method == "POST" and h.get("origin") is not None and _hostname(urlparse(h["origin"]).netloc) not in LOOPBACK:
            return self._deny(403, "bad_origin")                              # cross-site POST guard
        api = path.startswith("/api/ui/")
        if api and not hmac.compare_digest(h.get("x-bd-token") or query.get("t", ""), self.token):
            return self._deny(403, "bad_token")
        if len(body) > MAX_BODY:
            return self._deny(413, "too_large")

        if not UI_DIR.is_dir():
            return self._deny(404, "not_found")                              # deployed package ships no UI
        if method == "GET" and path in ("/", "/review"):
            name = "simple.html" if path == "/" else "review.html"
            html = (UI_DIR / name).read_text(encoding="utf-8").replace("__TOKEN__", self.token)
            return self._resp(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if method == "GET" and path.startswith("/static/") and path[8:] in STATIC:
            return self._resp(200, (UI_DIR / path[8:]).read_bytes(), STATIC[path[8:]])
        if method == "GET" and path == "/favicon.ico":
            return self._resp(204, b"", "image/x-icon")
        if not api:
            return self._deny(404, "not_found")

        action = path[len("/api/ui/"):]
        if method == "GET" and action == "page-image":
            data = self.docs.get(query.get("id", ""))
            try:
                page_no = int(query.get("page", "1"))
                dpi = min(200.0, max(40.0, float(query.get("dpi", "110"))))
            except ValueError:
                return self._deny(400, "bad_request")
            if data is None:
                return self._deny(404, "not_found")
            try:
                pdf = pdfium.PdfDocument(data)
                try:
                    page = pdf[page_no - 1]
                    png = render_png(page, dpi)
                    page.close()
                finally:
                    pdf.close()
            except Exception:
                return self._deny(404, "not_found")
            return self._resp(200, png, "image/png")
        if method == "GET" and action == "labels":
            try:
                return self._json(200, {"labels": gtm.load(self.gt_dir, query.get("id", ""))})
            except (ValueError, OSError, json.JSONDecodeError):
                return self._deny(400, "bad_request")
        if method == "POST" and action == "detect":
            data = body                               # only the uploaded bytes are ever processed
            if not data:
                return self._deny(400, "empty_body")
            with self.lock:
                status, payload = self._detect(data)
            if status == 200:
                did = gtm.doc_id(data)
                self.remember(did, data)
                payload["doc_id"] = did
            return self._json(status, payload)
        if method == "POST" and action == "labels":
            try:
                gtm.save(self.gt_dir, json.loads(body.decode("utf-8")))
            except (ValueError, KeyError, TypeError, UnicodeDecodeError):
                return self._deny(400, "invalid_labels")
            return self._json(200, {"saved": True})
        return self._deny(404, "not_found")
