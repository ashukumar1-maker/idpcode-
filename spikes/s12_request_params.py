"""S5 (PII-M0-T10): how azure.functions.HttpRequest exposes repeated, blank and `code` query parameters (in-process).
Uses the literal NOT-A-REAL-KEY; no real key, no document."""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import azure.functions as func


def observe() -> dict:
    url = "/api/detect?pii=a,b&pii=c&pii_raw=&code=NOT-A-REAL-KEY&foo=1"
    req = func.HttpRequest(method="POST", url=url, body=b"", headers={},
                           params={"pii": "c", "pii_raw": "", "code": "NOT-A-REAL-KEY", "foo": "1"})   # as a host supplies it: one value per name
    qs = parse_qs(urlparse(req.url).query, keep_blank_values=True)
    return {
        "url_keeps_full_query": req.url == url,
        "params_keys": sorted(req.params),
        "params_pii": req.params.get("pii"),
        "params_collapses_repeats": req.params.get("pii") == "c",
        "parse_qs_pii": qs.get("pii"),
        "parse_qs_keeps_blank_pii_raw": qs.get("pii_raw") == [""],
        "code_present_in_url": "code" in qs,
        "empty_query_url_gives_empty_map": parse_qs(urlparse(func.HttpRequest("GET", "/api/detect", body=b"").url).query,
                                                    keep_blank_values=True) == {},
    }
