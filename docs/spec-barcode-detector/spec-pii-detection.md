---
id: SPEC-barcode-detector-pii
title: "Spec: Barcode Detector - optional PII and account-number detection (epic)"
status: APPROVED (spec only) - 2026-12-11
mode: express
created: 2026-12-11
updated: 2026-12-11
amends: spec-barcode-detector.md (CAP-1 to CAP-13 stay authoritative; this file adds CAP-14 to CAP-25 and amends the contract of CAP-6 to schema 1.1)
companions:
  - ../prd-barcode-detector-pii-addendum.md
  - ../architecture-barcode-detector-pii-addendum.md
  - response-contract.md
  - failure-modes.md
  - conventions.md
sources:
  - ../prd-barcode-detector-pii-addendum.md
  - ../architecture-barcode-detector-pii-addendum.md
---

> **Canonical contract for the PII change.** Companions adopted by reference (not copied): the approved PRD change (FR-16 to FR-25, CON-6, SM-8 to SM-15, SM-C4, SM-C5, OQ-14 to OQ-26 at the recommended defaults) and the approved architecture change (AD-19 to AD-32, OD-1 to OD-9 at the recommended defaults). They hold the PII Type table, the AD rules and the owner decisions; this kernel states only what must be true and how it is proven. If a companion contradicts this kernel, raise it to the owner; do not choose silently. `response-contract.md` is the 1.0 draft: it is amended for 1.1 by plan task PII-M5-T11 (needs owner approval, because its hash is in the approved plan-index record). Where the draft and the real code differ (arrays vs `{x,y,width,height}`, `request_id`, error shapes) the real code and the architecture's "real code" table win.
>
> No `.memlog.md` was written: the `_provana/` scripts are not present in this repository and the existing spec folder carries none. The exact template wording was not available; the owner or parent may replace this blockquote with the canonical text.

## Approval record (blank; to be completed by the owner, never by the drafting agent)

| Field | Value |
| --- | --- |
| Approver (name, role) | The requesting owner (session user, hrushikesh.pradhan), approving in the Copilot chat session. Role/title not stated. |
| Decision (approved / approved with changes / rejected) | Approved as written |
| Date | 2026-12-11 |
| SHA-256 of the revision reviewed | bc008d29babbe8e79932babeab5e64cad6424fb91153f3e17d6843be1c34141b (before this record was filled) |
| Assumptions A-8 to A-17 and decisions D-P1 to D-P6 (see plan): accepted / changed | Accepted at the recommended defaults (D-P4 stays unverified) |
| Follow-up | None |

Approval of this spec authorises nothing else: not the plan, code, installs, commits, deployment, real documents, or any Compliance, Security or Legal sign-off (CON-6, OQ-21).

# Why

Provana IDP engineers already learn where machine-readable items sit on consumer statement pages. The owner also needs to know where personal data sits on the same pages, with the same coordinate contract, without that data leaving the HTTP response, and without any effect on existing barcode behaviour. Release 1 is rule-based on the PDF text layer, per request, masked by default, and stores nothing. This epic turns the approved PRD and architecture changes into testable capabilities; it does not change product intent and does not redact.

# Capabilities

Each capability: `intent` = WHAT, `success` = how proven. Automated checks use synthetic generated PDFs only; no real or Sample Set document is opened, read or displayed by any agent or test (SCN-1, CON-6).

**CAP-14 Per-request PII selection, off by default** (FR-16; AD-19, AD-23)
- intent: a caller names, on each `POST /api/detect`, which PII Types to detect, via optional query parameters `pii` (comma-separated ids or `all`) and `pii_raw` (`true`/`false`); with no option nothing PII-related runs; the body stays the raw PDF.
- success: no option gives `pii.status = not_requested` on every `ok` page and the PII branch is never entered (spy); `all` expands to every id of the running ruleset; each bad-option case returns 400 with its stable code, runs no detection (spy) and echoes no value (`invalid_pii_type`, `invalid_pii_option` for empty/blank token, empty list, repeated `pii` or `pii_raw`, `all` plus other ids, non-boolean `pii_raw`, value over 512 chars; `pii_raw_requires_type`); validation order is media type (415), options, body; other query parameters (for example `code`) are ignored and never logged; the next request starts from the default; PII requested while `BD_ENABLE_PII` is off returns 400 `pii_not_enabled`.

