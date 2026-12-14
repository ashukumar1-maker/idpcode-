---
name: Barcode Detector
type: architecture-spine
purpose: build-substrate
altitude: feature
paradigm: 'pure-core library with thin adapters (hexagonal), raster-first pipeline'
scope: 'Python 3.12 detection core, Azure Function HTTP adapter, local validation UI server and benchmark CLI for the approved PRD docs/prd-barcode-detector.md'
status: approved
created: '2026-12-10'
updated: '2026-12-10'
binds: [FR-1, FR-2, FR-3, FR-4, FR-5, FR-6, FR-7, FR-8, FR-9, FR-10, FR-11, FR-12, FR-13, FR-14, FR-15, CON-1, CON-2, CON-3, CON-4, CON-5]
sources: ['docs/prd-barcode-detector.md', 'docs/prd-barcode-detector-addendum.md', 'docs/elicitation-notes.md']
companions: []
---

# Architecture Spine — Barcode Detector

> Revision 2 (2026-12-10): incorporates an independent architecture review and an independent security review of revision 1. Revision 2 itself was not re-reviewed.
>
> **Approval record.** Approved by the designated product/technical owner (the requesting user, via explicit answer in session) on 2026-12-10, against revision 2 with SHA-256 `127777bf4c80583d3d5c4b292c9e39e2ff2199494bf991af18f861103cea6a83` (file as reviewed, `status: draft`). Open items carried with the approval: the Sample-data residency question is with Compliance, raised by the owner (see Deferred); endpoint authentication, telemetry sink, hosting plan, OCR adapter and licence rulings remain deferred as listed. Approval of architecture does not authorise deployment, resource creation, code or dependency installation outside the approved plan gates.

## Design Paradigm

**Hexagonal: one stateless, deterministic `detect(pdf_bytes, config) -> DetectionResult` core, driven by thin adapters.** Detection is raster-first: each page is rendered once and every pass works on that raster.

| Layer | Directory | Owns |
| --- | --- | --- |
| Core | `src/barcode_detector/core/` | geometry, render, passes, fusion, other-type lines, limits, models, sensitive text, telemetry, settings |
| Ground-truth model | `src/barcode_detector/groundtruth/` | Ground Truth schema, reader/writer, shared by the UI server and the benchmark; imports `core.models` types only |
| Adapters | `src/barcode_detector/adapters/azure/`, `adapters/ui_server/` | HTTP and filesystem edges only; no detection logic |
| Benchmark | `src/barcode_detector/benchmark/` | matching, metrics, report, CLI |
| Static UI | `ui/` | vendored HTML/JS, no build step |

```mermaid
graph LR
  AZ[adapters/azure<br/>function_app.py] --> CORE[core public API<br/>detect only]
  BM[benchmark CLI] --> CORE
  BM --> GTM[groundtruth model]
  UIS[adapters/ui_server] --> GTM
  UIS --> GEO[core.geometry + core.render<br/>display only]
  UIS -. HTTP proxy .-> AZ
  UI[ui/ static JS] -. HTTP .-> UIS
  GTM --> MODELS[core.models types]
  CORE --> GEO
  CORE --> PASSES[passes: decode, localise]
  CORE --> FUSE[fusion]
  CORE --> LINES[other_lines LineSource port]
  CORE --> TEL[telemetry allow-list]
```

Dependency rule: solid arrows are the only permitted imports; dotted arrows are runtime HTTP calls, not imports. The core imports no adapter, no web framework and no Azure SDK. `core/__init__` exports `detect`, the result models and the `geometry`/`render` modules only; it must not re-export the pipeline internals. The UI server may import `core.geometry` and `core.render` for display, never the pipeline. An import-boundary test enforces all of this.

## Invariants & Rules

### AD-1 — Single detection path in a pure core [ADOPTED: user chose raster-first]

- **Binds:** FR-1, FR-13, FR-15
- **Prevents:** a hidden second detection path in the UI or benchmark that drifts from the endpoint
- **Rule:** All detection lives behind `core.detect`. The Azure adapter and the benchmark call it. The UI reaches detection only through the Azure endpoint (via the loopback proxy). An import-boundary test fails on any other route.

### AD-2 — `geometry` is the sole owner of the page frame and every coordinate transform

