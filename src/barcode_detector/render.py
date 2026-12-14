"""Render a page once; every detection pass works on this raster."""
from __future__ import annotations

import math

import numpy as np
import pypdfium2 as pdfium

from .config import Config
from .geometry import Frame


def render_page(page: pdfium.PdfPage, cfg: Config) -> tuple[np.ndarray, Frame, float]:
    """Return (gray uint8 raster, frame, effective dpi). DPI is reduced if the raster would exceed the cap."""
    w_pt, h_pt = page.get_size()
    dpi = float(cfg.render_dpi)
    px = (w_pt * dpi / 72.0) * (h_pt * dpi / 72.0)
    if px > cfg.max_raster_px:
        dpi = dpi * math.sqrt(cfg.max_raster_px / px)
    bitmap = page.render(scale=dpi / 72.0, grayscale=True, may_draw_forms=False)
    arr = bitmap.to_numpy()
    if arr.ndim == 3:
        arr = arr[:, :, 0]
    arr = np.ascontiguousarray(arr)
    frame = Frame(width_pt=float(w_pt), height_pt=float(h_pt), raster_w=arr.shape[1], raster_h=arr.shape[0])
    return arr, frame, dpi


def render_png(page: pdfium.PdfPage, dpi: float) -> bytes:
    """Colour PNG for the local validation UI (display only)."""
    import struct
    import zlib

    bitmap = page.render(scale=dpi / 72.0, may_draw_forms=False)
    arr = bitmap.to_numpy()
    fmt = bitmap.format
    if arr.ndim == 2:
        arr = arr[:, :, None]
    if arr.shape[2] >= 3:
        rgb = arr[:, :, :3][:, :, ::-1]  # pdfium gives BGR(A)
    else:
        rgb = np.repeat(arr[:, :, :1], 3, axis=2)
    del fmt
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b""))