**CAP-15 PII Match record and geometry** (FR-17; AD-20, AD-22, AD-25)
- intent: each match states page, `pii_type`, `polygon_pt` (4 points), `bbox_pt` `{x,y,width,height}` in Page Points (top-left origin, after `/Rotate` and crop box, 0.01 pt), `confidence` in [0, 1] (2 decimals), `evidence` (subset of `pattern`, `checksum`, `keyword`, `context`), `value_masked` and `source = "textlayer"`; one match per text line; one match per type per span with cross-type overlap allowed; no duplicates of the same type on the same span; output ordered by `(bbox y, bbox x, pii_type, start index)`.
- success: on generated pages rotated 0/90/180/270 and with a non-default crop box, matched-box IoU against generator positions is at least 0.85 (SM-11); a page with PII requested and no match is `checked` with `matches: []`; a value split over two lines yields one match per line; a 9-digit value valid as `routing_number` and keyword-adjacent as `account_number` yields two matches; running the same PDF and options twice gives identical output (no clock, randomness, environment or global state); a span with no usable character boxes or whose boxes jump more than 0.6 character heights is dropped; text in a hidden or white text layer is reported (OD-7).

**CAP-16 Masked by default, raw only on explicit request** (FR-18; AD-26)
- intent: `value_masked` keeps only the last 4 alphanumeric characters (earlier alphanumerics become `*`, separators kept, length preserved, values of 4 or fewer alphanumerics fully masked, uniform for all types); a raw `value` field exists only when `pii_raw=true` and is otherwise absent (not null, not empty); raw `value` appears nowhere except the HTTP response body.
- success: masking property tests (at most 4 alphanumerics of the raw value survive; length preserved) on every type's fixtures; without `pii_raw` no `value` key exists anywhere in the response and the raw string never crosses the worker pipe; `pii_raw=true` without a type returns 400 `pii_raw_requires_type`; values travel as `Sensitive` (not a `str` subclass; `repr`, `str`, `format` give a fixed placeholder; `json.dumps` of a leaked one raises) until the single serialiser reveals them; `reveal()` has no caller outside the serialiser and tests (AST test).

**CAP-17 Text-layer gate and per-page status** (FR-19; AD-20, AD-25; OQ-13)
- intent: one text-layer usability gate decides both `other_lines` and PII, so a page is never `checked` for one and `not_available` for the other; each `ok` page carries `pii.status` in `checked`, `not_available`, `not_requested` or `error`; `matches` exists only when `checked`; `error_code` (`pii_failed` or `pii_limit_exceeded`) exists only when `error`; pages with page `status` `error` or `not_processed` carry no `pii` field; a PII-only fault never turns an `ok` page into a failed page (OD-1).
- success: on every corpus page `pii.status == "not_available"` exactly when `other_lines == "not_available"`; a scanned (image-only) page is never `checked` with an empty list (SM-13 = 100%); barcodes on scanned pages are unaffected; a forced PII fault leaves the page `ok`, barcode detections intact and `complete = false`; `find_other_lines` output is unchanged after it adopts the shared gate (baseline test); a future OCR source needs only a second `TextLayer` implementation (the port has exactly `usable`, `text`, `lines`, `polygon`).

**CAP-18 Rule-based detection with stated limits** (FR-20; AD-19, AD-21, AD-22, AD-24)
- intent: the 14 closed PII Type ids (`account_number`, `bank_loan_number`, `ssn_tax_id`, `payment_card`, `routing_number`, `iban`, `phone`, `email`, `date_of_birth`, `drivers_license`, `passport`, `postal_code`, `street_address`, `person_name`) are detected by data-only registry rules (compiled once; keyword proximity; checksum or structural validators written with the standard library), with locale `US` except `iban` (`INTL`); lower-recall types and unlabelled names are a documented, accepted gap; already-masked document values (`XXXX1234`) are reported only when keyword-adjacent and with reduced confidence; no model, NER, dictionary or new runtime dependency.
- success: registry invariants hold (ids unique and `^[a-z][a-z0-9_]*$`; every validator name resolves; every rule has at least one positive and one negative synthetic fixture; changing any rule without changing `RULESET_VERSION` fails a fingerprint test); validators pass public test vectors; `requirements.txt` and `pyproject.toml` runtime dependencies are unchanged (dependency-list test); the limitation sentence "Detection is rule-based on the PDF text layer. It can miss PII, especially names and addresses, and can flag non-PII. It is not a guarantee that a document is PII-free." is served once by `GET /api/pii-types` and shown wherever PII results are shown; adding a type or locale is a new registry entry and never changes an existing id's meaning.