- **Binds:** FR-2, FR-3, SM-3, A1
- **Prevents:** each pass or line source inventing its own origin, rotation, crop-box or rounding handling, and conversion bugs that corrupt IoU
- **Rule:** The page frame is the visible page after `/Rotate` and crop box, top-left origin, in Page Points. Only `core.geometry` performs transforms: raster pixels to frame, and PDF user space (bottom-left origin, as produced by the text layer) to frame. The pixel scale is computed per axis as `frame_pt / raster_px` from the actual raster size (never `72 / DPI` alone, because pdfium rounds the raster size). Coordinates are typed (`Px`, `PdfUser`, `Pt`); passes emit `Px`, `LineSource` adapters declare their own type, and results are `Pt`. Polygons are clamped to the frame (never silently clipped) and serialised to a fixed precision of 0.01 pt. A unit test proves round-trip error stays below the A1 limit on rotated and cropped pages. The response states visible-frame width and height in points and the Render DPI.

### AD-3 — Render once with pypdfium2; all passes emit base-raster pixels [ADOPTED: CON-3]

- **Binds:** FR-2, FR-3, CON-3
- **Prevents:** per-pass coordinate spaces (tiles, upscales) leaking into results
- **Rule:** Each page is rendered once at the base Render DPI. Passes that tile, upscale or invert map their polygons back to base-raster pixels before returning. PyMuPDF and other AGPL renderers are excluded. pdfium form-filling and JavaScript are never initialised. Caller bytes are never passed to `imdecode`, `imread` or any other image decoder; the only decoder of caller input is the PDF engine.

### AD-4 — Decode and localise are ports; `fusion` is the only stage that merges, drops or scores

- **Binds:** FR-2, FR-4, FR-5, SM-2, CON-1
- **Prevents:** duplicate suppression or confidence scattered across passes, non-deterministic ordering, adjacent distinct codes merged, flooding precision with false regions
- **Rule:** Passes return raw candidates with provenance (pass id, scale, tile). Only `fusion` merges, discards and produces `confidence`, a provisional relative score in [0, 1] whose meaning is settled under OQ-8. Pass order is sequential and fixed: (1) full-page zxing-cpp decode, all formats; (2) overlapping tiles, upscaling and an inverted pass for small codes; (3) OpenCV region candidates not covered by earlier results, re-decoded at higher scale. Pass-3 candidates that still fail to decode are emitted as `decoded=false` only if they pass configured shape, contrast and edge-mark-exclusion rules, so that undecoded regions do not flood precision. The "same code" test is IoU at or above `fusion_iou_threshold` AND (same decoded text OR at least one side undecoded); a decoded candidate beats an undecoded one. Distinct adjacent codes with different decoded text are never merged. pylibdmtx is not a dependency unless a spike shows zxing-cpp misses the known small DataMatrix.

### AD-5 — Other-type lines use a separate port and enum; text layer first

- **Binds:** FR-1, FR-7, OQ-6
- **Prevents:** `other` sharing the Symbology enum or code path, OCR becoming a hard dependency of the barcode path, and a silent empty list on pages that were never checked
- **Rule:** `LineSource` is a port returning Other-type detections with a declared coordinate type (AD-2). The first build ships only the text-layer adapter. A page has a usable text layer when pdfium text extraction returns at least `text_layer_min_chars` characters (configurable). Each page in the response carries `other_lines: checked | not_available`; scanned pages report `not_available` until the OCR adapter exists, so an empty list is never ambiguous. Font-name, shape (minimum characters, digit ratio, aspect ratio) and edge-mark exclusion rules live in config. A hidden OCR layer on a scan can defeat font-name detection; this residual risk is accepted and recorded. The OCR adapter is built second, after its licence review. Barcode detection on scanned pages is unaffected.

### AD-6 — Determinism

- **Binds:** FR-15, SM-4, A1
- **Prevents:** run-to-run drift that makes benchmarks meaningless
- **Rule:** Exact `==` dependency pins with hashes in a project-owned lock, fixed pass order, a single-threaded core with OpenCV and numpy thread counts pinned to 1, no randomness, and a configuration hash echoed in every result. Benchmark numbers are authoritative only from the Linux target environment; Windows runs are development only and covered by a parity check. The benchmark disables the deadline guard and fails if any page is not `ok`.

### AD-7 — One versioned response contract with per-page status [ADOPTED: user chose per-page status]

