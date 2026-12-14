---
title: "PRD Addendum: Barcode Detector technical notes (non-binding)"
status: draft
created: 2026-12-10
updated: 2026-12-10
---

# Addendum: technical-how and rejected alternatives

Companion to `prd-barcode-detector.md`. Everything here is background for the architect. It is not a requirement and not approved. All technical claims below are unverified unless stated; the architect must verify.

## 1. Library direction (confirmed constraint) and rejected alternatives

| Option | Status | Note |
|---|---|---|
| ZXing-C++ (decode) + OpenCV (localisation) | Chosen by user | Believed Apache-2.0; unverified; Legal to confirm (PRD OQ-4). |
| Dynamsoft barcode-qr-code-sdk | Rejected by user | Commercial; open-source only (PRD CON-1). Online licence check would also conflict with PRD FR-10. |
| PyMuPDF | Excluded | AGPL; sibling IDP projects avoid it (PRD CON-3). |
| pypdfium2 | Chosen for rendering | Used by sibling IDP projects. |

Open point: ZXing-C++ returns decode results with positions, but the "locate even if not decodable" behaviour (PRD FR-5) and Other-type lines (FR-7) are unlikely to come from the decoder alone. OpenCV-style localisation or a separate component may be needed. If an OCR component is considered for MICR lines, it needs a licence check (OQ-6).

## 2. Rendering and DPI

- Pixel coordinates are at the Render DPI; Page Points = pixels x 72 / Render DPI. Origin conversion to top-left must account for PDF page rotation and crop box (PRD FR-3).
- Small codes (~18 pt) need enough pixels per module; higher DPI helps recall but costs time and memory (SM-C2). Candidate values 300 and 400 were mentioned only as examples; tune on the Sample Set and the additional test documents (OQ-2, OQ-11).
- Observed pages are 522x1008 pt (about 7.25 x 14 in), so a full page at 400 DPI is roughly 2900 x 5600 px; memory per page should be checked against the chosen hosting plan.
- The small DataMatrix may be vector or an inline image. Rendering at DPI should treat both identically, but this should be tested.

## 3. Duplicate suppression

Duplicates typically arise from multi-scale or multi-method detection returning the same code twice. Suppression should be on geometry overlap with a documented threshold (PRD OQ-7), taking care not to merge adjacent distinct codes (FR-4).

## 4. Ground Truth circularity

If Candidate Labels come from the detector, a reviewer may confirm them without hunting for missed codes, which inflates recall. Mitigations to consider: record provenance per label (FR-14), report SM-C3, and spot-check pages without Candidate Labels by full-page visual review.

## 5. Synchronous hosting limit (unverified)

Azure Functions HTTP-triggered calls are believed to have a hard response-time ceiling of about 230 seconds regardless of function timeout settings, which would cap pages per synchronous request. Verify against current Microsoft documentation before sizing (PRD OQ-3). Blob trigger and async patterns are out of scope in v1.

## 6. Sample-data handling

Samples are consumer PII: local only, never committed, no decoded text in Ground Truth or outputs. Sample filenames may contain account-like identifiers; avoid logging them (PRD FR-9, AS-11). Compliance sign-off is needed before sharing (OQ-5).
