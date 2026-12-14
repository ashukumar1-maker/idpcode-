---
title: "PRD Change: Barcode Detector - PII and account-number detection (binding addendum)"
status: "APPROVED (requirements only) - 2026-12-11"
created: 2026-12-11
updated: 2026-12-11
amends: docs/prd-barcode-detector.md (status: approved, 2026-12-10)
---

> **Approval record.**
>
> | Field | Value |
> |---|---|
> | Approver | The requesting owner (session user, hrushikesh.pradhan), approving in the Copilot chat session. Role/title not stated; confirm if a different designated approver is required. |
> | Decision (approved / approved with changes / rejected) | Approved as written |
> | Date | 2026-12-11 |
> | SHA-256 of the draft revision reviewed | da2e637fdf4a3da0012f335dc306ad194a54212e030211d8f6cf70b1a86ec644 (file contents before this record was filled) |
> | Decisions made at approval (folded in without changing IDs) | Mixed documents, text layer only in release 1 (D2); rules/checksums only (D3); masked by default (D4); per-request configuration only (D5); counts-only logging (D6); QA with synthetic files only (D7) |
> | Open questions resolved, deferred or accepted as risk | OQ-14 to OQ-26 accepted at the recommended defaults stated in this file. OQ-4, OQ-6 and OQ-21 (Compliance/Security sign-off, Entra + network restriction) remain open and gate any real document. |
>
> Until this record is filled, nothing in this file changes the approved PRD, the approved architecture or any plan. When approved it is a product approval of requirements only, not of architecture, plan, test data or deployment, and not a Compliance, Security or Legal sign-off.

# PRD Change: PII and account-number detection

**Not to be confused with** `prd-barcode-detector-addendum.md`, which is non-binding technical background. This file is a **binding requirements change** once the owner approves it. It uses the base PRD's glossary (Page Point, Polygon, Bounding Box, Detection Endpoint, Operator, Render DPI, Confidence) verbatim. Latest existing IDs are FR-15, SM-7, SM-C3, CON-5, OQ-13 and AS-17; new IDs continue from them.

## 1. Summary and rationale

**Change.** Add an optional capability to the Detection Endpoint: find Account numbers and other personal information (**PII Matches**) in an uploaded PDF and return, per match, its type, page and location (same geometry as barcodes), a Confidence and a **masked** value. It is requested per call, is off unless requested, and stores nothing.

**Why.** Source: owner-confirmed decisions in session, 2026-12-11. The service already returns where machine-readable items are on consumer statements; the owner now also wants to know where personal data sits on the same pages. The stated downstream purpose is not described (see OQ-26); the contract is made coordinate-first, like barcodes, so any later crop, review or mask step can use it. This change does not itself redact.

**New term (glossary).** **PII Match**: one reported item on one page: a located piece of personal information of a **PII Type**, with fields per FR-17. A PII Match is not a Detection (FR-2) and never shares the Symbology `type` enumeration.

## 2. Owner-confirmed decisions (facts)

| # | Decision | Realised in |
|---|---|---|
| D1 | Detect Account numbers and other PII in PDFs; return page and coordinates in Page Points (same geometry as barcodes) per match. | FR-16, FR-17 |
| D2 | Documents are a mix of born-digital and scanned. Release 1 uses the PDF text layer only. Scanned/no-text-layer pages return pii status `not_available` (mirrors `other_lines`). OCR is deferred until its licence review (OQ-4/OQ-6) and is a separate approval. | FR-19 |
| D3 | Release 1 detection is rules, keyword proximity and checksums only (e.g. Luhn). No ML/NER. Names and addresses have lower recall; this limitation is stated. Proposed type list is owner-confirmable. | FR-20, OQ-14 |
| D4 | Each match returns type, page, polygon/bbox, Confidence, and the value masked by default (last 4 characters visible). Raw value only when the caller explicitly requests it. No redacted PDF (existing non-goal stays). | FR-17, FR-18 |
| D5 | Configurable per request only: the caller (QA page at `/ui`, and the API) selects PII types on each call. Nothing is saved server-side; no profile storage. | FR-16, FR-23 |
| D6 | Logs/telemetry carry counts per PII type only; never values, masked values or file names; nothing stored. Extends FR-9, FR-12 and the canary test. | FR-22, FR-23 |
| D7 | QA app is protected by function key only; synthetic/non-PII test files only; Entra authentication plus network restriction required before any real documents (OQ-4, `DEPLOYMENT.md`). Compliance and Security sign-off items are open. | CON-6, OQ-21 |