- **Binds:** FR-1, FR-2, FR-8, OQ-13, OQ-8, OQ-9
- **Prevents:** divergent response shapes, ambiguity between "no barcode" and "not processed", error text leaking content, divergent type enums
- **Rule:** One JSON Schema in `schemas/response.schema.json` is the single source for the response and for the `type` enum (closed; includes a provisional `unknown` for a located code of undetermined symbology, pending OQ-9). `schema_version` versions it. HTTP 200 carries per-page `status` (`ok`, `error`, `not_processed`), the `other_lines` field (AD-5) and a top-level `complete` flag. Request-level failures use stable error codes with human-readable messages that never contain document content. Native parser failures on malformed PDFs map to a 4xx at the adapter. Contract tests validate every response and error against the schema.

### AD-8 — Bounded work: one `limits` module, subprocess isolation and a deadline guard

- **Binds:** FR-1, A6, OQ-3
- **Prevents:** an unbounded or hostile request overrunning the platform ceiling or exhausting memory, and limits enforced inconsistently
- **Rule:** `core.limits` is the only place limits are defined or checked, in order: body size 25 MB (the adapter checks both `Content-Length` and the actual `len(body)`; any host-level limit is confirmed in the plan); page count 20 (rejected after open); a per-page raster pixel cap before render; a cap on total derived pixels per page (tiles, upscales, inversions); caps on tile count and candidate count per pass; a per-page time budget; and `request_deadline_s`, default 180 s, checked between pages and passes with the remaining pages returned `not_processed`. Because native calls cannot be interrupted, page processing runs in a spawned worker subprocess with a hard kill, a memory ceiling and no network; a killed or crashed page becomes `status=error`, not a 5xx. `host.json` sets `functionTimeout` below the 230 s platform ceiling and request concurrency to 1 ("one request at a time" is enforced, not assumed). The 230 s HTTP ceiling is treated as hard; any change to the page cap or per-page budget needs owner approval. The 20 pages at p95 10 s budget (200 s) exceeds the 180 s default deadline in the worst case, in which case trailing pages return `not_processed` with `complete=false`.

### AD-9 — Stateless processing

- **Binds:** FR-12
- **Prevents:** uploaded PDFs or page images persisting on disk or in caches
- **Rule:** The core opens PDFs from bytes and holds bitmaps in memory only, one page at a time. No `tempfile`, no on-disk cache, no cache keyed by document content, and the UI server keeps no page-image cache on disk. The worker subprocess is configured so that crash dumps are disabled. A test compares temp-directory listings and the working-directory tree before and after a request and fails the build on any write. Platform request buffering and the Windows pagefile are outside our control and are recorded as accepted risks for Compliance.

### AD-10 — Sensitive text is typed; every output channel goes through one allow-list

- **Binds:** FR-6, FR-9, SM-5
- **Prevents:** decoded text, filenames or document content reaching logs, traces, error messages or test artefacts
- **Rule:** Decoded text lives in a `Sensitive` wrapper with redacted `repr` and `str`, unwrapped only by the response serialiser. One `core.telemetry` module accepts only typed records (ids, counts, durations, enums); free-form log calls are banned elsewhere by test. Every handler (Azure adapter, UI server, benchmark CLI, worker subprocess) has a catch-all that maps exceptions to stable error codes; raw exception text is never emitted. The stdlib `http.server` `log_message` and `handle_error` are overridden. Third-party loggers are capped at WARNING. Filenames never appear in logs, URLs, CLI output or pytest ids: documents are referred to by content hash. The canary test runs known values, including fault-injection cases whose exception text contains the canary, through the system and greps stdout, stderr, host logs, JUnit output and `.pytest_cache`. Benchmark reports hold aggregates and coordinates only, enforced by the same canary.

### AD-11 — Frozen environment settings, no secrets in v1 [ADOPTED pattern: sibling `Settings.from_env`]

- **Binds:** FR-11, A1
- **Prevents:** credentials or tuning values scattered through code
- **Rule:** A frozen `Settings` loaded from prefixed environment variables, with a config hash. No secrets exist in v1. Data locations (Sample data, ground truth, manifest, benchmark output) are given by environment variables, never hard-coded, and must resolve to git-ignored paths. `.env`, `local.settings.json` and key files are git-ignored and a secret scan runs in the acceptance check. Any Application Insights connection string is configuration for the deployment gate, not stored in the repo.

### AD-12 — No network in the core

