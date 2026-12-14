---
title: "PRD: Barcode Detector (Azure Function App + local Validation UI)"
status: approved
created: 2026-12-10
updated: 2026-12-10
---

> **Approval record.** Approved by the designated product approver (the requesting user, via explicit answer in session) on 2026-12-10, against the draft revision with SHA-256 `21a06f45d44568edf6c1abf9d51c39b214740ca60d95cf1d64504bd87a95164d` (file as reviewed, `status: draft`). Decisions made at approval, folded in below without changing requirement IDs: FR-8 and FR-12 kept; OQ-2 resolved (design for born-digital and scanned pages); OQ-3 resolved (proposed limits accepted, tunable once measured); OQ-4 endpoint authentication deferred to the deployment gate; licence review (ZXing-C++, OpenCV) deferred to before release. Remaining open questions are non-blocking for architecture. `status: approved` is a product approval of requirements, not of architecture, plan or deployment.

# PRD: Barcode Detector

**Summary.** An internal developer tool: a synchronous HTTP endpoint (Python 3.12 Azure Function App, open-source libraries only) that finds barcodes in PDF documents and returns, per page, tight coordinates plus decode details, and a local-only Validation UI used to build and review the Ground Truth that measures accuracy. Accuracy targets (recall >= 98%, precision >= 95%, box IoU >= 0.85) are user-accepted but adjustable. They cannot yet be validated for 1D, QR, PDF417 or size/scan-quality variety, because the current sample set is thin on those (see 7.3 and OQ-2, OQ-11). Azure deployment is not authorised.

**Status of this document.** Approved by the designated product approver (the requesting user, self-declared in session) on 2026-12-10; see the approval record at the top of this file. This is a product approval of requirements only. Source of requirements: `docs/elicitation-notes.md` (user-confirmed as capturing intent, 2026-12-10). Items marked "Confirmed" there are requirements here; items marked [ASSUMPTION], [NOTE FOR PM] or listed in Open Questions are not confirmed.

---

## 0. Document Purpose

This PRD defines what the Barcode Detector must do and the conditions under which it is acceptable, so architecture, spec and test planning can start from one agreed capability list. It does not prescribe implementation; technical rationale and rejected alternatives are in `docs/prd-barcode-detector-addendum.md`. Stakes: internal tool, no consumer-facing output, but it processes consumer-PII documents (credit-card statements), so data handling rules are binding.

## 1. Vision

Any Provana engineer can send a PDF to one endpoint and get back exactly where every barcode is (page, tight polygon, box) and what it says when readable, with measured, reproducible accuracy and no consumer data leaving approved boundaries.

## 2. Target User

**Operator** (single role): an IDP engineer/developer at Provana who calls the endpoint, reviews detections in the local Validation UI, and runs the Benchmark Run. The Operator may also be a downstream IDP service calling the endpoint; no end consumer ever uses it.

[NOTE FOR PM] The consuming downstream process (what is done with the coordinates) is not described by the user. See OQ-12.

### 2.1 Jobs To Be Done

- When a document arrives, I need to know which pages carry barcodes and their exact location, so downstream steps can crop, decode or mask them.
- When I change the detector, I need a repeatable accuracy number against a reviewed Ground Truth, so I know whether I made it better or worse.
- When I review detections, I need to see them drawn on the page and fix wrong ones, so the Ground Truth is trustworthy.

### 2.2 Non-Users

End consumers, collection-agency staff and any external client. No hosted or multi-tenant access is in scope.

### 2.3 Key User Journeys (light, illustrative)

- **UJ-1 Detect.** Priya, an IDP developer, POSTs a statement PDF to the endpoint and reads back per-page detections, including one small DataMatrix that could not be decoded but is still located. (Persona name is illustrative.)
- **UJ-2 Review and build Ground Truth.** Priya opens the local Validation UI on the same PDF, sees detections overlaid on the rendered pages, deletes a false hit, draws a missed code, and saves coordinate-only labels.
- **UJ-3 Benchmark.** After changing a setting, Priya runs the Benchmark Run on the Sample Set and sees recall, precision and IoU against the targets.

## 3. Glossary

Each term is defined once and used verbatim throughout.

