"""Detection + page pictures + redaction for the hosted viewer. No Azure imports, so it can be tested on its own.

Detection runs through detect_isolated (killable worker process, request deadline), the same path as /api/detect.
"""
from __future__ import annotations

import base64
import io

import cv2
import numpy as np
import pypdfium2 as pdfium

from barcode_detector.config import Config
from barcode_detector.isolation import detect_isolated
from barcode_detector.overlay import render_overlay, render_plain


def process(data: bytes, dpi: float, cfg: Config | None = None) -> dict:
    """Detect, then return every page twice (original and with the numbered boxes) plus the detections."""
    cfg = cfg or Config.from_env()
    result = detect_isolated(data, cfg)
    pages = []
    for p in result["pages"]:
        n = p["page"]
        entry = {"page": n, "status": p.get("status"), "detections": []}
        if p.get("status") == "ok":
            plain, _, _, _ = render_plain(data, cfg, n, dpi)
            entry["original"] = base64.b64encode(plain).decode()
            entry["overlay"] = base64.b64encode(render_overlay(data, cfg, result, n, dpi)).decode()
            entry["detections"] = [
                {"type": d["type"], "decoded": d["decoded"], "text": d.get("text"),
                 "source": d.get("source"), "confidence": d.get("confidence"), "bbox_pt": d["bbox_pt"]}
                for d in p["detections"]
            ]
        pages.append(entry)
    return {"page_count": result["page_count"], "complete": result["complete"],
            "elapsed_s": result["elapsed_s"], "pages": pages}


def redact(data: bytes, dpi: float, cfg: Config | None = None, pad_pt: float = 1.5) -> dict:
    """Burn black boxes over every detection and rebuild the file from the flattened pages.

    The output PDF contains only page images, so the text and barcodes under the boxes are gone.
    """
    cfg = cfg or Config.from_env()
    result = detect_isolated(data, cfg)
    src = pdfium.PdfDocument(data)
    out = pdfium.PdfDocument.new()
    previews, count = [], 0
    scale = dpi / 72.0
    for p in result["pages"]:
        page = src[p["page"] - 1]
        w_pt, h_pt = page.get_size()
        img = np.ascontiguousarray(page.render(scale=scale).to_numpy()[:, :, :3])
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
        _, png = cv2.imencode(".png", img)
        previews.append(base64.b64encode(png.tobytes()).decode())
    buf = io.BytesIO()
    out.save(buf)
    return {"redacted_boxes": count, "pdf": base64.b64encode(buf.getvalue()).decode(), "pages": previews}
