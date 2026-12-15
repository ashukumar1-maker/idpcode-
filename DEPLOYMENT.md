# Deployment guide: Barcode Detector Function App

Nothing here has been run against Azure. No resource was created and nothing was deployed. Each step below needs an
explicit go-ahead from the owner (the approved plan has Azure deployment out of scope until separately authorised).

## What ships

`function_app.py`, `host.json`, `requirements.txt`, `qa_ui/` (3 static files, served only with `BD_ENABLE_QA_PAGE=1`) and
`src/barcode_detector/` (including the `pii/` package, `textlayer.py`, `sensitive.py`, `adapters/fetch_url.py`, and the
image-output modules `output.py` and `overlay.py`, `adapters/storage.py` for the Azure Storage source and `control_strip.py` for the control-strip boxes): 37 files in total (36 before the control strip, 35 before the Azure Storage source, 33 before the image output, 32 before FR-26 added `adapters/fetch_url.py`) as measured by
`scripts/package_check.py`. `.funcignore` keeps tests, docs, the local UI (`ui/`), `schemas/`, sample data, ground-truth
labels, `local.settings.json` and virtual environments out. Verify with
`python scripts/package_check.py` (builds the package from a clean folder, calls the function, checks nothing else ships).

Routes (`docs/change-endpoints-and-render.md`, plus the Azure Storage source below): `POST /api/detect` (function key; optional query options `pii`, `pii_raw`,
and `output`, `page`, `dpi`, below), `GET /api/health` (anonymous, returns no document data), `GET /ui` (anonymous, **only** with
`BD_ENABLE_QA_PAGE=1`, otherwise 404), `GET /api/storage/files` and `POST /api/storage/detect?name=<blob>` (function key; 404
`storage_not_configured` unless `BD_STORAGE_CONNECTION_STRING` is set). There is no `GET /api/pii-types`, no `/review`, no `/static/*` and no `/api/ui/*` any
more, and `BD_ENABLE_UI` has no effect on the Function host. The local labelling/review tool is started with `run_ui.cmd`
(not deployed).

**Azure Storage source (both apps; off unless `BD_STORAGE_CONNECTION_STRING` is set).** The app lists the `.pdf` blobs of one
container (`BD_STORAGE_CONTAINER`, optional folder `BD_STORAGE_PREFIX`) and processes one on request; the connection string
stays on the server (never sent to the browser, never logged; blob names and contents are not logged either).
- Detect app: `GET /api/storage/files` returns `{container, prefix, refresh_s, truncated, files: [{name, size, last_modified}]}`
  (newest first, at most 5000). `POST /api/storage/detect?name=<blob>` (empty body) downloads that blob and answers exactly like
  `/api/detect` (same `pii`, `pii_raw`, `output`, `page`, `dpi`, `images` options). The `/ui` page has an "Or a PDF from Azure
  Storage" list with a **Refresh** button and re-lists the container every `BD_STORAGE_REFRESH_S` seconds (default 300 = 5 min)
  while it is open.
- Viewer app (`viewer_app/`): the same `GET /api/storage/files`; `/api/process` and `/api/redact` accept `?blob=<name>` with an
  empty body. `/viewer` shows an "Azure Storage" panel (Refresh button, last refresh time, countdown to the next automatic refresh);
  the blobs appear in the file list and are processed when clicked or with "Process all files". A blob that changes in storage
  goes back to "Not processed"; one that is removed leaves the list. `/api/health` reports `"storage": true|false`.
- **Box editor (viewer).** The middle pane shows the page with one editable box per detection (the detection plus the same 1.5 pt
  margin redaction always used). Drag a box to move it, drag one of its 8 corner/edge handles to resize it, press Delete to
  remove the selected box, "Reset boxes" goes back to the detections. "Redact this file" sends exactly these boxes in the
  `X-BD-Boxes` header (`page,x,y,width,height;...` in points, top-left origin, at most 500; `none` = no boxes) and the server
  burns those instead of re-running detection; without the header `/api/redact` behaves as before. A bad header is 400
  `invalid_boxes`. Box coordinates are not document content and are not logged.
