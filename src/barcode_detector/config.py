"""Frozen settings. Every value can be overridden with a BD_* environment variable."""
from __future__ import annotations

import os
from dataclasses import dataclass, fields, replace


@dataclass(frozen=True)
class Config:
    render_dpi: int = 300
    max_pages: int = 20
    max_bytes: int = 25 * 1024 * 1024
    deadline_s: float = 180.0          # whole request; remaining pages become not_processed
    max_raster_px: int = 40_000_000    # per page; DPI is reduced to fit
    tile_size: int = 1024
    tile_overlap: float = 0.25
    tile_upscale: float = 2.0
    max_tiles: int = 80
    blind_tiles: bool = False          # thorough but slow: tile the whole page at higher scale
    strips: bool = True                # PDF417 strip pass (zxing misses PDF417 when other symbols share its columns)
    strip_height_pt: float = 150.0
    max_rois: int = 40                 # region candidates decoded per page
    fusion_iou: float = 0.5
    emit_undecoded: bool = True
    min_undecoded_pt: float = 10.0
    text_layer_min_chars: int = 20
    other_min_chars: int = 6
    other_digit_ratio: float = 0.6
    other_unnamed_min_chars: int = 12   # long digit-only runs in an unnamed embedded font (OCR/MICR scan lines)
    other_unnamed_digit_ratio: float = 0.85
    other_unnamed_min_height_pt: float = 6.0
    other_font_patterns: tuple[str, ...] = (
        "ocr", "micr", "e13b", "cmc7", "barcode", "3of9", "3 of 9", "code39", "code128", "code 128", "c39",
    )
    control_strip: bool = True              # print/mail control strip boxed pixel-tight (control_strip.py)
    control_strip_cv_fallback: bool = True  # also look for the strip from ink alone when the text layer finds none
    control_strip_box_style: str = "fields"  # "fields" = one box per token, "strip" = one box for the whole strip
    isolate: bool = True               # run detection in a killable worker process
    enable_pii: bool = False           # deployment switch for PII detection (off unless the owner turns it on)
    pii_max_page_chars: int = 200_000  # operational caps: all-or-nothing per page (limit work, never select types)
    pii_max_line_chars: int = 2_000
    pii_max_matches_per_page: int = 500
    enable_url_input: bool = False     # FR-26: accept {"url": <Blob SAS url>} on POST /api/detect (off unless the owner turns it on)
    url_allowed_hosts: tuple[str, ...] = ("*.blob.core.windows.net",)   # exact hosts or "*.suffix" entries

    @classmethod
    def from_env(cls, **overrides) -> "Config":
        values = {}
        for f in fields(cls):
            raw = os.environ.get("BD_" + f.name.upper())
            if raw is None:
                continue
            if f.type in ("int", int):
                values[f.name] = int(raw)
            elif f.type in ("float", float):
                values[f.name] = float(raw)
            elif f.type in ("bool", bool):
                values[f.name] = raw.strip().lower() in ("1", "true", "yes", "on")
            elif f.type in ("str", str):
                values[f.name] = raw.strip().lower()
            elif f.name in ("other_font_patterns", "url_allowed_hosts"):
                values[f.name] = tuple(p.strip().lower() for p in raw.split(",") if p.strip())
        return replace(cls(**values), **overrides)


class BDError(Exception):
    """Request-level failure with a stable code. The message never contains document content."""

    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(code)
        self.code, self.message, self.status = code, message, status