- **Binds:** FR-10, CON-1
- **Prevents:** a dependency or call that phones home or checks a licence online
- **Rule:** The core and its dependencies perform no network I/O. A test with sockets blocked runs the F1 requirements. The dependency licence manifest lists no commercial SDK and records every copyleft or LGPL component bundled in a wheel (for example FFmpeg in OpenCV wheels) for Legal's ruling on CON-1.

### AD-13 — Local-only validation UI with a hardened loopback server

- **Binds:** FR-13, FR-14, CON-4
- **Prevents:** a hosted UI, CDN calls, other local web pages driving the server, path traversal, XSS from decoded text, and PII leaving the machine
- **Rule:** The UI is static HTML and JS with vendored assets (a provenance record per asset: source, version, SHA-256), served by a stdlib-based Python server bound to `127.0.0.1`. The server enforces a Host allow-list, an Origin check and a per-launch random token on every non-GET request, and sends no CORS headers. Responses carry `Content-Security-Policy` with `default-src 'self'`, `frame-ancestors 'none'`, `base-uri 'none'` and `form-action 'none'`, plus `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. The proxy target is read from settings, restricted to loopback until the deployment gate, and `/detect` is forwarded unchanged. The browser sends PDFs as uploads; the server accepts no client file paths and reads PDFs only from a configured root with traversal protection. Ground-truth ids must match `^[0-9a-f]{64}$` and writes are validated against the Ground Truth schema, which has no text field. Decoded text is rendered with `textContent` only. Overlays are drawn in Page Points scaled to the displayed image. Only the UI server writes Ground Truth.

### AD-14 — Ground Truth and benchmark model

- **Binds:** FR-14, FR-15, SM-C3, OQ-7
- **Prevents:** PII in labels, circular-label inflation of recall, and matching rules hard-coded in code
- **Rule:** The shared `groundtruth` module owns the model. One JSON file per document, identified by the SHA-256 of the PDF bytes (never the filename), with a local git-ignored manifest mapping ids to paths (the manifest is itself sensitive). Per page: `page_index`, `width_pt`, `height_pt`, a `reviewed` flag and items. Per item: `type`, `polygon_pt` (4 points), `bbox_pt` and `provenance` (`proposed_confirmed`, `proposed_corrected`, `operator_added`). Decoded text and page images are never stored. Labels carry `gt_schema_version` plus the detector `schema_version` and config hash at proposal time. Matching and target parameters (`match_iou_threshold`, `one_to_one`, `iou_target_mode`, `dup_iou_threshold`, type agreement) live in one versioned benchmark config, values set under OQ-7; `dup_iou_threshold` must be at least `fusion_iou_threshold`, checked by a test. Benchmark reports include recall, precision, IoU, per-type counts, SM-C1 (false detections per page) and SM-C2 (p95 time per page and peak memory).

### AD-15 — Python 3.12 with verified, pinned dependencies [ADOPTED: CON-2 and sibling convention]

- **Binds:** CON-1, CON-2, CON-3
- **Prevents:** wheel mismatches between Windows development and the Linux target, unreviewed licences and unreviewed native code
- **Rule:** `requires-python >=3.12,<3.13`, exact pins with hashes (`--require-hashes`), own lock file, and a licence manifest. Each pinned wheel is confirmed for win_amd64 and manylinux x86_64 before adoption, and the bundled native libraries (pdfium, OpenCV, zxing-cpp) get a CVE lookup before the lock is frozen. The zxing-cpp pin is a version with confirmed wheels until a newer one is verified.

### AD-16 — Authentication seam denies by default

- **Binds:** FR-8, OQ-4
- **Prevents:** auth logic leaking into the core, and an anonymous endpoint that returns decoded text reaching any non-local environment
- **Rule:** The Azure adapter exposes one `authenticate(request)` hook that denies by default; the route's `auth_level` is `FUNCTION`. Anonymous access is permitted only when an explicit local-development setting is on and the listener is bound to loopback. A test fails if the route is anonymous outside that mode. The Core Tools local listener binding and key behaviour are confirmed in the plan. The UI proxy will need to hold a credential once the endpoint requires one; that is decided at the deployment gate (OQ-4).

### AD-17 — Test layers and PII-free CI [ADOPTED pattern: sibling `real_data` marker]

- **Binds:** FR-9, FR-10, FR-15, OQ-11
- **Prevents:** Sample Set files or decoded values entering CI, accuracy claims without coverage, and a skipped real-data suite going unnoticed
- **Rule:** Unit tests on synthetic generated PDFs (also the source for OQ-11 coverage); contract tests through the adapter against the schema; the privacy canary and fault-injection cases; the network-blocked run; the import-boundary test; and benchmark runs behind a `real_data` marker that skips when data is absent and reports the skip count in the run summary. CI contains no Sample Set files and runs on Linux as well as Windows. A pre-commit and CI check rejects any staged `*.pdf` or Ground Truth file.

### AD-18 — Observability sink is the platform logger, content-free

- **Binds:** FR-9, SM-5, SM-C1, SM-C2
- **Prevents:** default platform telemetry capturing request bodies, query strings or exception text, and untracked performance cost
- **Rule:** The only runtime output is the typed records of `core.telemetry` (request id, page count, per-page duration, peak memory, counts, status enums) written through the platform logger. `host.json` sets the host log level to Warning and disables body/query capture in any telemetry integration. Which sink is used (for example Application Insights) is decided at the deployment gate and must not capture content.

## Consistency Conventions

| Concern | Convention |
| --- | --- |
| Naming | Python `snake_case`; packages under `src/barcode_detector`; JSON fields `snake_case`; `type` values from the closed enum in `schemas/response.schema.json` plus `other` for Other-type |
| Data & formats | Geometry in Page Points, top-left origin, 4-point polygon plus axis-aligned bbox, 0.01 pt precision; pixels at the stated Render DPI; pages 1-based in the API and 0-based `page_index` in Ground Truth files; ids are content hashes; errors are `{code, message}` with stable codes |
| State & cross-cutting | No mutable global state; settings frozen; errors mapped at every handler edge; output only through `core.telemetry`; no network; no disk writes in the core |

## Stack

| Name | Version |
| --- | --- |
| Python | 3.12 (Linux target, Windows development) |
| Azure Functions runtime / Python programming model | v4 / v2 (decorator, `function_app.py`) |
| pypdfium2 | 5.15.2 |
| zxing-cpp | 3.2.0.post1 (confirmed cp312 abi3 wheels; newer 3.2.2 unverified) |
| opencv-python-headless | 5.1.0.95 (PyPI latest; wheel parity and CVEs to confirm at lock) |

Verification record (2026-12-10): zxing-cpp licence and wheel list from PyPI; pypdfium2 and OpenCV versions and licences from PyPI; HTTP 230 s ceiling, 210 MB request limit, Linux Consumption status and hosting options from Microsoft Learn (`learn.microsoft.com/azure/azure-functions/functions-scale`); Python 3.12 on runtime v4 and the v2 model from Microsoft Learn (`functions-reference-python`, `functions-versions`); zxing-cpp Python API from `wrappers/python/zxing.cpp` in the zxing-cpp repository.

## Structural Seed

```text
Barcode_detector/
  function_app.py          # Azure adapter entry (v2 model)
  host.json                # functionTimeout < 230 s, concurrency 1, log level Warning
  pyproject.toml           # exact pins + hashes, requires-python >=3.12,<3.13
  schemas/                 # response.schema.json (incl. type enum), ground_truth.schema.json
  src/barcode_detector/
    core/                  # geometry, render, passes/, fusion, other_lines/, limits, models, sensitive, telemetry, settings, pipeline
    groundtruth/           # shared Ground Truth model
    adapters/azure/        # request parsing, auth hook, error mapping
    adapters/ui_server/    # loopback server, /detect proxy, ground-truth writer
    benchmark/             # matcher, metrics, report, CLI
  ui/                      # vendored static HTML/JS + provenance record, no CDN
  tests/                   # unit, contract, canary, offline, import-boundary, real_data
  docs/                    # PRD, architecture, notes
  Sample data/             # PII, git-ignored, never committed
