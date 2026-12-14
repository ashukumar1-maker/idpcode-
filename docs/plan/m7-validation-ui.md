# M7 — Local Validation UI

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M4 (endpoint contract), M6 (Ground Truth model). **Blocks:** M8.

**Goal.** A browser UI on the developer machine: a hardened loopback server (stdlib only), a first-party static UI (no CDN, no third-party JavaScript), overlays computed in Page Points, review actions that produce coordinate-only Ground Truth with provenance, and a launcher. The UI reaches detection only through the Azure endpoint contract (a forwarding proxy), never through the pipeline (AD-1, AD-13).

**Exit criteria.** The server binds `127.0.0.1` only and enforces Host, Origin and per-launch token checks, security headers, silent logging, traversal-safe static serving and id-validated Ground Truth access; the overlay maths is verified against a real rendered page; review transitions and the save payload are unit-tested; no UI file contains an HTML-injection sink; assets carry provenance; the canary stays out of the server's output.

**Execution notes.**
- UI unit tests use the Node built-in runner (`node --test`, no npm packages). If `node` is absent (M0-T01 records this) those tasks cannot reach GREEN: stop and ask the owner for a JS runtime decision; do not skip them silently. The DOM glue in `ui/app.js` has no automated browser test; it is verified by the static safety check (M7-T17) and by the operator's visual check on a page with a known code position (M8-T10). This is plan risk R-9.
- UI assets live in `ui/`: `index.html`, `style.css`, `overlay.mjs`, `review.mjs`, `app.js`, `PROVENANCE.json`.
- Server tests start the server on port 0 in a thread and talk to it with `http.client`; the shared helper is created in M7-T01.
- The server keeps uploaded PDFs in memory only (at most 2 documents) and writes only Ground Truth files under the configured directory.
- The UI loads the PDF in the browser from the operator's file picker and uploads it; the server does not read PDFs from client-supplied paths (interpretation of AD-13: no server-side PDF reads exist, so the "configured root" rule applies to Ground Truth and static files only).

---

### M7-T01 Host allow-list, Origin check and per-launch token

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `src/barcode_detector/adapters/ui_server/__init__.py` (empty), `src/barcode_detector/adapters/ui_server/security.py`, `tests/test_ui_guard.py`.
**AC:** Every request needs a `Host` of `127.0.0.1:<port>` or `localhost:<port>`; every non-GET request also needs an `Origin` equal to `http://127.0.0.1:<port>` or `http://localhost:<port>` and the per-launch `X-UI-Token`; `new_token` returns an unpredictable value. **Covers:** FR-13, AD-13, CON-4 (F-20).

- Step 1 `tests/test_ui_guard.py`:
```python
import pytest
from barcode_detector.adapters.ui_server.security import Guard, new_token

pytestmark = pytest.mark.req("FR-13", "AD-13", "CON-4")
G = Guard(8123, "tok-123")
GOOD_ORIGIN = "http://127.0.0.1:8123"

@pytest.mark.parametrize("method,headers,ok", [
    ("GET", {"Host": "127.0.0.1:8123"}, True),
    ("GET", {"Host": "localhost:8123"}, True),
    ("GET", {"Host": "evil.example:8123"}, False),                       # DNS rebinding
    ("GET", {"Host": "127.0.0.1:9999"}, False),
    ("GET", {}, False),
    ("POST", {"Host": "127.0.0.1:8123", "Origin": GOOD_ORIGIN, "X-UI-Token": "tok-123"}, True),
    ("PUT", {"Host": "localhost:8123", "Origin": "http://localhost:8123", "X-UI-Token": "tok-123"}, True),
    ("POST", {"Host": "127.0.0.1:8123", "X-UI-Token": "tok-123"}, False),                          # no Origin
    ("POST", {"Host": "127.0.0.1:8123", "Origin": "http://evil.example", "X-UI-Token": "tok-123"}, False),
    ("POST", {"Host": "127.0.0.1:8123", "Origin": GOOD_ORIGIN}, False),                            # no token
    ("POST", {"Host": "127.0.0.1:8123", "Origin": GOOD_ORIGIN, "X-UI-Token": "nope"}, False),
    ("OPTIONS", {"Host": "127.0.0.1:8123", "Origin": "http://evil.example"}, False),               # no CORS preflight support
    ("DELETE", {"Host": "127.0.0.1:8123", "Origin": GOOD_ORIGIN, "X-UI-Token": "tok-123"}, True),
])
def test_guard(method, headers, ok):
    assert G.check(method, headers) is ok

def test_token_is_long_and_unique():
    a, b = new_token(), new_token()
    assert a != b and len(a) >= 40
```
- Step 2 (RED): `python -m pytest tests/test_ui_guard.py -q` -> `ModuleNotFoundError`.
- Step 3 `adapters/ui_server/security.py`:
```python
import hmac
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(32)


class Guard:
    def __init__(self, port: int, token: str):
        self._hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        self._origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        self._token = token

    def check(self, method: str, headers) -> bool:
        h = {k.lower(): v for k, v in headers.items()}
        if h.get("host") not in self._hosts:
            return False
        if method.upper() in ("GET", "HEAD"):
            return True
        if h.get("origin") not in self._origins:
            return False
        return hmac.compare_digest(h.get("x-ui-token", ""), self._token)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): request guard`).

### M7-T02 Security headers on every response

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Modify `src/barcode_detector/adapters/ui_server/security.py`; Create `tests/test_ui_headers.py`.
**AC:** `headers_for(content_type)` returns exactly the CSP `default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`, `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff` and the content type, and no `Access-Control-*` header. **Covers:** AD-13, FR-13.

- Step 1 `tests/test_ui_headers.py`:
```python
import pytest
from barcode_detector.adapters.ui_server.security import headers_for

pytestmark = pytest.mark.req("AD-13", "FR-13")

def test_headers():
    h = headers_for("text/html; charset=utf-8")
    assert h["Content-Security-Policy"] == "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    assert h["Cache-Control"] == "no-store" and h["Referrer-Policy"] == "no-referrer"
    assert h["X-Content-Type-Options"] == "nosniff" and h["Content-Type"] == "text/html; charset=utf-8"
    assert not [k for k in h if k.lower().startswith("access-control")]
```
- Step 2 (RED): `python -m pytest tests/test_ui_headers.py -q` -> `ImportError: cannot import name 'headers_for'`.
- Step 3 append to `security.py`:
```python
def headers_for(content_type: str) -> dict:
    return {"Content-Type": content_type,
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): security headers`).

### M7-T03 Server skeleton bound to loopback only

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `src/barcode_detector/adapters/ui_server/server.py`, `tests/support/uiserver.py`, `tests/test_ui_bind.py`.
**AC:** `make_server` binds `127.0.0.1`, refuses any other host, returns the server and the launch token, and answers a guarded request with the security headers and 403 with a fixed body when the guard fails. **Covers:** AD-13, FR-13, CON-4.

- Step 1 `tests/support/uiserver.py`:
```python
import http.client
import threading
from contextlib import contextmanager

from barcode_detector.adapters.ui_server.server import make_server


class Client:
    def __init__(self, port, token):
        self.port, self.token = port, token

    def request(self, method, path, body=None, headers=None, *, auth=True, host=None, origin=None):
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if method != "GET" and auth:
            h["Origin"] = origin or f"http://127.0.0.1:{self.port}"
            h["X-UI-Token"] = self.token
        h.update(headers or {})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data


@contextmanager
def running(settings, **kw):
    srv, token = make_server(settings, **kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield Client(srv.server_address[1], token)
    finally:
        srv.shutdown()
        srv.server_close()
```
`tests/test_ui_bind.py`:
```python
import json
import pytest
from barcode_detector.adapters.ui_server.server import make_server
from support.uiserver import running

pytestmark = pytest.mark.req("AD-13", "FR-13", "CON-4")

def test_binds_loopback_only(fast_settings):
    srv, token = make_server(fast_settings)
    try:
        assert srv.server_address[0] == "127.0.0.1" and len(token) >= 40
    finally:
        srv.server_close()
    for bad in ("0.0.0.0", "::", "192.168.1.5", "localhost", ""):
        with pytest.raises(ValueError):
            make_server(fast_settings, host=bad)

def test_guard_failures_are_403_with_a_fixed_body_and_headers(fast_settings):
    with running(fast_settings) as c:
        status, h, body = c.request("GET", "/", host="evil.example:80")
        assert status == 403 and json.loads(body) == {"error": "forbidden"}
        assert h["Content-Security-Policy"].startswith("default-src 'self'") and h["Cache-Control"] == "no-store"
        assert c.request("POST", "/api/upload", b"x", auth=False)[0] == 403
        assert not [k for k in h if k.lower().startswith("access-control")]
```
- Step 2 (RED): `python -m pytest tests/test_ui_bind.py -q` -> `ModuleNotFoundError: ...ui_server.server`.
- Step 3 `adapters/ui_server/server.py`:
```python
import json
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from barcode_detector.adapters.ui_server.security import Guard, headers_for, new_token

UI_DIR = Path(__file__).resolve().parents[4] / "ui"


@dataclass
class Context:
    guard: Guard | None = None
    token: str = ""
    ui_dir: Path = UI_DIR
    settings: object = None
    extra: dict = field(default_factory=dict)


class UiServer(ThreadingHTTPServer):
    daemon_threads = True
    ctx: Context


class Handler(BaseHTTPRequestHandler):
    server_version = "ValidationUI"
    sys_version = ""

    def _send(self, status: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(status)
        for k, v in headers_for(ctype).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj) -> None:
        self._send(status, json.dumps(obj).encode("utf-8"))

    def _dispatch(self) -> None:
        ctx = self.server.ctx
        if not ctx.guard.check(self.command, self.headers):
            return self._json(403, {"error": "forbidden"})
        return self._json(404, {"error": "not_found"})

    do_GET = do_POST = do_PUT = do_DELETE = do_OPTIONS = do_HEAD = _dispatch      # keep this line after the final `_dispatch` definition


def make_server(settings, *, host: str = "127.0.0.1", port: int = 0, ui_dir=None, token=None):
    if host != "127.0.0.1":
        raise ValueError("the UI server binds to 127.0.0.1 only")
    srv = UiServer((host, port), Handler)
    tok = token or new_token()
    srv.ctx = Context(Guard(srv.server_address[1], tok), tok, Path(ui_dir) if ui_dir else UI_DIR, settings)
    return srv, tok
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): loopback server skeleton`).