**CAP-19 Contract 1.1, errors and type list** (FR-21, FR-8; AD-23, AD-24, AD-25; OD-2, OD-5)
- intent: `SCHEMA_VERSION` is `"1.1"`, always emitted (also by `/api/health` and `/api/pii-types`); additions are optional and additive (top-level `pii` = `{requested_types, raw_values, ruleset_version}`; page `pii`; matches); no 1.0 field is renamed, removed or changed in meaning; `complete` is false if any page has `pii.status = error`; `GET /api/pii-types` (function key) returns `{schema_version, ruleset_version, limitations, types:[{id, label, locale, recall, requires_keyword}]}` with `Cache-Control: no-store`, or 404 `pii_not_enabled` when the switch is off; `schemas/response.schema.json` is the single source and is not shipped.
- success: schema-validation tests cover default, PII, raw, `not_available`, page `error`, limit and every 400 body plus the types payload; a test fails if the schema file changes without `SCHEMA_VERSION` changing; the one existing assertion of `"1.0"` is changed to `"1.1"` as an intended consequence; every error message is a fixed string that never contains document content, PII values or the offending parameter value; `detect` and `pii-types` responses carry `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` (OD-9).

**CAP-20 No regression with PII off** (FR-16, SM-14; AD-25, AD-30)
- intent: with PII not requested, every field that existed in 1.0 (`detections`, `other_lines`, geometry, `complete`, page fields) is identical to the pre-change output; only `schema_version` and the new always-present `pii` objects differ.
- success: a golden baseline captured from the unchanged code, on a fixed synthetic set (barcodes of several symbologies, rotated page, MICR-font other line, scanned-style page, multi-page, plain text page), compared field by field with `elapsed_s`, `schema_version` and `pii` removed, has zero differences; the pre-existing automated suite (64 tests at the time of planning) passes unchanged except the single intended `"1.0"` to `"1.1"` assertion.

**CAP-21 PII-free outputs and no retention** (FR-22, FR-23; AD-26, AD-27; SM-12, SM-15)
- intent: outside the HTTP response body the only PII-related outputs are a count per PII Type and the boolean `pii_raw`, logged by the parent in the existing `request done` record; values, masked values, file names, text snippets, query strings and the `code` parameter are never logged; exceptions and error bodies carry no content; nothing (text, matches, options) survives the request; no server-side setting selects PII types.
- success: the extended privacy canary (fixed fake values for every type; raw on and off; inline and isolated; `caplog` at DEBUG for all loggers and `capfd` for the spawned worker; inline fault injection whose exception text is the canary; isolated limit-trip and corrupt-text-layer cases; boolean helper so a failing assertion cannot print the value) and the post-run artifact scan (JUnit XML, `.pytest_cache`, temp directories) find 0 raw or masked renderings or file names; request-time directory listings are identical before and after PII requests; the `Config` field set and `BD_*` names contain no PII type selector (allow-list: `enable_pii`, `pii_max_*`); static tests find no `print`, `logging`, `warnings` or non-constant `raise` argument in the PII code and no module-level mutable state.

**CAP-22 Bounded PII work** (AD-29; SM-C5)
- intent: PII adds only text-extraction cost (one `count_chars`, one `get_text_range`, regex over capped lines, character boxes only for matched characters); operational limits `pii_max_page_chars` (200,000), `pii_max_line_chars` (2,000), `pii_max_matches_per_page` (500) are `Config` fields settable as `BD_PII_*`; exceeding any gives page `pii.status = error`, `error_code = pii_limit_exceeded`, with no partial matches; no new deadline.
- success: the character count is checked before `get_text_range` (spy order); each cap trips all-or-nothing on a synthetic page; each registry pattern runs adversarial input of cap length within a time bound; the benchmark reports p95 per-page time and peak memory with all types on versus off next to every recall figure; the 10% p95 target is reported, not assumed, and authoritative only on Linux.