| Term | Definition |
|---|---|
| **Operator** | The single user role in 2: a Provana IDP engineer or an internal downstream service acting for one. |
| **Detection Endpoint** | The synchronous HTTP POST endpoint of the Function App that accepts a PDF and returns Detections. |
| **Detection** | One reported item on one page: a located Barcode, or an Other-type line, with its fields (FR-2). |
| **Barcode** | A machine-readable code of any Symbology (1D such as Code128 and Code39, QR, DataMatrix, PDF417, others). |
| **Symbology** | The encoding family of a Barcode (e.g. QR, DataMatrix, Code128). |
| **Other-type Detection** | A Detection of an OCR/MICR-font numeric line. It is not a Barcode; it is reported with type `other`. |
| **Polygon** | Four corner points of a Detection, in Page Points, top-left origin. |
| **Bounding Box** | The axis-aligned rectangle enclosing the Polygon, in Page Points, top-left origin. |
| **Page Point** | 1/72 inch PDF unit. All geometry is expressed in Page Points, origin at the top-left of the page. |
| **Render DPI** | The resolution at which a page is rasterised for detection. Pixel coordinates in a Detection are at this resolution. |
| **Decoded** | A Detection whose content was read successfully (`decoded=true`); otherwise `decoded=false`. |
| **Confidence** | A numeric score per Detection expressing how likely it is a true Detection. Semantics: OQ-8. |
| **Ground Truth** | The reviewed set of true Barcodes and Other-type lines per page for the Sample Set. Holds coordinates and type only, never decoded text. |
| **Candidate Label** | A Detection proposed by the detector that the Operator has not yet confirmed or corrected. |
| **Sample Set** | The 16 consumer credit-card statement PDFs (64 pages) in `Barcode_detector/Sample data`. They contain PII and stay local. |
| **IoU** | Intersection over Union of a Detection's Bounding Box and a Ground Truth box. |
| **Validation UI** | The local-only interface that overlays Detections on rendered pages for review and correction. |
| **Benchmark Run** | A repeatable execution that scores Detections against the Ground Truth and reports recall, precision and IoU versus the targets. |

## 4. Features

### Feature F1: Detection Endpoint

**Description.** One synchronous POST that takes a PDF and returns all Detections, page by page, in a documented JSON contract.

**FR-1. Submit a PDF.** The Operator can POST a PDF to the Detection Endpoint and receive the full result in the same HTTP response. Realizes UJ-1.

Consequences (testable):
- A valid multi-page PDF returns HTTP 200 and JSON for all pages.
- A request that is not a PDF, or is a corrupt/encrypted PDF, returns a 4xx with the error model of FR-8, not a 5xx.
- No Blob trigger or asynchronous mode exists in v1.
- [ASSUMPTION: pages with zero Detections appear in the response as an entry with an empty list, so "no barcode" is distinguishable from "page not processed".]

Out of scope: page-image (PNG/JPG) input, pending OQ-10.

**FR-2. Detection fields.** The Operator can read, for every Detection: 1-based page number, type, Polygon, Bounding Box, pixel values at the Render DPI, page width and height, `decoded` flag, Confidence, and the decoded text when `decoded=true`. Realizes UJ-1.

Consequences (testable):
- Every field above is present in each Detection; decoded text is absent (or null) when `decoded=false`.
- Page numbers start at 1 and match the PDF page order.
- `type` carries the Symbology for Barcodes and `other` for Other-type Detections. [ASSUMPTION: Symbology values are a closed, documented enumeration (e.g. `qr`, `datamatrix`, `code128`, `pdf417`); the value for a located code whose Symbology cannot be determined is OQ-9.]

**FR-3. Geometry.** The Operator can rely on geometry in Page Points with top-left origin, plus pixel values at the Render DPI. Realizes UJ-1, UJ-2.

Consequences (testable):
- Polygon has exactly 4 points; Bounding Box encloses the Polygon.
- Response states page width and height in Page Points and the Render DPI used, so pixel-to-point conversion is reproducible.
- On a PDF whose page has a non-zero `/Rotate` or non-standard crop box, drawn Detections still land on the visible code. [ASSUMPTION: rotation and crop-box handling is in scope because wrong origin handling is the commonest source of coordinate error; confirm via OQ-2.]
- Bounding Box vs Ground Truth meets the IoU target in SM-3.

**FR-4. One Detection per code.** The Operator receives at most one Detection per physical code, with no duplicate or overlapping Detections of the same code. Realizes UJ-1.

