"""detect(): the one detection path. Stateless: PDF bytes in, JSON-able dict out; nothing is written anywhere."""
from __future__ import annotations

import base64
import logging
import time
from typing import Iterator

import pypdfium2 as pdfium

from . import SCHEMA_VERSION, pii as pii_pkg, textlayer
from .config import BDError, Config
from .control_strip import find_control_strip
from .fusion import fuse
from .geometry import Frame, bbox_dict, bbox_of, polygon_px_to_pt
from .other_lines import find_other_lines
from .passes import clean_undecoded, ink_present, pass1_full, pass2_regions, pass_strips, pass_tiles
from .pii import PiiLimitExceeded, PiiRequest
from .render import render_page

log = logging.getLogger("barcode_detector")   # counts and timings only, never document content


def open_pdf(data: bytes, cfg: Config) -> pdfium.PdfDocument:
    if not data:
        raise BDError("empty_body", "The request body is empty.", 400)
    if len(data) > cfg.max_bytes:
        raise BDError("too_large", f"The file exceeds {cfg.max_bytes // (1024 * 1024)} MB.", 413)
    if not data.lstrip()[:1024].startswith(b"%PDF"):
        raise BDError("invalid_pdf", "The body is not a PDF.", 422)
    try:
        pdf = pdfium.PdfDocument(data)
        n = len(pdf)
    except Exception:  # pdfium raises for corrupt or encrypted files; never echo its text
        raise BDError("invalid_pdf", "The PDF is corrupt, encrypted or unsupported.", 422) from None
    if n == 0:
        raise BDError("invalid_pdf", "The PDF has no pages.", 422)
    if n > cfg.max_pages:
        pdf.close()
        raise BDError("too_many_pages", f"The PDF has more than {cfg.max_pages} pages.", 422)
    return pdf


def _detection(page_no: int, c: dict, frame: Frame, dpi: float) -> dict:
    poly_px = [[round(x, 1), round(y, 1)] for x, y in c["poly"]]
    poly_pt = polygon_px_to_pt(frame, c["poly"])
    text_b64 = None
    text = c["text"]
    if c["decoded"] and c.get("bytes") is not None:
        try:
            c["bytes"].decode("utf-8")
        except UnicodeDecodeError:
            text, text_b64 = None, base64.b64encode(c["bytes"]).decode("ascii")
    return {
        "page": page_no,
        "type": c["type"],
        "polygon_pt": poly_pt,
        "bbox_pt": bbox_dict(bbox_of(poly_pt)),
        "polygon_px": poly_px,
        "bbox_px": bbox_dict(bbox_of(poly_px)),
        "decoded": bool(c["decoded"]),
        "text": text if c["decoded"] else None,
        "text_b64": text_b64,
        "confidence": c["confidence"],
        "source": c["source"],
    }


def _pii_result(page: pdfium.PdfPage, frame: Frame, cfg: Config, page_no: int, pii: PiiRequest | None) -> dict:
    """The per-page PII object. Its own fault domain: any failure here marks only the PII status (OD-1) and drops the
    exception, whose text could hold document content."""
    if pii is None or not pii.active:
        return {"status": "not_requested"}
    try:
        layer = textlayer.select_text_layer(page, frame, cfg)
        if layer is None:
            return {"status": "not_available"}
        return {"status": "checked", "matches": pii_pkg.find_pii(layer, page_no, pii, cfg)}
    except PiiLimitExceeded:
        return {"status": "error", "error_code": "pii_limit_exceeded"}
    except Exception:
        return {"status": "error", "error_code": "pii_failed"}


