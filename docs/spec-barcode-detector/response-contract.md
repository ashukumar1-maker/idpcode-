# Companion: Response contract (draft for `schemas/response.schema.json`)

Elaborates CAP-2, CAP-5, CAP-6 and CAP-9 of `spec-barcode-detector.md`. The JSON Schema file (written in plan task M4-T01) is the single source; this table is its human-readable draft. `schema_version` starts at `1.0`.

## Request

`POST /api/detect`, body = raw PDF bytes, `Content-Type: application/pdf` (or `application/octet-stream`). No query parameters in v1. No filename is accepted or echoed.

**Input: raw PDF or SAS URL (FR-26, `docs/change-sas-url-input.md`).** Exactly one input per request. Either the raw PDF body as above, or `Content-Type: application/json` with the body `{"url": "<https blob SAS url>"}` (no other key; `url` must be a non-empty string). With the JSON form the service fetches the PDF once, in memory, with one allow-listed HTTPS GET (host default `*.blob.core.windows.net`, port 443, no user-info, public addresses only, redirects not followed, 25 MB and 30 s caps) and then processes it exactly like an upload; the response schema is unchanged and the URL is never echoed. The JSON form works only when `BD_ENABLE_URL_INPUT=1` (otherwise 400 `url_input_not_enabled`). `pii` and `pii_raw` query options work with both forms. Validation order: media type, JSON/url shape, deployment switch, PII options, fetch, detection. Application logs carry only `input=url|body`, byte count and seconds.

## Success body (HTTP 200)

| Field | Type | Rule |
| --- | --- | --- |
| `schema_version` | string | `"1.0"` |
| `request_id` | string | 32 lowercase hex, generated per request |
| `config_hash` | string | SHA-256 hex of the detection-affecting settings |
| `render_dpi` | integer | the base Render DPI used |
| `page_count` | integer | pages in the PDF |
| `complete` | boolean | `true` only if every page is `ok` |
| `pages` | array | one entry per PDF page, in order, `page_count` entries |

Page entry:

| Field | Type | Rule |
| --- | --- | --- |
| `page` | integer | 1-based |
| `status` | enum | `ok`, `error`, `not_processed` |
| `width_pt`, `height_pt` | number | visible frame in Page Points after `/Rotate` and crop box; required when `status=ok` |
| `width_px`, `height_px` | integer | base raster size; required when `status=ok` |
| `other_lines` | enum | `checked` or `not_available`; required when `status=ok` |
| `detections` | array | required when `status=ok` (may be empty); absent otherwise |
| `error` | object | `{code, message}`, required when `status=error`; absent otherwise |

Detection:

| Field | Type | Rule |
| --- | --- | --- |
| `type` | enum | closed: `qr`, `microqr`, `rmqr`, `datamatrix`, `aztec`, `pdf417`, `maxicode`, `code128`, `code39`, `code93`, `codabar`, `itf`, `ean8`, `ean13`, `upca`, `upce`, `databar`, `databar_expanded`, `databar_limited`, `dxfilmedge`, `unknown` (provisional, OQ-9), plus `other` for Other-type lines |
| `polygon_pt` | array of 4 `[x, y]` | clockwise in the page frame starting at the vertex with the smallest `(y, x)`; 0.01 pt precision |
| `bbox_pt` | `[x_min, y_min, x_max, y_max]` | axis-aligned, encloses the polygon |
| `polygon_px`, `bbox_px` | as above | base-raster pixels at `render_dpi`, 0.01 precision |
| `decoded` | boolean | |
| `confidence` | number in [0, 1] | relative score from fusion (OQ-8 provisional); for `other` lines, `1.0` when the font matched and shape rules passed |
| `text` | string or null | present and non-null only when `decoded=true`, exactly as decoded |
| `text_encoding` | `utf-8`, `base64` or null | `utf-8` when the decoded bytes are valid UTF-8; otherwise `text` is base64 of the raw bytes (assumption A-1) |