Proposals below are **not** confirmed; each is tagged [ASSUMPTION] with a recommended default and tracked in section 8 and section 10.

## 3. Scope and effect on the approved PRD

| Existing item | Effect of this change (on approval) |
|---|---|
| PRD 5 non-goal "No handling or extraction of document content other than Barcode and Other-type location and decode" | **Amended:** PII Matches from the PDF text layer are now in scope. Still excluded: any other content extraction (full text, tables, field extraction), and PII inside barcode payloads. |
| PRD 5 non-goal "No redaction, cropping or downstream processing of located codes" | **Unchanged**, and extended to PII Matches: no redacted PDF, no cropping. |
| PRD 5 non-goal "No decoding-quality guarantees" | Unchanged for barcodes. PII recall limits are stated in FR-20. |
| FR-1, FR-2, FR-3 | Unchanged. FR-3 geometry rules apply identically to PII Matches. Barcode and Other-type output is unchanged when PII is not requested. |
| FR-7 / AD-5 (`other_lines`, text layer first) | Pattern reused: the same text-layer gate decides `other_lines` and PII availability. OCR remains deferred (OQ-6). |
| FR-8 (contract, schema version) | **Amended** by FR-21: additive fields, `schema_version` bump, new error codes. |
| FR-9 (no decoded text in logs) | **Extended** by FR-22 to PII values, masked values and file names. |
| FR-12 (no retention) | **Extended** by FR-23 to PII results and request options. |
| FR-13 to FR-15 (local Validation UI, Ground Truth, Benchmark) | **Not extended** in release 1 (OQ-25). PII accuracy is measured on generated synthetic documents (FR-25). |
| CON-4 (Validation UI local-only) | The QA page at `/ui` is an owner-approved exception recorded in `DEPLOYMENT.md` (QA app only, function key, `BD_ENABLE_QA_PAGE`). That approval is not in the base PRD change log; this change records it there (section 11) and makes the QA page a consumer of PII options (FR-24). The local Validation UI stays local-only and `/review`, `/api/ui/*` stay off in Azure. |
| CON-5 (no Azure deployment authorised) | Unchanged. This change authorises no deployment, provisioning or use of real documents. |
| PRD A3 (data governance), A4 (compliance), A9 (stakeholders) | Amended by CON-6 and OQ-21: the service now processes PII as a function, not only as incidental content. |
| Success metrics SM-1 to SM-7, SM-C1 to SM-C3 | Unchanged. New SM-8 to SM-15 and SM-C4 to SM-C5 added (section 7). |

**Non-goals added by this change (release 1):** OCR or any image-based PII detection; ML/NER or any model; PII found inside barcode or Other-type payloads; redacted/masked PDF output; saved PII profiles, tenant settings or any server-side configuration; PII support in the local Validation UI and Ground Truth; persistence of any PII output anywhere; international (non-US) formats beyond IBAN unless OQ-15 says otherwise.

## 4. Functional requirements

Realizes new journey **UJ-4 Find PII.** An Operator (or downstream service) POSTs a PDF with the PII types wanted and reads back, per page, where each match is and a masked value. Persona names are illustrative.

### PII Types proposed for release 1 (owner-confirmable, OQ-14)

| `pii_type` | Meaning | Release-1 method (requirement level; architect verifies) | Expected recall |
|---|---|---|---|
| `account_number` | Account number | Digit string gated by nearby keyword (e.g. "Account", "Acct") | Higher |
| `bank_loan_number` | Bank/loan/reference number | Digit/alphanumeric string gated by keyword (e.g. "Loan", "Reference") | Higher |
| `ssn_tax_id` | SSN / Tax ID (EIN/ITIN) | Format pattern plus validity rules; keyword raises Confidence | Higher |
| `payment_card` | Payment card number | 13-19 digits, Luhn checksum | Higher |
| `routing_number` | ABA routing number | 9 digits, ABA checksum | Higher |
| `iban` | IBAN | Format plus mod-97 checksum | Higher |
| `phone` | Phone number | Pattern (US formats) | Medium-high |
| `email` | Email address | Pattern | Higher |
| `date_of_birth` | Date of birth | Date pattern gated by keyword ("DOB", "Date of Birth") | Medium |
| `drivers_license` | Driver's licence number | Alphanumeric pattern gated by keyword | Medium |
| `passport` | Passport number | Pattern gated by keyword | Medium |
| `postal_code` | ZIP / postal code | Pattern, Confidence raised by city/state context | Medium |
| `street_address` | Street address | Street-number-plus-suffix pattern | **Lower** |
| `person_name` | Person name | Label/keyword proximity only (e.g. "Name:", "Borrower"); no name dictionaries or NER | **Lower** |