Consequences (testable):
- On the Sample Set, no two Detections on one page of the same code overlap above a threshold. [ASSUMPTION: "overlap" is judged by IoU between Detections; threshold set during build and recorded; see OQ-7.]
- A Barcode printed once is never reported twice because it was decoded by two methods or at two scales.
- Legitimately adjacent but distinct codes are not merged (tested with at least one page holding two distinct codes, per the coverage gap in OQ-11).

**FR-5. Undecodable codes still returned.** The Operator receives a Detection with `decoded=false` and a Confidence for any located code that cannot be decoded. Realizes UJ-1.

Consequences (testable):
- A deliberately blurred or truncated code in the test set yields a Detection with `decoded=false` and no decoded text.
- The Benchmark Run counts these Detections toward recall and precision identically to decoded ones.

**FR-6. Decoded text returned to caller.** The Operator receives the decoded text in the HTTP response when `decoded=true`. Realizes UJ-1.

Consequences (testable):
- Decoded text appears only in the response body and nowhere else (see FR-9).
- Text is returned exactly as decoded, with no normalisation beyond the encoding declared in the response schema. [ASSUMPTION]

**FR-7. Other-type lines.** The Operator receives OCR/MICR-font numeric lines as Detections of type `other`, separate from Barcodes. Realizes UJ-1.

Consequences (testable):
- Other-type Detections have the same geometry fields as Barcodes and are never reported with a Barcode Symbology.
- Filtering the response by `type != other` returns only Barcodes.
- Required format or minimum length of an Other-type line is undefined (OQ-6). Until decided, [ASSUMPTION: any OCR/MICR numeric line is reported, and test expectations for it are recorded as non-binding].

**FR-8. Documented contract and error model.** The Operator can rely on a published response schema, a schema version field and a machine-readable error model. Realizes UJ-1.

Consequences (testable):
- Response JSON validates against a published schema in the repo; contract tests fail on drift.
- Every error response carries a stable error code and a human-readable message and never includes document content or decoded text.
- [ASSUMPTION: versioning via a `schema_version` field; breaking changes bump the version. Endpoint auth scheme is OQ-4; nothing in this PRD assumes one.]

### Feature F2: Data Protection

**Description.** Documents contain consumer PII. These FRs make the detector safe to run on them.

**FR-9. No decoded text in logs or telemetry.** The Operator (and a reviewer) can verify that decoded text never appears in logs, traces or telemetry. Realizes UJ-1.

Consequences (testable):
- After running the Sample Set, a search of all application logs and telemetry output for any decoded value returns no match (log inspection step in the acceptance test).
- Request logs hold only non-content metadata (e.g. request id, page count, duration, counts). [ASSUMPTION: filename is also withheld from logs because filenames in this Sample Set may carry account identifiers; confirm with Compliance.]
- Error messages and exception traces contain no document content.

**FR-10. No external calls.** The Detection Endpoint processes a PDF without calling any external or offshore service. Realizes UJ-1.

Consequences (testable):
- With outbound network blocked in a test environment, every FR in F1 still passes.
- Dependency list contains no SDK that phones home or requires an online licence check.

**FR-11. No credentials in repo or configuration.** The repository and its configuration files contain no credentials, keys or connection strings. Realizes UJ-1.

Consequences (testable):
- A secret scan of the repo and config files reports zero findings in the acceptance check.

**FR-12. No retention of uploaded documents.** The Detection Endpoint does not retain the uploaded PDF or its page renderings after the response is returned. Realizes UJ-1.

Consequences (testable):
- After a request completes, no PDF bytes or page images from it remain on disk or in a store the service controls.
- [ASSUMPTION: stateless processing is wanted; not stated by the user. Retention policy for any temp files is for Compliance, OQ-5.]

### Feature F3: Validation UI (local only)

**Description.** A UI on the Operator's machine that shows what the detector found, so a human can judge it and build the Ground Truth.

**FR-13. Overlay Detections on pages.** The Operator can open a local PDF in the Validation UI and see Detections drawn over the rendered pages, obtained by calling the same Detection Endpoint. Realizes UJ-2.

Consequences (testable):
- The UI makes the same request to the same endpoint contract as any other client (no private detection path).
- The UI runs on the developer machine against local files and is not deployed or hosted anywhere (see CON-4).
- Each overlay is distinguishable by type and `decoded` state; Detections are placed correctly against the page (verified on a page with a known code position).

**FR-14. Review, correct and save labels.** The Operator can confirm, delete, add and adjust Detections in the Validation UI and save the result as Ground Truth. Realizes UJ-2.

