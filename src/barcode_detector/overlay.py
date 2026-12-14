"""output=image: one page rendered in colour with the detected areas drawn on it (display only).

Boxes and numbers only: no decoded text, no PII value (not even masked) is ever drawn or embedded. Marks follow the QA
page: decoded barcode green, found-but-not-decoded orange, numeric line blue, PII match magenta (only when PII was
requested and the page was checked). Numbers run over the whole document in response order, exactly like the results
table of the QA page (barcodes and numeric lines: 1, 2, ...; PII matches: P1, P2, ...), so a picture can be matched with
the JSON. Polygons come from polygon_pt (top-left origin, the same frame as the QA overlay) scaled to the pixel size.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from .config import BDError, Config
from .pipeline import open_pdf

# BGR values of the QA page colours (#12a150, #e8710a, #1d6fdc, #c026d3)
DECODED, UNDECODED, OTHER, PII = (80, 161, 18), (10, 113, 232), (220, 111, 29), (211, 38, 192)
_WHITE = (255, 255, 255)
_FONT = cv2.FONT_HERSHEY_SIMPLEX
_ORDER = {OTHER: 0, UNDECODED: 1, DECODED: 2}      # draw order: barcodes on top of numeric lines


def _kind_colour(d: dict):
    return OTHER if d.get("type") == "other" else (DECODED if d.get("decoded") else UNDECODED)


def _outline(img, poly_pt, sx: float, sy: float, colour) -> tuple[int, int]:
    pts = np.array([[round(x * sx), round(y * sy)] for x, y in poly_pt], dtype=np.int32).reshape(-1, 1, 2)
    cv2.polylines(img, [pts], True, colour, 2, cv2.LINE_8)
    return int(pts[:, 0, 0].min()), int(pts[:, 0, 1].min())


def _label(img, text: str, x0: int, y0: int, colour) -> None:
    (tw, th), base = cv2.getTextSize(text, _FONT, 0.45, 1)
    w, h = tw + 6, th + base + 4
    x = min(max(0, x0), max(0, img.shape[1] - w))
    y = y0 - h if y0 - h >= 0 else y0
    cv2.rectangle(img, (x, y), (x + w, y + h), colour, -1)
    cv2.putText(img, text, (x + 3, y + h - base - 2), _FONT, 0.45, _WHITE, 1, cv2.LINE_8)


def _bitmap_bgr(bitmap) -> np.ndarray:
    arr = bitmap.to_numpy()
    if arr.ndim == 2:
        arr = np.repeat(arr[:, :, None], 3, axis=2)
    return np.ascontiguousarray(arr[:, :, :3]).copy()


def _render_raster(data: bytes, cfg: Config, page_no: int, dpi: float):
    """(BGR array, w_pt, h_pt, effective dpi) of page `page_no` at about `dpi`, reduced when the raster would exceed
    cfg.max_raster_px."""
    pdf = open_pdf(data, cfg)
    try:
        page = pdf[page_no - 1]
        try:
            w_pt, h_pt = page.get_size()
            scale = dpi / 72.0
            px = (w_pt * scale) * (h_pt * scale)
            if px > cfg.max_raster_px:
                scale *= math.sqrt(cfg.max_raster_px / px)
            return _bitmap_bgr(page.render(scale=scale, may_draw_forms=False)), w_pt, h_pt, round(scale * 72.0, 2)
        finally:
            page.close()
    finally:
        pdf.close()


def _encode(img) -> bytes:
    ok, png = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 3])
    if not ok:
        raise BDError("render_failed", "The page image could not be rendered.", 500)
    return png.tobytes()


def render_plain(data: bytes, cfg: Config, page_no: int, dpi: float) -> tuple[bytes, int, int, float]:
    """images=true: the plain page, no marks (the client draws the boxes). Returns (PNG bytes, width_px, height_px,
    effective dpi); the effective dpi is lower than `dpi` when the cfg.max_raster_px cap applied."""
    img, _, _, eff_dpi = _render_raster(data, cfg, page_no, dpi)
    return _encode(img), int(img.shape[1]), int(img.shape[0]), eff_dpi


def render_overlay(data: bytes, cfg: Config, result: dict, page_no: int, dpi: float) -> bytes:
    """PNG bytes of page `page_no` (1-based) at about `dpi`, with the detections of `result` drawn on it.
    The effective resolution is reduced when the raster would exceed cfg.max_raster_px."""
    pages = result["pages"]
    page_info = pages[page_no - 1]
    drawn_before = sum(len(p.get("detections", ())) for p in pages[: page_no - 1])
    pii_on = bool((result.get("pii") or {}).get("requested_types"))
    pii_before = sum(len((p.get("pii") or {}).get("matches", ())) for p in pages[: page_no - 1]) if pii_on else 0
    img, w_pt, h_pt, _ = _render_raster(data, cfg, page_no, dpi)
    sx, sy = img.shape[1] / w_pt, img.shape[0] / h_pt
    numbered = [(drawn_before + i + 1, d) for i, d in enumerate(page_info.get("detections", ()))]
    for n, d in sorted(numbered, key=lambda t: _ORDER[_kind_colour(t[1])]):
        colour = _kind_colour(d)
        x0, y0 = _outline(img, d["polygon_pt"], sx, sy, colour)
        _label(img, str(n), x0, y0, colour)
    pii_state = page_info.get("pii") or {}
    if pii_on and pii_state.get("status") == "checked":
        for i, m in enumerate(pii_state.get("matches", ())):      # only geometry is read; value fields are never touched
            x0, y0 = _outline(img, m["polygon_pt"], sx, sy, PII)
            _label(img, "P%d" % (pii_before + i + 1), x0, y0, PII)
    return _encode(img)