### Feature F5: PII detection (extends F1)

**FR-16. Request PII detection per call.** The Operator can state, on each request to the Detection Endpoint, which PII Types to detect. Realizes UJ-4.

Consequences (testable):
- With no PII option, no PII detection runs and the response carries no PII Matches; barcode and Other-type output is byte-for-byte identical to the pre-change output apart from `schema_version` (FR-21). [ASSUMPTION A-18: PII is off unless requested; recommended default.]
- A request may name one or more PII Types from the closed list above. [ASSUMPTION A-19: an `all` shortcut is allowed, meaning every supported type; recommended.]
- An unknown PII Type, or an invalid option value, returns a 4xx with a stable error code and message that does not echo document content (FR-8, FR-21); no partial detection runs.
- Options apply to that request only. The next request starts from the default.
- Transport of options: [ASSUMPTION A-20: query parameters on `POST /api/detect` with the raw PDF as the body, e.g. a `pii` list and a `pii_raw` flag; recommended because the body contract stays unchanged.] See OQ-19.

**FR-17. PII Match fields.** The Operator receives, for every PII Match: `pii_type`, 1-based page number, Polygon, Bounding Box (Page Points, top-left origin, per FR-3), Confidence, and `value_masked`. Realizes UJ-4.

Consequences (testable):
- Geometry follows FR-3 on pages with non-zero `/Rotate` and non-standard crop boxes; the match lands on the visible text.
- A page with PII requested and no matches appears with an empty match list and pii status `checked` (distinguishable from `not_available`, FR-19).
- Multi-line values: [ASSUMPTION A-21: one PII Match per text line, no cross-line merging.] See OQ-23.
- A span may match more than one requested type (e.g. a 9-digit number as both `routing_number` and `account_number`); one match per type is reported and cross-type overlap is allowed. [ASSUMPTION A-22]
- Duplicate matches of the same type on the same span are not returned (FR-4 principle).
- Confidence semantics follow OQ-8 (relative score in [0, 1]); a checksum-valid, keyword-adjacent match scores higher than a pattern-only one. [ASSUMPTION A-23]

**FR-18. Masked by default; raw only on explicit request.** The Operator receives the value masked unless the request explicitly asks for raw values. Realizes UJ-4.

Consequences (testable):
- Default `value_masked` shows only the last 4 characters; every preceding alphanumeric character is replaced by a mask character; separators may be kept. [ASSUMPTION A-24: values of 4 or fewer characters are fully masked; the masking rule is uniform across types. See OQ-20.]
- A raw `value` field is present only when the request explicitly sets the raw option; otherwise it is absent (not null, not empty).
- Raw values appear only in the HTTP response body, never in any other channel (FR-22).
- Setting the raw option with no PII Type selected returns a 4xx.

**FR-19. Text layer only; scanned pages report not available.** Release 1 uses the PDF text layer only. Realizes UJ-4.

Consequences (testable):
- Each page carries a pii status: `checked` (text layer usable), `not_available` (no usable text layer, e.g. scanned), or `not_requested` (option absent). [ASSUMPTION A-25: status values and field name; architect names them in the schema.]
- The text-layer usability test is the same one used for `other_lines`, so a page cannot be `checked` for one and `not_available` for the other without a documented reason.
- A scanned page never returns an empty list in place of `not_available`.
- Barcode detection on scanned pages is unaffected.
- Page failure or exhausted time budget follows OQ-13: the page's own `status` (`error`, `not_processed`) takes precedence and no PII result is reported for that page; `complete` reflects it.
- Residual risk accepted: a hidden OCR text layer on a scan is treated as a text layer, so such pages may be `checked` with coordinates only as good as that layer.
- OCR is not built, selected or licensed under this change (OQ-6, OQ-4).

**FR-20. Rules, keyword proximity and checksums only; limits stated.** Release 1 detects PII by rules, keyword proximity and checksums only, with no ML/NER. Realizes UJ-4.