### M7-T04 Silent logging and a content-free catch-all

**Required skills/MCPs:** provana-tdd; [SEC]; [PII].
**Files:** Modify `src/barcode_detector/adapters/ui_server/server.py`; Create `tests/test_ui_silence.py`.
**AC:** The server prints nothing to stdout or stderr for normal requests, for guard failures or for exceptions in a route (including an exception whose text contains a canary), and an exception in a route returns 500 with a fixed body. **Covers:** FR-9, AD-10, AD-13.

- Step 1 `tests/test_ui_silence.py`:
```python
import json
import pytest
from barcode_detector.adapters.ui_server import server as srvmod
from support.canary import new_canary
from support.uiserver import running

pytestmark = pytest.mark.req("FR-9", "AD-10", "AD-13")

def test_no_output_for_requests_or_faults(fast_settings, capfd, monkeypatch):
    canary = new_canary()
    with running(fast_settings) as c:
        c.request("GET", "/")
        c.request("GET", "/", host="evil.example:80")
        def boom(self, ctx):
            raise RuntimeError("route failed for " + canary)
        monkeypatch.setattr(srvmod.Handler, "_route", boom, raising=False)
        status, _, body = c.request("GET", "/anything")
    out = capfd.readouterr()
    assert status == 500 and json.loads(body) == {"error": "internal"}
    assert out.out == "" and out.err == "" and canary not in body.decode()
```
- Step 2 (RED): `python -m pytest tests/test_ui_silence.py -q` -> `assert '127.0.0.1 - - [...] "GET / HTTP/1.1" ...' == ""` (default request logging) and the 500 case raises.
- Step 3 edit `server.py`: add
```python
    def log_message(self, format, *args):
        pass

    def _route(self, ctx):
        return self._json(404, {"error": "not_found"})

    def _dispatch(self) -> None:
        ctx = self.server.ctx
        try:
            if not ctx.guard.check(self.command, self.headers):
                return self._json(403, {"error": "forbidden"})
            return self._route(ctx)
        except Exception:
            try:
                self._json(500, {"error": "internal"})
            except Exception:
                pass
```
and on `UiServer`: `def handle_error(self, request, client_address): pass`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): silent logging and catch-all`).

### M7-T05 Static files: whitelist, traversal safety, token injection

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Modify `src/barcode_detector/adapters/ui_server/server.py`; Create `tests/test_ui_static.py`.
**AC:** Only `/`, `/index.html`, `/app.js`, `/overlay.mjs`, `/review.mjs`, `/style.css` are served, with the right content types; `GET /` returns the page with the launch token placed in `<meta name="ui-token">`; traversal and encoded-traversal paths return 404 and never read outside the UI directory. **Covers:** AD-13, FR-13.

- Step 1 `tests/test_ui_static.py`:
```python
import pytest
from support.uiserver import running

pytestmark = pytest.mark.req("AD-13", "FR-13")

@pytest.fixture
def ui(tmp_path):
    d = tmp_path / "ui"
    d.mkdir()
    (d / "index.html").write_text('<meta name="ui-token" content="__UI_TOKEN__">', encoding="utf-8")
    for n in ("app.js", "overlay.mjs", "review.mjs"):
        (d / n).write_text("// js", encoding="utf-8")
    (d / "style.css").write_text("/* css */", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
    return d

def test_whitelist_content_types_and_token(fast_settings, ui):
    with running(fast_settings, ui_dir=ui, token="T" * 43) as c:
        s, h, b = c.request("GET", "/")
        assert s == 200 and b'content="' + b"T" * 43 + b'"' in b and b"__UI_TOKEN__" not in b and h["Content-Type"].startswith("text/html")
        assert c.request("GET", "/app.js")[1]["Content-Type"].startswith("text/javascript")
        assert c.request("GET", "/overlay.mjs")[1]["Content-Type"].startswith("text/javascript")
        assert c.request("GET", "/style.css")[1]["Content-Type"].startswith("text/css")

@pytest.mark.parametrize("path", ["/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/app.js/../../secret.txt",
                                  "/index.html%00.txt", "/static/../index.html", "//etc/passwd", "/PROVENANCE.json", "/server.py"])
def test_traversal_and_unlisted_files_are_404(fast_settings, ui, path):
    with running(fast_settings, ui_dir=ui) as c:
        s, _, b = c.request("GET", path)
        assert s == 404 and b"outside" not in b
```
- Step 2 (RED): `python -m pytest tests/test_ui_static.py -q` -> status 404 for `/` (not implemented).
- Step 3 edit `server.py` `_route`:
```python
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/overlay.mjs": ("overlay.mjs", "text/javascript; charset=utf-8"),
          "/review.mjs": ("review.mjs", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}

    def _route(self, ctx):
        path = self.path.split("?", 1)[0]
        if self.command == "GET" and path in STATIC:
            name, ctype = STATIC[path]
            data = (ctx.ui_dir / name).read_bytes()
            if name == "index.html":
                data = data.replace(b"__UI_TOKEN__", ctx.token.encode("ascii"))
            return self._send(200, data, ctype)
        return self._json(404, {"error": "not_found"})
```
(The whitelist is the traversal defence: no path component is ever joined from the request.)
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): whitelisted static serving`).

### M7-T06 Upload into an in-memory store

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/adapters/ui_server/store.py`; Modify `server.py`; Create `tests/test_ui_upload.py`.
**AC:** `POST /api/upload` (token and Origin required) stores the PDF in memory only, returns `{"id": <sha256>, "page_count": n}`, rejects invalid, encrypted or oversize PDFs with fixed 4xx bodies, keeps at most 2 documents, and writes nothing to disk. **Covers:** FR-13, FR-12, AD-9, AD-13.

- Step 1 `tests/test_ui_upload.py`:
```python
import json
import pytest
from barcode_detector.groundtruth.model import doc_id
from support.pdfgen import PdfBuilder, not_a_pdf, password_protected
from support.uiserver import running

pytestmark = pytest.mark.req("FR-13", "FR-12", "AD-9", "AD-13")

def _pdf(n=2, w=100):
    b = PdfBuilder()
    for _ in range(n):
        b.add_page(width=w, height=w)
    return b.build()

def test_upload_returns_hash_and_page_count_and_writes_nothing(fast_settings, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pdf = _pdf()
    with running(fast_settings) as c:
        s, _, b = c.request("POST", "/api/upload", pdf, {"Content-Type": "application/pdf", "Content-Length": str(len(pdf))})
        assert s == 200 and json.loads(b) == {"id": doc_id(pdf), "page_count": 2}
        assert c.request("POST", "/api/upload", pdf, auth=False)[0] == 403
    assert list(tmp_path.iterdir()) == []

@pytest.mark.parametrize("data,code", [(not_a_pdf(), "invalid_pdf"), (password_protected(), "encrypted_pdf")])
def test_bad_pdfs_are_fixed_422s(fast_settings, data, code):
    with running(fast_settings) as c:
        s, _, b = c.request("POST", "/api/upload", data, {"Content-Length": str(len(data))})
        assert s == 422 and json.loads(b) == {"error": code}

def test_store_keeps_two_documents(fast_settings):
    from barcode_detector.adapters.ui_server.store import DocStore
    st = DocStore(max_docs=2)
    ids = [st.put(_pdf(1, 50 + i)) for i in range(3)]
    assert st.get(ids[0]) is None and st.get(ids[1]) is not None and st.get(ids[2]) is not None
```
- Step 2 (RED): `python -m pytest tests/test_ui_upload.py -q` -> `ModuleNotFoundError: ...store`.
- Step 3 `adapters/ui_server/store.py`:
```python
from collections import OrderedDict

from barcode_detector.groundtruth.model import doc_id


class DocStore:
    """In-memory only (AD-9): no cache on disk."""

    def __init__(self, max_docs: int = 2):
        self._docs: OrderedDict = OrderedDict()
        self._max = max_docs

    def put(self, data: bytes) -> str:
        did = doc_id(data)
        self._docs[did] = data
        self._docs.move_to_end(did)
        while len(self._docs) > self._max:
            self._docs.popitem(last=False)
        return did

    def get(self, did: str):
        return self._docs.get(did)
```
in `server.py` add `store: DocStore` to `Context` (created in `make_server`) and a body reader plus the upload route:
```python
    def _body(self, ctx) -> bytes | None:
        try:
            n = int(self.headers.get("Content-Length", ""))
            check_body_size(ctx.settings.limits, n, n)
        except (ValueError, DetectorError):
            self._json(413 if self.headers.get("Content-Length", "").isdigit() else 400, {"error": "bad_request"})
            return None
        return self.rfile.read(n)
    ...
        if self.command == "POST" and path == "/api/upload":
            data = self._body(ctx)
            if data is None:
                return
            try:
                with open_document(data) as doc:
                    count = len(doc)
                check_page_count(ctx.settings.limits, count)
            except DetectorError as e:
                return self._json(422, {"error": e.code.value})
            return self._json(200, {"id": ctx.store.put(data), "page_count": count})
```
(imports: `from barcode_detector.core.render import open_document`, `from barcode_detector.core.limits import check_body_size, check_page_count`, `from barcode_detector.core.errors import DetectorError`; these are on the core public allow-list).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): upload into memory`).

