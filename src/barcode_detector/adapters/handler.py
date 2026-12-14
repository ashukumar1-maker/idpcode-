"""Transport-independent request handling, shared by the Azure Function and the local UI server (one path)."""
from __future__ import annotations

import base64
import json
import logging
import time
from dataclasses import dataclass, replace

from .. import output, overlay
from ..config import BDError, Config
from ..isolation import detect_isolated
from ..output import OutputOptionError, parse_output
from ..pii import PiiRequestError, parse
from ..sensitive import Sensitive
from . import fetch_url

log = logging.getLogger("barcode_detector")

_PII_NOT_ENABLED = "PII detection is not enabled on this deployment."
_MAX_JSON_BYTES = 8192      # a SAS URL is well under this; a bigger JSON body is refused unread


def error_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def _reveal(obj):
    """json.dumps hook: the one place a Sensitive value is turned back into text. Anything else is a bug and fails."""
    if isinstance(obj, Sensitive):
        return obj.reveal()
    raise TypeError("not serialisable")


def to_json(payload: dict) -> str:
    """The only serialiser for responses that can carry PII values."""
    return json.dumps(payload, default=_reveal)


def _pii_counts(result: dict) -> dict:
    counts: dict[str, int] = {}
    for page in result.get("pages", []):
        for m in page.get("pii", {}).get("matches", ()):
            counts[m["pii_type"]] = counts.get(m["pii_type"], 0) + 1
    return counts


def _url_from_body(body: bytes) -> str:
    """The URL from a JSON body of exactly {"url": "<string>"}. Anything else is invalid_url (nothing is echoed)."""
    bad = BDError("invalid_url", fetch_url.MESSAGES["invalid_url"], fetch_url.STATUS["invalid_url"])
    if not isinstance(body, (bytes, bytearray)) or not body or len(body) > _MAX_JSON_BYTES:
        raise bad
    try:
        data = json.loads(bytes(body).decode("utf-8"))
    except Exception:       # bad UTF-8, bad JSON, absurd nesting: all the same fixed error
        raise bad from None
    if type(data) is not dict or set(data) != {"url"} or not isinstance(data["url"], str) or not data["url"]:
        raise bad
    return data["url"]


@dataclass(frozen=True)
class ImageResponse:
    """A successful output=image result: the PNG plus the counts-only facts that go into response headers."""
    png: bytes
    page: int
    page_count: int
    detections: int


def _prepare(body: bytes, content_type: str | None, cfg: Config, query: dict | None, fetcher, image: bool):
    """Validate the request and run detection. Returns (result, data, options, cfg) or raises BDError.

    Validation order: media type, JSON/url shape, deployment switch, PII options, output options, fetch, then detection."""
    url = None
    if content_type and content_type.split(";", 1)[0].strip().lower() == "application/json":
        url = _url_from_body(body)
        if not cfg.enable_url_input:
            raise BDError("url_input_not_enabled", fetch_url.MESSAGES["url_input_not_enabled"],
                          fetch_url.STATUS["url_input_not_enabled"])
    elif content_type and not any(t in content_type.lower() for t in ("pdf", "octet-stream")):
        raise BDError("unsupported_media_type", "Send the PDF as the raw request body (application/pdf).", 415)
    try:
        pii = parse(query)
    except PiiRequestError as e:
        raise BDError(e.code, e.message, 400) from None
    if pii.active and not cfg.enable_pii:
        raise BDError("pii_not_enabled", _PII_NOT_ENABLED, 400)
    try:
        opts = parse_output(query)
    except OutputOptionError as e:      # before the fetch and before any PDF work
        raise BDError(e.code, e.message, 400) from None
    if url is not None:
        t0 = time.monotonic()
        data = (fetcher or fetch_url.fetch)(url, cfg)
        spent = time.monotonic() - t0
        log.info("url fetched input=url bytes=%s seconds=%s", len(data), round(spent, 2),
                 extra={"input": "url", "bytes": len(data), "seconds": round(spent, 2)})
        cfg = replace(cfg, deadline_s=max(0.1, cfg.deadline_s - spent))     # the fetch counts against the deadline
    else:
        data = body
    result = detect_isolated(data, cfg, pii if pii.active else None)
    counts = _pii_counts(result)
    mode = "image" if image else "json"
    log.info("request done input=%s bytes=%s pages=%s complete=%s seconds=%s%s output=%s%s",
             "url" if url is not None else "body", len(data), result["page_count"], result["complete"],
             result["elapsed_s"],
             " pii_counts=" + ",".join(f"{k}:{v}" for k, v in sorted(counts.items())) if pii.active else "", mode,
             " images=true" if opts.images else "",
             extra={"pages": result["page_count"], "complete": result["complete"], "seconds": result["elapsed_s"],
                    "pii_counts": counts, "pii_raw": pii.raw, "output": mode, "images": opts.images})
    return result, data, opts, cfg