Consequences (testable):
- No model, NER or dictionary-based name list is used; a dependency list check confirms no new component without a licence check (CON-1, OQ-4).
- Types marked "lower" above (`street_address`, `person_name`) have lower recall by design. The API documentation and the QA page state: "Detection is rule-based on the PDF text layer. It can miss PII, especially names and addresses, and can flag non-PII. It is not a guarantee that a document is PII-free."
- Names not preceded by a recognised label are not detected; this is a documented, accepted gap, not a defect.
- Already-masked values in a document (e.g. `XXXX1234`): [ASSUMPTION A-26: reported only when keyword-adjacent and with reduced Confidence.] See OQ-24.
- Detection is deterministic (A1): same PDF and options give the same output.

**FR-21. Contract, schema version and compatibility.** The published response schema covers PII output, and existing consumers keep working. Realizes UJ-1, UJ-4. Amends FR-8.

Consequences (testable):
- PII fields are additive and optional; the schema stays a single source in the repo and contract tests cover default, PII-requested, raw-requested, `not_available`, and error responses.
- `schema_version` increases from 1.0. [ASSUMPTION A-27: minor bump to 1.1, emitted always so there is one response shape per version; recommended.] See OQ-18.
- A consumer that ignores unknown fields parses a default response unchanged. A strict 1.0 validator will see a new `schema_version` value; this is accepted. [ASSUMPTION]
- New stable error codes (e.g. invalid PII Type, raw option without type) with human-readable messages that never contain document content, PII values, or the offending parameter value.

### Feature F6: PII data protection (extends F2)

**FR-22. No PII in logs, traces or telemetry.** The Operator (and a reviewer) can verify that no PII appears outside the HTTP response body. Realizes UJ-4. Extends FR-9.

Consequences (testable):
- Logs and telemetry carry only: request id, page count, duration, and a **count per PII Type** (and optionally whether raw was requested, as a boolean). Never values, masked values, file names, or text snippets.
- Masked values are treated as sensitive for this purpose (last 4 characters are still PII).
- The canary test is extended: synthetic documents carrying known fake values of every PII Type, run with and without the raw option, including fault injection whose exception text contains the canary; grep of stdout, stderr, host logs, test output and caches finds neither raw nor masked values nor the file name.
- Error messages and exception traces contain no PII or document content (FR-8).
- Platform request logging may record the request URL; the option names and PII Type names are non-sensitive, and no option may carry a document value. [ASSUMPTION A-28]

**FR-23. Nothing retained; no server-side configuration.** The Detection Endpoint retains no PII output and stores no per-caller settings. Realizes UJ-4. Extends FR-12.

Consequences (testable):
- After a request completes, no PII values, masked values, match lists, extracted text or option choices remain on disk or in any store the service controls.
- No profile, preset, tenant or default-PII-types setting exists server-side; the only default is "off" (FR-16). The configuration surface adds no setting that selects PII types. (Operational limits and the QA-page switch are not PII configuration.)
- Extracted page text is held only in memory for the request.
- Verified by the same no-retention check as FR-12, extended to PII.

### Feature F7: QA page and test evidence

**FR-24. QA page supports PII options.** The QA page at `/ui` lets a tester choose PII Types (and the raw option) per request and view results. Realizes UJ-4. Constrains CON-4 exception.

Consequences (testable):
- The page calls `POST /api/detect` with the function key like any client; no private path, no anonymous detection path (FR-13 principle).
- Default on page load: no PII type selected. Selections are not stored in the browser (no cookies, local/session storage) or sent anywhere except the detect call.
- Results show masked values by default; the raw option is a separate, unticked-by-default control. [ASSUMPTION A-29: raw control is shown on the QA page, with the warning below; see OQ-20.]
- The page shows a visible notice: "QA use with synthetic or non-PII test files only. Do not upload real documents." and the FR-20 limitations text.
- Page script does not log PII values to the browser console.
- Available only where the QA-page switch is on (as in `DEPLOYMENT.md`); never in production.

**FR-25. Synthetic test corpus and PII benchmark.** PII accuracy and the privacy canary are tested on generated documents. Realizes UJ-4. Extends FR-15 in spirit; does not extend the Ground Truth tooling.

