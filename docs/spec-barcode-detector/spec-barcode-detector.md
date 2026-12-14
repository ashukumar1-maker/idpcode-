---
id: SPEC-barcode-detector
title: "Spec: Barcode Detector (Azure Function App + local Validation UI)"
status: approved
mode: express
created: 2026-12-10
updated: 2026-12-10
companions:
  - conventions.md
  - stack.md
  - response-contract.md
  - failure-modes.md
  - compliance-references.md
  - ../prd-barcode-detector.md
  - ../architecture-barcode-detector.md
sources:
  - ../prd-barcode-detector.md
  - ../architecture-barcode-detector.md
  - ../elicitation-notes.md
  - ../prd-barcode-detector-addendum.md
---

> **Canonical contract.** This kernel is the canonical statement of what Barcode Detector must do. Companions elaborate it and may not contradict it; if they do, the kernel wins and the companion is corrected. The approved PRD (`../prd-barcode-detector.md`, including its post-approval change log) and the approved architecture (`../architecture-barcode-detector.md`, revision 2) are ADOPTED by reference, not copied: they remain the authority for requirement intent (FR/CON/SM ids) and design rules (AD ids). This spec is `status: draft` until the owner approves it. (The exact template wording of this blockquote was not available to the author; the owner or parent should replace it with the canonical template text if it differs.)

# Why

Provana IDP engineers need to know where every barcode sits on every page of a consumer credit-card statement PDF, tightly, with measured and repeatable accuracy, without any consumer data leaving approved boundaries. This spec turns the approved PRD and architecture into testable capabilities and fixes the contract details the architecture left to specification. It does not change product intent.

# Capabilities

Each capability names the PRD requirements it realises. `intent` states WHAT; `success` states how it is proven. Automated success checks use synthetic generated PDFs only; no automated check opens, reads or displays a Sample Set PDF.

**CAP-1 Synchronous detection request** (FR-1; AD-1, AD-7)
- intent: a caller sends one PDF to one endpoint and receives the complete result for every page in the same HTTP response, with each page accounted for.
- success: a valid synthetic 20-page PDF returns HTTP 200 whose `pages` length equals the page count and every page carries a `status`; a page with no barcodes is `status=ok` with an empty `detections` list; a non-PDF body, a corrupt PDF and an encrypted PDF each return a 4xx error body, never a 5xx.

**CAP-2 Detection record and geometry** (FR-2, FR-3; AD-2, AD-3)
- intent: each detection states its page, type, 4-point polygon and axis-aligned box in Page Points (top-left origin, after `/Rotate` and crop box), the same geometry in pixels at the stated Render DPI, the page's visible width and height, the `decoded` flag, a confidence and the decoded text when decoded.
- success: every field is present and schema-valid; the polygon has 4 points and the box encloses it; on synthetic pages with `/Rotate` of 0, 90, 180 and 270 and with a non-default crop box, the box of each placed code has IoU >= 0.85 with the known placement (PRD SM-3) and the A1 round-trip test shows coordinate error below 0.01 IoU change.

**CAP-3 One detection per physical code** (FR-4; AD-4)
- intent: a code printed once is reported once, however many passes or scales found it, while distinct adjacent codes stay distinct.
- success: on synthetic pages, a single code found by several passes yields exactly one detection; two distinct adjacent codes with different decoded text yield two; the duplicate count across the synthetic corpus is 0.

**CAP-4 Locate codes that cannot be decoded** (FR-5; AD-4)
- intent: a located code that cannot be decoded is still returned, with `decoded=false`, no text and a confidence, without flooding precision with non-barcode regions.
- success: a deliberately damaged synthetic code yields one detection with `decoded=false` and no text; synthetic pages carrying edge ticks, corner marks and text blocks yield no undecoded detection; the benchmark counts decoded and undecoded detections identically.

**CAP-5 Other-type lines** (FR-7; AD-5)
- intent: OCR/MICR-font numeric lines on born-digital pages are reported as type `other`, separately from barcodes, and every page states whether lines were checked.
- success: a synthetic page with a MICR-named font line returns an `other` detection with the same geometry fields; a synthetic scanned (image-only) page reports `other_lines=not_available`; filtering `type != other` returns barcodes only; no `other` detection carries a barcode symbology value.

