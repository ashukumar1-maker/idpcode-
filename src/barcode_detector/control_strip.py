"""Print/mail control strips (e.g. '0000001 FIS33339 C 2 ... N Z 18 26/06/18 ... Page 1 of 2 ... 06272 MA MA 78611
16910000020007861101' plus a wrapped sub-code such as '0474'), boxed pixel-tight on the rendered page.

Ported from the standalone "Commercial-Safe, Non-LLM Batch PDF Control-Strip Redactor": the same signatures, thresholds
and 0-pad ink box builder, but on this pipeline's pdfium text layer and grayscale render (no pdfplumber / pypdf / Pillow).

  A. Digital page: words from the text layer -> a row spanning >= 65% of the page width that matches >= 3 strip
     signatures (and none of the exclusions) -> the ink tokens on that row (and the sub-code under its left end).
  B. Scanned page (or no digital match, when control_strip_cv_fallback is on): the same strip found from ink geometry
     alone (OpenCV connected components; no OCR).

Only boxes leave this module: the recognised text is never returned or logged.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np
import pypdfium2 as pdfium

from .config import Config
from .geometry import Frame, bbox_dict, user_to_frame

STRIP_PATTERNS = {
    "prefix_7digit": re.compile(r"\b\d{7}\b"),
    "job_code": re.compile(r"\b[A-Z]{2,4}\d{4,6}\b"),
    "iso_date": re.compile(r"\b\d{2}/\d{2}/\d{2}\b"),
    "page_counter": re.compile(r"\bPage\s+\d+\s+of\s+\d+\b", re.IGNORECASE),
    "facility_batch": re.compile(r"\b\d{5}\s+[A-Z]{2}\s+[A-Z]{2}\s+\d{5}\b"),
    "tracking_id": re.compile(r"\b\d{16,24}\b"),
}

EXCLUSION_PATTERNS = [
    re.compile(r"statement\s+date\s*:", re.IGNORECASE),
    re.compile(r"facsimile", re.IGNORECASE),
    re.compile(r"not\s+an\s+original", re.IGNORECASE),
]

_MAX_LINE_CHARS = 2000      # rows longer than this are never regex-matched (bounds the work per row)


@dataclass
class WordBox:
    text: str
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2.0

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2.0

    @property
    def height(self) -> float:
        return self.y2 - self.y1


# ------------------------------------------------------------------------------------------------ ink tokens / boxes
def _extract_tight_ink_tokens(gray: np.ndarray, core_thresh: int = 180,
                              fringe_thresh: int = 225) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Word-level ink components with horizontal-only dilation (0.42% of page width): bridges kerning inside a word
    but never merges adjacent lines."""
    h, w = gray.shape[:2]
    ink_core = (gray < core_thresh).astype(np.uint8)
    ink_full = (gray < fringe_thresh).astype(np.uint8)
    k_word = max(2, int(round(w * 0.0042)))
    merged = cv2.dilate(ink_core, np.ones((1, k_word), np.uint8), iterations=1)
    n_tok, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    tokens: list[dict[str, Any]] = []
    for i in range(1, n_tok):
        x, y, tw, th, area = stats[i]
        if area < 5:
            continue
        patch = ink_core[y:y + th, x:x + tw]
        ys, xs = np.where(patch > 0)
        if len(ys) == 0:
            continue
        ix1, iy1 = int(x) + int(xs.min()), int(y) + int(ys.min())
        ix2, iy2 = int(x) + int(xs.max()), int(y) + int(ys.max())
        tokens.append({"x1": ix1, "y1": iy1, "x2": ix2, "y2": iy2, "cx": (ix1 + ix2) / 2.0, "cy": (iy1 + iy2) / 2.0,
                       "w": ix2 - ix1 + 1, "h": iy2 - iy1 + 1})
    return ink_full, tokens