Consequences (testable):
- A generated corpus of synthetic PDFs with fake values and known positions covers every PII Type, born-digital text layers, rotated/cropped pages, scanned-style pages with no text layer, and multi-page files; no real consumer data is used. [ASSUMPTION A-30: recommended.]
- A PII-free canary set (documents with look-alike non-PII digits, dates and addresses) measures false positives.
- Expected positions come from the generator, not from the detector (avoids the SM-C3 circularity).
- The benchmark reports recall, precision and box IoU per PII Type and for `not_available` correctness; output holds counts and metrics only (FR-22).
- Deterministic: two runs on unchanged code and data give identical numbers.

## 5. Constraints and non-functional requirements

- **CON-6. Real documents gate.** No real consumer document may be sent to any endpoint with PII detection until (a) Microsoft Entra authentication plus network restriction (IP restriction or private endpoint) is in place (OQ-4, `DEPLOYMENT.md`), and (b) Compliance and Security sign-off in OQ-21 is recorded. Until then, function-key protection is sufficient for synthetic/non-PII test files only. Testable: deployment checklist; smoke/QA test files are synthetic.
- **CON-1 to CON-3, CON-5 apply.** Open-source only, Python 3.12, pypdfium2 text extraction, no deployment authorised. Any new dependency (e.g. a checksum or IBAN library) needs a licence check and is avoided where standard-library code suffices.
- **FR-10 applies:** no external call, no phone-home, for PII detection too.
- **Privacy:** PII values and masked values are sensitive data in every channel except the HTTP response body (FR-22); residency and US-only rules (A3) unchanged.
- **Performance:** one request at a time; limits of A6 unchanged (20 pages, 25 MB, 180 s deadline). [ASSUMPTION A-31: PII with all types selected adds no more than 10% to p95 per-page time and no material peak-memory increase, since text is already extracted for `other_lines`; recommended target, unmeasured.] Must be re-measured (OQ-22).
- **Determinism and no regression:** the existing barcode/Other-type test suite passes unchanged with PII off.
- **Honesty of output:** the limitation text of FR-20 is shown wherever PII results are presented.

## 6. Performance and capacity (proposal only)

No numbers are confirmed. Budget in A6 stays authoritative until OQ-22 is answered; A-31 is a proposal.

## 7. Success metrics

Targets below are **proposals** (OQ-16), measured on the synthetic corpus of FR-25 only. They say nothing about real documents until OQ-17 is resolved.

| ID | Metric | Proposed target | Validates |
|---|---|---|---|
| SM-8 | Recall, `account_number`, born-digital pages | >= 98% | FR-17, FR-20 |
| SM-9 | Recall, structured types with checksum or fixed format (`payment_card`, `routing_number`, `iban`, `ssn_tax_id`, `email`, `phone`) | >= 95% each [ASSUMPTION] | FR-20 |
| SM-10 | Recall, label-dependent and lower-recall types (`person_name`, `street_address`, `date_of_birth`, `drivers_license`, `passport`, `postal_code`, `bank_loan_number`) | Reported, no target in release 1 | FR-20 |
| SM-11 | Precision per type (tracked), box IoU of matched PII Matches vs generator positions | Precision reported, no target; IoU >= 0.85 (as SM-3) | FR-17, FR-25 |
| SM-12 | PII values, masked values or file names found in logs/telemetry/artefacts after canary run (raw on and off) | 0 | FR-22 |
| SM-13 | Scanned/no-text-layer pages reported `not_available` (and never `checked` with an empty list) | 100% | FR-19 |
| SM-14 | Regression: barcode/Other-type output with PII off differs from pre-change output | 0 differences (except `schema_version`) | FR-16, FR-21 |
| SM-15 | PII results, options or extracted text remaining after a request | 0 | FR-23 |

### Counter-metrics

| ID | Counter-metric | Counterbalances | Rule |
|---|---|---|---|
| SM-C4 | False PII Matches per page on the PII-free canary set | SM-8 to SM-10 (recall can be bought by loosening rules) | Recall gains are not accepted if false positives per page rise materially; threshold set with OQ-16 |
| SM-C5 | p95 time per page and peak memory with PII on vs off | SM-8 to SM-10 | Reported next to every recall number (extends SM-C2) |

### Evidence gap (explicit)