**CAP-6 Versioned contract and error model** (FR-8; AD-7; OQ-13, OQ-9 provisional)
- intent: one published JSON Schema defines the response, the closed `type` enum (including provisional `unknown`), per-page `status`, `other_lines`, a top-level `complete` flag and the error body; the detail is in `response-contract.md`.
- success: every success and error response produced by the contract tests validates against `schemas/response.schema.json`; a change to the schema or the enum without a `schema_version` change fails a test; no error message contains document content or decoded text.

**CAP-7 Content-free outputs** (FR-6, FR-9; AD-10, AD-18)
- intent: decoded text appears only in the HTTP response body; logs, telemetry, errors, test artefacts and benchmark output never carry it, nor filenames.
- success: the canary test, which decodes known canary values and injects faults whose exception text contains them, finds zero occurrences in stdout, stderr, host and application logs, JUnit XML, `.pytest_cache` and benchmark output.

**CAP-8 Offline, secret-free and stateless operation** (FR-10, FR-11, FR-12; AD-9, AD-11, AD-12)
- intent: processing makes no network calls, needs no credentials and leaves no copy of the PDF or its renderings on disk.
- success: the F1 behaviours pass with sockets blocked in the parent and the worker; a secret scan of the repository reports zero findings; temp-directory and working-directory listings are identical before and after a request.

**CAP-9 Bounded work and deadline** (PRD A6, OQ-3; AD-8)
- intent: no request can exceed its size, page, pixel, tile, candidate, per-page-time or request-deadline limits; a page that crashes, hangs or exhausts memory is contained and reported, not propagated.
- success: over-limit bodies and page counts are rejected before processing; a page forced to hang or crash yields `status=error` and later pages still run; when the deadline (default 180 s, injected clock in tests) passes, the remaining pages are `not_processed` and `complete=false`; the HTTP response is 200 in these cases.

**CAP-10 Deny-by-default access seam** (AD-16; OQ-4 deferred)
- intent: the endpoint refuses callers unless an explicit local-development setting is on and the listener is loopback; the scheme itself is decided at the deployment gate.
- success: the route is function-level authenticated by default; a test fails if the route is anonymous outside local-development mode; the `authenticate` hook denies by default.

**CAP-11 Local Validation UI overlay** (FR-13; AD-13; CON-4)
- intent: an Operator opens a local PDF in a browser UI served from the developer machine and sees detections drawn on the rendered pages, obtained only through the same endpoint contract.
- success: the UI server binds `127.0.0.1` only, enforces Host, Origin and per-launch token checks and the security headers; overlays are computed from Page Points and are distinguishable by type and `decoded` state; decoded text is rendered with `textContent` only; no private detection path exists (import-boundary test).

**CAP-12 Review and save coordinate-only Ground Truth** (FR-14; AD-13, AD-14)
- intent: the Operator can confirm, delete, add and adjust detections and save them as Ground Truth that holds page, type, geometry and per-item provenance only.
- success: a saved file validates against `ground_truth.schema.json`, which has no text field and rejects one; ids are 64-hex content hashes; each item carries one of `proposed_confirmed`, `proposed_corrected`, `operator_added`; traversal and malformed ids are refused.

**CAP-13 Repeatable benchmark** (FR-15; AD-6, AD-14, AD-17)
- intent: the Operator runs one command over a Ground Truth set and gets recall, precision, IoU summary, per-type and per-page-kind breakdown, ground-truth counts, SM-4, SM-7, SM-C1 to SM-C3 and pass/fail against the targets, with coordinates, counts and metrics only.
- success: two runs on unchanged code and data produce identical numbers (timing fields excluded); a synthetic corpus with known ground truth reproduces the expected metrics; a non-`ok` page fails the run; the real-data suite reports how many tests it skipped.

# Constraints

- CON-1 Open-source libraries only; no commercial SDK (PRD). Bends design: ZXing-C++ plus OpenCV, dependency and licence manifests, no network in the core.
- CON-2 Python 3.12 on Linux in a US region (PRD). Bends design: `requires-python >=3.12,<3.13`; wheels must exist for the Linux target and the Windows development machine.
- CON-3 pypdfium2 renders; AGPL libraries excluded (PRD). Bends design: one render module; the PDF engine is the only decoder of caller input.
- CON-4 Validation UI is local-only (PRD). Bends design: loopback server, no CDN, no hosting.
- CON-5 No deployment is authorised (PRD). Bends design: no infrastructure code; the hosting, auth and telemetry choices stay at the deployment gate.
- SCN-1 Sample Set PDFs are consumer PII: they are never opened, viewed or logged by an agent or automated test, never committed, and appear only in operator-run steps with coordinate-only output. Bends design: synthetic generated PDFs for all automated tests; content-hash ids instead of filenames.
- SCN-2 The synchronous HTTP ceiling is 230 s and one request runs at a time (architecture AD-8). Bends design: a 180 s default request deadline and per-page isolation in a worker subprocess.
- SCN-3 Results are deterministic, and benchmark numbers are authoritative only from the Linux target environment (AD-6). Bends design: exact pins with hashes, fixed pass order, single-threaded core, a Windows/Linux parity check.
- SCN-4 No dependency is adopted without a verified wheel for both platforms, a CVE lookup and a licence record (AD-15). Bends design: the first plan milestone is a spike and decision-record milestone.

