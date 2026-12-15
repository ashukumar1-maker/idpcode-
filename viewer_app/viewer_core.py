"""Detection + page pictures + redaction for the hosted viewer. No Azure imports, so it can be tested on its own.

Detection runs through detect_isolated (killable worker process, request deadline), the same path as /api/detect.
"""
from __future__ import annotations

import base64
import io
import math

import cv2
import numpy as np
import pypdfium2 as pdfium

from barcode_detector.config import BDError, Config
from barcode_detector.isolation import detect_isolated
from barcode_detector.overlay import render_overlay, render_plain
from barcode_detector.pipeline import open_pdf


def process(data: bytes, dpi: float, cfg: Config | None = None) -> dict:
    """Detect, then return every page twice (original and with the numbered boxes) plus the detections."""
    cfg = cfg or Config.from_env()
    result = detect_isolated(data, cfg)
    pages = []
    for p in result["pages"]:
        n = p["page"]
        entry = {"page": n, "status": p.get("status"), "detections": [],
                 "width_pt": p.get("width_pt"), "height_pt": p.get("height_pt")}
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


MAX_BOXES = 500


def parse_boxes(raw: str | None) -> list[tuple[int, float, float, float, float]] | None:
    """Edited boxes from the X-BD-Boxes header: 'page,x,y,w,h;...' in visible-page points (top-left origin).
    None = header absent (use the detections). An empty header means 'no boxes' (nothing blacked out)."""
    if raw is None:
        return None
    raw = raw.strip()
    if not raw or raw.lower() == "none":
        return []
    items = raw.split(";")
    if len(items) > MAX_BOXES:
        raise BDError("invalid_boxes", f"At most {MAX_BOXES} boxes can be sent.", 400)
    out = []
    for item in items:
        parts = item.split(",")
        try:
            if len(parts) != 5:
                raise ValueError
            page = int(parts[0])
            x, y, w, h = (float(v) for v in parts[1:])
            if page < 1 or not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
                raise ValueError
        except ValueError:
            raise BDError("invalid_boxes", "Each box must be 'page,x,y,width,height' with positive size.", 400) from None
        out.append((page, x, y, w, h))
    return out


def redact(data: bytes, dpi: float, cfg: Config | None = None, pad_pt: float = 1.5,
           boxes: list[tuple[int, float, float, float, float]] | None = None) -> dict:
    """Burn black boxes and rebuild the file from the flattened pages. Without `boxes` every detection is covered
    (padded by pad_pt); with `boxes` (the viewer's edited boxes, already padded) exactly those are covered and
    detection is skipped.

    The output PDF contains only page images, so the text and barcodes under the boxes are gone.
    """
    cfg = cfg or Config.from_env()
    if boxes is None:
        result = detect_isolated(data, cfg)
        per_page = {p["page"]: [(d["bbox_pt"]["x"] - pad_pt, d["bbox_pt"]["y"] - pad_pt,
                                 d["bbox_pt"]["width"] + 2 * pad_pt, d["bbox_pt"]["height"] + 2 * pad_pt)
                                for d in p["detections"]] for p in result["pages"]}
        src = pdfium.PdfDocument(data)
    else:
        src = open_pdf(data, cfg)                  # same size/page/format checks as detection
        per_page = {i + 1: [] for i in range(len(src))}
        for page, x, y, w, h in boxes:
            if page not in per_page:
                raise BDError("invalid_boxes", "A box refers to a page that is not in the PDF.", 400)
            per_page[page].append((x, y, w, h))
    out = pdfium.PdfDocument.new()
    previews, count = [], 0
    scale = dpi / 72.0
    for n in sorted(per_page):
        page = src[n - 1]
        w_pt, h_pt = page.get_size()
        img = np.ascontiguousarray(page.render(scale=scale).to_numpy()[:, :, :3])
        for x, y, w, h in per_page[n]:
            x0 = max(0, int(x * scale))
            y0 = max(0, int(y * scale))
            x1 = min(img.shape[1], int((x + w) * scale) + 1)
            y1 = min(img.shape[0], int((y + h) * scale) + 1)
            if x1 > x0 and y1 > y0:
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