def _build_pixel_tight_boxes(main_tokens: list[dict], sub_tokens: list[dict], other_tokens: list[dict],
                             ink_full: np.ndarray, box_style: str = "fields") -> list[dict[str, Any]]:
    """Snap each target box to its ink plus a 1 px anti-aliased fringe (no padding), peel off an oversized leading 'X'
    marker, clamp against all non-target ink and guarantee the boxes do not overlap."""
    h, w = ink_full.shape[:2]
    main_tokens = sorted(main_tokens, key=lambda t: t["x1"])

    x_marker_tokens: list[dict] = []
    if len(main_tokens) >= 2:
        rest_med_h = float(np.median([t["h"] for t in main_tokens[1:]]))
        rest_med_y1 = float(np.median([t["y1"] for t in main_tokens[1:]]))
        first = main_tokens[0]
        if first["w"] < w * 0.03 and (first["h"] > rest_med_h * 1.20
                                      or first["y1"] < rest_med_y1 - max(2, rest_med_h * 0.22)):
            x_marker_tokens = [first]
            main_tokens = main_tokens[1:]

    def snap_to_fringe(t: dict) -> tuple[int, int, int, int]:
        sx1, sy1 = max(0, t["x1"] - 1), max(0, t["y1"] - 1)
        sx2, sy2 = min(w - 1, t["x2"] + 1), min(h - 1, t["y2"] + 1)
        ys, xs = np.where(ink_full[sy1:sy2 + 1, sx1:sx2 + 1] > 0)
        if len(ys) > 0:
            return sx1 + int(xs.min()), sy1 + int(ys.min()), sx1 + int(xs.max()), sy1 + int(ys.max())
        return t["x1"], t["y1"], t["x2"], t["y2"]

    def clamp_against(bx1, by1, bx2, by2, ref_x1, ref_y1, ref_x2, ref_y2, avoid_list) -> list[int]:
        bx1, by1 = max(0, bx1), max(0, by1)
        bx2, by2 = min(w - 1, bx2), min(h - 1, by2)
        for o in avoid_list:
            if bx1 <= o["x2"] and bx2 >= o["x1"]:
                if o["y1"] >= ref_y2:
                    by2 = min(by2, o["y1"] - 1)
                elif o["y2"] <= ref_y1:
                    by1 = max(by1, o["y2"] + 1)
            if by1 <= o["y2"] and by2 >= o["y1"]:
                if o["x1"] >= ref_x2:
                    bx2 = min(bx2, o["x1"] - 1)
                elif o["x2"] <= ref_x1:
                    bx1 = max(bx1, o["x2"] + 1)
        return [int(bx1), int(by1), int(bx2), int(by2)]

    raw_boxes: list[dict[str, Any]] = []
    if x_marker_tokens:
        xm = x_marker_tokens[0]
        raw_boxes.append({"label": "left_x_marker", "box_xyxy": clamp_against(
            *snap_to_fringe(xm), xm["x1"], xm["y1"], xm["x2"], xm["y2"], other_tokens + main_tokens + sub_tokens)})
    if main_tokens:
        if box_style == "strip":
            snapped = [snap_to_fringe(t) for t in main_tokens]
            mx1, my1 = min(s[0] for s in snapped), min(s[1] for s in snapped)
            mx2, my2 = max(s[2] for s in snapped), max(s[3] for s in snapped)
            raw_boxes.append({"label": "main_control_strip", "box_xyxy": clamp_against(
                mx1, my1, mx2, my2, mx1, my1, mx2, my2, other_tokens + x_marker_tokens + sub_tokens)})
        else:
            for t in main_tokens:
                raw_boxes.append({"label": "main_control_strip_token", "box_xyxy": clamp_against(
                    *snap_to_fringe(t), t["x1"], t["y1"], t["x2"], t["y2"], other_tokens + x_marker_tokens + sub_tokens)})
    if sub_tokens:
        snapped_sub = [snap_to_fringe(t) for t in sub_tokens]
        sx1, sy1 = min(s[0] for s in snapped_sub), min(s[1] for s in snapped_sub)
        sx2, sy2 = max(s[2] for s in snapped_sub), max(s[3] for s in snapped_sub)
        raw_boxes.append({"label": "left_sub_code", "box_xyxy": clamp_against(
            sx1, sy1, sx2, sy2, sx1, sy1, sx2, sy2, other_tokens + main_tokens + x_marker_tokens)})

    for i in range(len(raw_boxes)):                       # pairwise hard non-overlap
        for j in range(i + 1, len(raw_boxes)):
            a, b = raw_boxes[i]["box_xyxy"], raw_boxes[j]["box_xyxy"]
            if a[0] <= b[2] and a[2] >= b[0] and a[1] <= b[3] and a[3] >= b[1]:
                ox = min(a[2], b[2]) - max(a[0], b[0])
                oy = min(a[3], b[3]) - max(a[1], b[1])
                if oy <= ox:
                    if a[1] < b[1]:
                        mid = (a[3] + b[1]) // 2
                        a[3], b[1] = mid, mid + 1
                    else:
                        mid = (b[3] + a[1]) // 2
                        b[3], a[1] = mid, mid + 1
                else:
                    if a[0] < b[0]:
                        mid = (a[2] + b[0]) // 2
                        a[2], b[0] = mid, mid + 1
                    else:
                        mid = (b[2] + a[0]) // 2
                        b[2], a[0] = mid, mid + 1
    return [b for b in raw_boxes if b["box_xyxy"][2] >= b["box_xyxy"][0] and b["box_xyxy"][3] >= b["box_xyxy"][1]]


