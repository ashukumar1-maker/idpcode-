"""The only place that converts coordinates.

Frame = the visible page (after /Rotate and crop box), top-left origin, in PDF points.
Raster pixels -> points uses a per-axis scale (frame_pt / raster_px) because pdfium rounds the raster size.
"""
from __future__ import annotations

import ctypes
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

PRECISION = 2  # decimals of a point


@dataclass(frozen=True)
class Frame:
    width_pt: float
    height_pt: float
    raster_w: int
    raster_h: int

    @property
    def sx(self) -> float:
        return self.width_pt / self.raster_w

    @property
    def sy(self) -> float:
        return self.height_pt / self.raster_h

    @property
    def dpi_x(self) -> float:
        return 72.0 * self.raster_w / self.width_pt

    def px_to_pt(self, x: float, y: float) -> tuple[float, float]:
        return self.clamp(x * self.sx, y * self.sy)

    def clamp(self, x: float, y: float) -> tuple[float, float]:
        return (round(min(max(x, 0.0), self.width_pt), PRECISION),
                round(min(max(y, 0.0), self.height_pt), PRECISION))


def user_to_frame(page: pdfium.PdfPage, frame: Frame, x: float, y: float) -> tuple[float, float]:
    """PDF user space (bottom-left origin, unrotated) -> visible frame points (top-left origin)."""
    k = 8  # device units per point for sub-point precision
    sx, sy = int(round(frame.width_pt * k)), int(round(frame.height_pt * k))
    dx, dy = ctypes.c_int(), ctypes.c_int()
    pdfium_c.FPDF_PageToDevice(page.raw, 0, 0, sx, sy, 0, x, y, ctypes.byref(dx), ctypes.byref(dy))
    return frame.clamp(dx.value / k, dy.value / k)


def polygon_px_to_pt(frame: Frame, poly_px) -> list[list[float]]:
    return [list(frame.px_to_pt(x, y)) for x, y in poly_px]


def bbox_of(points) -> list[float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def bbox_dict(b) -> dict:
    return {"x": round(b[0], PRECISION), "y": round(b[1], PRECISION),
            "width": round(b[2] - b[0], PRECISION), "height": round(b[3] - b[1], PRECISION)}


def iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if inter <= 0:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def containment(inner, outer) -> float:
    """Share of `inner` that lies inside `outer`."""
    ix = max(0.0, min(inner[2], outer[2]) - max(inner[0], outer[0]))
    iy = max(0.0, min(inner[3], outer[3]) - max(inner[1], outer[1]))
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return (ix * iy) / area if area > 0 else 0.0
