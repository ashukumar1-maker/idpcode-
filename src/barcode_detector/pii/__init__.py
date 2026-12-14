"""PII detection on the PDF text layer: rule-based, stdlib only, nothing stored.

Public API: find_pii, list_types, LIMITATIONS, RULESET_VERSION, PiiRequest.
"""
from __future__ import annotations

from ..sensitive import Sensitive
from .engine import scan_line
from .errors import PiiLimitExceeded
from .locate import locate
from .masking import mask
from .registry import RULES, RULESET_VERSION
from .request import PiiRequest, PiiRequestError, parse

__all__ = ("find_pii", "list_types", "LIMITATIONS", "RULESET_VERSION", "PiiRequest", "PiiRequestError", "PiiLimitExceeded",
           "parse")

LIMITATIONS = ("Detection is rule-based on the PDF text layer. It can miss PII, especially names and addresses, and "
               "can flag non-PII. It is not a guarantee that a document is PII-free.")


def list_types() -> tuple[dict, ...]:
    return tuple({"id": r.id, "label": r.label, "locale": r.locale, "recall": r.recall,
                  "requires_keyword": r.requires_keyword} for r in RULES)


def find_pii(layer, page_no: int, request: PiiRequest, cfg) -> list[dict]:
    """Matches on one page, ordered by (bbox y, bbox x, type, start index). Values are masked here; the raw string is
    kept only when the request asks for it. Raises PiiLimitExceeded (no partial result) on a line or match cap."""
    rules = [r for r in RULES if r.id in request.types]
    found = []
    for line_start, line_end in layer.lines:
        if line_end - line_start > cfg.pii_max_line_chars:
            raise PiiLimitExceeded()
        line = layer.text[line_start:line_end]
        for cand in scan_line(line, rules):
            where = locate(layer, line_start, cand)
            if where is None:
                continue
            polygon, bbox = where
            match = {"page": page_no, "pii_type": cand.pii_type, "polygon_pt": polygon, "bbox_pt": bbox,
                     "confidence": cand.confidence, "evidence": list(cand.evidence),
                     "value_masked": Sensitive(mask(cand.raw)), "source": "textlayer"}
            if request.raw:
                match["value"] = Sensitive(cand.raw)
            found.append(((bbox["y"], bbox["x"], cand.pii_type, line_start + cand.start), match))
            if len(found) > cfg.pii_max_matches_per_page:
                raise PiiLimitExceeded()
    found.sort(key=lambda item: item[0])
    return [m for _, m in found]