# ------------------------------------------------------------------------------------------------ A. digital page
def page_words(page: pdfium.PdfPage, frame: Frame, x_tolerance: float = 2.0) -> list[WordBox]:
    """Words of the text layer in visible-frame points (top-left origin), split on whitespace, line breaks and
    horizontal gaps wider than x_tolerance (like pdfplumber's extract_words)."""
    tp = page.get_textpage()
    n = tp.count_chars()
    if n <= 0:
        return []
    text = tp.get_text_range(0, n)
    words: list[WordBox] = []
    cur_t, cur_b = "", None

    def flush():
        nonlocal cur_t, cur_b
        if cur_t.strip() and cur_b is not None:
            words.append(WordBox(cur_t.strip(), *cur_b))
        cur_t, cur_b = "", None

    for i in range(n):
        ch = text[i] if i < len(text) else ""
        if not ch.strip():
            flush()
            continue
        l, b, r, t = tp.get_charbox(i, loose=True)
        (ax, ay), (bx, by) = user_to_frame(page, frame, l, t), user_to_frame(page, frame, r, b)
        box = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        if cur_b is not None:
            same_row = abs((box[1] + box[3]) / 2 - (cur_b[1] + cur_b[3]) / 2) <= 0.5 * max(1e-6, box[3] - box[1])
            if not same_row or box[0] - cur_b[2] > x_tolerance or box[0] < cur_b[0] - x_tolerance:
                flush()
        if cur_b is None:
            cur_b = box
        else:
            cur_b = (min(cur_b[0], box[0]), min(cur_b[1], box[1]), max(cur_b[2], box[2]), max(cur_b[3], box[3]))
        cur_t += ch
    flush()
    return words