An `other` detection has `decoded=false`, `text=null`, `text_encoding=null` in the first build.

## Error body (non-200)

```json
{ "schema_version": "1.0", "error": { "code": "invalid_pdf", "message": "The request body is not a readable PDF." } }
```

Messages are fixed strings per code and never contain document content, decoded text, filenames or exception text.

| Code | HTTP | Meaning |
| --- | --- | --- |
| `bad_request` | 400 | missing or inconsistent length/body |
| `unauthorized` | 401 | authenticate hook denied |
| `payload_too_large` | 413 | body over 25 MB (header or actual) |
| `unsupported_media_type` | 415 | content type not allowed |
| `not_a_pdf` | 422 | body lacks a PDF header |
| `invalid_pdf` | 422 | corrupt or unparsable PDF; also worker crash or timeout at open (assumption A-3) |
| `encrypted_pdf` | 422 | password required |
| `page_limit_exceeded` | 422 | more than 20 pages |
| `internal_error` | 500 | unexpected failure; message is fixed |
| `url_input_not_enabled` | 400 | JSON/URL input sent while `BD_ENABLE_URL_INPUT` is off |
| `invalid_url` | 400 | JSON body is not exactly `{"url": "<string>"}`, or the URL is malformed |
| `url_host_not_allowed` | 400 | not `https`, other port, user-info, IP literal/localhost, host off the allow-list, or a non-public resolved address |
| `fetch_failed` | 502 | storage refused or failed (3xx, 401/403/404, other status, network error); no detail |
| `fetch_timeout` | 504 | fetching exceeded the 30 s limit |
| `too_large` | 413 | fetched file exceeds `BD_MAX_BYTES` (header or streamed) |

The six `url_*`/`fetch_*`/`too_large` messages are constant and never contain the URL, host, blob name or token.

Page-level error codes (inside a page `error` object, HTTP stays 200): `page_timeout`, `page_crashed`, `page_memory_exceeded`, `page_too_large`, `page_failed`.

## Rules

- Pages are always listed, so "no barcode" (`ok`, empty list) differs from "not processed".
- Breaking changes (field removal or rename, enum value removal, meaning change) bump the major of `schema_version`; additive enum values bump the minor. A test fails if the schema file changes without `schema_version` changing.
- The `type` enum in the schema is the single source; `core.models.Symbology` is checked against it for drift by test M4-T02.
- Ground Truth uses its own schema and 0-based `page_index`; benchmark code converts `page - 1`.

## Schema 1.1: PII addendum

Amendment authorised by the approved PII plan (`docs/plan/pii-detection.md`, task PII-M5-T11, D-P6). `schemas/response.schema.json` is the single source and supersedes this draft where they differ: for example the array notation for `bbox_pt` above is superseded by the shipped `{x, y, width, height}` object shape. Nothing in the 1.0 fields is renamed, removed or changed in meaning; `schema_version` is now `"1.1"` and is also returned by `/api/health` and `/api/pii-types`.

**Request.** `POST /api/detect` still takes the raw PDF; two optional query parameters are added: `pii` (comma-separated type ids, or `all`) and `pii_raw` (`true` or `false`). Other parameters are ignored. PII is off unless `pii` is present, and requests are refused (400 `pii_not_enabled`) unless the deployment sets `BD_ENABLE_PII=1`. `GET /api/pii-types` (function key) returned `{schema_version, ruleset_version, limitations, types: [{id, label, locale, recall, requires_keyword}]}`, or 404 `pii_not_enabled`; **this endpoint was removed on 2026-12-14** (see the note below).

**New fields.** Top level `pii`: `{requested_types, raw_values, ruleset_version}`. Each page with `status=ok` has `pii`: `{status, matches?, error_code?}` where `status` is `checked` (text layer usable and scanned; `matches` present, may be empty), `not_available` (no usable text layer), `not_requested`, or `error` (`error_code` is `pii_failed` or `pii_limit_exceeded`). A match is `{page, pii_type, polygon_pt, bbox_pt, confidence, evidence, value_masked, source}` plus `value` only when `pii_raw=true` (absent otherwise, never null). `complete` is `true` only if every page is `ok` and no page has `pii.status=error`.