def process_page(pdf: pdfium.PdfDocument, index: int, cfg: Config, pii: PiiRequest | None = None) -> dict:
    t0 = time.monotonic()
    page = pdf[index]
    try:
        gray, frame, dpi = render_page(page, cfg)
        px_per_pt = frame.raster_w / frame.width_pt
        cands = pass1_full(gray)
        if cfg.strips:
            cands += pass_strips(gray, cfg, px_per_pt)
        if cfg.blind_tiles:
            cands += pass_tiles(gray, cfg)
        cands = clean_undecoded(gray, cands, cfg, px_per_pt)
        cands += clean_undecoded(gray, pass2_regions(gray, [c["poly"] for c in cands], cfg, px_per_pt), cfg, px_per_pt)
        fused = [c for c in fuse(cands, cfg.fusion_iou) if ink_present(gray, *bbox_of(c["poly"]))]
        detections = [_detection(index + 1, c, frame, dpi) for c in fused]
        other_status, others = find_other_lines(page, frame, cfg)
        for o in others:
            poly = o["poly_pt"]
            bx = bbox_of([[x * frame.raster_w / frame.width_pt, y * frame.raster_h / frame.height_pt] for x, y in poly])
            if not ink_present(gray, *bx):      # invisible text layer: nothing to mark
                continue
            detections.append({
                "page": index + 1, "type": "other", "polygon_pt": poly, "bbox_pt": bbox_dict(bbox_of(poly)),
                "polygon_px": [[round(x * frame.raster_w / frame.width_pt, 1), round(y * frame.raster_h / frame.height_pt, 1)]
                               for x, y in poly],
                "bbox_px": None, "decoded": False, "text": None, "text_b64": None, "confidence": 0.5,
                "source": "textlayer"})
            detections[-1]["bbox_px"] = bbox_dict(bbox_of(detections[-1]["polygon_px"]))
        try:
            detections += find_control_strip(page, frame, gray, cfg, index + 1)
        except Exception:                       # own fault domain: never lose the barcodes; no exception text logged
            log.warning("control strip failed page=%s", index + 1)
        status, err = "ok", None
        out = {"page": index + 1, "status": status, "width_pt": round(frame.width_pt, 2),
               "height_pt": round(frame.height_pt, 2), "render_dpi": round(dpi, 2),
               "raster_px": [frame.raster_w, frame.raster_h], "other_lines": other_status,
               "pii": _pii_result(page, frame, cfg, index + 1, pii),
               "elapsed_s": round(time.monotonic() - t0, 3), "detections": detections}
        log.info("page done page=%s detections=%s seconds=%s", index + 1, len(detections), out["elapsed_s"],
                 extra={"page": index + 1, "count": len(detections), "seconds": out["elapsed_s"]})
        return out
    except Exception:   # one bad page must not fail the request; the exception text may hold content
        return {"page": index + 1, "status": "error", "error_code": "page_failed", "detections": [],
                "other_lines": "not_available", "elapsed_s": round(time.monotonic() - t0, 3)}
    finally:
        page.close()


def iter_pages(data: bytes, cfg: Config, pii: PiiRequest | None = None) -> Iterator[tuple[str, dict]]:
    """Yields ('meta', {...}) then ('page', {...}) per page. Raises BDError for request-level failures."""
    pdf = open_pdf(data, cfg)
    try:
        yield "meta", {"page_count": len(pdf)}
        for i in range(len(pdf)):
            yield "page", process_page(pdf, i, cfg, pii)
    finally:
        pdf.close()


def assemble(page_count: int, pages: list[dict], cfg: Config, elapsed: float, pii: PiiRequest | None = None) -> dict:
    done = {p["page"]: p for p in pages}
    full = [done.get(i, {"page": i, "status": "not_processed", "detections": [], "other_lines": "not_available"})
            for i in range(1, page_count + 1)]
    pii = pii or PiiRequest.OFF
    complete = all(p["status"] == "ok" and p.get("pii", {}).get("status") != "error" for p in full)
    return {"schema_version": SCHEMA_VERSION, "page_count": page_count,
            "complete": complete, "render_dpi": cfg.render_dpi,
            "elapsed_s": round(elapsed, 3),
            "pii": {"requested_types": list(pii.types), "raw_values": pii.raw,
                    "ruleset_version": pii_pkg.RULESET_VERSION},
            "pages": full}


def detect(data: bytes, cfg: Config | None = None, pii: PiiRequest | None = None) -> dict:
    """In-process detection (tests, benchmark). The HTTP adapters use isolation.detect_isolated."""
    cfg = cfg or Config.from_env()
    t0 = time.monotonic()
    count, pages = 0, []
    for kind, payload in iter_pages(data, cfg, pii):
        if kind == "meta":
            count = payload["page_count"]
        else:
            pages.append(payload)
            if time.monotonic() - t0 > cfg.deadline_s:
                break
    return assemble(count, pages, cfg, time.monotonic() - t0, pii)