- Names are checked (must be under the prefix, end in `.pdf`, no `..` / `\` / empty segments, at most 1024 characters) and the
  size is checked before download against `BD_MAX_BYTES`. Errors: 400 `invalid_blob_name` / `ambiguous_input` (viewer: body and
  `blob` together), 404 `storage_not_configured` / `blob_not_found`, 413 `too_large`, 502 `storage_error`, 500
  `storage_not_configured` (connection string set but no container).
- Use a dedicated storage account or container for these PDFs and store the connection string as a **Key Vault reference**
  (`@Microsoft.KeyVault(SecretUri=https://<vault>.vault.azure.net/secrets/<name>/)`), not in plain text. Synthetic files only on
  QA until the Entra + network gate below is met.

**Image output.** `POST /api/detect?output=image&page=1&dpi=110` returns `image/png` (the page with the detected areas drawn:
boxes and numbers only, never decoded text or PII values) instead of JSON; `page` is 1..page count, `dpi` 40..200. Errors stay
JSON: 400 `invalid_output` / `invalid_page` / `invalid_dpi`, 422 `page_not_available`, 500 `render_failed`. The default
(`output=json`) is unchanged. The picture is drawn in the parent process after the detection worker has finished (one page, at
most `BD_MAX_RASTER_PX` pixels, memory about 3 bytes per pixel for the page). Headers: `Cache-Control: no-store`, counts-only
`X-BD-Page`, `X-BD-Page-Count`, `X-BD-Detections` (counts only). In Postman use the response's **Preview** tab.

**Page pictures in the JSON (`images=true`).** `POST /api/detect?images=true[&dpi=100]` adds `pages[i].image`
(`{mime, dpi, width_px, height_px, data_b64}`, a plain base64 PNG, no marks) to every page with status `ok`; the `/ui` page
uses it to show the real page under its boxes (so a deployed QA page needs no new setting). Default `dpi` is 100 here; 400
`invalid_images` for any other value, a repeat, or `output=image` together. The pictures are rendered one after the other in the
parent process after detection, under the same `BD_MAX_RASTER_PX` cap; a page that fails to render only loses its `image`.
Responses are larger (a 20-page document is a few MB), so there is a bigger memory and payload cost only on requests that ask for
it; the default is unchanged. Logs carry counts only (`images=true`, how many pictures), never picture data.

**PII detection (optional, off by default).** Response schema is now **1.1**: it adds `pii` objects and changes nothing in
1.0 (see `docs/spec-barcode-detector/response-contract.md`, "Schema 1.1: PII addendum"). PII is rule-based on the PDF text
layer only, per request, never configured on the server: `POST /api/detect?pii=<type ids | all>` (comma separated;
the ids are the 14 listed in README.md and shown as checkboxes on the `/ui` page) returns masked values; `&pii_raw=true` additionally returns the raw value in each match
(`pii_raw` needs at least one type). Send the key in the `x-functions-key` header, **not** `?code=` (query strings can appear
in platform logs). Per-page `pii.status` is `checked`, `not_available` (scanned or no text layer) or `not_requested`,
or `error` (then `complete=false`). "No matches" never means the document is PII-free. Enable it with `BD_ENABLE_PII=1`
**on the QA app only** and only with **synthetic** files: before any real document is processed the Entra authentication
and network restriction gate below must be in place and the Compliance/Security sign-off (OQ-21) closed.

**QA test page (owner-approved exception to CON-4, QA app only).** Set `BD_ENABLE_QA_PAGE=1` to serve a static page from
`qa_ui/` at `/ui` (its script and stylesheet come from the same route: `/ui?asset=qa.js`, `/ui?asset=qa.css`; any other
`asset` value returns the page). You paste the function key (only needed on a deployed app; local hosts do not check keys) and
choose a PDF; the browser calls `POST /api/detect` with the key (header sent only when the box is not empty),
so detection stays behind the function key and no anonymous detection path exists. The page shows a "Configure what to detect"
card straight away: the server embeds the PII type list in the HTML (HTML-escaped data attribute, no key and no extra request).
With `BD_ENABLE_PII=1` it offers per-request PII checkboxes (nothing ticked by default, a
"Return raw values" box that clears after every Process, nothing stored in the browser, Raw JSON and Download omit raw
values); without it the card says PII detection is not enabled on this deployment. Leave `BD_ENABLE_QA_PAGE` unset in production.
**How to look at the UI:** open `https://<qa-app>.azurewebsites.net/ui` (or `http://localhost:7071/ui` with `func start`).

**SAS URL input (FR-26, `docs/change-sas-url-input.md`; off by default, QA app only until Security signs off, OQ-21).**
With `BD_ENABLE_URL_INPUT=1`, `POST /api/detect` also accepts `Content-Type: application/json` with `{"url": "<blob SAS url>"}`;
the service makes one HTTPS GET of that URL, in memory only (nothing written to disk), then processes the bytes like an upload.
Safeguards: `https` and port 443 only, no user-info, host must match `BD_URL_ALLOWED_HOSTS` (default `*.blob.core.windows.net`;
comma list of exact hosts or `*.suffix`), every resolved address must be public (no private, loopback, link-local or 169.254.0.0/16
metadata addresses; storage behind a private endpoint is not supported), redirects are not followed, 25 MB and 30 s caps. The
URL, token, host and blob name are never logged or returned; errors are `invalid_url`, `url_host_not_allowed`, `fetch_failed`,
`fetch_timeout`, `too_large`, `url_input_not_enabled`. **Callers must use a read-only, short-lived SAS** (minutes, one blob, `r` permission only, never an account key);
a function-key holder can make the service fetch any allow-listed blob they hold a SAS for (by design). Use synthetic files on QA.

## Recommended Azure setup (decisions for the owner)

| Item | Recommendation | Why |
|---|---|---|
| Region | A US region only | Provana rule: customer data never leaves US data centres |
| Plan | Flex Consumption (Linux, Python 3.12, 2048 MB instances) or Premium EP1 if cold starts matter | Linux Consumption is retired for new apps; Python 3.12 is supported |
| Concurrency | `maxConcurrentRequests` 2 (in `host.json`) | Each request runs a CPU-heavy worker process; about 200-400 MB per page worker |
| Auth | Function key at minimum; Microsoft Entra authentication plus IP restriction or a private endpoint before any real client documents | Documents contain consumer PII and the response contains decoded text and, with `pii`, masked (or with `pii_raw=true` raw) personal data. **Entra plus network restriction is a precondition for real documents (CON-6); until then synthetic files only.** Send the key in `x-functions-key`, not `?code=` |
| Storage | The host's own storage account with managed identity (`AzureWebJobsStorage__accountName`) | Required by the Functions host; the app itself stores nothing |
| Monitoring | Application Insights with sampling; no body capture | The code never logs decoded text, PII values or document content, and application logging is counts-only (tested with canaries). Query strings (option names and type ids, never values) may still appear in platform request logs, so keep the key out of the URL |

## App settings

| Setting | Value |
|---|---|
| `FUNCTIONS_WORKER_RUNTIME` | `python` |
| `BD_PREWARM` | `1` (keeps a detection worker ready so the first request is fast) |
| `BD_ENABLE_UI` | **not set** (no effect on the Function host any more; the local labelling UI is `run_ui.cmd`) |
| `BD_ENABLE_QA_PAGE` | `1` on the QA app only (key-based test page at `/ui`); not set in production (then `/ui` is 404) |
| `BD_ENABLE_PII` | unset = PII off (default; `pii` requests get 400 `pii_not_enabled`; the `/ui` page shows "PII detection is not enabled"). `1` on the **QA app only**, synthetic files only, until the Entra + network gate is met |
| `BD_ENABLE_URL_INPUT` | unset = off (default; JSON/URL requests get 400 `url_input_not_enabled`, no socket opened). `1` on the **QA app only** (`IDP-Barcode-detector-qa`), synthetic blobs only |
| `BD_URL_ALLOWED_HOSTS` | default `*.blob.core.windows.net`; comma list of exact hosts or `*.suffix` (narrow it to your storage account host, e.g. `<account>.blob.core.windows.net`) |
| `BD_PII_MAX_PAGE_CHARS` / `BD_PII_MAX_LINE_CHARS` / `BD_PII_MAX_MATCHES_PER_PAGE` | `200000` / `2000` / `500` (defaults; operational caps, all-or-nothing per page, they never select types) |
| `BD_ISOLATE` | leave unset or `1` (the worker process isolation also applies to PII) |
| `BD_RENDER_DPI` | `300` (default; `400` improves very small codes at about 1.8x the time) |
| `BD_DEADLINE_S` | `180` (must stay below the 230 s platform limit) |
| `BD_MAX_PAGES` / `BD_MAX_BYTES` | `20` / `26214400` (defaults) |
| `BD_BLIND_TILES` | unset (`1` adds a slow thorough pass for very small or faint codes) |
| `BD_CONTROL_STRIP` | unset = on. Finds the print/mail control strip (a row spanning at least 65% of the page width that matches at least 3 of: 7-digit prefix, job code, dd/mm/yy date, "Page x of y", facility batch, 16-24 digit tracking id; rows with "Statement Date:", "facsimile" or "not an original" are skipped) and its wrapped sub-code; returns pixel-tight `other` boxes with `source: "control_strip"` and no text, which the viewer's redaction blacks out. `0` turns it off |
| `BD_CONTROL_STRIP_CV_FALLBACK` | unset = on: when the text layer finds no strip (always on scanned pages) the strip is looked for from ink geometry alone (OpenCV, no OCR). `0` = text layer only (scanned pages then get no strip boxes) |
| `BD_CONTROL_STRIP_BOX_STYLE` | `fields` (default, one box per token) or `strip` (one box for the row plus one for the sub-code) |
| `BD_STORAGE_CONNECTION_STRING` | unset = Azure Storage source off. Set to a Key Vault reference holding the storage connection string |
| `BD_STORAGE_CONTAINER` | the container with the PDFs (required when the connection string is set) |
| `BD_STORAGE_PREFIX` | optional folder inside the container, e.g. `incoming/` |
| `BD_STORAGE_REFRESH_S` | `300` (default; how often the open page re-lists the container, minimum 30) |
| `BD_VIEWER_MAX_DPI` / `BD_VIEWER_DEFAULT_DPI` | viewer app only: `300` / `150` (defaults) |

Templates with every setting: `local.settings.json.example` (detect app) and `viewer_app/local.settings.json.example`
(copy to `local.settings.json` for `func start`; that file is git- and deploy-ignored).

## Deploy (only when authorised)

### 1. Create the Function Apps (once)

```powershell
$rg = "<resource-group>"; $loc = "eastus"; $sa = "<hoststorageaccount>"
az group create -n $rg -l $loc
az storage account create -n $sa -g $rg -l $loc --sku Standard_LRS     # the Functions host's own storage
# Detect app and viewer app: Flex Consumption, Linux, Python 3.12
az functionapp create -n <app-name>    -g $rg -s $sa --flexconsumption-location $loc --runtime python --runtime-version 3.12 --instance-memory 2048
az functionapp create -n <viewer-name> -g $rg -s $sa --flexconsumption-location $loc --runtime python --runtime-version 3.12 --instance-memory 2048
```

### 2. Settings (Azure Storage source + the usual BD_* settings)

```powershell
# Connection string in Key Vault, referenced from the app (give the app's managed identity "Key Vault Secrets User").
az keyvault secret set --vault-name <vault> -n bd-storage-conn --value "<storage connection string>"
foreach ($app in "<app-name>", "<viewer-name>") {
  az functionapp identity assign -n $app -g $rg
  az functionapp config appsettings set -n $app -g $rg --settings `
    "BD_STORAGE_CONNECTION_STRING=@Microsoft.KeyVault(SecretUri=https://<vault>.vault.azure.net/secrets/bd-storage-conn/)" `
    "BD_STORAGE_CONTAINER=<container>" "BD_STORAGE_PREFIX=" "BD_STORAGE_REFRESH_S=300" "BD_PREWARM=1"
}
az functionapp config appsettings set -n <app-name> -g $rg --settings "BD_ENABLE_QA_PAGE=1"   # QA app only
```

### 3. Publish

```powershell
# Detect app (from the repository root; .funcignore keeps tests, docs, viewer_app and samples out)
func azure functionapp publish <app-name> --python --build remote
# Viewer app: build the self-contained package, then publish it
python scripts/build_viewer_package.py --check
Push-Location dist/viewer_app; func azure functionapp publish <viewer-name> --python --build remote; Pop-Location
```

### 4. Verify

```powershell
python scripts/smoke_test.py --url https://<app-name>.azurewebsites.net --key <function key> --storage   # --storage: BD_STORAGE_* set
# Viewer: open https://<viewer-name>.azurewebsites.net/viewer, paste the function key; the Azure Storage panel lists the PDFs
```

Further smoke-test variants (QA app):

```powershell
func azure functionapp publish <app-name> --python --build remote
python scripts/smoke_test.py --url https://<app-name>.azurewebsites.net --key <function key>
python scripts/smoke_test.py --url https://<qa-app>.azurewebsites.net --key <function key> --qa-page --pii   # QA app with PII on
python scripts/smoke_test.py --url https://<qa-app>.azurewebsites.net --key <function key> --qa-page --pii --sas-url "<SAS of a synthetic PDF blob>"   # QA app with BD_ENABLE_URL_INPUT=1
```

Without `--sas-url` the smoke test expects URL input to be off (JSON refused with 400 `url_input_not_enabled`, or 415). With
`--sas-url` it checks the allow-list refusal, the malformed-body refusal, a real fetch of the synthetic blob, that the URL is not
echoed, and that plain `http` is refused. The SAS is never printed by the script (it is visible in the process list while it runs; use a short-lived one).

Deploy to a staging slot first; the smoke test checks health, key enforcement, a known QR (decoded text and tight box),
schema 1.1, a clean 422 for bad input, the `output=image` picture (PNG, and the `invalid_output` / `invalid_dpi` /
`invalid_page` codes), the `images=true` page pictures (a decodable PNG per ok page, absent by default, `invalid_images`), PII behaviour, that the removed routes (`/api/pii-types`, `/review`, `/api/ui/*`, `/static/qa.js`) are 404 and that no UI is served (pass `--qa-page` for the QA app, which expects
the QA page and its two assets at `/ui`; pass `--pii` when `BD_ENABLE_PII=1`, otherwise it expects PII to be refused with 400
`pii_not_enabled`). The PII checks use a generated synthetic PDF and print check names only. The "refused without a key"
checks are meaningful only against Azure (Core Tools does not enforce keys locally).

**Rollback of the Azure Storage source.** Delete (or unset) `BD_STORAGE_CONNECTION_STRING` and restart: the storage routes return
404 `storage_not_configured`, the pages show "Could not list Azure Storage" and uploads keep working. Rotate the storage key if
the connection string may have leaked.

**Rollback of URL input.** Delete (or unset) `BD_ENABLE_URL_INPUT` on the QA app and restart: JSON/URL requests return 400
`url_input_not_enabled` at once and raw-PDF uploads are unaffected. Revoke or let the test SAS expire.

**Rollback.** PII is a deployment switch and a per-request option: unset `BD_ENABLE_PII` (and `BD_ENABLE_QA_PAGE`) and
restart to turn it off at once; barcode behaviour and the 1.0 fields are unchanged either way. The route/image-output change
(`docs/change-endpoints-and-render.md`) is rolled back by redeploying the previous package (settings are unchanged). To return to the previous
build, redeploy the previous package or swap the staging slot back. A consumer that strictly checks
`schema_version == "1.0"` must be updated to accept `1.1` (additive).

## Readiness checklist

| Check | Status |
|---|---|
| Automated tests (detection, API, privacy canary, security, hardening, benchmark model) | Pass (see the final run in the hand-over) |
| Deployment package builds from a clean folder and runs standalone | Pass (`scripts/package_check.py`) |
| Real Azure Functions host (Core Tools) serves the API on Windows | Pass |
| False marks on the 16 sample PDFs | None left: only decoded DataMatrix and numeric lines |
| Behaviour on Linux (spawn-based worker inside the Azure host) | **Not verified.** Run the smoke test on a staging slot before production |
| Load and memory test on the chosen SKU | **Not done** |
| Accuracy on real documents (recall, precision) | **Not measured:** needs your reviewed labels (local UI via `run_ui.cmd`, then `python -m barcode_detector.benchmark`) |
| Barcode types other than DataMatrix on real documents | Passes on synthetic PDFs only: your samples contain none |
| Legal: licence rulings (OpenCV bundles LGPL FFmpeg; pdfium dependency licences) | **Open** |
| Compliance: OneDrive location of sample data; earlier agent viewing of sample pages | **Open** |
| Security: authentication choice (function key vs Entra, network restriction) | **Open** |
| Windows memory ceiling for the worker | Not enforced (Linux Flex instance memory is the limit) |
| PII detection on Linux (spawn-based worker inside the Azure host) | **PII on Linux not verified.** Run `smoke_test.py ... --pii` on a staging slot |
| PII accuracy on real documents | **Not measured.** Only synthetic corpora were used (see `docs/plan/pii-evidence.md`); the benchmark script and p95/memory timing harness were not built in this iteration |
| Compliance and Security sign-off for PII (OQ-21), Entra authentication and network restriction | **Open.** The QA page and PII may process **synthetic** files only until closed |
| QA page manual checklist (C1 to C20 in `docs/plan/pii-evidence.md`) | **Not yet run in a browser** |

## Operations

- Limits: 20 pages, 25 MB, 180 s per request. Pages not finished in time come back `not_processed` and `complete=false`.
- Errors (JSON `{"error": {"code", "message"}}`, never containing document content): 400 `empty_body`, 413 `too_large`,
  415 `unsupported_media_type`, 422 `invalid_pdf` / `too_many_pages`, 504 `deadline_exceeded`, 500 `internal_error`.
  PII option errors, all 400 with fixed messages that never echo the input: `invalid_pii_type`, `invalid_pii_option`,
  `pii_raw_requires_type`, `pii_not_enabled`. A page can carry `pii.status = error` (`pii_failed` / `pii_limit_exceeded`)
  and then `complete` is `false`. Image-output errors (`output=image`): 400 `invalid_output`, `invalid_page`, `invalid_dpi`,
  `invalid_images` (also for `images=true`);
  422 `page_not_available`; 500 `render_failed` (fixed messages, input never echoed).
- A crashed or killed worker marks the page `error`; the request still returns what was finished.
- Nothing is written to disk and no document is retained after the response. PII values are never logged or stored;
  responses are `Cache-Control: no-store`. Logging is counts-only.