Consequences (testable):
- The saved Ground Truth contains page, type and geometry only; it contains no decoded text and no page images. (This follows the confirmed sample-PII handling decision.)
- The Operator can add a Barcode the detector missed; the saved Ground Truth is distinguishable (per item) between "detector proposed, confirmed", "detector proposed, corrected" and "added by Operator". [ASSUMPTION: needed so the Benchmark Run can detect circular labelling; see SM-C3.]
- Ground Truth files can be stored in the repo without containing PII, but are not committed until Compliance sign-off (OQ-5).

### Feature F4: Benchmark

**Description.** A repeatable accuracy measurement against the Ground Truth.

**FR-15. Benchmark Run.** The Operator can run a Benchmark Run over the Sample Set (or any Ground Truth set) and get recall, precision and IoU reported against the targets. Realizes UJ-3.

Consequences (testable):
- Output reports recall, precision, IoU summary, and pass/fail versus each target, plus per-type (Symbology and `other`) breakdown. [ASSUMPTION: per-type breakdown is needed to expose the coverage gap in 7.3.]
- Output reports counts of Ground Truth items per type so a thin category is visible.
- The Benchmark Run is deterministic: two runs on unchanged code and data give identical numbers.
- Output holds coordinates, counts and metrics only, no decoded text (FR-9).
- Matching rule between Detections and Ground Truth items is OQ-7.

## 5. Non-Goals (Explicit)

- No Blob-trigger or asynchronous/batch processing in v1.
- No hosted or multi-user Validation UI.
- No commercial or closed-source SDK (Dynamsoft or any other).
- No decoding-quality guarantees: locating a code is the product; decoding is best effort (FR-5).
- No Azure deployment, infrastructure code or environment provisioning (not authorised).
- No handling or extraction of document content other than Barcode and Other-type location and decode.
- No redaction, cropping or downstream processing of located codes.

## 6. MVP Scope

[NOTE FOR PM] No MVP cut or phasing was elicited; the user confirmed one set of requirements. The split below only separates confirmed items from the rest and does not invent a staging.

### 6.1 In scope (confirmed)

FR-1 to FR-7, FR-9 to FR-11, FR-13 to FR-15, plus CON-1 to CON-5. FR-8 and FR-12 are PM-added candidates carried as [ASSUMPTION] (contract hygiene and the stateless data rule) and need owner confirmation.

### 6.2 Out of scope

Page-image input (OQ-10), anything in 5, any deployment, any extension of the Symbology set beyond what the chosen open-source libraries support, and any numeric performance commitment until OQ-3 is answered.

## 7. Success Metrics

Targets are the user-accepted adjustable values. They are not a commitment until the Ground Truth in 7.3 exists.

| ID | Metric | Target | Validates |
|---|---|---|---|
| SM-1 | Recall (Detections matching a Ground Truth item / all Ground Truth items), all types combined and per type | >= 98% | FR-2, FR-3, FR-5, FR-7 |
| SM-2 | Precision (Detections matching a Ground Truth item / all Detections) | >= 95% | FR-4, FR-7 |
| SM-3 | Box IoU of matched Detections against Ground Truth | >= 0.85 [ASSUMPTION: applied to every matched pair as a minimum, or to the mean; to be chosen, OQ-7] | FR-3 |
| SM-4 | Duplicate/overlapping Detections of one code across the Sample Set | 0 | FR-4 |
| SM-5 | Occurrences of decoded text found in logs/telemetry after a full Sample Set run | 0 | FR-9 |
| SM-6 | Secret-scan findings and outbound external calls during a Benchmark Run | 0 | FR-10, FR-11 |
| SM-7 | Located-but-undecodable codes returned with `decoded=false` (share of Ground Truth codes located regardless of decode) | Reported; target none set | FR-5 |

### 7.1 Counter-metrics

| ID | Counter-metric | Counterbalances | Rule |
|---|---|---|---|
| SM-C1 | False Detections per page (and per page-type) | SM-1 (recall can be bought by loosening thresholds) | Recall gains are not accepted if SM-2 falls below target |
| SM-C2 | Processing time per page at the Render DPI used (p95), and peak memory per request | SM-1 (higher Render DPI raises recall for small codes but costs time and memory) | Numeric budget set after OQ-3; reported next to every recall number |
| SM-C3 | Share of Ground Truth items marked "added by Operator" and share "detector proposed, confirmed unchanged" | SM-1 (Ground Truth seeded by the detector can overstate recall) | Reported with every Benchmark Run; a high "confirmed unchanged" share triggers a full-page manual re-check of a sample |

