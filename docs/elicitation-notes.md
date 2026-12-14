# Barcode Detector — Requirements Elicitation Inputs

> Status: CONFIRMED by the user as capturing product intent (2026-12-10). Not a PRD and not an approval of scope.
> Designated product approver: the requesting user (self-declared in session). Q7 resolved.
> Sample PII handling (Q8, partially resolved): samples stay local and are never committed; labels and test outputs hold coordinates only, no decoded text; Compliance sign-off still required before any sharing.
> Produced by `provana-discovery` (analyst synthesis, parent-checked against user answers).

**Summary:** Discovery inputs for an Azure Function App (Python 3.12, open-source only) that detects barcodes in PDF documents and returns tight coordinates. Scope of symbologies, library, coordinate format, UI, input mode and decode policy are user-confirmed. Accuracy targets are accepted as adjustable. Several decisions are open, including auth, volume and latency, DPI, licence review, sample-data handling, and the product approver.

## Sources and confirmed facts

Source key: **U** = user statement in this session; **A** = analyst visual inspection (partial, unverified); **O** = organisation constraint.

- U: Build an Azure Function App that detects barcodes in documents and returns exact page and coordinates plus other details. Coordinates must be tight, not overlapping.
- U: Candidate libraries the user found were Dynamsoft barcode-qr-code-sdk, ZXing and OpenCV. The user later decided on open-source only.
- U: Sample data is 16 PDFs in `Barcode_detector/Sample data`. The documents are consumer credit-card statements, which contain PII.
- U: Must detect small, large and other types of barcodes. An optional UI is wanted to validate detections.
- U: Runtime is Python 3.12 on a Linux Azure Function App in a US region. pypdfium2 is used for rendering, because sibling IDP projects use it and it avoids AGPL, so PyMuPDF is excluded. Azure deployment is not yet authorised.
- O: Customer data stays in US data centres, never offshore. No PII outside approved environments. No credentials in code.
- A (partial, unverified): Only 7 of 64 pages from 5 of 16 files were inspected.
  - All inspected pages are 522x1008 pt, born-digital, with a text layer.
  - A small ~18x18 pt DataMatrix appears at the left margin on p3 of 3069051_COS, p3 of 3721380_COS and p2 of 3649837_LAS. It may be vector or inline.
  - OCR/MICR-font numeric lines and edge tick/corner marks were also seen.
  - No 1D or QR codes were seen.

## Business problem and measurable outcomes

- Problem (U): Documents need barcodes located automatically, with exact page and tight coordinates. The consuming process is not described (open question).
- Candidate outcome targets (U accepted as "adjustable"): recall >= 98%, precision >= 95%, box IoU >= 0.85, measured against ground truth built from the 16 samples.
- Ground-truth process (U): candidate labels are produced from the samples and reviewed by the user in the local UI.
- Operational targets (max pages, file size, latency, volume): NOT yet asked or confirmed.

## Scope, business rules and constraints

Confirmed (U):
1. **Symbologies:** all, including 1D (Code128, Code39 and others), QR, DataMatrix and PDF417. OCR/MICR-font numeric lines are also reported, as a separate "other" type.
2. **Libraries:** open-source only, ZXing-C++ with OpenCV for localisation. Dynamsoft and any commercial SDK are not allowed.
3. **Coordinates:** 4-corner polygon in PDF points with top-left origin, plus an axis-aligned bbox. Page numbers are 1-based. Each result includes page width and height, and pixel values at the render DPI.
4. **Validation UI:** local-only, on the developer machine, against local files. No hosted UI.
5. **Input:** synchronous HTTP upload of a PDF, optionally a page image. The UI uses the same endpoint. Blob trigger is out of scope for now.
6. **Decode policy:** return the location even if the barcode cannot be decoded (decoded=false plus confidence). Return decoded text to the caller but never log it.
7. **Deployment:** not authorised. Any Azure deployment needs separate approval.

## Decisions, assumptions and open questions

**Assumptions (not confirmed):**
- A1: "log barcode" in the original request means "large/long". Non-blocking since all symbologies are in scope.
- A2: The samples are representative of production. Visual inspection covered about 11% of pages (7 of 64).
- A3: The ~18 pt DataMatrix is the smallest target. Unverified.

**Open questions:**

| # | Question | Owner | Blocking? |
|---|---|---|---|
| Q1 | What does "log barcode" mean? | User | No |
| Q2 | Do production documents differ from these statements (scans, other issuers, images, rotation)? | User / Product | Yes, for accuracy claims |
| Q3 | Max pages, file size, latency and expected volume? | User / Product | Yes, for design sizing |
| Q4 | Auth on the Function App endpoint (function key, Entra ID or other)? | User / Security | Yes, before any deployment |
| Q5 | Render DPI (e.g. 300 vs 400, small-code recall trade-off)? | Engineering, validated on samples | No, tune during build |
| Q6 | Legal review of open-source licences (ZXing-C++ and OpenCV believed Apache-2.0, not verified). | Legal / Compliance | Yes, before release |
| Q7 | Who is the designated product approver? | User | Yes, for scope approval |
| Q8 | May PII samples be used for ground-truth labelling and stored in a repo? | Compliance / Data owner | Yes, before labels or samples are committed |
| Q9 | Does the "other" OCR/MICR type need a defined format or minimum length? | User | No |
| Q10 | Is page-image input in scope for v1? | User | No |

## Feature/acceptance candidates

All are CANDIDATES for Product Management review. None is approved.

- C1: A POST endpoint accepts a PDF and returns JSON detections per page.
- C2: Each detection includes page (1-based), type, 4-corner polygon and bbox in points, pixel values at the render DPI, page width and height, decoded flag, confidence and, if decoded, the text.
- C3: A bbox is tight: IoU >= 0.85 against ground truth, and no overlapping duplicate detections of one code.
- C4: Undecodable codes are still returned with decoded=false.
- C5: Decoded text never appears in logs or telemetry (verifiable by log inspection).
- C6: OCR/MICR numeric lines are returned under a separate "other" type.
- C7: A local-only UI overlays detections on the pages for review and correction.
- C8: A benchmark run on the labelled samples reports recall, precision and IoU against the targets.
- C9: Processing makes no calls to external or offshore services.
- C10: No credentials are present in code or config in the repo.

## Ownership and handoff

- Evidence and questions go to Product Management. The product approver is not yet named (Q7). No PRD approval or delivery gate is advanced by this document.
- Escalations: Q4 (Security), Q6 (Legal), Q8 (Compliance, PII).
- Next: answer Q2, Q3, Q7 and Q8, and verify the sample inspection across all 16 files.
- Existing canonical PRD: none. BRD/product brief: not needed unless stakeholders require one.
- External board linkage: not linked.
