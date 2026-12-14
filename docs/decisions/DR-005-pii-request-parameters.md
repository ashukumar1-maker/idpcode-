# DR-005 PII request parameters: reading repeated, blank and `code` query parameters

## Question

How does `azure.functions.HttpRequest` expose repeated and blank query parameters and the platform `code` parameter, so that `pii.request.parse` (AD-23) can detect repeats and blanks and ignore `code`?

## Method

PII-M0-T10, executed 2026-12-11 in-process (`azure-functions` 1.26.0, Python 3.12.10): `spikes/s12_request_params.py`, `spikes/test_s12_request_params.py`, observations in `spikes/out/s12.json`. The `code` value is the literal `NOT-A-REAL-KEY`. Core Tools (`run_func.cmd`) was not used, and the Flex platform was not touched: local-host and platform behaviour is **unverified** and is to be checked at staging (plan Appendix A).

## Result

| Observation | Result |
| --- | --- |
| `req.url` | keeps the full query string as given |
| `urllib.parse.parse_qs(urlparse(req.url).query, keep_blank_values=True)` | keeps repeated names (`pii` gave `["a,b", "c"]`) and blank values (`pii_raw=` gave `[""]`) |
| `code` | present in the URL map, so the parser must ignore it explicitly |
| `req.params` | a name-to-one-value mapping supplied by the host (empty when not supplied); it cannot show repeats, so it is not usable for validation |

## Decision

The Azure adapter builds the query map with `parse_qs(urlparse(req.url).query, keep_blank_values=True)` and passes it to `handle_detect(..., query=...)`. `pii.request.parse` accepts a mapping of name to list of values, reads only `pii` and `pii_raw`, and ignores every other name (including `code`) without logging it. Re-check on Core Tools and at staging before relying on it in production.

## Affects

AD-23, FR-16; PII-M1-T23, T24; PII-M2-T17, T21.

## Status

Status: proposed