### 7.2 Measurement basis

Metrics are computed by the Benchmark Run (FR-15) on a Ground Truth built from the 16 Sample Set PDFs and reviewed by the Operator in the Validation UI (FR-14). The designated product approver (the requesting user) is the reviewer. [ASSUMPTION: one reviewer; no second-reviewer agreement measure is required for an internal tool.]

### 7.3 Evidence gap (explicit)

- Analyst inspection covered only 7 of 64 pages from 5 of 16 files (about 11%). Everything seen was born-digital, 522x1008 pt, with a text layer; one small (~18x18 pt) DataMatrix was seen on three inspected pages; OCR/MICR lines and edge tick/corner marks were also seen; no 1D or QR codes were seen.
- Consequently the claims "detects 1D, QR, PDF417" and "small, large and other types" cannot be validated by the Sample Set alone, and SM-1 to SM-3 on the Sample Set say nothing about scanned documents, rotated pages, other issuers or other sizes.
- Needed: additional or synthetic non-PII test documents covering each Symbology, a range of sizes, rotations and scan qualities (OQ-11), and a complete inspection of all 16 files (the remaining 89% of pages).
- Until then, accuracy results must be reported as "on the Sample Set" and the per-type breakdown (FR-15) must show which types have too few Ground Truth items to support a claim.

## Adapt-In Clusters

### A1. Cross-Cutting NFRs

- Determinism: same PDF, same configuration, same output (supports FR-15).
- Coordinates are never silently clipped or rounded in a way that changes IoU above 0.01. [ASSUMPTION]
- Operability: errors are explicit; partial failure behaviour (one page fails) is OQ-13.

### A2. Constraints and Guardrails (Safety, Privacy, Cost)

- CON-1. Open-source libraries only; no Dynamsoft or other commercial SDK. Confirmed library direction: ZXing-C++ for decoding with OpenCV for localisation (technical rationale in addendum). Testable: dependency manifest and licence list contain no commercial or copyleft-restricted component.
- CON-2. Python 3.12 on a Linux Azure Function App in a US region. Testable: runtime and region setting in any future approved deployment definition.
- CON-3. PDF rendering uses pypdfium2 (sibling IDP projects use it); AGPL libraries such as PyMuPDF are excluded.
- CON-4. Validation UI is local-only, on the developer machine, against local files.
- CON-5. Azure deployment is not authorised. Any deployment, resource provisioning or sharing outside the local machine needs separate explicit approval.
- Cost: no cost target elicited. [NOTE FOR PM] See OQ-3.

### A3. Data Governance

- Residency: Provana and customer data stay in US data centres; never offshore (organisation constraint). Applies to any future deployment and to any third-party service (none permitted by FR-10).
- PII: the Sample Set contains consumer PII. Decided: samples stay local and are never committed; Ground Truth and test outputs hold coordinates only, no decoded text. Compliance sign-off is required before any sharing or committing of samples or labels (OQ-5).
- Logging: no decoded text in logs or telemetry (FR-9). No document content in error messages (FR-8).
- Retention: stateless service (FR-12, assumption).

### A4. Compliance and Regulatory (context only)

Provana operates in consumer finance and legal compliance, under frameworks including FDCPA, FCRA, TCPA, GLBA, SCRA and CFPB UDAAP, plus state licensing. This tool produces no consumer-facing content, so none of these is expected to impose a functional requirement on the detector, but it handles consumer credit-card statements, so PII handling and any sharing of samples or outputs must be reviewed by Legal and Compliance. This PRD states no legal conclusion. Open-source licence review is OQ-4 below (notes Q6) and also routes to Legal.

### A5. Developer Product / API Contracts

- Endpoint: a single synchronous POST accepting a PDF (FR-1), responding with JSON (FR-2, FR-3).
- Response schema: per-page list of Detections; fields per FR-2; includes Render DPI and page dimensions; schema version (FR-8).
- Error model: stable error codes, no content leakage (FR-8).
- Versioning: `schema_version` field (assumption, FR-8).
- Authentication: undecided (OQ-4); required before any deployment.
- Idempotency: the endpoint is read-only with respect to documents; repeated calls on the same PDF yield the same result (determinism).

