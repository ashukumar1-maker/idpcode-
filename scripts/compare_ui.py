"""Local side-by-side viewer: original PDF pages on the left, detection overlay on the right.

Run:  .venv\\Scripts\\python scripts\\compare_ui.py   then open http://127.0.0.1:8770
Loopback only; nothing is written to disk. The browser keeps a small history in localStorage.
"""
import base64
import io
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

from barcode_detector.config import Config  # noqa: E402
from barcode_detector.overlay import render_overlay, render_plain  # noqa: E402
from barcode_detector.pipeline import detect  # noqa: E402

PORT = 8770
PAGE = (Path(__file__).with_name("compare_ui.html")).read_bytes()


def process(data: bytes, dpi: float) -> dict:
    cfg = Config()
    result = detect(data, cfg)
    pages = []
    for p in result["pages"]:
        n = p["page"]
        plain, w, h, _ = render_plain(data, cfg, n, dpi)
        overlay = render_overlay(data, cfg, result, n, dpi)
        pages.append({
            "page": n,
            "original": base64.b64encode(plain).decode(),
            "overlay": base64.b64encode(overlay).decode(),
            "detections": [
                {"type": d["type"], "decoded": d["decoded"], "text": d.get("text"),
                 "source": d.get("source"), "confidence": d.get("confidence"), "bbox_pt": d["bbox_pt"]}
                for d in p["detections"]
            ],
        })
    return {"page_count": result["page_count"], "elapsed_s": result["elapsed_s"], "pages": pages}


def redact(data: bytes, dpi: float, pad_pt: float = 1.5) -> dict:
    """Burn black boxes over every detection and rebuild the file from the flattened pages.

    The output PDF contains only page images, so the text and barcodes under the boxes are gone.
    """
    cfg = Config()
    result = detect(data, cfg)
    src = pdfium.PdfDocument(data)
    out = pdfium.PdfDocument.new()
    previews, count = [], 0
    scale = dpi / 72.0
    for p in result["pages"]:
        page = src[p["page"] - 1]
        w_pt, h_pt = page.get_size()
        bitmap = page.render(scale=scale)
        img = np.ascontiguousarray(bitmap.to_numpy()[:, :, :3])
        for d in p["detections"]:
            b = d["bbox_pt"]
            x0 = max(0, int((b["x"] - pad_pt) * scale))
            y0 = max(0, int((b["y"] - pad_pt) * scale))
            x1 = min(img.shape[1], int((b["x"] + b["width"] + pad_pt) * scale) + 1)
            y1 = min(img.shape[0], int((b["y"] + b["height"] + pad_pt) * scale) + 1)
            img[y0:y1, x0:x1] = 0
            count += 1
        flat = pdfium.PdfBitmap.new_native(img.shape[1], img.shape[0], pdfium.raw.FPDFBitmap_BGR)
        flat.to_numpy()[:, :, :3] = img
        new_page = out.new_page(w_pt, h_pt)
        obj = pdfium.PdfImage.new(out)
        obj.set_bitmap(flat)
        obj.set_matrix(pdfium.PdfMatrix().scale(w_pt, h_pt))
        new_page.insert_obj(obj)
        new_page.gen_content()
        ok, png = cv2.imencode(".png", img)
        previews.append(base64.b64encode(png.tobytes()).decode())
    buf = io.BytesIO()
    out.save(buf)
    return {"redacted_boxes": count, "pdf": base64.b64encode(buf.getvalue()).decode(), "pages": previews}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if not self.path.startswith(("/process", "/redact")):
            return self._send(404, b"not found", "text/plain")
        try:
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            dpi = max(50.0, min(float(self.headers.get("X-Dpi", "700")), 700.0))
            work = redact if self.path.startswith("/redact") else process
            self._send(200, json.dumps(work(data, dpi)).encode(), "application/json")
        except Exception as exc:  # report to the page instead of dropping the connection
            self._send(500, json.dumps({"error": str(exc)}).encode(), "application/json")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    print(f"Side-by-side viewer on http://127.0.0.1:{PORT}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
