"""Standalone local UI server (alternative to the UI served by `func start`).

    python -m barcode_detector.adapters.ui_server --gt-dir ground-truth

Binds to 127.0.0.1 only. Logic lives in ui_app.UiApp (shared with the Azure Function host).
"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ..config import Config
from .ui_app import UiApp


def make_handler(app: UiApp):
    class H(BaseHTTPRequestHandler):
        server_version = "bd-ui"
        sys_version = ""

        def log_message(self, *a):      # no access log: paths can carry document ids
            pass

        def handle_error(self, *a):
            pass

        def _run(self, method: str):
            u = urlparse(self.path)
            query = {k: v[0] for k, v in parse_qs(u.query).items()}
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if 0 < n <= 26 * 1024 * 1024 else b""
            status, headers, out = app.handle(method, u.path, query, dict(self.headers), body)
            self.send_response(status)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

    return H


def build_server(port: int, gt_dir, upstream: str | None = None, cfg: Config | None = None):
    if upstream and urlparse(upstream).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("--upstream must be a loopback URL until the deployment gate approves otherwise")
    app = UiApp(gt_dir, cfg, upstream)
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    app.port = srv.server_address[1]
    return srv, app


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--gt-dir", default="ground-truth", help="where coordinate-only labels are saved")
    ap.add_argument("--upstream", help="proxy detection to a running endpoint, e.g. http://localhost:7071/api/detect")
    a = ap.parse_args(argv)
    srv, app = build_server(a.port, a.gt_dir, a.upstream)
    from ..isolation import prewarm
    prewarm()                      # start a detection worker now so the first upload is fast
    print(f"Validation UI: http://127.0.0.1:{app.port}/   (loopback only; Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