### M7-T07 Rendered page images for display

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/adapters/ui_server/display.py`; Modify `server.py`; Create `tests/test_ui_page_image.py`.
**AC:** `GET /api/doc/<id>/page/<n>.png?dpi=<d>` returns a PNG whose size matches the page at the DPI (clamped to 50-200), with `X-Frame-Width-Pt` and `X-Frame-Height-Pt` headers; unknown ids, non-hex ids and out-of-range pages return 404; a bad `dpi` returns 400; nothing is written to disk. **Covers:** FR-13, AD-9, AD-13.

- Step 1 `tests/test_ui_page_image.py`:
```python
import json
import cv2, numpy as np, pytest
from support.pdfgen import PdfBuilder, draw_code
from support.uiserver import running

pytestmark = pytest.mark.req("FR-13", "AD-9", "AD-13")

def _upload(c):
    b = PdfBuilder()
    draw_code(b.add_page(width=240, height=240), "qr", "UI-IMG-1", (30, 30, 110, 110)); b.add_page(width=120, height=120)
    pdf = b.build()
    return json.loads(c.request("POST", "/api/upload", pdf, {"Content-Length": str(len(pdf))})[2])["id"]

def test_png_size_headers_and_errors(fast_settings, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with running(fast_settings) as c:
        did = _upload(c)
        s, h, data = c.request("GET", f"/api/doc/{did}/page/1.png?dpi=100")
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        assert s == 200 and h["Content-Type"] == "image/png" and abs(img.shape[1] - 240 * 100 / 72) <= 2
        assert float(h["X-Frame-Width-Pt"]) == 240.0 and float(h["X-Frame-Height-Pt"]) == 240.0
        big = cv2.imdecode(np.frombuffer(c.request("GET", f"/api/doc/{did}/page/1.png?dpi=5000")[2], np.uint8), cv2.IMREAD_GRAYSCALE)
        assert abs(big.shape[1] - 240 * 200 / 72) <= 2                                   # clamped to 200
        assert c.request("GET", f"/api/doc/{did}/page/3.png")[0] == 404
        assert c.request("GET", f"/api/doc/{'0' * 64}/page/1.png")[0] == 404
        assert c.request("GET", "/api/doc/not-a-hash/page/1.png")[0] == 404
        assert c.request("GET", f"/api/doc/{did}/page/1.png?dpi=abc")[0] == 400
    assert list(tmp_path.iterdir()) == []
```
- Step 2 (RED): `python -m pytest tests/test_ui_page_image.py -q` -> status 404 for the first PNG request.
- Step 3 `adapters/ui_server/display.py`:
```python
import cv2

from barcode_detector.core.limits import Limits
from barcode_detector.core.render import open_document, page_frame, render_page


def render_png(pdf_bytes: bytes, page_index: int, dpi: int):
    """Display image only (grayscale PNG of our own raster; caller bytes are never passed to an image decoder)."""
    with open_document(pdf_bytes) as doc:
        page = doc[page_index]
        try:
            frame = page_frame(page)
            raster = render_page(page, frame, dpi, Limits())
        finally:
            page.close()
    ok, png = cv2.imencode(".png", raster.pixels)
    if not ok:
        raise ValueError("encode failed")
    return png.tobytes(), frame
```
In `server.py` extend `_send(self, status, body, ctype="application/json", extra=None)` so it also sends the `extra` header dict, add `import re` and `from urllib.parse import parse_qs, urlsplit`, import `render_png`, and add the route:
```python
PAGE_RE = re.compile(r"^/api/doc/([0-9a-f]{64})/page/([0-9]{1,4})\.png$")
        m = PAGE_RE.match(path)
        if self.command == "GET" and m:
            data = ctx.store.get(m.group(1))
            q = parse_qs(urlsplit(self.path).query)
            try:
                dpi = min(200, max(50, int(q.get("dpi", ["110"])[0])))
            except ValueError:
                return self._json(400, {"error": "bad_request"})
            idx = int(m.group(2)) - 1
            if data is None or idx < 0:
                return self._json(404, {"error": "not_found"})
            try:
                png, frame = render_png(data, idx, dpi)
            except Exception:
                return self._json(404, {"error": "not_found"})
            return self._send(200, png, "image/png", {"X-Frame-Width-Pt": str(round(frame.width_pt, 2)), "X-Frame-Height-Pt": str(round(frame.height_pt, 2))})
```
(`doc[page_index]` raises `IndexError` for a missing page, caught by the broad `except` that maps to 404; this broad catch emits nothing.)
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): page images`).

### M7-T08 Proxy target must be loopback

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `src/barcode_detector/adapters/ui_server/proxy.py`; Modify `server.py`; Create `tests/test_ui_proxy_target.py`.
**AC:** `parse_target` accepts only `http://127.0.0.1:<port>/<path>`, `http://localhost:<port>/<path>` and `http://[::1]:<port>/<path>` without user-info, and `make_server` raises when `ui_proxy_target` is anything else. **Covers:** AD-13, FR-10, CON-4 (F-22).

- Step 1 `tests/test_ui_proxy_target.py`:
```python
import dataclasses
import pytest
from barcode_detector.adapters.ui_server.proxy import parse_target
from barcode_detector.adapters.ui_server.server import make_server

pytestmark = pytest.mark.req("AD-13", "FR-10", "CON-4")

@pytest.mark.parametrize("url,expected", [
    ("http://127.0.0.1:7071/api/detect", ("127.0.0.1", 7071, "/api/detect")),
    ("http://localhost:7071/api/detect", ("localhost", 7071, "/api/detect")),
    ("http://[::1]:7071/api/detect", ("::1", 7071, "/api/detect")),
])
def test_loopback_targets(url, expected):
    assert parse_target(url) == expected

@pytest.mark.parametrize("url", ["https://127.0.0.1:7071/api/detect", "http://example.com/api/detect", "http://10.0.0.5:7071/x",
                                 "http://127.0.0.1.evil.example:7071/x", "http://user@127.0.0.1:7071/x", "http://127.0.0.1/x",
                                 "ftp://127.0.0.1:21/x", "", "http://0.0.0.0:7071/x"])
def test_everything_else_is_refused(url):
    with pytest.raises(ValueError):
        parse_target(url)

def test_make_server_refuses_a_remote_target(fast_settings):
    with pytest.raises(ValueError):
        make_server(dataclasses.replace(fast_settings, ui_proxy_target="http://example.com:7071/api/detect"))
```
- Step 2 (RED): `python -m pytest tests/test_ui_proxy_target.py -q` -> `ModuleNotFoundError: ...proxy`.
- Step 3 `adapters/ui_server/proxy.py`:
```python
from urllib.parse import urlsplit

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def parse_target(url: str) -> tuple:
    u = urlsplit(url)
    if u.scheme != "http" or u.username or u.password or u.hostname not in LOOPBACK_HOSTS or u.port is None:
        raise ValueError("proxy target must be an http loopback address with a port")
    return (u.hostname, u.port, u.path or "/")
```
in `make_server` add `proxy = parse_target(settings.ui_proxy_target)` before binding and store it in the context (`ctx.extra["proxy"] = proxy`).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): loopback-only proxy target`).

### M7-T09 `POST /detect` forwards the PDF unchanged

**Required skills/MCPs:** provana-tdd; [PII]; [SEC].
**Files:** Modify `src/barcode_detector/adapters/ui_server/proxy.py`, `server.py`; Create `tests/test_ui_proxy.py`.
**AC:** The proxy forwards the request body byte for byte with the same `Content-Type` to the target, relays its status, content type and body (including a 422), returns a fixed 502 `proxy_error` body when the target is unreachable, and requires the token and Origin. **Covers:** FR-13, AD-1, AD-13.

- Step 1 `tests/test_ui_proxy.py`:
```python
import dataclasses, json, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from support.uiserver import running

pytestmark = pytest.mark.req("FR-13", "AD-1", "AD-13")