def verify_strip_from_pdf_words(words: list[WordBox], page_w: float, page_h: float) -> dict[str, Any]:
    if not words:
        return {"strip_found": False}
    sorted_words = sorted(words, key=lambda t: (t.cy, t.x1))
    baselines: list[list[WordBox]] = []
    y_tol = max(2.0, page_w * 0.0055)
    for tok in sorted_words:
        for line in baselines:
            if abs(tok.cy - sum(t.cy for t in line) / len(line)) <= y_tol:
                line.append(tok)
                break
        else:
            baselines.append([tok])

    best_line, best_score = None, 0
    for line in baselines:
        line.sort(key=lambda t: t.x1)
        line_text = " ".join(t.text for t in line)
        if len(line_text) > _MAX_LINE_CHARS or any(p.search(line_text) for p in EXCLUSION_PATTERNS):
            continue
        if (line[-1].x2 - line[0].x1) / page_w < 0.65:
            continue
        matched = [name for name, pat in STRIP_PATTERNS.items() if pat.search(line_text)]
        if len(matched) >= 3 and len(matched) > best_score:
            best_score, best_line = len(matched), (line, matched)
    if not best_line:
        return {"strip_found": False}

    main_words, matched_rules = best_line
    med_h = float(np.median([t.height for t in main_words]))
    sub_words: list[WordBox] = []
    for line in baselines:
        if line is main_words or len(line) > 2:
            continue
        line.sort(key=lambda t: t.x1)
        if not re.fullmatch(r"\d{3,5}", " ".join(t.text for t in line).strip()):
            continue
        ly1 = min(t.y1 for t in line)
        lx1, lx2 = line[0].x1, line[-1].x2
        for anchor in main_words[:2]:
            if (-2.0 <= ly1 - anchor.y2 <= med_h * 2.5 and abs(lx1 - anchor.x1) <= page_w * 0.035
                    and lx2 <= anchor.x2 + page_w * 0.035):
                sub_words = list(line)
                break
        if sub_words:
            break
    return {
        "strip_found": True,
        "matched_rules": matched_rules,
        "main_cy_pt": float(np.median([t.cy for t in main_words])),
        "main_x2_pt": main_words[-1].x2,
        "sub_cy_pt": float(np.median([t.cy for t in sub_words])) if sub_words else None,
        "sub_x1_pt": sub_words[0].x1 if sub_words else None,
        "sub_x2_pt": sub_words[-1].x2 if sub_words else None,
    }


def build_ink_boxes_from_verified_pdf_band(gray: np.ndarray, det: dict[str, Any], page_w_pt: float, page_h_pt: float,
                                           box_style: str = "fields") -> list[dict[str, Any]]:
    h, w = gray.shape[:2]
    sx, sy = w / page_w_pt, h / page_h_pt
    ink_full, all_tokens = _extract_tight_ink_tokens(gray)
    main_cy_px, main_x2_px = det["main_cy_pt"] * sy, det["main_x2_pt"] * sx
    tol_y, tol_x = max(3.0, w * 0.0065), max(4.0, w * 0.015)
    main_tokens = [t for t in all_tokens if abs(t["cy"] - main_cy_px) <= tol_y and t["x1"] <= main_x2_px + tol_x
                   and t["h"] <= w * 0.022]
    if not main_tokens:
        return []
    main_ids = {id(t) for t in main_tokens}
    sub_tokens: list[dict] = []
    if det.get("sub_cy_pt") is not None:
        sub_cy_px, sub_x1_px, sub_x2_px = det["sub_cy_pt"] * sy, det["sub_x1_pt"] * sx, det["sub_x2_pt"] * sx
        sub_tokens = [t for t in all_tokens if id(t) not in main_ids and abs(t["cy"] - sub_cy_px) <= tol_y
                      and t["x2"] >= sub_x1_px - tol_x and t["x1"] <= sub_x2_px + tol_x and t["h"] <= w * 0.022]
    target_ids = main_ids | {id(t) for t in sub_tokens}
    other_tokens = [t for t in all_tokens if id(t) not in target_ids]
    return _build_pixel_tight_boxes(main_tokens, sub_tokens, other_tokens, ink_full, box_style=box_style)