**CAP-23 QA page PII controls** (FR-24; AD-28; CON-4 exception)
- intent: the existing QA page at `/ui` (only where `BD_ENABLE_QA_PAGE=1`) lets a tester choose PII Types per request from `GET /api/pii-types`, tick a separate raw-value control, and read results, using the function key and `POST /api/detect` like any client.
- success: after the key `change` event the page loads the list with `x-functions-key`; 401/403 shows the key message; 404 `pii_not_enabled` hides the PII section and leaves the barcode flow untouched; nothing is ticked on load; the raw checkbox is unticked, disabled while no type is ticked, carries the synthetic-only warning and resets to unticked after every Process; the request URL is built with `URLSearchParams` from returned ids only; the table shows masked values (raw column only when raw came back), per-page status and counts-only banner; PII polygons use a separate id namespace; the fixed notice "QA use with synthetic or non-PII test files only. Do not upload real documents." and the limitation text are visible; Raw JSON and Download JSON omit raw `value` and use a generic file name; values are inserted with `textContent` only; static tests find no `localStorage`, `sessionStorage`, `cookie`, `indexedDB`, `innerHTML` or `console.` in `qa.js`; no new static file, `_QA_FILES`, the registered routes and the CSP string are unchanged; a manual checklist on synthetic files records the browser behaviour (no JS runner is added).

**CAP-24 Synthetic corpus and PII benchmark** (FR-25; AD-30; SM-8 to SM-11, SM-13, SM-C4)
- intent: PII accuracy and the canary are tested on deterministic in-memory generated PDFs with fake values and generator-computed positions (not detector output): every type, born-digital, rotated, cropped, image-only, multi-page, pre-masked values, and a PII-free look-alike set for false positives.
- success: `scripts/pii_benchmark.py` prints recall, precision, box IoU per type, `not_available` correctness, false matches per page on the look-alike set, and p95 time and peak memory with PII on versus off, as counts and metrics only; two runs on unchanged code give identical numbers; SM-12, SM-13, SM-14, SM-15 are hard gates from the start; SM-8 and SM-9 become pass/fail thresholds only after the owner accepts OQ-16 (until then reported); SM-10 is reported without target.

**CAP-25 Deployment switch and real-document gate** (CON-6, FR-23; AD-31, AD-32)
- intent: PII processing is reachable only where the owner turns on `BD_ENABLE_PII` (unset = off; `1` only on the QA app); no storage, queue, secret or Azure resource is added; `BD_ISOLATE` stays unset or `1`; real documents stay blocked until Entra plus network restriction and the OQ-21 sign-off are recorded.
- success: with the switch off, `pii` options and `/api/pii-types` answer `pii_not_enabled`; `package_check.py` proves the package contains the PII files and no `schemas/`, `tests/` or PDFs and that `/api/pii-types` is `FUNCTION`; `smoke_test.py` (staging only, when authorised) proves the types endpoint is refused without a key, a masked match with no `value`, the 400 codes and `not_available`; `DEPLOYMENT.md` lists the new route, options, settings, error codes, file list and open readiness rows; no deployment, app-setting change or real document is part of this spec's delivery.

# Constraints

- CON-1 Open source only; the PII code uses the standard library (`re`, `dataclasses`). Bends design: no PII/NER/checksum library; a dev-only JSON Schema library for tests needs a licence record first (OD-5; `jsonschema` is present in the venv but is not declared in `pyproject.toml`).
- CON-3 / FR-10 pypdfium2 supplies the text layer; no external call. Bends design: no OCR, no network.
- CON-5 / CON-6 No deployment authorised; no real document until the release gate. Bends design: synthetic data only; QA-only client; switch off by default.
- AD-19 Import boundaries: `pii.registry`, `validators`, `masking`, `engine`, `request` are pure; only `pii.locate` touches pdfium and `geometry`; `pipeline` imports only the `pii` public API; PII code runs inside the spawned worker. Bends design: tested by AST.
- AD-23 `PiiRequest` is never a `Config` field, never read from the environment, never in a hash. Bends design: options travel as a separate worker job argument.
- FR-22 Masked values are sensitive: every channel except the HTTP body.
- SCN-3 Determinism: no clocks (date-of-birth validity is calendar-valid with year 1900-2099, no "not in the future" check), no randomness, no process-wide state.
- Existing behaviour: the existing suite and the 1.0 barcode output with PII off must not change (CAP-20).

# Non-goals