class Upstream:
    def __init__(self, status=200, body=b'{"ok":true}'):
        seen = self.seen = {}
        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers["Content-Length"])
                seen["body"], seen["ctype"] = self.rfile.read(n), self.headers["Content-Type"]
                self.send_response(status); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
                self.end_headers(); self.wfile.write(body)
            def log_message(self, *a): pass
        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/api/detect"
    def close(self):
        self.srv.shutdown(); self.srv.server_close()

def test_body_is_forwarded_unchanged_and_the_reply_relayed(fast_settings):
    up = Upstream(422, b'{"error":{"code":"invalid_pdf"}}')
    try:
        s = dataclasses.replace(fast_settings, ui_proxy_target=up.url)
        pdf = b"%PDF-1.7\n" + bytes(range(256)) * 10
        with running(s) as c:
            status, h, body = c.request("POST", "/detect", pdf, {"Content-Type": "application/pdf", "Content-Length": str(len(pdf))})
            assert c.request("POST", "/detect", pdf, auth=False)[0] == 403
        assert up.seen["body"] == pdf and up.seen["ctype"] == "application/pdf"
        assert status == 422 and json.loads(body)["error"]["code"] == "invalid_pdf" and h["Content-Type"].startswith("application/json")
    finally:
        up.close()

def test_unreachable_target_is_a_fixed_502(fast_settings):
    s = dataclasses.replace(fast_settings, ui_proxy_target="http://127.0.0.1:9/api/detect")
    with running(s) as c:
        status, _, body = c.request("POST", "/detect", b"%PDF-1.7", {"Content-Type": "application/pdf", "Content-Length": "8"})
    assert status == 502 and json.loads(body) == {"error": "proxy_error"}
```
- Step 2 (RED): `python -m pytest tests/test_ui_proxy.py -q` -> status 404 (route missing).
- Step 3 append to `proxy.py`:
```python
import http.client


def forward(target: tuple, body: bytes, content_type: str, timeout: float = 240.0) -> tuple:
    host, port, path = target
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": content_type, "Content-Length": str(len(body))})
        r = conn.getresponse()
        return r.status, r.getheader("Content-Type", "application/json"), r.read()
    finally:
        conn.close()
```
and the route in `server.py`:
```python
        if self.command == "POST" and path == "/detect":
            data = self._body(ctx)
            if data is None:
                return
            try:
                status, ctype, out = forward(ctx.extra["proxy"], data, self.headers.get("Content-Type", "application/pdf"))
            except Exception:
                return self._json(502, {"error": "proxy_error"})
            return self._send(status, out, ctype)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): detect proxy`).

### M7-T10 Ground Truth read with strict ids

**Required skills/MCPs:** provana-tdd; [SEC]; [PII].
**Files:** Modify `src/barcode_detector/adapters/ui_server/server.py`; Create `tests/test_ui_gt_read.py`.
**AC:** `GET /api/gt/<id>` returns the saved file for a 64-hex id or 404; any other id (traversal, uppercase, short, extra path segments) returns 400 or 404 and never touches another path; with no Ground Truth directory configured it returns 503 `not_configured`; the directory must be outside the repository or git-ignored at server start. **Covers:** FR-14, AD-13, AD-14, AD-11 (F-21).

- Step 1 `tests/test_ui_gt_read.py`:
```python
import dataclasses, json
import pytest
from barcode_detector.groundtruth.io import write_gt
from barcode_detector.groundtruth.model import GroundTruth, GtItem, GtPage, Provenance
from barcode_detector.adapters.ui_server.server import make_server
from support.uiserver import running

pytestmark = pytest.mark.req("FR-14", "AD-13", "AD-14", "AD-11")
POLY = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

def _gt(did):
    return GroundTruth(did, "1.0", "c" * 64, (GtPage(0, 100.0, 100.0, True, (GtItem("qr", POLY, (0.0, 0.0, 10.0, 10.0), Provenance.OPERATOR_ADDED),)),))

def test_read_and_id_validation(fast_settings, tmp_path):
    gt_dir = tmp_path / "gt"; gt_dir.mkdir()
    (tmp_path / "secret.json").write_text('{"leak": 1}', encoding="utf-8")
    write_gt(_gt("a" * 64), gt_dir)
    s = dataclasses.replace(fast_settings, ground_truth_dir=gt_dir)
    with running(s) as c:
        status, _, body = c.request("GET", "/api/gt/" + "a" * 64)
        assert status == 200 and json.loads(body)["doc_id"] == "a" * 64
        assert c.request("GET", "/api/gt/" + "b" * 64)[0] == 404
        for bad in ("../secret", "..%2fsecret", "A" * 64, "a" * 63, "a" * 64 + "/x", "%2e%2e%2fsecret"):
            status, _, body = c.request("GET", "/api/gt/" + bad)
            assert status in (400, 404) and b"leak" not in body

def test_unconfigured_directory_is_503(fast_settings):
    with running(fast_settings) as c:
        assert c.request("GET", "/api/gt/" + "a" * 64)[0] == 503

def test_directory_inside_the_repository_must_be_ignored(fast_settings):
    from barcode_detector.adapters.ui_server import server as m
    with pytest.raises(ValueError):
        make_server(dataclasses.replace(fast_settings, ground_truth_dir=m.UI_DIR.parent / "src" / "gt"))
```
- Step 2 (RED): `python -m pytest tests/test_ui_gt_read.py -q` -> status 404 for the valid id (route missing).
- Step 3 edit `server.py`: in `make_server` add
```python
    if settings.ground_truth_dir is not None:
        require_ignored_location(settings.ground_truth_dir, UI_DIR.parent)
```
and the route:
```python
GT_RE = re.compile(r"^/api/gt/([^/]+)$")
        m = GT_RE.match(path)
        if m and self.command == "GET":
            if ctx.settings.ground_truth_dir is None:
                return self._json(503, {"error": "not_configured"})
            try:
                gt = read_gt(ctx.settings.ground_truth_dir, m.group(1))
            except GtInvalid:
                return self._json(400, {"error": "bad_request"})
            except FileNotFoundError:
                return self._json(404, {"error": "not_found"})
            return self._json(200, to_dict(gt))
```
(imports from `barcode_detector.groundtruth.io`, `.manifest` and `.model`; the Ground Truth package is allowed for adapters).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): ground truth read`).

### M7-T11 Ground Truth write: schema-validated, no text, id must match

**Required skills/MCPs:** provana-tdd; [PII]; [SEC].
**Files:** Modify `src/barcode_detector/adapters/ui_server/server.py`; Create `tests/test_ui_gt_write.py`.
**AC:** `PUT /api/gt/<id>` (token and Origin required) writes a schema-valid document whose `doc_id` equals the URL id; a body with a `text` field, any other schema violation, an id mismatch or malformed JSON returns a fixed 400 and writes nothing; error bodies never echo the payload. **Covers:** FR-14, AD-13, AD-14 (F-21).

- Step 1 `tests/test_ui_gt_write.py`:
```python
import dataclasses, json
import pytest
from barcode_detector.groundtruth.model import GroundTruth, GtItem, GtPage, Provenance, to_dict
from support.uiserver import running

pytestmark = pytest.mark.req("FR-14", "AD-13", "AD-14")
POLY = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))

def _doc(did="a" * 64):
    return to_dict(GroundTruth(did, "1.0", "c" * 64, (GtPage(0, 100.0, 100.0, True, (GtItem("qr", POLY, (0.0, 0.0, 10.0, 10.0), Provenance.PROPOSED_CONFIRMED),)),)))

def _put(c, did, payload):
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return c.request("PUT", "/api/gt/" + did, data, {"Content-Type": "application/json", "Content-Length": str(len(data))})

def test_valid_write_and_rejections(fast_settings, tmp_path):
    gt_dir = tmp_path / "gt"; gt_dir.mkdir()
    s = dataclasses.replace(fast_settings, ground_truth_dir=gt_dir)
    with running(s) as c:
        assert _put(c, "a" * 64, _doc())[0] == 200 and (gt_dir / ("a" * 64 + ".json")).exists()
        leaky = _doc("b" * 64); leaky["pages"][0]["items"][0]["text"] = "CANARY-leak"
        for did, payload in (("b" * 64, leaky), ("c" * 64, _doc("d" * 64)), ("e" * 64, b"{not json"), ("..%2fx", _doc())):
            status, _, body = _put(c, did, payload)
            assert status == 400 and json.loads(body) == {"error": "bad_request"} and b"CANARY" not in body
        assert c.request("PUT", "/api/gt/" + "a" * 64, b"{}", auth=False)[0] == 403
    assert sorted(p.name for p in gt_dir.iterdir()) == ["a" * 64 + ".json"]
```
- Step 2 (RED): `python -m pytest tests/test_ui_gt_write.py -q` -> status 404 for the PUT.
- Step 3 add to the `GT_RE` route in `server.py`:
```python
        if m and self.command == "PUT":
            if ctx.settings.ground_truth_dir is None:
                return self._json(503, {"error": "not_configured"})
            data = self._body(ctx)
            if data is None:
                return
            try:
                payload = json.loads(data)
                if payload.get("doc_id") != m.group(1):
                    raise GtInvalid("id mismatch")
                write_gt_dict(payload, ctx.settings.ground_truth_dir)
            except (GtInvalid, ValueError, AttributeError):
                return self._json(400, {"error": "bad_request"})
            return self._json(200, {"saved": True})
```
(`json.JSONDecodeError` is a `ValueError`; `write_gt_dict` validates the schema, which has no text field.)
- Step 4 (GREEN): passes; M7-T10 tests stay green.
- Step 5: checkpoint (`feat(ui): ground truth write`).