# ------------------------------------------------------------------------------------------------ B. scanned page
def detect_from_image_cv(gray: np.ndarray, box_style: str = "fields") -> list[dict[str, Any]]:
    h, w = gray.shape[:2]
    ink_full, all_tokens = _extract_tight_ink_tokens(gray)
    min_h, max_h = max(3, int(round(w * 0.004))), max(10, int(round(w * 0.022)))
    small_tokens = sorted((t for t in all_tokens if min_h <= t["h"] <= max_h and t["w"] < w * 0.35),
                          key=lambda t: t["cy"])
    baselines: list[list[dict]] = []
    y_tol = max(2.5, w * 0.0055)
    for tok in small_tokens:
        for line in baselines:
            if abs(tok["cy"] - float(np.mean([t["cy"] for t in line]))) <= y_tol:
                line.append(tok)
                break
        else:
            baselines.append([tok])

    candidates = []
    for line in baselines:
        line.sort(key=lambda t: t["x1"])
        if len(line) < 6:
            continue
        x1, x2 = line[0]["x1"], line[-1]["x2"]
        span_ratio = (x2 - x1) / w
        gaps = [line[i + 1]["x1"] - line[i]["x2"] for i in range(len(line) - 1)]
        large_gaps = [g for g in gaps if g > w * 0.04]
        fill_ratio = sum(t["w"] for t in line) / max(1, (x2 - x1))
        med_h = float(np.median([t["h"] for t in line]))
        if not (span_ratio >= 0.75 and (x1 / w) <= 0.055 and len(large_gaps) >= 3 and fill_ratio < 0.60
                and med_h <= w * 0.0108):
            continue
        rt = line[-1]
        if rt["w"] / w < 0.095 or rt["w"] / max(1.0, med_h) < 9.5:
            continue
        candidates.append({"line": line, "med_h": med_h, "span_ratio": span_ratio, "tracking_w": rt["w"] / w})
    if not candidates:
        return []

    best = max(candidates, key=lambda c: (c["tracking_w"], c["span_ratio"]))
    main_tokens = list(best["line"])
    sub_tokens: list[dict] = []
    for line in baselines:
        if line is best["line"] or len(line) > 2:
            continue
        ly1 = min(t["y1"] for t in line)
        lx1, lx2 = min(t["x1"] for t in line), max(t["x2"] for t in line)
        for anchor in main_tokens[:2]:
            if (0 <= ly1 - anchor["y2"] <= best["med_h"] * 2.0 and abs(lx1 - anchor["x1"]) <= w * 0.03
                    and lx2 <= anchor["x2"] + w * 0.03):
                sub_tokens = list(line)
                break
        if sub_tokens:
            break
    target_ids = {id(t) for t in main_tokens} | {id(t) for t in sub_tokens}
    other_tokens = [t for t in all_tokens if id(t) not in target_ids]
    return _build_pixel_tight_boxes(main_tokens, sub_tokens, other_tokens, ink_full, box_style=box_style)


# ------------------------------------------------------------------------------------------------ pipeline entry
def find_control_strip(page: pdfium.PdfPage, frame: Frame, gray: np.ndarray, cfg: Config,
                       page_no: int) -> list[dict[str, Any]]:
    """Detections (schema 'detection' objects, type 'other', source 'control_strip', no text) for the strip on
    this page. Digital verification first; the image-only detector on pages without words, or on any page when
    control_strip_cv_fallback is on."""
    if not cfg.control_strip:
        return []
    style = cfg.control_strip_box_style if cfg.control_strip_box_style in ("fields", "strip") else "fields"
    words = page_words(page, frame)
    boxes: list[dict] = []
    if words:
        det = verify_strip_from_pdf_words(words, frame.width_pt, frame.height_pt)
        if det["strip_found"]:
            boxes = build_ink_boxes_from_verified_pdf_band(gray, det, frame.width_pt, frame.height_pt, style)
    if not boxes and (not words or cfg.control_strip_cv_fallback):
        boxes = detect_from_image_cv(gray, style)
    out = []
    for b in boxes:
        x1, y1, x2, y2 = b["box_xyxy"]
        poly_px = [[float(x1), float(y1)], [float(x2 + 1), float(y1)], [float(x2 + 1), float(y2 + 1)],
                   [float(x1), float(y2 + 1)]]
        poly_pt = [[round(x * frame.sx, 2), round(y * frame.sy, 2)] for x, y in poly_px]
        out.append({"page": page_no, "type": "other", "polygon_pt": poly_pt,
                    "bbox_pt": bbox_dict((poly_pt[0][0], poly_pt[0][1], poly_pt[2][0], poly_pt[2][1])),
                    "polygon_px": poly_px, "bbox_px": bbox_dict((x1, y1, x2 + 1, y2 + 1)),
                    "decoded": False, "text": None, "text_b64": None, "confidence": 0.9, "source": "control_strip"})
    return out
