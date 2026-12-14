---
title: "Change: three-route Function App, always-visible UI configuration, and image output for POST /api/detect"
status: "APPROVED - 2026-12-14 (owner instruction in the Copilot chat session)"
created: 2026-12-14
amends: "docs/architecture-barcode-detector-pii-addendum.md AD-23/AD-24 (GET /api/pii-types route, OD-4), AD-28 (QA page loads types from the endpoint); docs/prd-barcode-detector-pii-addendum.md FR-24; docs/prd-barcode-detector.md FR-8 (contract), FR-13 (UI hosted by the Function host); docs/change-sas-url-input.md (unchanged)"
---

> **Approval record.** Requested and approved by the owner (session user, hrushikesh.pradhan) in the chat on 2026-12-14:
> "i only want health and ui, and the actual one which i can test through postman, nothing else", an option in Postman to
> get either the coordinates only or the rendered page with the marked areas, and visible configure options in the UI.
> Not a Compliance, Security or Legal sign-off (OQ-21 stays open).

## 1. Routes: exactly three

| Function | Route | Methods | Auth |
|---|---|---|---|
| `detect` | `/api/detect` | POST | function key |
| `health` | `/api/health` | GET | anonymous |
| `ui` | `/ui` | GET | anonymous, only when `BD_ENABLE_QA_PAGE=1` (else 404) |

Removed from the Function App: `GET /api/pii-types`, `/review`, `/api/ui/detect`, `/api/ui/labels`, `/api/ui/page-image`,
and every `/static/*` route. `BD_ENABLE_UI` no longer has an effect on the Function host. The local labelling/review tool
(FR-13/FR-14) keeps working through `run_ui.cmd` / `adapters/ui_server.py`, which are unchanged.

`/ui` serves its own assets through the same route: `/ui` (HTML), `/ui?asset=qa.js`, `/ui?asset=qa.css` (allow-list of
exactly those two names; anything else returns the HTML page). CSP stays `default-src 'self'` (no inline script or style).

## 2. UI: configuration always visible

- The server embeds the PII type list in the HTML it serves (an HTML-escaped JSON `data-` attribute on the configuration
  block), so the checkboxes appear at once, without the function key and without any extra request. When
  `BD_ENABLE_PII` is off, the block shows "PII detection is not enabled on this deployment" and no checkboxes.
- A clearly titled card "Configure what to detect" (barcodes are always on; PII types, Select all / None, "Return raw values", and
  the existing SAS URL field live next to it). Nothing is ticked by default; per-request only; nothing persisted (unchanged).
- The Process button no longer requires a key to be typed (local hosts do not check keys). The key header is sent only
  when the box is non-empty; a 401/403 still shows the existing message.

## 3. API: `output` option on POST /api/detect (default unchanged)

Query parameters (work with both a raw PDF body and the SAS URL JSON body, and with `pii` / `pii_raw`):

| Param | Values | Default | Meaning |
|---|---|---|---|
| `output` | `json` / `image` | `json` | `json`: the existing coordinates response, nothing else. `image`: the response body is a PNG of one rendered page with the detected areas drawn on it. |
| `page` | integer 1..page_count | `1` | Which page to render (only with `output=image`). |
| `dpi` | number 40..200 | `110` | Render resolution of the picture (only with `output=image`). |

`output=image` details: `Content-Type: image/png`; `Cache-Control: no-store`; `X-Content-Type-Options: nosniff`; counts-only
headers `X-BD-Page`, `X-BD-Page-Count`, `X-BD-Detections` (no values). Marks: barcode decoded = green, found but not decoded =
orange, numeric line = blue, PII match = magenta (only when `pii` is requested), each with its number. The picture never
contains decoded text or PII values (boxes and numbers only). Errors keep the JSON error body with fixed codes:
`invalid_output`, `invalid_page` (not an integer, or outside 1..page_count), `invalid_dpi` (400, validated before any PDF
work except the page-count check), `page_not_available` (422: that page was not processed or errored), `render_failed` (500).
Default `output=json` responses are byte-identical to today.

## 3b. Addendum (2026-12-14, owner request): page pictures in the JSON response, for the UI

The QA page draws the detected areas over a blank sheet because the JSON has no page picture. New option on
`POST /api/detect` (valid with a raw PDF body and the SAS URL body, and with `pii`/`pii_raw`):

- `images=true|false` (default `false`; only `true`/`false` accepted, else 400 `invalid_images`; repeated or empty -> 400)
  and `dpi` (same 40..200 rule, default 100 when `images=true`).
- With `images=true` and `output=json` every page whose status is `ok` gets an additive field
  `pages[i].image = {"mime": "image/png", "dpi": <effective dpi>, "width_px": n, "height_px": n, "data_b64": "<base64 PNG>"}`.
  The picture is the plain rendered page (no marks drawn); the client overlays the boxes. Pages that are not `ok` get no `image`.
  `images=true` together with `output=image` -> 400 `invalid_images`. One detection run per request (no re-detection per page).
- Default responses (`images` absent/false) stay byte-identical. Schema version stays 1.1 (additive, only on request).
- Rendering uses the same parent-process, try/except, `max_raster_px`-capped path as `output=image`; a failure on one page
  omits that page's `image` and does not fail the request; logs carry counts only.
- The QA page requests `images=true`, draws each page picture under the existing SVG overlay (same coordinates), keeps all
  overlay toggles, and removes `image` (and decoded barcode text and raw PII values) from the Raw JSON panel and the
  Download JSON. CSP `img-src` allows `data:` (already present). Pictures are never persisted.

## 4. Acceptance (test-first)

- Exactly the three functions exist; no route contains `{`; `/ui` is 404 unless `BD_ENABLE_QA_PAGE=1`; `/ui?asset=` serves
  only `qa.js` and `qa.css`; function auth levels: `detect` FUNCTION, `health` and `ui` ANONYMOUS.
- `/ui` HTML contains the embedded type list (14 ids) when PII is enabled and the "not enabled" notice when it is not; the
  list needs no key; values are HTML-escaped.
- `output=image`: PNG signature, size ~ page_pt x dpi/72, boxes visible (pixels of the mark colours at the detection
  location), correct for rotated/cropped synthetic pages, works with `pii`, with the SAS URL body, invalid values give the
  fixed codes, headers as above, no PII value or file name in any log (canary tests extended).
- Existing barcode/PII/URL tests pass unchanged except tests that exercised the removed routes (rewritten for the new route set).
- `package_check` and `smoke_test` updated (3 routes; `output=image` check), README/DEPLOYMENT/response-contract updated.
- Redeploy to QA only; settings unchanged; rollback = previous deployment.
