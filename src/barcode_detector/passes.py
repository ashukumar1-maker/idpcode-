"""Detection passes. Each returns raw candidates in BASE-RASTER PIXELS; fusion merges them.

Pass 1  full-page zxing-cpp decode (all formats, rotated, inverted, errors reported).
Pass 2  region pass: OpenCV finds candidate regions, a cheap structure test keeps the plausible ones, and those are
        upscaled and re-decoded. A region that still fails to decode is kept as decoded=False only if it looks like a
        real symbol, so undecodable-but-located codes are reported without flooding precision with text.
Tiles   optional blind tiling (BD_BLIND_TILES=1): thorough but slow, for hunting very small or faint codes.
clean_undecoded: zxing reports a damaged linear code as a zero-height scan line; expand it to a real box or drop it.
"""
from __future__ import annotations

import cv2
import numpy as np
import zxingcpp

from .config import Config
from .geometry import containment, iou

MIN_CONTRAST_STD = 85.0   # black/white symbols measure ~110-125; grey artwork and icons measure ~50-75

_NAME = {"QRCode": "qr", "MicroQRCode": "microqr", "RMQRCode": "rmqr"}


def _type_name(fmt) -> str:
    n = fmt.name
    return _NAME.get(n, n.lower())


def _poly_from_position(pos, sx=1.0, sy=1.0, ox=0.0, oy=0.0):
    pts = (pos.top_left, pos.top_right, pos.bottom_right, pos.bottom_left)
    return [(p.x / sx + ox, p.y / sy + oy) for p in pts]


def _read(img: np.ndarray, rotate: bool = True, invert: bool = True):
    return zxingcpp.read_barcodes(img, try_rotate=rotate, try_downscale=True, try_invert=invert, return_errors=True)


def _candidate(r, poly, source: str) -> dict:
    valid = bool(r.valid)
    return {
        "poly": poly,
        "type": _type_name(r.format),
        "decoded": valid,
        "text": r.text if valid else None,
        "bytes": bytes(r.bytes) if valid else None,
        "source": source,
        "score": 0.9 if valid else 0.6,
    }


def _bbox(poly):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def pass1_full(gray: np.ndarray) -> list[dict]:
    return [_candidate(r, _poly_from_position(r.position), "pass1") for r in _read(gray)]


# ---------------------------------------------------------------- strips (stacked symbols)