**New errors (all HTTP 400, fixed messages that never echo input).** `invalid_pii_type`, `invalid_pii_option`, `pii_raw_requires_type`, `pii_not_enabled`. Responses carry `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.

> **Removed endpoint (2026-12-14, `docs/change-endpoints-and-render.md`).** `GET /api/pii-types` no longer exists; the type list is embedded server-side in the `/ui` page. The library still has `pii.list_types()` (ids: `account_number`, `bank_loan_number`, `ssn_tax_id`, `payment_card`, `routing_number`, `iban`, `phone`, `email`, `date_of_birth`, `drivers_license`, `passport`, `postal_code`, `street_address`, `person_name`). The Function App exposes exactly three routes: `POST /api/detect`, `GET /api/health`, `GET /ui` (only with `BD_ENABLE_QA_PAGE=1`).

## Output option: `output=json|image` (2026-12-14, schema unchanged)

`POST /api/detect` takes three more optional query parameters, valid with a raw PDF body or a SAS-URL JSON body and combined with `pii` / `pii_raw`: `output` (`json` default, or `image`), `page` (integer, default `1`) and `dpi` (number 40..200, default `110`). Repeated parameters, empty values and any other shape are rejected. With `output=json` (or none) the response is exactly the schema 1.1 JSON above, byte-for-byte unchanged. `schema_version` stays `"1.1"`: an image response has no JSON body and the JSON shape did not change.

**Image response (HTTP 200).** Body: a PNG of page `page` rendered at `dpi` (about page points x dpi / 72 pixels; reduced only when the raster would exceed `BD_MAX_RASTER_PX`), with the detected areas drawn from `polygon_pt` (top-left origin): decoded barcode green, found-but-not-decoded orange, numeric line (`other`) blue, PII match magenta (only when `pii` was requested and the page's `pii.status` is `checked`), each with its number (document-wide, in response order; PII matches `P1`, `P2`, ...). No decoded text and no PII value, masked or raw, is drawn or embedded; `pii_raw` has no effect on the picture. Headers: `Content-Type: image/png`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and counts-only `X-BD-Page` (the page drawn), `X-BD-Page-Count`, `X-BD-Detections` (detections on that page).

**Page pictures in the JSON (additive, only on request).** `images` (`true`/`false`, default `false`; anything else, a repeat or an empty value is 400 `invalid_images`) with `dpi` (40..200, default `100` when `images=true`). With `images=true` and `output=json`, every page with `status: "ok"` gets `pages[i].image = {"mime": "image/png", "dpi": <effective dpi, lower than requested only when BD_MAX_RASTER_PX capped it>, "width_px": n, "height_px": n, "data_b64": "<base64 PNG>"}`: the plain rendered page with no marks, for a client that draws the `polygon_pt` boxes itself. Pages that are not `ok` get no `image`, and a page whose picture could not be drawn simply has none (the request still succeeds). `images=true` together with `output=image` is 400 `invalid_images`; the option is validated before any PDF work or URL fetch. Without `images` (or with `images=false`) the response is byte-for-byte unchanged; `schema_version` stays `"1.1"`. Logs record counts only (`images=true`, number of pictures), never picture data. The response can be large; prefer `output=image` to look at one marked page.

**New errors (JSON error body, fixed messages that never echo input).** `invalid_output`, `invalid_page` (not a positive integer, or greater than the page count), `invalid_dpi` (not a number in 40..200) and `invalid_images` (see above): all 400. The option syntax is validated before any PDF work or URL fetch; only the page-count bound waits for the page count. `page_not_available` (422): the requested page is not `status=ok` (not processed in time, or failed). `render_failed` (500): the picture could not be drawn. Logs record counts and `output=image|json` only.