- Synthetic documents do not reproduce real statement layouts, fonts, label wording or text-layer quirks; recall on real documents is **unproven**.
- Release-1 recall for names and addresses is expected to be low; the numbers above exclude them from targets on purpose.
- Scanned documents get no PII results in release 1; the share of the real mix that is scanned is unknown, so effective coverage is unknown (OQ-14, OQ-26).
- Any measurement on the real Sample Set requires Compliance (OQ-5, OQ-17) and must keep values out of labels and reports.

## 8. Assumptions

None is confirmed; numbering continues from AS-17. Each also appears inline, tagged `A-nn` (inline `A-nn` is the same item as `AS-nn` here).

| # | Assumption (recommended default) | Where |
|---|---|---|
| AS-18 | PII detection is off unless requested; barcode behaviour unchanged by default. | FR-16 |
| AS-19 | An `all` shortcut selects every supported type. | FR-16 |
| AS-20 | Options travel as query parameters on `POST /api/detect`; body stays the raw PDF. | FR-16, OQ-19 |
| AS-21 | One PII Match per text line; no cross-line merging. | FR-17, OQ-23 |
| AS-22 | One match per type per span; cross-type overlap allowed. | FR-17 |
| AS-23 | Confidence is a relative score in [0, 1]; checksum plus keyword scores higher. | FR-17, OQ-8 |
| AS-24 | Uniform last-4 masking; values of 4 or fewer characters fully masked. | FR-18, OQ-20 |
| AS-25 | Per-page pii status values `checked`, `not_available`, `not_requested`. | FR-19 |
| AS-26 | Pre-masked values reported only when keyword-adjacent, with lower Confidence. | FR-20, OQ-24 |
| AS-27 | `schema_version` becomes 1.1 (additive) and is always emitted. | FR-21, OQ-18 |
| AS-28 | Option and type names in platform URL logs are non-sensitive. | FR-22 |
| AS-29 | QA page exposes the raw option, off by default, with a synthetic-only warning. | FR-24, OQ-20 |
| AS-30 | Test data is generated synthetic PDFs plus a PII-free canary set. | FR-25, OQ-17 |
| AS-31 | PII adds at most 10% p95 per-page time; no material memory increase. | Section 5, OQ-22 |
| AS-32 | Release 1 formats are US-centred (plus IBAN). | OQ-15 |
| AS-33 | PII in barcode payloads and Other-type lines is out of scope. | Section 3 |

## 9. Risks

| # | Risk | Effect | Mitigation / owner |
|---|---|---|---|
| R-1 | Returning raw PII over HTTP (when requested) and masked last-4 values widens exposure; the QA app is protected by function key only. | Real PII sent to an under-protected endpoint. | CON-6 gate; synthetic-only notice (FR-24); raw off by default; Security and Compliance (OQ-21, OQ-4). |
| R-2 | Rule-only detection misses names, addresses and unlabelled PII; users read "no matches" as "PII-free". | False assurance, privacy incident downstream. | FR-20 limitation text; per-type recall reported; do not use as sole control; owner to confirm acceptance (OQ-14). |
| R-3 | Scanned pages return nothing in release 1 in a mixed corpus. | Large coverage hole. | Explicit `not_available` (FR-19); OCR approval and licence review (OQ-6); measure scanned share (OQ-26). |
| R-4 | A PII value leaks into logs, exceptions, URLs, test artefacts or browser storage. | Policy breach. | FR-22, FR-24, extended canary (SM-12); filename withheld. |
| R-5 | Keyword-gated rules produce false positives on statements full of digits (balances, reference numbers). | Noise, low precision. | PII-free canary set, SM-C4; precision tracked per type. |
| R-6 | Synthetic-only validation overstates real-world accuracy. | Wrong decisions on recall. | Evidence gap stated; OQ-17 for a Compliance-approved local measurement. |
| R-7 | Schema bump or new fields break a strict consumer. | Integration failure. | Additive change, contract tests, OQ-18. |
| R-8 | New dependency (checksum/IBAN library) carries an unreviewed licence. | Release blocker. | Prefer none; licence check (CON-1, OQ-4). |
| R-9 | Added latency/memory against the unmeasured Linux plan. | Missed budgets. | Re-measure (OQ-22); SM-C5. |
| R-10 | Option parameters echoed in platform logs or error text. | Minor leakage. | Options carry names only; error messages do not echo values (FR-21, FR-22). |

## 10. Open questions

"Blocks" states what the question blocks. Existing questions keep their numbers; new ones continue from OQ-13.