def _failure(e: BDError) -> tuple[int, dict]:
    log.warning("request rejected code=%s status=%s", e.code, e.status, extra={"code": e.code})
    return e.status, error_body(e.code, e.message)


def _unexpected() -> tuple[int, dict]:
    log.error("request failed code=internal_error", extra={"code": "internal_error"})   # never surface exception text
    return 500, error_body("internal_error", "The document could not be processed.")


def _with_images(result: dict, data: bytes, cfg: Config, dpi: float) -> dict:
    """images=true: a copy of `result` where every page with status ok carries pages[i].image (plain PNG, base64).

    Pages are rendered one after the other in this process, after the detection worker has finished. A page whose
    render fails simply gets no image (nothing about the failure, which may contain document text, is kept or logged).
    The detection result itself is not modified. Logs carry counts only."""
    pages, done, failed = [], 0, 0
    for page in result["pages"]:
        if page.get("status") != "ok":
            pages.append(page)
            continue
        try:
            png, w_px, h_px, eff_dpi = overlay.render_plain(data, cfg, page["page"], dpi)
            pages.append({**page, "image": {"mime": "image/png", "dpi": eff_dpi, "width_px": w_px, "height_px": h_px,
                                            "data_b64": base64.b64encode(png).decode("ascii")}})
            done += 1
        except Exception:
            pages.append(page)
            failed += 1
    log.info("page images done count=%s omitted=%s", done, failed, extra={"images_done": done, "images_omitted": failed})
    return {**result, "pages": pages}


def handle_detect(body: bytes, content_type: str | None = None, cfg: Config | None = None,
                  query: dict | None = None, fetcher=None) -> tuple[int, dict]:
    """PDF bytes in -> (http status, JSON-able dict). Error messages never contain document content.

    Two inputs: the raw PDF body (unchanged), or `Content-Type: application/json` with {"url": "<blob SAS url>"} (FR-26),
    which is fetched once, in memory, then processed exactly like an upload. `fetcher(url, cfg) -> bytes` is injectable.
    Validation order: media type, JSON/url shape, deployment switch, PII options, output options, fetch, then detection.
    `query` maps parameter names to lists of values; only `pii`, `pii_raw`, `output`, `page`, `dpi` and `images` are read
    and nothing from it is logged. This function always returns the coordinates (JSON); the picture is
    `handle_detect_image`. With images=true each ok page also carries a plain page picture (pages[i].image)."""
    cfg = cfg or Config.from_env()
    try:
        result, data, opts, cfg = _prepare(body, content_type, cfg, query, fetcher, image=False)
        if opts.images:
            result = _with_images(result, data, cfg, opts.dpi)
        return 200, result
    except BDError as e:
        return _failure(e)
    except Exception:
        return _unexpected()


def handle_detect_image(body: bytes, content_type: str | None = None, cfg: Config | None = None,
                        query: dict | None = None, fetcher=None) -> tuple[int, "ImageResponse | dict"]:
    """Same inputs and validation as handle_detect, then the picture of one page: (200, ImageResponse) or
    (status, error dict). The page must exist (invalid_page, 400) and have status ok (page_not_available, 422); a drawing
    failure is render_failed (500) with a constant message. The picture is drawn in this process, after the detection
    worker has finished, from the already-validated PDF bytes."""
    cfg = cfg or Config.from_env()
    try:
        result, data, opts, cfg = _prepare(body, content_type, cfg, query, fetcher, image=True)
        if opts.page > result["page_count"]:
            raise BDError("invalid_page", output.MESSAGES["invalid_page"], 400)
        page = result["pages"][opts.page - 1]
        if page.get("status") != "ok":
            raise BDError("page_not_available", "That page was not processed or could not be read.", 422)
        try:
            png = overlay.render_overlay(data, cfg, result, opts.page, opts.dpi)
        except Exception:        # pdfium/cv2 text can hold document content; nothing is surfaced
            raise BDError("render_failed", "The page image could not be rendered.", 500) from None
        return 200, ImageResponse(png, opts.page, result["page_count"], len(page["detections"]))
    except BDError as e:
        return _failure(e)
    except Exception:
        return _unexpected()