```

```mermaid
flowchart LR
  PDF[PDF bytes] --> OPEN[open + limits]
  OPEN --> PAGE[per page, in worker subprocess: render once]
  PAGE --> P1[pass 1: full-page decode]
  P1 --> P2[pass 2: tiles, upscale, invert]
  P2 --> P3[pass 3: OpenCV candidates not yet covered + re-decode]
  OPEN --> TXT[LineSource: text layer, PdfUser coordinates]
  P3 --> FUSE[fusion: merge, score]
  FUSE --> GEO[geometry: px and PdfUser to Page Points]
  TXT --> GEO
  GEO --> OUT[versioned JSON + per-page status]
```

**Deployment and environments:** Deferred (see below). Local development runs the Function App with Azure Functions Core Tools; no cloud resources are created by this architecture.

## Capability → Architecture Map

| Capability / Area | Lives in | Governed by |
| --- | --- | --- |
| FR-1, FR-8 endpoint, contract, errors | `adapters/azure`, `schemas/` | AD-1, AD-7, AD-8, AD-16 |
| FR-2, FR-3 fields and geometry | `core.geometry`, `core.models` | AD-2, AD-3 |
| FR-4 one detection per code | `core.fusion` | AD-4 |
| FR-5 undecodable located | `core.passes` (OpenCV pass), `core.fusion` | AD-4 |
| FR-6 decoded text | `core.models`, serialiser | AD-7, AD-10 |
| FR-7 Other-type lines | `core.other_lines` | AD-5 |
| FR-9 no decoded text in logs | `core.telemetry`, `core.sensitive` | AD-10, AD-18 |
| FR-10 no external calls | whole core | AD-12 |
| FR-11 no credentials | `core.settings` | AD-11 |
| FR-12 no retention | `core`, adapters | AD-9 |
| FR-13, FR-14 validation UI | `ui/`, `adapters/ui_server`, `groundtruth/` | AD-13, AD-14 |
| FR-15 benchmark | `benchmark/` | AD-6, AD-14, AD-17 |
| CON-1, CON-2 | dependency manifest | AD-12, AD-15 |
| CON-3 | `core.render` | AD-3 |
| CON-4 | `adapters/ui_server`, `ui/` | AD-13 |
| CON-5 | plan gates | Deferred |
| SM-C1, SM-C2 | `benchmark/`, `core.telemetry` | AD-14, AD-18 |

## Deferred

- **Hosting plan and environments** (Flex Consumption, Premium, Dedicated, Container Apps): deployment is not authorised and CON-2 only fixes Linux, Python 3.12 and a US region. Linux Consumption is retired for new apps.
- **Endpoint authentication scheme** (OQ-4): decided at the deployment gate with Security; AD-16 holds the seam and the default-deny behaviour.
- **Telemetry sink** (for example Application Insights): decided at the deployment gate; AD-18 fixes only the content-free rule.
- **Sample-data location and residency (Compliance, new item):** the Sample data folder sits in a OneDrive for Business location, which is cloud-synced with recycle-bin retention. Whether that meets the US-only residency and approved-environment rules is unverified and needs a Compliance ruling; the options are a non-synced, encrypted local path via the data-location environment variables (AD-11) or written approval for the current location. Ground-truth and benchmark output paths follow the same ruling.
- **Render DPI value** (300 or 400): tuned on samples; AD-3 fixes only that it is a single base value.
- **OCR engine, licence and the scanned-page adapter for Other-type lines**: second build after licence review.
- **pylibdmtx fallback**: only if a spike shows zxing-cpp misses the known small DataMatrix.
- **Confidence meaning** (OQ-8), **matching and IoU values** (OQ-7), **final `unknown` type semantics** (OQ-9): values set in config and the schema before the benchmark is signed off.
- **Binary payload rule for FR-6** (text versus base64 bytes): decided in the response schema during specification.
- **Page-image input** (OQ-10): out of scope for v1.
- **Licence rulings** for opencv-python-headless (bundled LGPL FFmpeg), pypdfium2 dependency licences and zxing-cpp: Legal, before release. CON-1 wording ("no copyleft-restricted component") may need Legal's reading against bundled LGPL components.
- **Remaining dependency pins** (`azure-functions`, numpy, a JSON Schema validator, the lock tool, the secret-scan tool, the synthetic-PDF generator): chosen and verified in the plan.
- **Spikes before behaviour is frozen** (first plan tasks, not architecture inputs): whether zxing-cpp with `return_errors` reports a position for undecodable symbols (zxing-cpp documents `return_errors` for symbols with errors such as checksum failures, but a position for a fully undecodable symbol is unconfirmed); the known small DataMatrix at 300 versus 400 DPI; rotation and crop-box handling; PDF font-name access for MICR detection; Core Tools listener binding and key behaviour; host-level request body limit. AD-4 already carries the OpenCV fallback for the first.