| # | Question | Owner | Recommended default | Blocks |
|---|---|---|---|---|
| OQ-14 | Confirm the exact PII Type list and groupings in section 4 (e.g. `ssn_tax_id` as one type; `account_number` vs `bank_loan_number`; include `drivers_license`, `passport`, `postal_code`, `street_address`, `person_name`) and accept the lower recall for names and addresses. | Owner | List as proposed | Spec and schema enumeration; not architecture |
| OQ-15 | Locale scope: US formats only (plus IBAN), or other countries (phone, postal code, tax IDs, licences)? | Owner | US plus IBAN | Rule set |
| OQ-16 | Accuracy targets per type: accept SM-8 to SM-11 and a false-positive ceiling for SM-C4? Recall-first, precision tracked. | Owner | As proposed in section 7 | SM sign-off (not build start) |
| OQ-17 | Test data: generated synthetic PDFs plus PII-free canary set accepted? May the reviewed real Sample Set be used for local-only measurement, and who labels it (coordinates only)? | Owner; Compliance (OQ-5) | Synthetic only in release 1 | Any claim about real-document accuracy |
| OQ-18 | Schema version: bump to 1.1 additive and always emitted, or keep 1.0 when PII is off? Any known strict 1.0 consumers? | Owner; Engineering | 1.1 additive, always emitted | Contract design |
| OQ-19 | Option transport: query parameters on `POST /api/detect` (types list, `all`, raw flag) versus header or multipart; exact names. | Owner; Engineering | Query parameters | Contract design |
| OQ-20 | Masking edge cases (uniform last-4 for emails, names, addresses and short values) and the raw option: may the raw option exist at all in release 1, and should the QA page expose it? | Owner; Compliance | Uniform last-4; raw option exists, off by default; QA page shows it with warning | Raw option release; any use on real documents |
| OQ-21 | Compliance and Security sign-off: is PII detection (and returning masked/raw values) acceptable under GLBA/FDCPA-type obligations and the US-only/approved-environment rules; Entra authentication plus network restriction in place (extends OQ-4 and OQ-5). | Compliance; Security (not named) | Not signed off | **Any real document; any non-QA deployment** |
| OQ-22 | Latency and memory: accept proposal A-31, and re-measure on the chosen SKU (still not done for barcodes). | Engineering; Owner | At most 10% p95 overhead | SM-C5 sign-off |
| OQ-23 | Multi-line values (addresses, names): one match per line, or one merged match across lines? | Owner | One per line | Contract detail |
| OQ-24 | Values already masked in the document (e.g. `XXXX1234`): detect, ignore or flag? | Owner | Report only if keyword-adjacent, low Confidence | Precision/recall definition |
| OQ-25 | Should the local Validation UI, Ground Truth and Benchmark also cover PII Matches? | Owner | No, release 1 | Scope of FR-13 to FR-15 |
| OQ-26 | What does the caller do with PII coordinates (review, mask, route), and what share of real documents is scanned (decides when OCR is needed)? Extends OQ-12. | Owner | Unknown | OCR priority; contract extras |
| OQ-6 (existing) | OCR for Other-type and PII on scanned pages: component choice and licence review. Still deferred; separate approval. | Owner; Legal | Deferred | Scanned-page PII |
| OQ-4 (existing) | Endpoint authentication (function key now; Entra plus network restriction before real documents) and licence review. Status raised: now a gate under CON-6. | Security; Legal | Deployment gate | Real documents / release |

Phase-blocking for architecture of this change: none, provided the owner accepts or answers OQ-18 and OQ-19 (contract shape) before spec. OQ-21 blocks real-document use, not build against synthetic data.

## 11. Change log

- 2026-12-11: Drafted (status DRAFT - PENDING OWNER APPROVAL). Source: owner-confirmed decisions D1-D7 in session; proposals recorded as AS-18 to AS-33 and OQ-14 to OQ-26. No requirement of the approved PRD was edited; all effects are listed in section 3.
- Records, for the base PRD, the QA page exception to CON-4 already approved by the owner and documented in `DEPLOYMENT.md` (QA app only, function key, `BD_ENABLE_QA_PAGE=1`, local UI and `/review`, `/api/ui/*` stay off). Pending approval of this file, confirm that this record is accurate.
- After approval: owner fills the approval record; this file's `status` is changed by the owner or the parent, not by the drafting agent. Architecture, spec and plan changes follow as separate steps.