- OCR or any image-based PII detection; ML, NER, name or address dictionaries; PII inside barcode or Other-type payloads.
- Redacted or masked PDF output; cropping; any downstream processing.
- Saved PII profiles, tenant settings or any server-side configuration; persistence of any PII output anywhere.
- PII in the local Validation UI, Ground Truth or the base benchmark (OQ-25); locales beyond US plus IBAN (OQ-15).
- Any claim of accuracy on real documents; any use of real or Sample Set documents.
- Choosing the Entra/network scheme, the OCR component, or Compliance/Security/Legal outcomes.

# Success signal

Accepted when: every CAP success check passes on Windows with no unexpected skips; the golden-baseline comparison (SM-14), the privacy canary and artifact scan (SM-12), the `not_available` correctness checks (SM-13) and the retention checks (SM-15) are green and are hard gates; the benchmark report lists recall, precision, IoU per type (SM-8 to SM-11), false matches per page on the look-alike set (SM-C4) and time and memory on versus off (SM-C5), on synthetic data only, with recall targets reported (not enforced) until OQ-16 is accepted; the pre-existing suite passes unchanged apart from the one intended `"1.1"` assertion; `package_check.py` passes; an AI-independent review (not the author) finds no unresolved blocker; the requirements-to-evidence table has no FR-16 to FR-25, CON-6 or AD-19 to AD-32 without evidence. Statements are limited to "on synthetic documents". Linux behaviour, real-document recall and Compliance/Security sign-off are explicitly unproven.

# Assumptions

Unverified; each is also tracked in the plan. A-1 to A-7 of the base spec stay in force.

- A-8 Confidence starting constants (provisional, tuned only on the synthetic corpus; any change bumps `RULESET_VERSION` and is recorded): pattern-only base 0.40; keyword +0.25; checksum or structural validity +0.30; pre-masked factor 0.5; clamp to [0, 1], round to 2 decimals. Ordering invariant (tested): checksum+keyword > checksum-only > keyword-only > pattern-only.
- A-9 Keyword window: 40 characters before the candidate on the same line (`context = same_line` for every release-1 rule; `same_or_previous_line` is a reserved field value, not enabled). Seed keywords come from the PRD examples ("Account", "Acct", "Loan", "Reference", "DOB", "Date of Birth", "Name:", "Borrower"); final lists, `emit_floor` values (default 0.50) and per-rule bases are recorded in a decision record at PII-M5-T12 for owner review.
- A-10 `RULESET_VERSION` is an opaque string, first value `r1`; echoed as `pii.ruleset_version` and by `/api/pii-types`.
- A-11 SSN structural rule: area not 000, 666 or 900-999; group not 00; serial not 0000. ITIN and EIN prefix tables come from public IRS rules and are **unverified**; PII-M1-T06 verifies them against the public IRS publications and records the source. Synthetic values are generated from a fixed seed and are fake; collision with a real person's number is possible only by chance.
- A-12 IBAN length table comes from the public ISO 13616 registry; a country code not in the table is invalid. Transcription risk is covered by published example IBANs in tests.
- A-13 NANP phone structure: area code and exchange code first digit 2-9, 10 digits (optional leading 1), common US separators.
- A-14 The deployment switch is a `Config` field `enable_pii` (env `BD_ENABLE_PII`, default false), read by the handler and the `pii-types` route; the architecture left its location open. It is a switch, not a type selector (CAP-21 allow-list).
- A-15 Names `pii`, `requested_types`, `raw_values`, `ruleset_version`, `status`, `matches`, `error_code`, `evidence`, `value_masked`, `value` are as in AD-25.
- A-16 `schemas/response.schema.json` follows the real response shapes; it is excluded by `.funcignore`.
- A-17 The golden baseline compares exactly on the capture platform (Windows); a cross-platform float tolerance of 0.01 pt is allowed only if the owner approves it (decision D-P5).

# Open Questions

Carried from the approved PRD/architecture, unchanged; none blocks build against synthetic data.

- OQ-4 / OQ-21 Entra plus network restriction; Compliance and Security sign-off: block any real document and any non-QA deployment.
- OQ-6 OCR for scanned pages (deferred; separate approval).
- OQ-16 Accuracy targets as enforced thresholds; OQ-17 real-document measurement; OQ-22 latency/memory on the target SKU; OQ-26 downstream use of coordinates and scanned share.
- Plan-level decisions D-P1 to D-P6 (see plan): switch location, JS test approach, pre-change snapshot (no commit exists), staging slot availability on Flex, float tolerance, edits to approved documents.