### M7-T12 `index.html` static safety

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `ui/index.html`, `ui/style.css` (placeholder replaced in M7-T14), `tests/test_ui_html.py`.
**AC:** The page has no inline script or style, no event-handler attribute, no external URL, loads only same-origin module script and stylesheet, and carries the token meta placeholder; it contains the controls the app needs (`pdf`, `run`, `save`, `addtype`, `status`, `pages`). **Covers:** AD-13, FR-13, CON-4.

- Step 1 `tests/test_ui_html.py`:
```python
import pathlib, re
from html.parser import HTMLParser
import pytest

pytestmark = pytest.mark.req("AD-13", "FR-13", "CON-4")
HTML = (pathlib.Path(__file__).resolve().parents[1] / "ui" / "index.html").read_text(encoding="utf-8")

class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.tags, self.ids, self.inline_scripts, self.bad_attrs, self.refs = [], set(), 0, [], []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.tags.append(tag)
        if "id" in a: self.ids.add(a["id"])
        if tag == "script" and "src" not in a: self.inline_scripts += 1
        self.bad_attrs += [k for k in a if k.startswith("on") or k == "style"]
        self.refs += [a[k] for k in ("src", "href", "action") if k in a]
    def handle_data(self, data):
        pass

def _parse():
    p = P(); p.feed(HTML); return p

def test_no_inline_code_and_no_external_references():
    p = _parse()
    assert p.inline_scripts == 0 and p.bad_attrs == [] and "style" not in p.tags
    assert all(r.startswith("/") and not r.startswith("//") for r in p.refs), p.refs
    assert not re.search(r"https?://|//cdn|@import|javascript:", HTML, re.I)

def test_required_controls_and_token_placeholder():
    p = _parse()
    assert {"pdf", "run", "save", "addtype", "status", "pages"} <= p.ids
    assert '<meta name="ui-token" content="__UI_TOKEN__">' in HTML
    assert '<script type="module" src="/app.js"></script>' in HTML
```
- Step 2 (RED): `python -m pytest tests/test_ui_html.py -q` -> `FileNotFoundError: ui/index.html`.
- Step 3 `ui/index.html`:
```html
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Barcode Validation UI (local only)</title>
  <meta name="ui-token" content="__UI_TOKEN__">
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <header>
    <h1>Barcode Validation UI</h1>
    <p>Local only. Pages, decoded values and labels stay on this machine.</p>
  </header>
  <main>
    <section id="controls">
      <input type="file" id="pdf" accept="application/pdf">
      <button id="run" disabled>Detect</button>
      <label>Add as <select id="addtype">
        <option value="datamatrix">datamatrix</option><option value="qr">qr</option><option value="code128">code128</option>
        <option value="code39">code39</option><option value="pdf417">pdf417</option><option value="unknown">unknown</option>
        <option value="other">other</option></select></label>
      <button id="save" disabled>Save labels</button>
      <span id="status" role="status"></span>
    </section>
    <section id="legend"><span class="key k-decoded">decoded barcode</span><span class="key k-undecoded">located, not decoded</span><span class="key k-other">other line</span><span class="key k-confirmed">confirmed</span></section>
    <section id="pages"></section>
  </main>
  <script type="module" src="/app.js"></script>
</body>
</html>
```
`ui/style.css`: `/* styles are added in M7-T14 */`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): page shell`).

### M7-T13 Overlay geometry, verified against a real rendered page

**Required skills/MCPs:** provana-tdd; [JS] (Node built-in test runner, no packages).
**Files:** Create `ui/overlay.mjs`, `tests/js/overlay.test.mjs`, `tests/test_js_units.py`, `tests/jsutil/emit_overlay.mjs` (helper scripts live in `tests/jsutil/`, not `tests/js/`, so the Node runner never treats them as tests), `tests/test_ui_overlay_fidelity.py`.
**AC:** `bboxToCss` and `cssToBbox` convert between Page Points and displayed pixels using `displayWidthPx / frame.width_pt` and round-trip; on a real page served by the UI server, the box computed from a detection's `bbox_pt` lands on the rendered code within 2 displayed pixels. **Covers:** FR-13, AD-2, AD-13.

- Step 1 `tests/js/overlay.test.mjs`:
```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { bboxToCss, cssToBbox } from '../../ui/overlay.mjs';

const frame = { width_pt: 522, height_pt: 1008 };

test('scales Page Points by displayed width over frame width', () => {
  const css = bboxToCss([100, 200, 118, 218], frame, 261);          // k = 0.5
  assert.deepEqual(css, { left: 50, top: 100, width: 9, height: 9 });
});

test('round trips', () => {
  const b = [12.34, 56.78, 90.12, 99.99];
  const back = cssToBbox(bboxToCss(b, frame, 733), frame, 733);
  back.forEach((v, i) => assert.ok(Math.abs(v - b[i]) < 1e-9));
});
```
`tests/test_js_units.py` (runs every JS test from pytest; skips visibly when Node is absent):
```python
import pathlib, shutil, subprocess
import pytest

pytestmark = pytest.mark.req("FR-13", "AD-13")
ROOT = pathlib.Path(__file__).resolve().parents[1]