def pass_strips(gray: np.ndarray, cfg: Config, px_per_pt: float) -> list[dict]:
    """zxing-cpp's PDF417 detector fails when other dark structure shares the symbol's columns on the page
    (for example a QR code above it). Reading full-width horizontal strips avoids that."""
    h, _ = gray.shape
    sh = max(64, int(cfg.strip_height_pt * px_per_pt))
    step = max(1, sh // 2)
    fm = [zxingcpp.BarcodeFormat.PDF417, zxingcpp.BarcodeFormat.MicroPDF417]
    out: list[dict] = []
    starts = sorted({min(y, max(0, h - sh)) for y in range(0, max(1, h - sh) + step, step)})
    for y0 in starts:
        crop = gray[y0:y0 + sh]
        if crop.size == 0 or float(crop.std()) < 3.0:
            continue
        for r in zxingcpp.read_barcodes(crop, formats=fm, try_rotate=True, try_downscale=True, try_invert=True):
            out.append(_candidate(r, _poly_from_position(r.position, 1.0, 1.0, 0.0, float(y0)), "strips"))
    return out


# ---------------------------------------------------------------- optional blind tiling

def tile_boxes(h: int, w: int, size: int, overlap: float, limit: int):
    step = max(1, int(size * (1 - overlap)))
    ys = list(range(0, max(1, h - size) + step, step)) or [0]
    xs = list(range(0, max(1, w - size) + step, step)) or [0]
    boxes = sorted({(min(x, max(0, w - size)), min(y, max(0, h - size)),
                     min(w, min(x, max(0, w - size)) + size), min(h, min(y, max(0, h - size)) + size))
                    for y in ys for x in xs})
    if len(boxes) > limit:
        stride = len(boxes) / limit
        boxes = [boxes[int(i * stride)] for i in range(limit)]
    return boxes


def pass_tiles(gray: np.ndarray, cfg: Config) -> list[dict]:
    out: list[dict] = []
    h, w = gray.shape
    s = cfg.tile_upscale
    for (x0, y0, x1, y1) in tile_boxes(h, w, cfg.tile_size, cfg.tile_overlap, cfg.max_tiles):
        crop = gray[y0:y1, x0:x1]
        if crop.size == 0 or float(crop.std()) < 3.0:
            continue
        img = cv2.resize(crop, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        for r in _read(img):
            out.append(_candidate(r, _poly_from_position(r.position, s, s, x0, y0), "tiles"))
    return out


# ---------------------------------------------------------------- structure test

def _binarize(crop: np.ndarray) -> np.ndarray:
    _, b = cv2.threshold(crop, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return b


def looks_like_symbol(crop: np.ndarray, min_side_px: float) -> tuple[bool, float]:
    """Cheap structure test: linear = every row matches the middle row (text does not); matrix = square, dense
    transitions both ways and a solid finder edge."""
    h, w = crop.shape[:2]
    if min(h, w) < min_side_px or crop.std() < MIN_CONTRAST_STD:   # grey graphics and logos are not symbols
        return False, 0.0
    b = _binarize(crop)
    dark = float(b.mean())
    if not 0.2 <= dark <= 0.8:
        return False, 0.0
    aspect = max(h, w) / max(1, min(h, w))
    if aspect >= 1.8:
        if w < h:
            return False, 0.0
        lo, hi = int(h * 0.15), max(int(h * 0.15) + 3, int(h * 0.85))
        mid = b[h // 2] > 0
        rows = b[lo:hi:max(1, (hi - lo) // 20)] > 0
        if len(rows) < 3 or mid.sum() == 0:
            return False, 0.0
        jac = [float((r & mid).sum() / max(1, (r | mid).sum())) for r in rows]
        score = float(np.mean(jac))
        flips = float(np.abs(np.diff(b[h // 2].astype(np.int8))).sum())
        return (score >= 0.88 and flips >= 12), score
    if aspect > 1.5:
        return False, 0.0
    tx = float(np.abs(np.diff(b.astype(np.int8), axis=1)).sum(axis=1).mean())
    ty = float(np.abs(np.diff(b.astype(np.int8), axis=0)).sum(axis=0).mean())
    t = max(2, int(min(h, w) * 0.12))
    edges = [b[:, :t].mean(), b[-t:, :].mean(), b[:, -t:].mean(), b[:t, :].mean()]
    solid = sum(e > 0.75 for e in edges)
    ok = tx >= 4 and ty >= 4 and solid >= 1
    return ok, min(1.0, (tx + ty) / 40.0)


def _jaccard(a: np.ndarray, b: np.ndarray) -> float:
    u = (a | b).sum()
    return float((a & b).sum() / u) if u else 0.0


def refine_linear(gray: np.ndarray, x0: int, x1: int, y: int, max_grow: int = 800):
    """Grow a zero-height scan line up and down while rows keep matching it; returns (x0, y0, x1, y1) or None."""
    h, w = gray.shape
    x0, x1, y = max(0, x0), min(w, x1), min(max(y, 0), h - 1)
    if x1 - x0 < 8:
        return None
    band = gray[max(0, y - 2): y + 3, x0:x1]
    thr, _ = cv2.threshold(band, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    scan = gray[y, x0:x1] < thr
    if scan.sum() == 0:
        return None

    def grow(step):
        r, gaps, last = y, 0, y
        for _ in range(max_grow):
            n = r + step
            if n < 0 or n >= h:
                break
            if _jaccard(gray[n, x0:x1] < thr, scan) >= 0.85:
                last, gaps = n, 0
            else:
                gaps += 1
                if gaps > 2:
                    break
            r = n
        return last

    return x0, grow(-1), x1, grow(1) + 1


def ink_present(gray: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> bool:
    """Sanity guard: a mark must sit on real ink. Nothing may be reported over a blank (white) area."""
    h, w = gray.shape
    crop = gray[int(max(0, y0)):int(min(h, y1 + 1)), int(max(0, x0)):int(min(w, x1 + 1))]
    if crop.size == 0:
        return False
    return float((crop < 128).mean()) >= 0.04 and float(crop.std()) >= 25.0


def clean_undecoded(gray: np.ndarray, cands: list[dict], cfg: Config, px_per_pt: float) -> list[dict]:
    """Turn zxing's undecoded results into real boxes, or drop them when they are only text or noise."""
    out = []
    min_side = cfg.min_undecoded_pt * px_per_pt
    for c in cands:
        if c["decoded"] or c["source"] == "roi":
            out.append(c)
            continue
        if not cfg.emit_undecoded:
            continue
        x0, y0, x1, y1 = _bbox(c["poly"])
        if y1 - y0 < 3:   # zero-height scan line from a linear reader
            box = refine_linear(gray, int(x0), int(x1), int(round((y0 + y1) / 2)))
            if box is None:
                continue
            x0, y0, x1, y1 = box
        crop = gray[int(max(0, y0)):int(y1), int(max(0, x0)):int(x1)]
        ok, structure = looks_like_symbol(crop, min_side) if crop.size else (False, 0.0)
        if not ok:
            continue
        out.append({**c, "poly": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "score": 0.4 + 0.2 * min(1.0, structure)})
    return out


# ---------------------------------------------------------------- pass 2: region localisation

def _scaled(gray: np.ndarray, max_px: int):
    s = 1.0 if gray.size <= max_px else (max_px / gray.size) ** 0.5
    g = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else gray
    return g, s


def _detector_regions(gray: np.ndarray):
    g, s = _scaled(gray, 9_000_000)
    boxes = []
    for make in (lambda: cv2.barcode.BarcodeDetector(), lambda: cv2.QRCodeDetector()):
        try:
            res = make().detectMulti(g)
            if res[0] and res[1] is not None:
                for q in np.asarray(res[1]).reshape(-1, 4, 2):
                    boxes.append((float(q[:, 0].min() / s), float(q[:, 1].min() / s),
                                  float(q[:, 0].max() / s), float(q[:, 1].max() / s)))
        except Exception:   # a localiser failing must never fail the page
            continue
    return boxes


def _gradient_regions(gray: np.ndarray):
    """Horizontal bar-like regions (linear symbols) by gradient coherence."""
    g, s = _scaled(gray, 12_000_000)
    gx = cv2.convertScaleAbs(cv2.Scharr(g, cv2.CV_32F, 1, 0))
    gy = cv2.convertScaleAbs(cv2.Scharr(g, cv2.CV_32F, 0, 1))
    d = cv2.blur(cv2.subtract(gx, gy), (9, 9))
    _, t = cv2.threshold(d, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = cv2.morphologyEx(t, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (21, 7)))
    t = cv2.dilate(cv2.erode(t, None, iterations=3), None, iterations=3)
    cnts, _ = cv2.findContours(t, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return [(x / s, y / s, (x + w) / s, (y + h) / s) for x, y, w, h in map(cv2.boundingRect, cnts) if w * h >= 400]


def _matrix_regions(gray: np.ndarray, px_per_pt: float):
    """Compact dark blobs (2D symbols fuse into a solid block when closed)."""
    g, s = _scaled(gray, 12_000_000)
    b = (_binarize(g) * 255).astype(np.uint8)
    k = max(3, int(round(1.6 * px_per_pt * s)))
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    cnts, _ = cv2.findContours(b, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    lo, hi = 5 * px_per_pt * s, 260 * px_per_pt * s
    out = []
    for x, y, w, h in map(cv2.boundingRect, cnts):
        if lo <= w <= hi and lo <= h <= hi and 0.55 <= w / h <= 1.8:
            out.append((x / s, y / s, (x + w) / s, (y + h) / s))
    return out


def tighten_box(gray: np.ndarray, box, pad_frac: float = 0.6):
    """Snap a rough region to the real symbol: grow the window, join the bars/modules that overlap the region into
    one blob, and return the tight extent of the ink in that blob (or None)."""
    h, w = gray.shape
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    px, py = max(10.0, pad_frac * bw), max(10.0, pad_frac * bh)
    wx0, wy0, wx1, wy1 = int(max(0, x0 - px)), int(max(0, y0 - py)), int(min(w, x1 + px)), int(min(h, y1 + py))
    win = gray[wy0:wy1, wx0:wx1]
    if win.size == 0:
        return None
    ink = (_binarize(win) * 255).astype(np.uint8)
    k = max(3, int(round(min(bw, bh) * 0.08)))
    if bw >= 1.8 * bh:      # linear symbol: bridge the gaps between bar groups horizontally, not vertically
        kernel = np.ones((max(3, k // 2), max(k, int(bw * 0.05))), np.uint8)
    else:
        kernel = np.ones((k, k), np.uint8)
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, kernel)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(closed)
    rx0, ry0, rx1, ry1 = int(x0 - wx0), int(y0 - wy0), int(x1 - wx0), int(y1 - wy0)
    region = labels[max(0, ry0):max(0, ry1), max(0, rx0):max(0, rx1)]
    if region.size == 0:
        return None
    counts = np.bincount(region.ravel(), minlength=n)
    counts[0] = 0                                  # background
    best = int(counts.argmax())
    if counts[best] == 0:
        return None
    ys, xs = np.nonzero((labels == best) & (ink > 0))
    if xs.size == 0:
        return None
    return (wx0 + int(xs.min()), wy0 + int(ys.min()), wx0 + int(xs.max()) + 1, wy0 + int(ys.max()) + 1)


def _covered(box, known, thr=0.5) -> bool:
    return any(iou(box, k) > 0.3 or containment(box, k) > thr for k in known)


def pass2_regions(gray: np.ndarray, known_polys: list, cfg: Config, px_per_pt: float) -> list[dict]:
    h, w = gray.shape
    known = [_bbox(p) for p in known_polys]
    min_side = cfg.min_undecoded_pt * px_per_pt
    detected = [(b, True) for b in _detector_regions(gray)]
    guessed = [(b, False) for b in _gradient_regions(gray) + _matrix_regions(gray, px_per_pt)]
    scored = []
    for box, from_detector in detected + guessed:
        if _covered(box, known):
            continue
        x0, y0, x1, y1 = box
        inner = gray[int(max(0, y0)):int(y1), int(max(0, x0)):int(x1)]
        if inner.size == 0:
            continue
        ok, structure = looks_like_symbol(inner, min_side)
        if ok or from_detector:
            scored.append((structure + (1.0 if from_detector else 0.0), box, ok))
    scored.sort(key=lambda t: -t[0])
    out: list[dict] = []
    seen: list = []
    for _, box, ok in scored[: cfg.max_rois]:
        if _covered(box, seen, 0.8):
            continue
        seen.append(box)
        x0, y0, x1, y1 = box
        pad = max(8.0, 0.15 * max(x1 - x0, y1 - y0))
        cx0, cy0, cx1, cy1 = int(max(0, x0 - pad)), int(max(0, y0 - pad)), int(min(w, x1 + pad)), int(min(h, y1 + pad))
        crop = gray[cy0:cy1, cx0:cx1]
        scale = float(np.clip(160.0 / max(1.0, min(crop.shape)), 1.0, 4.0))
        img = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale > 1 else crop
        decoded_any = False
        for r in _read(img):
            out.append(_candidate(r, _poly_from_position(r.position, scale, scale, cx0, cy0), "pass2"))
            decoded_any = decoded_any or bool(r.valid)
        if not decoded_any and ok and cfg.emit_undecoded:
            tb = tighten_box(gray, box)
            if tb is None:
                continue
            tx0, ty0, tx1, ty1 = tb
            tight_ok, _ = looks_like_symbol(gray[ty0:ty1, tx0:tx1], min_side)
            if not tight_ok:                       # the snapped box must still look like a symbol
                continue
            out.append({"poly": [(tx0, ty0), (tx1, ty0), (tx1, ty1), (tx0, ty1)], "type": "unknown", "decoded": False,
                        "text": None, "bytes": None, "source": "roi", "score": 0.35})
    return out