### A6. Performance Budgets

No numbers were confirmed. All of the following are unset and tracked under OQ-3; none may be treated as agreed.

| Parameter | Value | Status |
|---|---|---|
| Max pages per request | 20 | Accepted by approver 2026-12-10; tunable once measured |
| Max file size | 25 MB | Accepted by approver 2026-12-10; tunable once measured |
| Latency per request / per page | p95 <= 10 s per page | Accepted by approver 2026-12-10; tunable once measured |
| Expected request volume | one request at a time | Accepted by approver 2026-12-10; tunable once measured |
| Render DPI | not set (candidates 300 or 400 only as examples) | OQ-2b / tune during build |

[NOTE FOR PM] A synchronous HTTP call has a platform response-time ceiling; see addendum for the unverified figure. This bounds the usable page count per request and is why OQ-3 blocks design sizing.

### A7. Language, Runtime and Dependency Policy

Python 3.12 (CON-2). Open-source only (CON-1). pypdfium2 for rendering; no AGPL (CON-3). ZXing-C++ and OpenCV are believed to be Apache-2.0 but this is unverified; Legal must confirm before release (OQ-4). Any additional dependency (for example an OCR component for Other-type lines) needs a licence check before adoption (OQ-6).

### A8. Integration and Dependencies

- Sibling IDP projects (same repository family) use Python 3.12 and pypdfium2; this project aligns with them.
- Consumes: PDFs from the Operator or an internal caller.
- Produces: JSON Detections, Ground Truth files (coordinates only), Benchmark reports.
- No external services (FR-10).

### A9. Stakeholders and Approvals

| Role | Who | Status |
|---|---|---|
| Product approver | Requesting user (self-declared) | Approval of this PRD: given 2026-12-10 (see approval record) |
| Security (auth, OQ-4) | Not named | Review needed before any deployment |
| Legal (licences, OQ-4) | Not named | Review needed before release |
| Compliance / Data owner (PII, OQ-5) | Not named | Sign-off needed before sharing or committing samples/labels |

## 8. Open Questions

"Notes ID" maps to `elicitation-notes.md`. "Blocks" states what the question blocks. Phase-blocking = unsafe to proceed to architecture without an answer or an explicit decision to accept the risk.

| # | Question | Owner | Blocks | Notes ID |
|---|---|---|---|---|
| OQ-1 | What does "log barcode" in the original request mean (assumed "large/long")? | User | Nothing (all Symbologies in scope) | Q1 |
| OQ-2 | RESOLVED 2026-12-10 (approver): design for BOTH born-digital and scanned pages, including rotation. Accuracy on scans is reported separately and stays unproven until test documents exist (OQ-11). Still open: other issuers; Render DPI (300 vs 400), tuned on samples. | Engineering for DPI | Nothing for architecture | Q2, Q5 |
| OQ-3 | RESOLVED 2026-12-10 (approver accepted proposals): 20 pages, 25 MB, p95 <= 10 s per page, one request at a time (see A6). Cost ceiling still unset. | User / Product | Nothing for architecture | Q3 |
| OQ-4 | DEFERRED by approver: endpoint authentication (function key, Entra ID, other) is decided at the deployment gate, with Security. Licence review of ZXing-C++, OpenCV and any further dependency (believed Apache-2.0, unverified) is required before release, with Legal. | Security; Legal | Deployment gate / release; not architecture | Q4, Q6 |
| OQ-5 | May Ground Truth labels (coordinates only) and any samples be committed or shared, and what is the retention rule for temp files and test outputs? Compliance sign-off. | Compliance / Data owner | Committing labels or sharing samples | Q8 (residual) |
| OQ-6 | Does the Other-type need a defined format or minimum length? Is it expected to work on scanned pages, which may need an OCR component (dependency and licence)? Should edge tick/corner marks seen in samples be excluded? | User | Non-blocking for architecture, affects precision and dependency policy | Q9 (+ PM-added) |
| OQ-7 | How are Detections matched to Ground Truth (IoU match threshold, one-to-one matching) and how is the IoU target applied (every pair vs mean)? What overlap threshold defines a duplicate (FR-4)? | User / Engineering | Benchmark definition; before SM sign-off | PM-added |
| OQ-8 | What does Confidence mean (calibrated probability or relative score) and what scale? | User / Engineering | Non-blocking | PM-added |
| OQ-9 | What `type` value is returned for a located code whose Symbology cannot be determined? | User / Engineering | Non-blocking; affects contract | PM-added |
| OQ-10 | Is page-image (PNG/JPG) input in scope for v1? | User | Non-blocking (currently out of scope) | Q10 |
| OQ-11 | Where do additional or synthetic non-PII test documents come from, covering 1D, QR, PDF417, other Symbologies, small and large sizes, rotations and scan qualities? Who completes the review of all 16 files? | User / Product | Validation of SM-1 to SM-3 beyond the sample type (phase-blocking for accuracy claims, not for starting architecture) | PM-added (gap from Q2, A2, A3) |
| OQ-12 | What downstream process consumes the coordinates (crop, decode, mask) and does it need anything else in the contract? | User | Non-blocking; may change the contract | Notes "business problem" |
| OQ-13 | On partial failure (one page cannot be rendered or processed), does the endpoint fail the whole request or return the other pages with a per-page error? | User / Engineering | Contract design | PM-added |