@pytest.mark.skipif(not shutil.which("node"), reason="node not installed (plan risk R-9)")
def test_node_unit_tests_pass():
    files = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "tests" / "js").glob("*.test.mjs"))
    assert files
    done = subprocess.run(["node", "--test", *files], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout[-600:]
```
`tests/jsutil/emit_overlay.mjs`:
```js
import { bboxToCss } from '../../ui/overlay.mjs';
const [x0, y0, x1, y1, wpt, hpt, wpx] = process.argv.slice(2).map(Number);
console.log(JSON.stringify(bboxToCss([x0, y0, x1, y1], { width_pt: wpt, height_pt: hpt }, wpx)));
```
`tests/test_ui_overlay_fidelity.py`:
```python
import json, shutil, subprocess
import cv2, numpy as np, pytest
from support.pdfgen import PdfBuilder, draw_code
from support.uiserver import running

pytestmark = pytest.mark.req("FR-13", "AD-2")

@pytest.mark.skipif(not shutil.which("node"), reason="node not installed (plan risk R-9)")
def test_overlay_box_lands_on_the_rendered_code(fast_settings):
    bbox = (30.0, 40.0, 110.0, 120.0)
    b = PdfBuilder(); draw_code(b.add_page(width=240, height=240, rotate=90, cropbox=(10.0, 10.0, 230.0, 200.0)), "qr", "FID-1", bbox)
    pdf = b.build()
    with running(fast_settings) as c:
        did = json.loads(c.request("POST", "/api/upload", pdf, {"Content-Length": str(len(pdf))})[2])["id"]
        _, h, data = c.request("GET", f"/api/doc/{did}/page/1.png?dpi=100")
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    ys, xs = np.where(img < 128)
    ink = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    out = subprocess.run(["node", "tests/jsutil/emit_overlay.mjs", *map(str, bbox), h["X-Frame-Width-Pt"], h["X-Frame-Height-Pt"], str(img.shape[1])],
                         capture_output=True, text=True, check=True)
    css = json.loads(out.stdout)
    want = (css["left"], css["top"], css["left"] + css["width"], css["top"] + css["height"])
    assert all(abs(a - b) <= 2.0 for a, b in zip(ink, want)), (ink, want)
```
- Step 2 (RED): `node --test tests/js/overlay.test.mjs` -> `ERR_MODULE_NOT_FOUND: ui/overlay.mjs`.
- Step 3 `ui/overlay.mjs`:
```js
// Overlays are placed in Page Points scaled to the displayed image width (AD-13).
export function scale(frame, displayWidthPx) {
  return displayWidthPx / frame.width_pt;
}

export function bboxToCss(bboxPt, frame, displayWidthPx) {
  const k = scale(frame, displayWidthPx);
  const [x0, y0, x1, y1] = bboxPt;
  return { left: x0 * k, top: y0 * k, width: (x1 - x0) * k, height: (y1 - y0) * k };
}

export function cssToBbox(rect, frame, displayWidthPx) {
  const k = scale(frame, displayWidthPx);
  return [rect.left / k, rect.top / k, (rect.left + rect.width) / k, (rect.top + rect.height) / k];
}
```
- Step 4 (GREEN): `node --test tests/js/overlay.test.mjs` and `python -m pytest tests/test_js_units.py tests/test_ui_overlay_fidelity.py -q` pass.
- Step 5: checkpoint (`feat(ui): overlay geometry`).

### M7-T14 Overlays are distinguishable by type and decoded state

**Required skills/MCPs:** provana-tdd; [JS].
**Files:** Modify `ui/overlay.mjs`, `ui/style.css`; Create `tests/js/overlay_class.test.mjs`, `tests/test_ui_css.py`.
**AC:** `overlayClass` returns different class strings for a decoded barcode, an undecoded located code, an `other` line and a confirmed state; the stylesheet gives each a different `border-color`. **Covers:** FR-13.

- Step 1 `tests/js/overlay_class.test.mjs`:
```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { overlayClass } from '../../ui/overlay.mjs';

test('distinct classes per kind and state', () => {
  const a = overlayClass({ type: 'qr', decoded: true }, 'proposed');
  const b = overlayClass({ type: 'unknown', decoded: false }, 'proposed');
  const c = overlayClass({ type: 'other', decoded: false }, 'proposed');
  const d = overlayClass({ type: 'qr', decoded: true }, 'confirmed');
  assert.equal(new Set([a, b, c, d]).size, 4);
  assert.match(a, /ov-barcode/); assert.match(a, /decoded/); assert.match(b, /ov-unknown/); assert.match(b, /undecoded/); assert.match(c, /ov-other/); assert.match(d, /confirmed/);
});
```
`tests/test_ui_css.py`:
```python
import pathlib, re
import pytest

pytestmark = pytest.mark.req("FR-13")
CSS = (pathlib.Path(__file__).resolve().parents[1] / "ui" / "style.css").read_text(encoding="utf-8")

def _color(selector):
    m = re.search(re.escape(selector) + r"\s*\{[^}]*border-color:\s*([^;]+);", CSS)
    assert m, selector
    return m.group(1).strip()

def test_each_overlay_kind_has_its_own_border_color():
    colors = [_color(s) for s in (".ov-barcode.decoded", ".ov-unknown.undecoded", ".ov-other", ".ov.confirmed")]
    assert len(set(colors)) == 4
```
- Step 2 (RED): `node --test tests/js/overlay_class.test.mjs` -> `SyntaxError: ... does not provide an export named 'overlayClass'`.
- Step 3 append to `overlay.mjs`:
```js
export function overlayClass(det, status) {
  const kind = det.type === 'other' ? 'other' : det.type === 'unknown' ? 'unknown' : 'barcode';
  return `ov ov-${kind} ${det.decoded ? 'decoded' : 'undecoded'} ${status === 'confirmed' ? 'confirmed' : 'proposed'}`;
}
```
`ui/style.css`:
```css
body { font-family: sans-serif; margin: 1rem; }
.page { position: relative; display: inline-block; margin: 0 1rem 1rem 0; vertical-align: top; }
.page img { display: block; max-width: 70vw; border: 1px solid #888; }
.ov { position: absolute; box-sizing: border-box; border: 2px solid; background: transparent; cursor: pointer; }
.ov-barcode.decoded { border-color: #1a9850; }
.ov-unknown.undecoded { border-color: #f46d43; border-style: dashed; }
.ov-other { border-color: #2c7bb6; }
.ov.confirmed { border-color: #6a3d9a; border-width: 3px; }
.key { display: inline-block; margin-right: 1rem; padding: 0 .4rem; border: 2px solid; }
.k-decoded { border-color: #1a9850; } .k-undecoded { border-color: #f46d43; border-style: dashed; } .k-other { border-color: #2c7bb6; } .k-confirmed { border-color: #6a3d9a; }
.items { font-size: 0.85rem; max-width: 24rem; }
```
- Step 4 (GREEN): both tests pass; `python -m pytest tests/test_ui_html.py -q` stays green (the CSS contains no `@import` or URL).
- Step 5: checkpoint (`feat(ui): overlay classes and styles`).

### M7-T15 Review actions and provenance

**Required skills/MCPs:** provana-tdd; [JS]; [PII].
**Files:** Create `ui/review.mjs`, `tests/js/review.test.mjs`.
**AC:** Proposed items start unconfirmed; `confirm` marks them confirmed; `adjust` marks a detector item corrected and keeps an operator-added item operator-added; `addItem` creates an operator item with a rectangle polygon; `removeItem` drops an item; `toGtItems` keeps only confirmed items, maps provenance to `proposed_confirmed`, `proposed_corrected` or `operator_added`, and never copies decoded text or any other field. **Covers:** FR-14, AD-14, SM-C3.

- Step 1 `tests/js/review.test.mjs`:
```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { proposeItems, confirm, adjust, addItem, removeItem, toGtItems } from '../../ui/review.mjs';

const det = { type: 'datamatrix', polygon_pt: [[0, 0], [10, 0], [10, 10], [0, 10]], bbox_pt: [0, 0, 10, 10], decoded: true, text: 'CANARY-123', confidence: 0.9 };

test('proposed items are not saved until confirmed', () => {
  const items = proposeItems([det]);
  assert.equal(toGtItems(items).length, 0);
  assert.equal(toGtItems([confirm(items[0])])[0].provenance, 'proposed_confirmed');
});

test('adjusting a detector item is a correction; an operator item stays operator_added', () => {
  const corrected = adjust(confirm(proposeItems([det])[0]), [1, 1, 11, 11]);
  const out = toGtItems([corrected])[0];
  assert.equal(out.provenance, 'proposed_corrected');
  assert.deepEqual(out.bbox_pt, [1, 1, 11, 11]);
  assert.deepEqual(out.polygon_pt, [[1, 1], [11, 1], [11, 11], [1, 11]]);
  const added = adjust(addItem('qr', [5, 5, 25, 25]), [6, 6, 26, 26]);
  assert.equal(toGtItems([added])[0].provenance, 'operator_added');
});

test('added items carry a rectangle polygon and the chosen type', () => {
  const [g] = toGtItems([addItem('qr', [5, 5, 25, 25])]);
  assert.equal(g.type, 'qr');
  assert.deepEqual(g.polygon_pt, [[5, 5], [25, 5], [25, 25], [5, 25]]);
});

test('delete removes and nothing but the whitelisted fields leave', () => {
  const items = proposeItems([det, { ...det, bbox_pt: [20, 20, 30, 30], polygon_pt: [[20, 20], [30, 20], [30, 30], [20, 30]] }]);
  assert.equal(removeItem(items, 0).length, 1);
  const g = toGtItems(items.map(confirm))[0];
  assert.deepEqual(Object.keys(g).sort(), ['bbox_pt', 'polygon_pt', 'provenance', 'type']);
  assert.ok(!JSON.stringify(g).includes('CANARY'));
});
```
- Step 2 (RED): `node --test tests/js/review.test.mjs` -> `ERR_MODULE_NOT_FOUND: ui/review.mjs`.
- Step 3 `ui/review.mjs`:
```js
// Pure review logic. Items carry UI-only fields (display_text) that never reach the saved Ground Truth.
const rect = (b) => [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]];

export function proposeItems(detections) {
  return detections.map((d) => ({
    type: d.type, polygon_pt: d.polygon_pt, bbox_pt: d.bbox_pt, origin: 'detector', edited: false, status: 'proposed',
    decoded: d.decoded, display_text: d.text ?? null,
  }));
}

export const confirm = (item) => ({ ...item, status: 'confirmed' });

export const adjust = (item, bboxPt) => ({ ...item, bbox_pt: bboxPt, polygon_pt: rect(bboxPt), edited: true, status: 'confirmed' });

export const addItem = (type, bboxPt) => ({
  type, polygon_pt: rect(bboxPt), bbox_pt: bboxPt, origin: 'operator', edited: false, status: 'confirmed', decoded: false, display_text: null,
});

export const removeItem = (items, index) => items.filter((_, i) => i !== index);

function provenance(item) {
  if (item.origin === 'operator') return 'operator_added';
  return item.edited ? 'proposed_corrected' : 'proposed_confirmed';
}

export function toGtItems(items) {
  return items.filter((i) => i.status === 'confirmed')
    .map((i) => ({ type: i.type, polygon_pt: i.polygon_pt, bbox_pt: i.bbox_pt, provenance: provenance(i) }));
}
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): review actions and provenance`).

### M7-T16 Ground Truth payload: 0-based pages, schema-valid, no text

**Required skills/MCPs:** provana-tdd; [JS]; [PII].
**Files:** Modify `ui/review.mjs`; Create `tests/jsutil/emit_payload.mjs`, `tests/test_ui_payload_schema.py`.
**AC:** `buildGroundTruth` maps 1-based page numbers to 0-based `page_index`, sets `reviewed` per page, and produces a document that validates against `ground_truth.schema.json` and contains no `text`, `display_text` or decoded value anywhere. **Covers:** FR-14, AD-14.

- Step 1 `tests/jsutil/emit_payload.mjs`:
```js
import { proposeItems, confirm, addItem, buildGroundTruth } from '../../ui/review.mjs';

const det = { type: 'qr', polygon_pt: [[0, 0], [10, 0], [10, 10], [0, 10]], bbox_pt: [0, 0, 10, 10], decoded: true, text: 'CANARY-PAYLOAD', confidence: 1 };
const pages = [
  { page: 1, width_pt: 522, height_pt: 1008, reviewed: true, items: [confirm(proposeItems([det])[0]), addItem('datamatrix', [20, 20, 40, 40])] },
  { page: 2, width_pt: 522, height_pt: 1008, reviewed: false, items: [] },
];
console.log(JSON.stringify(buildGroundTruth({ docId: 'a'.repeat(64), detectorSchemaVersion: '1.0', configHash: 'b'.repeat(64), pages })));
```
`tests/test_ui_payload_schema.py`:
```python
import json, pathlib, shutil, subprocess
import jsonschema, pytest

pytestmark = pytest.mark.req("FR-14", "AD-14")
ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas" / "ground_truth.schema.json").read_text(encoding="utf-8"))

@pytest.mark.skipif(not shutil.which("node"), reason="node not installed (plan risk R-9)")
def test_payload_validates_and_has_no_text():
    out = subprocess.run(["node", "tests/jsutil/emit_payload.mjs"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    payload = json.loads(out)
    jsonschema.Draft202012Validator(SCHEMA).validate(payload)
    assert "CANARY" not in out and "display_text" not in out and '"text"' not in out
    assert [p["page_index"] for p in payload["pages"]] == [0, 1] and [p["reviewed"] for p in payload["pages"]] == [True, False]
    assert [i["provenance"] for i in payload["pages"][0]["items"]] == ["proposed_confirmed", "operator_added"]
```
- Step 2 (RED): `python -m pytest tests/test_ui_payload_schema.py -q` -> node error `does not provide an export named 'buildGroundTruth'`.
- Step 3 append to `review.mjs`:
```js
export function buildGroundTruth({ docId, detectorSchemaVersion, configHash, pages }) {
  return {
    gt_schema_version: '1.0',
    doc_id: docId,
    detector_schema_version: detectorSchemaVersion,
    config_hash: configHash,
    pages: pages.map((p) => ({
      page_index: p.page - 1,
      width_pt: p.width_pt,
      height_pt: p.height_pt,
      reviewed: Boolean(p.reviewed),
      items: toGtItems(p.items),
    })),
  };
}
```
Pages that failed detection (no dimensions) are excluded by the caller before this function (`app.js` passes only `ok` pages).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): ground truth payload`).

### M7-T17 `app.js` DOM glue and the injection-sink check

**Required skills/MCPs:** provana-tdd; [SEC]; [JS]. The DOM behaviour has no automated browser test (risk R-9); the static check and the operator's visual check cover it.
**Files:** Create `ui/app.js`, `tests/test_ui_js_safety.py`.
**AC:** No file in `ui/` contains an HTML-injection or dynamic-code sink (`innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, `setAttribute('style'`, `srcdoc`, `javascript:`, dynamic `import(`), any absolute URL, or more than one `fetch(` call; `app.js` imports only `/overlay.mjs` and `/review.mjs`; decoded text is assigned only through `textContent`. **Covers:** AD-13, FR-13, FR-6.

- Step 1 `tests/test_ui_js_safety.py`:
```python
import pathlib, re
import pytest

pytestmark = pytest.mark.req("AD-13", "FR-13", "FR-6")
UI = pathlib.Path(__file__).resolve().parents[1] / "ui"
JS = [p for p in UI.iterdir() if p.suffix in (".js", ".mjs")]
SINKS = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new\s+Function|setAttribute\(\s*['\"]style|srcdoc|javascript:|\bimport\s*\(")

def test_scanner_regex_detects_sinks():
    assert SINKS.search("el.innerHTML = x") and SINKS.search("eval(code)") and not SINKS.search("el.textContent = x")

def test_no_sinks_no_absolute_urls_in_ui_files():
    assert JS
    for p in JS:
        text = p.read_text(encoding="utf-8")
        assert not SINKS.search(text), p.name
        assert not re.search(r"https?://|//cdn", text), p.name

def test_app_js_shape():
    text = (UI / "app.js").read_text(encoding="utf-8")
    assert re.findall(r"from '([^']+)'", text) == ["/overlay.mjs", "/review.mjs"]
    assert text.count("fetch(") == 1
    assert "textContent" in text and "display_text" in text
```
- Step 2 (RED): `python -m pytest tests/test_ui_js_safety.py -q` -> `FileNotFoundError: ui/app.js` in the shape test.
- Step 3 `ui/app.js`:
```js
import { bboxToCss, cssToBbox, overlayClass } from '/overlay.mjs';
import { proposeItems, confirm, removeItem, adjust, addItem, buildGroundTruth } from '/review.mjs';

const token = document.querySelector('meta[name="ui-token"]').content;
const $ = (id) => document.getElementById(id);
const DPI = 110;
const state = { file: null, docId: null, detector: null, pages: [] };

const api = (path, init = {}) => fetch(path, { ...init, headers: { 'X-UI-Token': token, ...(init.headers || {}) } });
const say = (msg) => { $('status').textContent = msg; };

$('pdf').addEventListener('change', (ev) => { state.file = ev.target.files[0] || null; $('run').disabled = !state.file; });

$('run').addEventListener('click', async () => {
  if (!state.file) return;
  const bytes = await state.file.arrayBuffer();
  const headers = { 'Content-Type': 'application/pdf' };
  say('Uploading...');
  const up = await api('/api/upload', { method: 'POST', body: bytes, headers });
  if (!up.ok) return say('Upload failed');
  const meta = await up.json();
  say('Detecting...');
  const det = await api('/detect', { method: 'POST', body: bytes, headers });
  if (!det.ok) return say('Detection failed');
  const result = await det.json();
  state.docId = meta.id;
  state.detector = result;
  state.pages = result.pages.map((p) => ({
    page: p.page, status: p.status, width_pt: p.width_pt, height_pt: p.height_pt, reviewed: false,
    items: p.status === 'ok' ? proposeItems(p.detections) : [],
  }));
  render();
  $('save').disabled = false;
  say('Done');
});

function render() {
  const root = $('pages');
  root.replaceChildren();
  state.pages.forEach((pg) => {
    const wrap = document.createElement('div');
    wrap.className = 'page';
    if (pg.status !== 'ok') {
      wrap.textContent = `Page ${pg.page}: ${pg.status}`;
      root.append(wrap);
      return;
    }
    const img = document.createElement('img');
    img.src = `/api/doc/${state.docId}/page/${pg.page}.png?dpi=${DPI}`;
    const list = document.createElement('ul');
    list.className = 'items';
    const refresh = () => {
      wrap.querySelectorAll('.ov').forEach((n) => n.remove());
      draw(pg, wrap, img, list, refresh);
    };
    img.addEventListener('load', refresh);
    const done = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.addEventListener('change', () => { pg.reviewed = box.checked; });
    done.append(box, ' page reviewed');
    wrap.append(img, done, list);
    attachDrawing(pg, img, refresh);
    root.append(wrap);
  });
}

function draw(pg, wrap, img, list, refresh) {
  list.replaceChildren();
  const frame = { width_pt: pg.width_pt, height_pt: pg.height_pt };
  pg.items.forEach((item, idx) => {
    const css = bboxToCss(item.bbox_pt, frame, img.clientWidth);
    const ov = document.createElement('div');
    ov.className = overlayClass(item, item.status);
    ov.style.left = `${css.left}px`;
    ov.style.top = `${css.top}px`;
    ov.style.width = `${css.width}px`;
    ov.style.height = `${css.height}px`;
    ov.addEventListener('click', () => { pg.items[idx] = confirm(item); refresh(); });
    wrap.append(ov);
    const li = document.createElement('li');
    li.textContent = `${item.type}${item.decoded ? ' (decoded)' : ''} ${item.display_text ?? ''}`;      // decoded text only via textContent
    const del = document.createElement('button');
    del.textContent = 'delete';
    del.addEventListener('click', () => { pg.items = removeItem(pg.items, idx); refresh(); });
    li.append(' ', del);
    list.append(li);
  });
}

function attachDrawing(pg, img, refresh) {
  let start = null;
  img.addEventListener('pointerdown', (ev) => { ev.preventDefault(); start = { x: ev.offsetX, y: ev.offsetY }; });
  img.addEventListener('pointerup', (ev) => {
    if (!start) return;
    const rect = { left: Math.min(start.x, ev.offsetX), top: Math.min(start.y, ev.offsetY),
                   width: Math.abs(ev.offsetX - start.x), height: Math.abs(ev.offsetY - start.y) };
    start = null;
    if (rect.width < 6 || rect.height < 6) return;
    pg.items.push(addItem($('addtype').value, cssToBbox(rect, { width_pt: pg.width_pt, height_pt: pg.height_pt }, img.clientWidth)));
    refresh();
  });
}

$('save').addEventListener('click', async () => {
  const body = buildGroundTruth({ docId: state.docId, detectorSchemaVersion: state.detector.schema_version, configHash: state.detector.config_hash,
                                  pages: state.pages.filter((p) => p.status === 'ok') });
  const res = await api(`/api/gt/${state.docId}`, { method: 'PUT', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } });
  say(res.ok ? 'Labels saved' : 'Save failed');
});
```
(The pointer-drawing and overlay-click behaviour is confirmed only by the operator's visual check, plan risk R-9.)
- Step 4 (GREEN): passes; `python -m pytest tests/test_ui_html.py tests/test_ui_js_safety.py -q`.
- Step 5: checkpoint (`feat(ui): app glue`).

### M7-T18 Asset provenance record

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `scripts/update_provenance.py`, `ui/PROVENANCE.json`, `tests/test_ui_provenance.py`.
**AC:** `ui/PROVENANCE.json` lists every file in `ui/` (except itself) with `source`, `version` and SHA-256 that match the file contents; any unlisted file, hash mismatch or non-first-party entry without a `url` and `licence` fails the test. **Covers:** AD-13, CON-1, FR-13.

- Step 1 `tests/test_ui_provenance.py`:
```python
import hashlib, json, pathlib
import pytest

pytestmark = pytest.mark.req("AD-13", "CON-1", "FR-13")
UI = pathlib.Path(__file__).resolve().parents[1] / "ui"

def _record():
    return {e["file"]: e for e in json.loads((UI / "PROVENANCE.json").read_text(encoding="utf-8"))["assets"]}

def test_every_asset_is_listed_with_a_matching_hash():
    rec = _record()
    files = {p.name for p in UI.iterdir() if p.is_file() and p.name != "PROVENANCE.json"}
    assert set(rec) == files
    for name, e in rec.items():
        assert hashlib.sha256((UI / name).read_bytes()).hexdigest() == e["sha256"], name
        assert e["version"] and e["source"]
        if e["source"] != "first-party":
            assert e.get("url") and e.get("licence"), name
```
- Step 2 (RED): `python -m pytest tests/test_ui_provenance.py -q` -> `FileNotFoundError: ui/PROVENANCE.json`.
- Step 3 `scripts/update_provenance.py`:
```python
import hashlib, json, pathlib

UI = pathlib.Path(__file__).resolve().parents[1] / "ui"
VERSION = "0.1.0"


def main() -> None:
    old = {}
    f = UI / "PROVENANCE.json"
    if f.exists():
        old = {e["file"]: e for e in json.loads(f.read_text(encoding="utf-8"))["assets"]}
    assets = []
    for p in sorted(UI.iterdir()):
        if p.is_file() and p.name != "PROVENANCE.json":
            e = dict(old.get(p.name, {"source": "first-party", "version": VERSION}))
            e.update(file=p.name, sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            assets.append(e)
    f.write_text(json.dumps({"assets": assets}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
```
Run `python scripts/update_provenance.py` (re-run after any change to a UI file; the test reminds you).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(ui): asset provenance record`).

### M7-T19 Launcher and the canary through the UI server

**Required skills/MCPs:** provana-tdd; [PII]; [SEC].
**Files:** Create `src/barcode_detector/adapters/ui_server/__main__.py`, `tests/test_ui_launcher.py`, `tests/test_ui_canary.py`.
**AC:** `main(env, serve=False)` builds the server from environment settings and prints only `Validation UI: http://127.0.0.1:<port>/` (no token, no paths); with a live endpoint behind the proxy, a canary decoded by the real handler passes through the UI server to the caller (positive control) while stdout, stderr and the Ground Truth directory contain no canary, and a Ground Truth write carrying the canary in a forbidden field is refused. **Covers:** FR-9, SM-5, AD-10, AD-13, CON-4.

- Step 1 `tests/test_ui_launcher.py`:
```python
import re
import pytest
from barcode_detector.adapters.ui_server.__main__ import main

pytestmark = pytest.mark.req("AD-13", "CON-4", "AD-10")

def test_prints_only_the_loopback_url(capsys):
    srv = main({"BD_UI_PROXY_TARGET": "http://127.0.0.1:7071/api/detect"}, serve=False)
    try:
        out = capsys.readouterr().out.strip()
        assert re.fullmatch(r"Validation UI: http://127\.0\.0\.1:\d+/", out)
    finally:
        srv.server_close()
```
`tests/test_ui_canary.py`:
```python
import dataclasses, json, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import pytest
from barcode_detector.adapters.azure.handler import handle_detect
from support.canary import canary_pdf, new_canary
from support.http import allow_all
from support.uiserver import running

pytestmark = pytest.mark.req("FR-9", "SM-5", "AD-10", "AD-13")

def _endpoint(settings):
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            r = handle_detect(body, dict(self.headers), settings, authenticate=allow_all)
            self.send_response(r.status); self.send_header("Content-Type", r.content_type); self.send_header("Content-Length", str(len(r.body)))
            self.end_headers(); self.wfile.write(r.body)
        def log_message(self, *a): pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def test_canary_passes_through_and_leaves_no_trace(fast_settings, tmp_path, capfd):
    canary = new_canary()
    s = dataclasses.replace(fast_settings, render_dpi=150)
    ep = _endpoint(s)
    gt_dir = tmp_path / "gt"; gt_dir.mkdir()
    ui_settings = dataclasses.replace(s, ground_truth_dir=gt_dir, ui_proxy_target=f"http://127.0.0.1:{ep.server_address[1]}/api/detect")
    pdf = canary_pdf(canary, pages=1)
    try:
        with running(ui_settings) as c:
            status, _, body = c.request("POST", "/detect", pdf, {"Content-Type": "application/pdf", "Content-Length": str(len(pdf))})
            assert status == 200 and canary.encode() in body                      # positive control
            leaky = {"gt_schema_version": "1.0", "doc_id": "a" * 64, "detector_schema_version": "1.0", "config_hash": "b" * 64,
                     "pages": [{"page_index": 0, "width_pt": 1.0, "height_pt": 1.0, "reviewed": True, "items": [], "text": canary}]}
            data = json.dumps(leaky).encode()
            ws, _, wb = c.request("PUT", "/api/gt/" + "a" * 64, data, {"Content-Length": str(len(data))})
            assert ws == 400 and canary.encode() not in wb
    finally:
        ep.shutdown(); ep.server_close()
    out = capfd.readouterr()
    assert canary not in out.out + out.err and list(gt_dir.iterdir()) == []
```
- Step 2 (RED): `python -m pytest tests/test_ui_launcher.py -q` -> `ModuleNotFoundError: ...ui_server.__main__`.
- Step 3 `adapters/ui_server/__main__.py`:
```python
import os, sys

from barcode_detector.adapters.ui_server.server import make_server
from barcode_detector.core.settings import Settings


def main(env=None, serve: bool = True):
    env = os.environ if env is None else env
    srv, _token = make_server(Settings.from_env(env))
    print(f"Validation UI: http://127.0.0.1:{srv.server_address[1]}/")
    if serve:
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            srv.server_close()
        return None
    return srv


if __name__ == "__main__":
    main()
    sys.exit(0)
```
(The file is on the free-form-output allow-list from M1-T14; it prints one fixed line. The token is delivered only inside the served HTML.)
- Step 4 (GREEN): `python -m pytest tests/test_ui_launcher.py tests/test_ui_canary.py -q` passes. The canary test is a regression proof of AD-10 for the UI path (convention C-7); a failure identifies a leak.
- Step 5: checkpoint (`feat(ui): launcher and canary proof`).

### M7-T20 Operator runbook: Validation UI

**Required skills/MCPs:** provana-tdd (documentation check); [PII].
**Files:** Create `docs/runbook-validation-ui.md`; Modify `tests/test_runbooks.py`.
**AC:** The runbook explains how to start the endpoint locally in development mode on loopback, start the UI, upload a PDF, run detection, review (confirm, delete, add, adjust), mark pages reviewed and save, how to check the overlay on a page with a known code position, and the safety rules; a test checks the required statements. **Covers:** FR-13, FR-14, CON-4, OQ-5, SM-C3.

- Step 1 add to `tests/test_runbooks.py`:
```python
def test_ui_runbook_has_the_required_statements():
    t = (DOCS / "runbook-validation-ui.md").read_text(encoding="utf-8")
    for needle in ("python -m barcode_detector.adapters.ui_server", "BD_DEV_ANONYMOUS", "BD_BIND_HOST", "127.0.0.1", "func start",
                   "BD_GROUND_TRUTH_DIR", "never commit", "coordinates", "page reviewed", "known code position", "non-synced"):
        assert needle in t, needle
```
- Step 2 (RED): `python -m pytest tests/test_runbooks.py -q` -> `FileNotFoundError: docs/runbook-validation-ui.md`.
- Step 3 write `docs/runbook-validation-ui.md`: Purpose; Safety rules (local only; loopback; samples are consumer PII; no agent views them; use a non-synced encrypted folder pending the Compliance ruling OQ-5; never commit Ground Truth, manifests or outputs); Start the endpoint (copy `local.settings.sample.json` to `local.settings.json`, set `BD_DEV_ANONYMOUS=1` and `BD_BIND_HOST=127.0.0.1`, run `func start` from the repository root; the result of spike DR-011 says whether Core Tools listens beyond loopback: follow its mitigation); Start the UI (`python -m barcode_detector.adapters.ui_server` with `BD_GROUND_TRUTH_DIR` set to a git-ignored folder; open the printed URL); Review procedure (choose the PDF, Detect, click a box to confirm it, use delete for a false hit, drag on the page to add a missed code choosing the type first, mark each page reviewed after checking the whole page including areas with no box, then Save labels); SM-C3 note (a high share of "confirmed unchanged" labels triggers a full-page manual re-check of a sample); Check the overlay on a page with a known code position (the operator confirms the box sits on the code on one known page before trusting the rest; this is the manual check that backs FR-13); Troubleshooting (403: the token changes on each launch, reload the page).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs: validation UI operator runbook`).