# Non-goals

- No Blob trigger, asynchronous or batch mode.
- No hosted or multi-user UI.
- No commercial or closed-source SDK.
- No decoding-quality guarantee: locating is the product, decoding is best effort.
- No Azure deployment, infrastructure code or resource provisioning.
- No OCR for scanned pages in the first build; no page-image (PNG/JPG) input.
- No redaction, cropping or other downstream processing of located codes.
- No choice of endpoint authentication scheme, telemetry sink or hosting plan.

# Success signal

The detector is accepted for the first build when: every CAP `success` check passes on Windows and on Linux with no unexpected skips (only platform-marker and `real_data` skips are expected); the canary, offline, import-boundary, secret-scan and stateless checks are green; the requirements-to-evidence table has no FR, CON or AD without evidence; and the Operator has run the benchmark and the UI locally on the Sample Set and recorded coordinates-only results. Accuracy statements are limited to "on the Sample Set and the synthetic corpus" until non-PII coverage exists for 1D, QR, PDF417, size and scan-quality variety (PRD 7.3, OQ-11). Meeting the PRD targets (recall >= 98%, precision >= 95%, IoU >= 0.85) is reported, not assumed.

# Assumptions

Unverified; each is also tracked in the plan.

- A-1 Decoded bytes are returned as `text` with `text_encoding` `utf-8` when the bytes are valid UTF-8, otherwise as base64 with `text_encoding` `base64`. This settles the architecture's deferred "binary payload rule for FR-6"; the owner should confirm.
- A-2 The request body is the raw PDF (`application/pdf` or `application/octet-stream`); multipart is not accepted.
- A-3 Error codes and HTTP statuses follow `response-contract.md`. A worker crash or timeout while opening a PDF is reported as `422 invalid_pdf`, because FR-1 requires 4xx for corrupt input and a native failure at open is indistinguishable from it.
- A-4 Numeric defaults are provisional starting values to be tuned on measured data: Render DPI 300 (final value from spike M0-T09), `fusion_iou_threshold` 0.5, per-page hard budget 30 s, raster pixel cap 40 million, derived pixels per page 400 million, tile cap 64 and candidate cap 200 per pass, benchmark `match_iou_threshold` 0.5.
- A-5 FR-2 "page width and height for every Detection" is met by the enclosing page object, not by repeating the values in each detection.
- A-6 The Validation UI needs no third-party JavaScript; its assets are first-party, with a provenance record (source, version, SHA-256) per file.
- A-7 Page `width_pt` and `height_pt` are the visible frame after `/Rotate` and crop box.

# Open Questions

Only genuinely unresolved items; owners are in the plan index.

- OQ-4 Endpoint authentication scheme: deployment gate, Security.
- OQ-5 Sample-data residency (OneDrive) and label commit/sharing: Compliance.
- OQ-6 Other-type line format and minimum length; edge-mark exclusion rule values.
- OQ-7 Matching IoU, one-to-one rule, how the IoU target is applied, duplicate threshold: values are config; owner sets them before benchmark sign-off.
- OQ-8 Meaning of confidence (provisional relative score in [0, 1]).
- OQ-9 Final semantics of the `unknown` type.
- OQ-11 Non-PII coverage documents for 1D, QR, PDF417, sizes, rotations and scan qualities; completing the review of all 16 sample files.
- OQ-12 Downstream consumer needs.
- SQ-1 Which CI platform runs the Windows and Linux jobs, and where the Linux target environment for authoritative benchmarks lives (WSL, container or hosted agent).
- SQ-2 Per-page hard time budget value and whether the Windows development memory ceiling may be best-effort (see `failure-modes.md`).
- SQ-3 Legal ruling on bundled LGPL components (for example FFmpeg in OpenCV wheels) against CON-1 wording.
