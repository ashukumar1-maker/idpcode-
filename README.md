# Barcode Detector

Finds every barcode in a PDF and returns its **page number and exact coordinates** (4-corner polygon and bounding
box in PDF points, top-left origin), plus decode details. Includes an Azure Function endpoint, a local-only
validation UI, and a benchmark that measures recall, precision and box tightness.

Open-source only: pypdfium2 (render), zxing-cpp (decode), OpenCV (localise). No commercial SDK, no network calls,
nothing is stored. Python 3.12.

## Run

```powershell
.venv\Scripts\Activate.ps1          # once per terminal
func start                          # the API (and, with BD_ENABLE_QA_PAGE=1, the test page)
```

The Function App has these routes:

| Route | Method | Auth | Purpose |
|---|---|---|---|
| `/api/detect` | POST | function key | the PDF in, coordinates (JSON, default) or a picture (`?output=image`) out |
| `/api/health` | GET | anonymous | liveness probe |
| `/ui` | GET | anonymous | the test page; only when `BD_ENABLE_QA_PAGE=1`, otherwise 404 |
| `/api/storage/files` | GET | function key | the PDFs in the configured Azure Storage container (404 unless `BD_STORAGE_*` is set) |
| `/api/storage/detect?name=<blob>` | POST | function key | reads that PDF from the container; same options and answer as `/api/detect` |

Nothing else is served (no `/review`, no `/static/*`, no `/api/pii-types`, no `/api/ui/*`). Local hosts (`func start`) do
not check the function key, so locally you can leave the key empty.

**See the UI.** Set `BD_ENABLE_QA_PAGE=1` (and `BD_ENABLE_PII=1` to get the PII options) in the git-ignored
`local.settings.json`, run `func start` and open **http://localhost:7071/ui**. The page shows a "Configure what to detect"
card at once (no key needed): barcodes are always on; with PII enabled the PII type checkboxes, Select all / None and
"Return raw values" are there too. Choose a PDF (or paste a SAS URL), click **Process**, and you get a results table plus every
page with numbered boxes. The page and its two assets are all served by the one `/ui` route (`/ui?asset=qa.js`,
`/ui?asset=qa.css`).

