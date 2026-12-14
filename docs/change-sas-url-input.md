---
title: "Change: accept a Blob SAS URL as input to POST /api/detect (requirements + architecture + plan, combined)"
status: "APPROVED - 2026-12-14"
created: 2026-12-14
amends: "docs/prd-barcode-detector.md FR-10 (no external calls), FR-12 (nothing stored), FR-8 (contract); docs/architecture-barcode-detector.md AD-12 (no network in the core), AD-16 (auth)"
---

> **Approval record.**
>
> | Field | Value |
> |---|---|
> | Approver | The requesting owner (session user, hrushikesh.pradhan), in the Copilot chat session |
> | Decision | Approved as written |
> | Date | 2026-12-14 |
> | SHA-256 of revision reviewed | f999f1d246ea56072855de0aa691bb4f62f63147703022d85370bc2ccb55a3ee (before this record was filled) |

## Why

Callers hold documents in Azure Blob Storage. Today they must download the PDF and upload the bytes. They want to send a
read-only SAS URL instead (Postman, and the QA page).

## Requirement changes

- **FR-26 (new). SAS URL input.** `POST /api/detect` accepts either (a) the raw PDF body (unchanged), or (b)
  `Content-Type: application/json` with body `{"url": "<https blob SAS url>"}`. In case (b) the service fetches the PDF
  once, in memory, and processes it exactly as if it had been uploaded. `pii` and `pii_raw` query options work with both.
- **FR-10 amended.** "No external calls" now means: detection (the core and the spawned worker) never uses the network.
  The only permitted outbound call is the single, allow-listed HTTPS GET of the caller's SAS URL, made by the HTTP adapter
  before detection starts, only when `BD_ENABLE_URL_INPUT=1`.
- **FR-12 unchanged.** The fetched bytes live in memory only. Nothing is written to disk. The URL and its token are never
  stored or logged.
- **Default off.** `BD_ENABLE_URL_INPUT` is unset by default (JSON/URL input returns 400 `url_input_not_enabled`). Set to `1`
  on the QA app only, until Security signs off (OQ-21).

## Safeguards (SSRF and secret handling)

1. **Scheme and host:** `https` only, port 443 only, no user-info in the URL. Host must match an allow-list, default
   `*.blob.core.windows.net` (override with `BD_URL_ALLOWED_HOSTS`, comma list of exact hosts or `*.suffix`). Anything else
   returns 400 `url_host_not_allowed`.
2. **Resolved address check:** every address the host resolves to must be public (not loopback, private, link-local,
   multicast, reserved or the metadata range 169.254.0.0/16). Otherwise 400 `url_host_not_allowed`.
3. **No redirects followed.** A 3xx from storage is treated as a fetch failure.
4. **Size and time:** abort when `Content-Length` or bytes read exceed `BD_MAX_BYTES` (25 MB) -> 413 `too_large`; connect and read
   timeouts of 30 s in total, counted against the request deadline -> 504 `fetch_timeout`.
5. **Validation:** the fetched bytes go through the same checks as an uploaded PDF (magic bytes, page cap, etc.).
6. **Secrecy:** the URL, its query string (the SAS token), host and blob name are never logged, echoed in errors, put in
   telemetry or returned in the response. Error codes are fixed: `invalid_url`, `url_host_not_allowed`, `fetch_failed`
   (including 401/403/404 from storage, with no detail), `fetch_timeout`, `too_large`, `url_input_not_enabled`. Logs carry only
   `input=url|body`, byte count and seconds.
7. **Auth unchanged:** the function key is still required. The SAS should be read-only and short-lived (caller's duty; documented).
8. **One input only:** a JSON body with any key other than `url`, or a `url` that is not a string, is 400 `invalid_url`;
   JSON body plus raw PDF is not possible (single body).

## Design

- New adapter module `src/barcode_detector/adapters/fetch_url.py` (stdlib `urllib`/`http.client`, `ipaddress`, `socket`); no
  new dependency. Called from `adapters/handler.py` only, before `detect_isolated`. The core and the worker are untouched
  (AD-12 holds for them; an import-boundary test keeps `fetch_url` out of the core).
- `Config` gains `enable_url_input` (`BD_ENABLE_URL_INPUT`), `url_allowed_hosts` (`BD_URL_ALLOWED_HOSTS`).
- `function_app.py`: `detect` passes `Content-Type`/body to the handler as today (no route change).
- Response: unchanged schema 1.1. No new field.
- QA page (`qa_ui/`): an optional "Or paste a SAS URL" password-type field; when filled it sends `{"url": ...}` as JSON.
  Never persisted, cleared after every Process, never shown in the Raw JSON panel.
- Local UI (`ui/`, loopback): unchanged.

## Acceptance (test-first)

- Raw-PDF behaviour is byte-identical to now (existing 976 tests pass).
- With the switch off, JSON/url -> 400 `url_input_not_enabled`; no socket opened (tested).
- Allow-list: `http://`, other ports, user-info, other hosts, IP literals, `localhost`, `*.blob.core.windows.net.evil.com`,
  `evilblob.core.windows.net` -> 400 `url_host_not_allowed`; no socket opened (tested).
- Resolved private/loopback/link-local/metadata addresses are refused (tested with a stubbed resolver).
- Redirect, timeout, oversize (header and streamed), 403/404, non-PDF payload each map to the fixed codes; no URL/token in any
  response body or log record (canary token test over caplog and capfd).
- Happy path with a local fake HTTPS-equivalent stub (fetch function injected) returns the same result as uploading the PDF.
- Package check, smoke test (switch on and off) and DEPLOYMENT.md updated; QA app setting `BD_ENABLE_URL_INPUT=1` set on
  `IDP-Barcode-detector-qa` only, then redeploy.

## Open risks

- A function-key holder can make the service fetch any allow-listed blob they hold a SAS for (by design).
- Storage accounts behind private endpoints will resolve to private IPs and be refused; not supported in this change.
- Real SAS behaviour is verified on QA with a SAS for a synthetic blob only (no real documents).
