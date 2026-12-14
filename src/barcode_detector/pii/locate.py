"""Spans to Page-Point geometry. The only pii module that imports geometry; it never sees pdfium directly."""
from __future__ import annotations

from ..geometry import bbox_dict, bbox_of


def locate(layer, line_start: int, cand):
    """(polygon_pt, bbox_pt) for a candidate of the line starting at `line_start`, or None when the text layer has
    no usable character boxes for it (one text line, non-blank characters). Polygon points are already clamped and
    rounded to 0.01 pt by geometry.user_to_frame."""
    poly = layer.polygon(line_start + cand.start, line_start + cand.end)
    if poly is None:
        return None
    return poly, bbox_dict(bbox_of(poly))