The local **labelling and review tool** (ground-truth labels, benchmark) is not part of the Function App any more: start it
with `.\run_ui.cmd` (http://127.0.0.1:8765, loopback only, upload-only). Tests: `.venv\Scripts\python.exe -m pytest -q`, then the benchmark:

```powershell
.venv\Scripts\python.exe -m barcode_detector.benchmark --pdf-dir "Sample data" --gt-dir ground-truth
```

## Deploying

See [DEPLOYMENT.md](DEPLOYMENT.md) (readiness checklist, app settings, smoke test). `python scripts/package_check.py`
verifies the deployment package; `python scripts/smoke_test.py --url ... --key ...` verifies a deployed app.

The QA app serves a key-based test page at `/ui` when `BD_ENABLE_QA_PAGE=1`: paste the function key (deployed apps only),
choose a PDF, click Process. (`/` itself belongs to the Functions host and shows its default welcome page.) `func start`
and the portal list the concrete routes above: `/api/detect`, `/api/health`, `/ui`, `/api/storage/files` and `/api/storage/detect`.

**Azure Storage source (both apps).** Set `BD_STORAGE_CONNECTION_STRING`, `BD_STORAGE_CONTAINER` and optionally
`BD_STORAGE_PREFIX` / `BD_STORAGE_REFRESH_S` (default 300 s) — see `local.settings.json.example` and
`viewer_app/local.settings.json.example`. The `/ui` page and the side-by-side viewer (`viewer_app/`, `/viewer`) then list the
container's PDFs, re-list them every 5 minutes while open and have a **Refresh** button; a listed PDF is processed when you pick
it. In the viewer you can also **edit the boxes** before redacting: drag a box to move it, drag its handles to resize it,
Delete removes it, "Reset boxes" restores the detections; redaction then blacks out exactly your boxes. Details, Key Vault reference and the deploy commands for both apps: [DEPLOYMENT.md](DEPLOYMENT.md).

**QA page and PII.** With `BD_ENABLE_PII=1` as well, the "Configure what to detect" card lists the PII types at once: the
server embeds the list in the page, so there is no key to enter and no extra request. The card has one checkbox per type
grouped by recall, **Select all** / **None**, nothing ticked by default (PII off, barcodes only). Without `BD_ENABLE_PII` the
card says "PII detection is not enabled on this deployment." and shows no checkboxes. Ticked types are sent for that request only
(`?pii=a,b`); "Return raw values (instead of masked)" sends `pii_raw=true` and clears itself after every Process. Results
show a PII table (type, page, masked value, position, size, confidence), magenta boxes on the pages (toggle **Show PII**),
and a per-page status. Nothing is saved in the browser, and the Raw JSON panel and Download JSON never contain raw values.
The function-key header is sent only when the key box is not empty. **Use synthetic or non-PII test files only on QA.**
To try it locally, run a Function host with `BD_ENABLE_QA_PAGE=1` and `BD_ENABLE_PII=1` (`BD_ENABLE_UI` has no effect on the
Function host any more).

## Validate the detections (local labelling UI)

Start it with `.\run_ui.cmd` (http://127.0.0.1:8765).

1. Choose a PDF and click Process. Boxes are drawn over every page: **green** decoded, **orange** located but not
   decoded, **blue** other (OCR/MICR numeric line), **purple** added by you.
2. Click a box to select it (details on the left; decoded text is shown but never saved). **Delete selected** removes a
   wrong box; **Add box** (key `a`) then drag draws one the detector missed; the type box changes the type.
3. Tick **this page is reviewed** (or **Mark all pages reviewed**) and **Save labels**. Labels are coordinates and
   types only, in `ground-truth/<sha256>.json` (git-ignored). Candidate labels for the 16 samples are already there.
4. Run the benchmark. Only reviewed pages are scored. Targets: recall >= 98%, precision >= 95%, 95% of matched
   boxes with IoU >= 0.85.

## API

`POST /api/detect` with the raw PDF as the body (`Content-Type: application/pdf`). Function-key auth (`x-functions-key`
header preferred, or `?code=`) when deployed; `GET /api/health` is the only anonymous API route (`GET /ui` is anonymous too,
but only exists on an app with `BD_ENABLE_QA_PAGE=1`).

### Postman recipes

1. **Raw PDF body.** `POST https://<app>/api/detect` (locally `http://localhost:7071/api/detect`). Headers:
   `Content-Type: application/pdf` and, when deployed, `x-functions-key: <key>`. Body: **binary**, select the PDF file.
   Send: the response is the JSON below (coordinates only).
2. **SAS URL body** (needs `BD_ENABLE_URL_INPUT=1`). Same URL, headers `Content-Type: application/json` and
   `x-functions-key: <key>`, body **raw / JSON**: `{"url": "<read-only SAS URL of a synthetic PDF blob>"}`.
3. **The picture instead of the coordinates.** Add `?output=image&page=1&dpi=110` to either request. The response is a
   PNG (`Content-Type: image/png`) of that page with the detected areas drawn on it. In Postman, open the **Preview** tab of the
   response (or **Send and Download** to save the PNG); the Body > Pretty tab shows binary for an image. The counts-only
   response headers `X-BD-Page`, `X-BD-Page-Count` and `X-BD-Detections` tell you which page you got.
4. **With PII.** Add `pii=all` (or a list of type ids, e.g. `pii=email,phone`) to any of the above, for example
   `?output=image&page=1&pii=all` draws the PII matches in magenta. The ids are: `account_number`, `bank_loan_number`,
   `ssn_tax_id`, `payment_card`, `routing_number`, `iban`, `phone`, `email`, `date_of_birth`, `drivers_license`, `passport`,
   `postal_code`, `street_address`, `person_name`. `pii_raw=true` (needs a type) adds the raw value to the JSON response; it
   never changes the picture. The type list is not served by an endpoint any more: it is the list above, and the `/ui` page
   shows it as checkboxes.

### Output option: `output=json|image`

| Query parameter | Values | Default | Meaning |
|---|---|---|---|
| `output` | `json` / `image` | `json` | `json`: the coordinates response below, byte-for-byte as before. `image`: a PNG of one page with the detected areas drawn. |
| `page` | integer 1..page count | `1` | The page to draw (used with `output=image`). |
| `dpi` | number 40..200 | `110` | Resolution of the picture (used with `output=image`); the picture is about page points x dpi / 72 pixels. |

Marks (boxes and numbers only; the picture never carries decoded text or a PII value): **green** decoded barcode, **orange**
found but not decoded, **blue** numeric line (OCR/MICR), **magenta** PII match (only when `pii` was requested and the page was
checked). Numbers run over the document in response order, as in the `/ui` results table (PII matches are `P1`, `P2`, ...). The
rendered page itself is shown as it is, so text that is printed on the page is visible in the picture, as on any rendering.
Response headers: `Content-Type: image/png`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `X-BD-Page`,
`X-BD-Page-Count`, `X-BD-Detections` (the number of detections on that page; counts only).

Errors keep the JSON error body. Option errors are 400 with fixed messages that never echo your input: `invalid_output`,
`invalid_page` (not a whole number, or outside 1..page count), `invalid_dpi`. They are checked before any PDF work (and before a
SAS URL is fetched), except the page-count check. `page_not_available` is 422 (that page was not processed in time or failed),
`render_failed` is 500. Repeated `output`/`page`/`dpi`/`images` parameters are rejected. `page` and `dpi` are validated whenever they
are present, also with `output=json`.

### Option: `images=true` (page pictures inside the JSON)

Add `&images=true` (default `false`; only `true` or `false`; with `dpi`, default `100` here) to a normal JSON request (raw PDF body
or SAS URL body, with or without `pii`). Every page whose `status` is `ok` then gets an extra field
`pages[i].image = {"mime": "image/png", "dpi": <effective dpi>, "width_px": n, "height_px": n, "data_b64": "<base64 PNG>"}`: the
plain page, with no marks (the `/ui` page draws the boxes itself over it). Other pages get no `image`; if one page cannot be
drawn it just has no `image`. **The response gets large** (roughly 100 KB to 1 MB or more per page at 100 dpi, base64 adds a third),
so in Postman prefer the default, or use `output=image` to look at one marked page. `images=true` together with `output=image`,
or any value other than `true`/`false`, a repeated or empty `images`, is 400 `invalid_images`. Without `images` the response is
byte-for-byte unchanged.

```json
{ "schema_version": "1.1", "page_count": 4, "complete": true, "render_dpi": 300, "elapsed_s": 5.1,
  "pii": { "requested_types": [], "raw_values": false, "ruleset_version": "r1" },
  "pages": [ { "page": 2, "status": "ok", "width_pt": 522.0, "height_pt": 1008.0, "other_lines": "checked",
    "pii": { "status": "not_requested" },
    "detections": [ { "page": 2, "type": "datamatrix", "decoded": true, "text": "...", "text_b64": null,
      "confidence": 0.99, "polygon_pt": [[3.0,720.1],[21.0,720.1],[21.0,737.2],[3.0,737.2]],
      "bbox_pt": {"x":3.0,"y":720.1,"width":18.0,"height":17.1}, "polygon_px": [...], "bbox_px": {...},
      "source": "pass1" } ] } ] }
```

- `type`: `qr`, `datamatrix`, `pdf417`, `code128`, `code39`, `ean13`, `aztec`, ... plus `other` (OCR/MICR numeric line, or
  with `source: "control_strip"` a print/mail control strip such as `0000001 FIS33339 C 2 ... Page 1 of 2 ... 16910000020007861101`
  and its wrapped sub-code: pixel-tight boxes per token, found from the text layer or, on scanned pages, from the ink alone;
  the strip text is never returned. Settings: `BD_CONTROL_STRIP`, `BD_CONTROL_STRIP_CV_FALLBACK`, `BD_CONTROL_STRIP_BOX_STYLE`)
  and `unknown` (a located symbol of undetermined type). `decoded=false` means located but unreadable.
- Page `status`: `ok`, `error`, `not_processed` (time budget). `complete` is true only if every page is `ok` (and no page has a
  PII error). `other_lines` is `not_available` for pages without a text layer (scans): barcodes are still detected there.
- Errors: `{"error": {"code", "message"}}` with 400/413/415/422/500/502/504; messages never contain document content.
- Limits: 20 pages, 25 MB, 180 s per request (BD_* environment variables change them; see `config.py`).

### SAS URL input (optional, off unless `BD_ENABLE_URL_INPUT=1`)

Instead of uploading the PDF you can send a read-only Blob SAS URL (change record `docs/change-sas-url-input.md`, FR-26).
Postman: `POST https://<app>/api/detect` (add `?pii=email,phone` as usual), headers `Content-Type: application/json` and
`x-functions-key: <key>`, raw body:

```json
{"url": "<SAS URL of the blob>"}
```

- Only the `url` key is accepted. The service fetches the file once, in memory, and processes it like an upload; the response is the same schema 1.1.
- Only `https` on port 443 and hosts matching `BD_URL_ALLOWED_HOSTS` (default `*.blob.core.windows.net`); no user-info, IP literals or redirects; public addresses only; 25 MB and 30 s caps.
- Errors: 400 `url_input_not_enabled`, `invalid_url`, `url_host_not_allowed`; 502 `fetch_failed` (includes 401/403/404 from storage); 504 `fetch_timeout`; 413 `too_large`. Messages never contain the URL, host, blob name or token.
- Use a **read-only, short-lived SAS of a synthetic file**; the URL and token are never logged, stored or returned. The QA page has a password-type "SAS URL (optional)" field that is cleared after every Process.

### PII detection (optional, off unless `BD_ENABLE_PII=1`)

Schema 1.1 adds PII objects; every 1.0 field is unchanged and, with no options, barcode behaviour is identical.

- The type list (ids, labels, `recall` higher / medium / lower) is embedded in the `/ui` page; there is no endpoint for it. The
  ids are listed in the Postman recipes above. `pii=all` selects every type. With PII off a `pii` request is 400 `pii_not_enabled`.
- `POST /api/detect?pii=email,phone` (or `pii=all`) checks the PDF **text layer** with rules and returns, per page,
  `pii.status` = `checked` (with `matches`), `not_available` (scanned page or no text layer), `not_requested` or `error`.
  Each match has `pii_type`, `polygon_pt`, `bbox_pt`, `confidence`, `evidence`, `value_masked` (masked by default).
- `&pii_raw=true` also returns the raw `value` of each match (needs at least one `pii` type). Use it with synthetic files only.
- Option errors are 400: `invalid_pii_type`, `invalid_pii_option`, `pii_raw_requires_type`, `pii_not_enabled`. The error text never
  echoes your input. Other query parameters are ignored.
- Limitation, always: "Detection is rule-based on the PDF text layer. It can miss PII, especially names and addresses, and can
  flag non-PII. It is not a guarantee that a document is PII-free." No matches does not mean the document is PII-free.
- **Synthetic or non-PII test files only** until Entra authentication and network restriction are in place (see
  [DEPLOYMENT.md](DEPLOYMENT.md)). Nothing is stored or logged (counts only). Design: `docs/spec-barcode-detector/spec-pii-detection.md`
  and `docs/plan/pii-detection.md`.

## How it works

Each page is rendered once (pypdfium2, 300 DPI). Pass 1 decodes the whole page with zxing-cpp (all formats, rotated,
inverted). Pass 2 finds candidate regions with OpenCV, keeps those that look like a symbol, upscales and re-decodes
them; regions that still will not decode are reported as `decoded=false` if they have symbol structure. Fusion
merges duplicates into one detection per code. All pixel-to-point conversion happens in `geometry.py` (per-axis
scale, rotation and crop box handled by the visible-page frame). Detection runs in a worker process that is killed
at the deadline. `BD_BLIND_TILES=1` adds a slow thorough tiling pass for very small or faint codes.

## Privacy

Decoded text is returned to the caller and never logged (tested with a canary). No document is written to disk.
`Sample data/`, `ground-truth/`, PDFs and images are git-ignored. The UI binds to 127.0.0.1 only and checks Host,
Origin and a per-launch token. Nothing is deployed and no cloud resource is created.

## Layout

`function_app.py` Azure entry · `src/barcode_detector/` core (`pipeline`, `passes`, `fusion`, `geometry`,
`other_lines`, `isolation`), `adapters/` (handler, ui_server), `groundtruth.py`, `benchmark.py` · `ui/` static page ·
`tests/` synthetic-PDF tests · `docs/` PRD, architecture, plan (approved earlier; the code follows them with the
simplifications listed in the hand-over notes).