Phase-blocking for architecture: none remaining (OQ-2 and OQ-3 resolved, OQ-4 deferred to the deployment gate by the approver). OQ-11 blocks accuracy claims, not architecture.

## Change log (after approval)

Recorded 2026-12-10 from the owner's explicit answers during architecture; these resolve or narrow items above and are carried by the approved architecture (`docs/architecture-barcode-detector.md`). They do not change requirement IDs.

- **OQ-13 resolved:** on a page failure or an exhausted time budget the endpoint returns HTTP 200 with per-page `status` (`ok`, `error`, `not_processed`) and a top-level `complete` flag (affects FR-1, FR-8).
- **FR-7 / OQ-6 / OQ-2 narrowed for the first build:** Other-type lines come from the PDF text layer on born-digital pages. On scanned pages the response reports `other_lines: not_available` until an OCR adapter is built (second build, after its licence review). Barcode detection on scanned pages is unaffected. SM-1 and SM-2 for `other` are therefore measured on born-digital pages only until then.
- **OQ-9 provisional:** a located code of undetermined symbology uses the type value `unknown`, defined in the response schema.
- **OQ-8 provisional:** Confidence is a relative score in [0, 1] produced only by the fusion stage; its meaning stays open.
- **OQ-3 refinement:** the default request deadline is 180 s (below the 230 s platform ceiling), so in the worst case trailing pages return `not_processed`.
- **OQ-5 addition (Compliance, raised by the owner):** the Sample data sits in a OneDrive for Business folder (cloud-synced). Whether that meets the US-only residency and approved-environment rules, and whether prior agent viewing of 7 sample pages during discovery was within policy, are with Compliance. No agent views the sample PDFs from now on.

## 9. Assumptions Index

Every inline [ASSUMPTION] is listed. None is confirmed.

| # | Assumption | Where |
|---|---|---|
| AS-1 | "Log barcode" means "large/long" (notes A1). | OQ-1 |
| AS-2 | The Sample Set is representative of production; inspection covered about 11% of pages (notes A2). | 7.3, OQ-2 |
| AS-3 | The ~18 pt DataMatrix is the smallest target (notes A3). | 7.3 |
| AS-4 | Pages with zero Detections appear as an empty entry. | FR-1 |
| AS-5 | Symbology `type` values are a closed documented enumeration. | FR-2 |
| AS-6 | Rotation and crop-box handling is in scope. | FR-3 |
| AS-7 | Overlap for FR-4 is judged by IoU between Detections; threshold recorded. | FR-4 |
| AS-8 | Decoded text is returned unnormalised. | FR-6 |
| AS-9 | Other-type: report any OCR/MICR numeric line until OQ-6 is answered. | FR-7 |
| AS-10 | Versioning via `schema_version`. | FR-8 |
| AS-11 | Filenames are withheld from logs. | FR-9 |
| AS-12 | Stateless processing; no retention of uploads or renderings. | FR-12 |
| AS-13 | Ground Truth items carry provenance (confirmed / corrected / added). | FR-14 |
| AS-14 | Per-type breakdown in the benchmark output. | FR-15 |
| AS-15 | IoU target applied per matched pair or mean (to be chosen). | SM-3 |
| AS-16 | One reviewer; no second-reviewer agreement measure. | 7.2 |
| AS-17 | Coordinate rounding does not change IoU by more than 0.01. | A1 |
