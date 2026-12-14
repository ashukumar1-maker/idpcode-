---
name: Barcode Detector - PII addendum
type: architecture-spine-change
purpose: build-substrate
altitude: feature
paradigm: 'unchanged: pure-core library with thin adapters (hexagonal). PII is a second, text-layer-only branch of the per-page pipeline, behind a TextLayer port'
scope: 'Architecture change for the approved PRD change docs/prd-barcode-detector-pii-addendum.md (FR-16 to FR-25, CON-6): optional per-request PII detection on POST /api/detect, a PII type list endpoint, response schema 1.1, QA page controls, tests and deployment notes'
status: 'APPROVED (architecture only) - 2026-12-11': '2026-12-11'
updated: '2026-12-11'
amends: 'docs/architecture-barcode-detector.md (status: approved, 2026-12-10)'
binds: [FR-16, FR-17, FR-18, FR-19, FR-20, FR-21, FR-22, FR-23, FR-24, FR-25, CON-6, SM-8, SM-9, SM-10, SM-11, SM-12, SM-13, SM-14, SM-15, SM-C4, SM-C5]
sources: ['docs/prd-barcode-detector-pii-addendum.md', 'docs/prd-barcode-detector.md', 'docs/architecture-barcode-detector.md', 'DEPLOYMENT.md', 'function_app.py', 'src/barcode_detector/*', 'qa_ui/*', 'tests/*', 'scripts/*']
companions: []
---

# Architecture Change - Barcode Detector PII addendum

> **Status: DRAFT - PENDING OWNER APPROVAL.** Nothing in this file is approved, implemented, planned or deployed. It amends nothing until the owner approves it; the approved architecture (`docs/architecture-barcode-detector.md`, AD-1 to AD-18) stays authoritative until then. Approval of this file is architecture approval only: it does not authorise code, dependency installation, deployment, resource creation, use of real documents, or any Compliance, Security or Legal sign-off (CON-6, OQ-21).
>
> **Approval record (to be completed by the owner; the drafting agent leaves it blank).**
>
> | Field | Value |
> | --- | --- |
> | Approver (name, role) | The requesting owner (session user, hrushikesh.pradhan), approving in the Copilot chat session. Role/title not stated. |
> | Decision (approved / approved with changes / rejected) | Approved as written |
> | Date | 2026-12-11 |
> | SHA-256 of the revision reviewed | 9ae553e0ffd42e93ee5e39c85ef1ce83dd5d8cb63ca95ce7cab9f384be74ebbf (file contents before this record was filled) |
> | Owner decisions OD-1 to OD-9 (section "Decisions needing owner choice"): accepted / changed | All accepted at the recommended defaults |
> | Open items accepted, deferred or taken as risk | Accepted as listed in the file; AD-8 vs host.json concurrency mismatch left as is (out of scope) |
> | Follow-up: base architecture, spec and plan updated | |

## Reading guide and what is inherited

Numbering continues from the approved architecture: new decisions are **AD-19 to AD-32**. AD-1 to AD-18 are inherited as binding; section "Amendments to approved ADs" lists the ones this change touches and how (amended in place on approval, never renumbered). A new AD that conflicts with an inherited one is a conflict to surface, not an override; none is intended.

**Architecture versus real code (read this first).** The approved architecture describes `core/`, `adapters/azure/`, `schemas/`, `core.telemetry` and `Sensitive`. The real repository is flat and smaller. Decisions below are bound to the **real files**; where the approved text and the code differ, this file follows the code and says so.

| Approved architecture says | Real code (verified by reading it) | Used here |
| --- | --- | --- |
| `core/` subpackage: geometry, render, passes, fusion, other_lines, limits, settings, pipeline | Flat modules in `src/barcode_detector/`: `geometry.py`, `render.py`, `passes.py`, `fusion.py`, `other_lines.py`, `pipeline.py`, `config.py` (`Config` holds the limits), `isolation.py` | Flat file names |
| `adapters/azure/` | `function_app.py` (routes, QA page serving) and `adapters/handler.py` (`handle_detect`, error mapping) | Those two files |
| `adapters/ui_server/` | `adapters/ui_app.py`, `adapters/ui_server.py` (local validation UI; not extended, OQ-25) | Untouched |
| Static QA page is a CON-4 exception recorded only in DEPLOYMENT.md | `qa_ui/qa.html`, `qa.js`, `qa.css`, served at `/ui` when `BD_ENABLE_QA_PAGE=1` | `qa_ui/` |
| `schemas/response.schema.json` is the single source (AD-7) | **No `schemas/` directory exists**; the 1.0 contract lives only in code and `docs/spec-barcode-detector/response-contract.md` | OD-5 |
| `Sensitive` wrapper, `core.telemetry`, AST test banning free-form logging (AD-10) | **Not present.** Decoded text is a plain `str` in the result dict; logging is the stdlib `barcode_detector` logger with counts only; the canary test is `test_decoded_text_never_reaches_logs_or_output` (caplog and capsys) | AD-26, AD-27 introduce `Sensitive` for PII values only |
| Per-detection `bbox_pt` as array, error bodies carry `schema_version`, `request_id`, `config_hash` | `bbox_pt` is `{x, y, width, height}`; error body is `{"error": {code, message}}`; no `request_id` or `config_hash`; codes are `empty_body`, `too_large`, `too_many_pages`, `invalid_pdf`, `unsupported_media_type`, `deadline_exceeded`, `internal_error` | Real shapes and codes |
| AD-8: request concurrency 1 | `host.json`: `maxConcurrentRequests` 2, `functionTimeout` 00:03:40 | Unchanged here; flagged under Deferred |
| `text_layer_min_chars` default 50 (conventions) | `Config.text_layer_min_chars = 20` | The code value; one gate (AD-20) |
| Import-boundary and AST tests | No such test files exist in `tests/` | AD-30 adds them for the new code only |

## Design Paradigm (delta)

Unchanged: one stateless `detect` path, thin adapters, everything runs per page inside the killable spawned worker (AD-1, AD-8). **New:** `process_page` gains an optional text-only branch. When PII is not requested the branch does not run, so barcode and Other-type processing and cost are unchanged. The raster passes never see PII, and the PII branch never sees the raster.

```mermaid
graph LR
  FA[function_app.py<br/>detect, pii-types routes] --> H[adapters/handler.py<br/>options in, serialiser out]
  H --> REQ[pii.request<br/>parse and validate options]
  H --> ISO[isolation.py<br/>worker job + PiiRequest]
  ISO --> PL[pipeline.process_page]
  PL --> OL[other_lines.py]
  PL --> PI[pii public API<br/>find_pii]
  OL --> TL[textlayer.py<br/>TextLayer port]
  PI --> TL
  PI --> ENG[pii.engine<br/>pure, no pdfium]
  ENG --> REG[pii.registry + validators]
  PI --> MSK[pii.masking]
  TL --> GEO[geometry.py]
  FA --> TYP[pii.registry list_types]
  H --> SEN[sensitive.py]
  PI --> SEN
  QA[qa_ui/ static JS] -. HTTP with key .-> FA
```

Solid arrows are the only permitted imports (AD-19). The dotted arrow is a runtime HTTP call.

```mermaid
flowchart LR
  R[POST /api/detect with pii and pii_raw] --> V[parent: validate options, 4xx before any PDF work]
  V --> W[worker: open PDF, per page]
  W --> B[barcode passes and other_lines, unchanged]
  W --> Q{PII requested?}
  Q -- no --> NR[pii.status not_requested]
  Q -- yes --> U{text layer usable?}
  U -- no --> NA[pii.status not_available]
  U -- yes --> S[scan each text line, validate, dedupe]
  S --> M[mask in worker; raw kept only if requested]
  M --> L[span to char boxes to geometry to polygon_pt]
  L --> P[page dict over the pipe]
  B --> P
  NR --> P
  NA --> P
  P --> O[parent: counts to log, Sensitive revealed only by serialiser, no-store]
```

## Invariants & Rules

### AD-19 - PII lives in one `pii` package behind a narrow public API, inside the worker

- **Binds:** FR-16, FR-20, FR-10, CON-1, AS-33
- **Prevents:** PII logic spreading into `pipeline.py`, `other_lines.py` or the adapters; the engine depending on pdfium (untestable without PDFs); a second detection path in the UI; an unreviewed dependency
- **Rule:** New code is `src/barcode_detector/pii/` (`__init__.py` public API, `request.py`, `registry.py`, `validators.py`, `engine.py`, `masking.py`, `locate.py`) plus two small top-level modules, `textlayer.py` (AD-20) and `sensitive.py` (AD-26). Dependency rules, enforced by an AST import test (AD-30): `pii.registry`, `validators`, `masking`, `engine` and `request` are **pure Python** (standard library only; no pdfium, numpy, cv2, logging or adapters); only `pii.locate` touches pdfium and `geometry`; `pipeline.py` imports only the `pii` public API; `pii` must not import `pipeline`, `passes`, `render`, `fusion`, `isolation` or any adapter. Scanning and locating run in `pipeline.process_page`, which already runs inside the spawned worker, so extracted text never exists in the Functions host process; the parent only parses options, receives match dicts over the pipe and serialises. Detection uses the standard-library `re` and plain code only: **no new runtime dependency** (CON-1, R-8). The local Validation UI, Ground Truth and benchmark are not extended (OQ-25): `ui_app.py` keeps calling `handle_detect` without options, so PII stays off there by construction.
- **Rejected:** (a) PII inside `other_lines.py`, which mixes two unrelated rule sets and would put barcode regression risk (SM-14) on every PII change; (b) parent-process extraction, which breaks the isolation and kill guarantees of AD-8; (c) a PII library (Presidio, spaCy, `python-stdnum`): NER and model weights contradict FR-20, and LGPL or large transitive dependencies raise the CON-1 and licence risk that the PRD says to avoid; the checksums needed are about 60 lines of standard-library code.

### AD-20 - One text-layer port, one usability gate, one place that maps spans to Page Points; OCR is a future second implementation

- **Binds:** FR-17, FR-19, AD-2, AD-5, OQ-6, OQ-26
- **Prevents:** `other_lines` and PII disagreeing about whether a page has a text layer; a second coordinate conversion; PII logic hard-wired to pdfium so OCR needs a rewrite; per-character ctypes cost on every page
- **Rule:** `textlayer.py` defines the **TextLayer** port with these members, and nothing else may be assumed by the engine:

| Member | Meaning |
| --- | --- |
| `usable` | True when pdfium reports at least `Config.text_layer_min_chars` characters. This is the **single gate**: `other_lines.find_other_lines` is changed to call the same function (a one-line change that must leave its output byte-identical; SM-14), so a page cannot be `checked` for one and `not_available` for the other (FR-19) |
| `text` | The page text read once (`count_chars` and `get_text_range`), not modified |
| `lines` | `(start, end)` index ranges split at the newline characters pdfium emits; the engine scans one line at a time |
| `polygon(start, end)` | The four corner points in **Page Points** for a span, or `None` when the span has no non-blank character boxes or its boxes jump vertically by more than 0.6 character heights (not one text line) |

Release 1 has one implementation, `PdfiumTextLayer`. It fetches per-character boxes (`get_charbox`) **only for characters inside matched spans** (not for the whole page, and never font names), takes the union of the non-blank boxes in PDF user space, and converts the four corners with `geometry.user_to_frame`, exactly as `other_lines.py` does. No other module converts coordinates (AD-2); polygons are clamped and rounded by `geometry` (0.01 pt) and `bbox_pt` is built with `bbox_dict(bbox_of(...))`, so rotated and cropped pages behave as for barcodes (FR-3). **OCR seam:** a future `OcrTextLayer` (after licence review, OQ-4/OQ-6, separate approval) implements the same members, producing text from words and converting pixel boxes with `Frame.px_to_pt`; a single `select_text_layer(page, cfg)` returns a `TextLayer` or `None`, and `None` is exactly the `not_available` case. The engine, registry, masking, schema and QA page do not change when OCR is added. No OCR code, component or licence decision is made here.
- **Rejected:** (a) duplicating the extraction inside `pii/` (two gates, double cost); (b) fetching all per-character boxes and font names for every page (the existing `other_lines` loop already does several ctypes calls per character; PII must add almost none, AD-29); (c) a full `LineSource` refactor of `other_lines` now: out of scope and a regression risk for a feature whose first rule is "barcode output is unchanged".

### AD-21 - Rule registry: closed type ids, data-only rules, checksum validators, extensible by adding entries

- **Binds:** FR-20, FR-17, OQ-14, OQ-15, AS-23, AS-26, AS-32, SM-C4
- **Prevents:** rules scattered through code, per-type behaviour that cannot be reviewed or tested uniformly, locale creep changing existing output, runtime-supplied patterns
- **Rule:** `pii/registry.py` holds a module-level tuple of frozen `PiiRule` records, compiled once at import. The type id is the API value and is permanent. Release 1 seeds the 14 ids of the PRD (OQ-14 at the recommended default): `account_number`, `bank_loan_number`, `ssn_tax_id`, `payment_card`, `routing_number`, `iban`, `phone`, `email`, `date_of_birth`, `drivers_license`, `passport`, `postal_code`, `street_address`, `person_name`. A rule has these fields:

| Field | Purpose |
| --- | --- |
| `id`, `label`, `locale` (`US` or `INTL`), `recall` (`higher`, `medium`, `lower`) | Identity and what the types endpoint and QA page show; locale is `US` for all but `iban` (`INTL`), OQ-15 default |
| `pattern`, `value_group` | Candidate regex, compiled with `re.ASCII`, bounded by "not preceded or followed by a letter or digit" lookarounds; the group that is the value |
| `keywords`, `keyword_window`, `keyword_required`, `context` (`same_line` or `same_or_previous_line`) | Keyword proximity: a keyword before the candidate on the same line within the window; `same_or_previous_line` is the hook for table headers above a value (detail deferred) |
| `validator` | Name of a function in `pii/validators.py`, or none |
| `base`, `keyword_bonus`, `checksum_bonus`, `premasked_factor`, `emit_floor` | Confidence arithmetic (AD-22); `emit_floor` stops weak patterns (a bare 5-digit ZIP or 9-digit run) being emitted without context, which is how SM-C4 is protected |

`validators.py` implements, with no library: Luhn with length 13 to 19; ABA routing (weights 3-7-1, mod 10); IBAN mod 97 with a country-length table; SSN/ITIN/EIN structural validity (e.g. SSN area not 000, 666 or 900-999, group not 00, serial not 0000; ITIN and EIN prefix tables from public IRS rules, cited in the spec); NANP phone structure; calendar-valid date of birth. Validators are pure functions returning a boolean and never raise with the value. **Extensibility rule:** a new type or a new locale is a new registry entry plus a validator if needed; it never changes the meaning of an existing id (a UK phone is a new id, not `phone` widened), because that would change output for existing callers. Adding an id is an additive, minor-version change (AD-25); `all` always means "every id of the running ruleset" and the response echoes `ruleset_version`. A `RULESET_VERSION` string changes whenever any rule changes; a test fails if the registry fingerprint changes without it (same discipline as the schema rule in `response-contract.md`). Registry invariants are tests (AD-30): ids unique and matching `^[a-z][a-z0-9_]*$`; every validator name resolves; every rule has at least one positive and one negative synthetic fixture; no pattern shows super-linear behaviour on adversarial input (AD-29).
- **Rejected:** (a) JSON/YAML rule files or environment-defined rules: loading rules from disk or settings creates a configuration surface FR-23 forbids and unreviewed regexes; (b) caller-supplied patterns: ReDoS and an abuse path; (c) hard-coded `if` chains per type; (d) one wide "all PII" regex.

### AD-22 - Match semantics are fixed and deterministic

- **Binds:** FR-17, FR-20, OQ-23, OQ-24, AS-21, AS-22, AS-23, AS-26
- **Prevents:** run-to-run drift (FR-20 determinism), duplicate or contradictory matches, rules interpreting masked or odd text differently per type
- **Rule:** (1) The engine scans each `TextLayer` line separately, so a match never crosses a line (OQ-23 default, AS-21). (2) Scanning uses a **length-preserving fold** of the line (non-breaking space to space; Unicode dash and minus variants to `-`), so match indices stay aligned with the original characters; the original text, not the folded text, is what gets masked. (3) For each requested rule: find candidates, apply the keyword gate and the validator, compute confidence = `base + keyword_bonus*keyword + checksum_bonus*checksum`, clamped to [0, 1] and rounded to 2 decimals (relative score per OQ-8; checksum plus keyword scores above pattern-only, AS-23), drop candidates below `emit_floor`. (4) Different types may match the same span, one match per type (AS-22). (5) Within one type, overlapping candidates collapse to one by the order: validator passed, keyword present, longer span, earlier start. (6) A value already masked in the document (`XXXX1234`) is a candidate only for rules that allow it, only with a keyword, and with confidence multiplied by `premasked_factor` (OQ-24 default). (7) Names are found only after a recognised label; no dictionary (FR-20). (8) Output order is by `(bbox y, bbox x, pii_type, start index)`. (9) A span whose `polygon()` is `None` is dropped. (10) Hidden or white text in the text layer is **reported** (no ink check, unlike `other_lines`): it is still personal data in the file (OD-7). (11) No randomness, no clocks, no environment input, no process-wide state.
- **Rejected:** NER, dictionaries, context windows over the whole page, cross-line merging in release 1.

### AD-23 - Per-request options are query parameters on `POST /api/detect`; off by default; strict validation before any PDF work

- **Binds:** FR-16, FR-18, FR-21, FR-23, OQ-18, OQ-19, AS-18, AS-19, AS-20, SM-14
- **Prevents:** barcode behaviour changing by default, partial runs on bad options, options becoming server-side configuration, error text echoing input, the platform's own `code` parameter being mistaken for an option
- **Rule:** `POST /api/detect` keeps the raw PDF body and its content-type check. Two optional query parameters are added: `pii` (comma-separated type ids, or `all`) and `pii_raw` (`true` or `false`). The Azure adapter builds a name-to-values map from `req.url` (so repeated parameters are visible; `req.params` hides them) and passes it to `handle_detect(body, content_type, cfg, query=None)`. Parameters other than these two are **ignored and never logged** (the host uses `code` for the function key). `pii.request.parse(query)` returns a frozen `PiiRequest(types: tuple[str, ...], raw: bool)`, sorted and de-duplicated, with `PiiRequest.OFF` as the default. **`PiiRequest` is not a `Config` field**, is read from no environment variable, is not in any config hash and is passed to the worker as a separate job argument (`isolation._run_job` receives `(data, cfg, pii)`), so FR-23 ("no setting selects PII types") holds structurally. Validation order is media type (415), then options, then body (`empty_body`, `invalid_pdf`, ...), so a bad option runs no detection at all.

| Condition | HTTP | Code (fixed message; the offending value is never echoed) |
| --- | --- | --- |
| Unknown type id (ids are exact, lower case, whitespace around a token trimmed) | 400 | `invalid_pii_type` |
| `pii` present but empty, an empty token, `pii` or `pii_raw` repeated, `all` combined with other ids, `pii_raw` not `true`/`false`, value longer than 512 characters | 400 | `invalid_pii_option` |
| `pii_raw=true` with no type selected | 400 | `pii_raw_requires_type` |
| PII requested while the deployment switch is off (OD-3) | 400 | `pii_not_enabled` |

`pii_raw=false`, or no parameters, is the default and changes nothing. `all` expands to every id of the running ruleset (AS-19).
- **Rejected:** (a) a request header: invisible in tooling and not the contract the PRD proposed; (b) multipart or a JSON body: changes the raw-PDF body contract, adds parsing cost and memory; (c) a server-side profile or default-on setting (FR-23, D5); (d) silently ignoring an unknown id (a typo would look like "no PII found", a false assurance, R-2); (e) rejecting unknown query parameters (would break key-in-URL callers).

### AD-24 - `GET /api/pii-types` lists the available types; function-key protected

- **Binds:** FR-24, FR-20, FR-16, SM-14
- **Prevents:** the QA page and the API disagreeing about type ids and limits; a hard-coded list in JavaScript drifting from the registry; widening the anonymous surface
- **Rule:** A new route `api/pii-types` (function name `pii_types`, `GET`, `auth_level=FUNCTION`; the host `routePrefix` is empty, so the literal route includes `api/`). It returns the registry, never document data: `{schema_version, ruleset_version, limitations, types: [{id, label, locale, recall, requires_keyword}]}`. `limitations` carries the FR-20 sentence once, so the API and the QA page show the same words. Response is static, `Cache-Control: no-store`. When the deployment switch is off it returns 404 with code `pii_not_enabled`. The existing test that only `health` and the opt-in UI routes are anonymous stays true and gains `pii_types: FUNCTION`.
- **Why FUNCTION, not ANONYMOUS:** the list is not sensitive, but `health` is anonymous only as a platform probe; the QA page already holds a key to use `/api/detect`, so anonymity buys nothing and would add an anonymous route to a service whose CON-6 posture is "key now, Entra later". Cost: the QA page loads the list only after the key is entered (AD-28).
- **Rejected:** (a) types list embedded in `qa.js` (drift); (b) types injected into the anonymous `/ui` HTML at serve time (unauthenticated disclosure of capability, and the static-file serving stays dumb); (c) types returned inside `/api/health`.

### AD-25 - Response schema 1.1: additive `pii` objects, always emitted, per-page status

- **Binds:** FR-17, FR-19, FR-21, FR-8, OQ-13, OQ-18, AS-25, AS-27, SM-13, SM-14
- **Prevents:** two response shapes per version, a scanned page returning an empty list that looks like "no PII", an existing consumer breaking, a schema that changes without a version change
- **Rule:** `SCHEMA_VERSION` becomes `"1.1"` and is always emitted (also by `/api/health` and `/api/pii-types`). No existing field is renamed, removed or changed in meaning. Added fields:

| Where | Field | Shape |
| --- | --- | --- |
| Top level | `pii` | `{requested_types: [ids], raw_values: bool, ruleset_version: string}`; `requested_types` is empty and `raw_values` false when PII is off |
| Each page with `status = ok` | `pii` | `{status, matches?, error_code?}` |
| `pii.status` | `checked`, `not_available`, `not_requested`, `error` | `checked`: text layer usable and scanned; `not_available`: no usable text layer (the same gate as `other_lines`); `not_requested`: option absent; `error`: the PII step failed or hit a limit while the page itself is `ok` (OD-1, an addition to AS-25) |
| `pii.matches` | present **only** when `status = checked`; may be empty | one object per match, below |
| `pii.error_code` | present only when `status = error` | `pii_failed` or `pii_limit_exceeded` |
| Pages with `status` `error` or `not_processed` | no `pii` field | the page status takes precedence (FR-19, OQ-13) |

A PII match: `{page, pii_type, polygon_pt (4 points), bbox_pt {x, y, width, height}, confidence, evidence [pattern|checksum|keyword|context], value_masked, source: "textlayer"}`, plus `value` **only** when the request set `pii_raw=true` (absent, never null or empty, otherwise). Geometry shapes are those of `detections` in the real code. `complete` stays "every page `ok`" and additionally becomes `false` if any page has `pii.status = error`, so a partial PII result is never reported as complete. **Compatibility:** consumers that ignore unknown fields see the 1.0 fields unchanged; a strict `schema_version == "1.0"` check fails, which is accepted (FR-21, OQ-18 default). The `pii` object is additive output of the new feature; SM-14 is evidenced field-by-field on everything that existed in 1.0 (`detections`, `other_lines`, geometry, `complete` when PII is off) against a golden baseline captured before the change (AD-30), because `elapsed_s` already makes literal byte equality impossible (OD-2). **Schema source:** create `schemas/response.schema.json` covering the whole 1.1 response and the new error bodies, as AD-7 already requires but the repository lacks (OD-5); a test fails if the schema file changes without `schema_version` changing; the schema file is excluded from the deployment package (`.funcignore`) because only tests use it.
- **Rejected:** (a) keeping 1.0 when PII is off (two shapes per version; the PRD's AS-27 recommended always-emit); (b) emitting `matches: []` for `not_available` (the ambiguity FR-19 forbids); (c) a `pii` field on non-`ok` pages (contradicts FR-19 precedence); (d) failing the whole page on a PII-only fault (a PII bug would destroy barcode results; this is the alternative to OD-1).

### AD-26 - Masking happens in the worker at match creation; values travel only as `Sensitive`; raw crosses the pipe only if requested

- **Binds:** FR-18, FR-22, SM-12, AS-24, AD-10 (extends)
- **Prevents:** raw PII existing longer or in more places than needed; a masked or raw value reaching a log, `repr`, exception or error body; a serialiser that quietly emits a leaked value
- **Rule:** **Masking rule** (`pii/masking.py`, pure, length-preserving): within the matched original text, keep the last 4 alphanumeric characters, replace every earlier alphanumeric character with `*`, keep separators; a value with 4 or fewer alphanumerics is fully masked; uniform for all types (AS-24, OQ-20 default). Masking runs in the worker as soon as a match is accepted. If `raw` was not requested, the raw string is discarded in that same function and is never put in the match dict, so it never crosses the pipe. If `raw` was requested, `value` is added. `sensitive.py` defines `Sensitive`, a wrapper that is **not a `str` subclass** (so `json.dumps` raises `TypeError` instead of quietly emitting it), with `repr`, `str` and `format` returning a fixed `<redacted>` string, picklable for the worker pipe, and one method `reveal()`. `value_masked` and `value` are always wrapped (masked values count as sensitive, FR-22). The serialiser in `adapters/handler.py` (`to_json`, used by `function_app.py`) calls `json.dumps` with a `default` hook that reveals; it is the **only** caller of `reveal()` outside tests (AST test). A forgotten hook fails closed as a 500 `internal_error`. Code in `pii/` contains no `print`, `logging` or `warnings` use and no `raise` whose arguments are non-constant (AST test), so exception text cannot carry a value; `process_page` and `isolation` already drop exception text. Existing barcode `text` stays a plain `str`; moving it to `Sensitive` is deferred (see Deferred), not required by this change.
- **Rejected:** (a) a `str` subclass (bypasses the allow-list); (b) masking in the parent (raw would cross the pipe and sit in the host process by default); (c) returning raw by default or a separate raw endpoint (D4); (d) type-specific masking in release 1 (OQ-20 default is uniform).

### AD-27 - Allowed outputs, no retention, response headers

- **Binds:** FR-22, FR-23, SM-12, SM-15, AS-28, AD-9, AD-18 (extends)
- **Prevents:** PII reaching logs, telemetry, URLs, caches or disk; a PII result or option surviving the request
- **Rule:** Outside the HTTP response body the only PII-related output is **a count per PII type** and, optionally, `pii_raw` as a boolean. They are logged by the **parent** in the existing `request done` record (`handler.handle_detect`) from the assembled result by counting match `pii_type` fields (the worker has no log handler configured, so a worker-side line would be lost anyway); the worker's own `page done` record may add the same counts but never more. Never logged: values, masked values, file names, text snippets, query strings, the `code` parameter. Error bodies keep fixed messages (`invalid_pii_type` etc.); `handle_detect` keeps its catch-all that never emits exception text. **No retention:** no new module-level mutable state; compiled patterns are immutable constants; `TextLayer`, text and matches live only inside `process_page`; the isolated path kills the worker after every request (`detect_isolated`), so extracted text cannot survive in any process; `detect(isolate=False)` is for tests and the benchmark only, and `BD_ISOLATE` must not be disabled in a deployment (DEPLOYMENT.md, AD-31). `/api/detect` and `/api/pii-types` responses gain `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` (a header-only change, OD-9). Platform request logs may record the URL: option names and type ids are non-sensitive (AS-28); clients should send the key in `x-functions-key`, not `?code=`, because the platform may log the URL.
- **Rejected:** a debug "log PII" flag; hashing values for logs (a hash of a short numeric is reversible by enumeration).

### AD-28 - QA page: per-request controls, no persistence, `textContent` only

- **Binds:** FR-24, FR-20, FR-22, CON-4 (QA exception), OQ-20, AS-29
- **Prevents:** PII persisting in the browser, markup injection from document text, a private detection path, an unclear raw-value control
- **Rule:** Only `qa_ui/qa.html`, `qa.js`, `qa.css` change; **no new static file, so `_QA_FILES`, the `_register` list and the CSP string in `function_app.py` do not change** (`connect-src 'self'` already covers `/api/pii-types`). Behaviour:
  - After the key is entered (the `change` event), the page calls `GET /api/pii-types` with `x-functions-key`. 401/403 shows the existing key message; 404 `pii_not_enabled` hides the PII section with "PII detection is not enabled on this deployment" and leaves the barcode flow untouched.
  - The PII section lists one checkbox per returned type, grouped by `recall`, with Select all and Select none; **nothing is ticked on load**. A separate raw-value checkbox is unticked, disabled while no type is ticked, shown with a synthetic-files-only warning, and **resets to unticked after every Process** (OD-8).
  - Processing sends `POST /api/detect?pii=<ids>[&pii_raw=true]` built with `URLSearchParams` from the ids the endpoint returned (no free-text input), with the key in `x-functions-key`, exactly like barcodes (no private path).
  - Results: a "PII matches" table (number, page, type, masked value, raw value column only when raw values came back, confidence, position) and per-page status text (`checked`, `not available - no text layer`, `error`); PII polygons are drawn on the existing page canvases with a distinct style and an id namespace separate from barcodes. The banner shows counts per type only.
  - Visible, fixed texts: "QA use with synthetic or non-PII test files only. Do not upload real documents." and the `limitations` text from the types endpoint wherever PII results appear (FR-20).
  - **No persistence:** no `localStorage`, `sessionStorage`, cookie or IndexedDB; the selection is **not** remembered, not even in `sessionStorage` (FR-24 forbids it, and the key is already memory-only); no `console.*` calls. A static check on `qa.js` enforces both (AD-30).
  - Values are inserted with `textContent` or `setAttribute` of non-markup strings only; no `innerHTML`.
  - The "Raw JSON" panel and "Download JSON" use a copy with raw `value` fields removed (OD-6); the on-screen table is the only place raw values appear, and the downloaded file name is generic (not derived from the PDF name).
- **Rejected:** remembering the selection (FR-24); a raw toggle that persists across requests; a downloadable file that contains raw values.

### AD-29 - Bounded work: text-only cost, hard caps, no new deadline

- **Binds:** FR-19, AD-8, AS-31, OQ-22, SM-C5
- **Prevents:** a large text layer or a pathological regex starving the worker; partial results presented as complete; unmeasured performance claims
- **Rule:** Extraction cost is one `count_chars`, one `get_text_range`, regex passes over short lines, and `get_charbox` only for matched characters; no per-character font calls and no raster work (AD-20). The `Config` gains operational limits, settable as `BD_PII_*` environment variables (they limit work, they do not select types): `pii_max_page_chars` (default 200,000), `pii_max_line_chars` (2,000), `pii_max_matches_per_page` (500). The character count is checked **before** `get_text_range`. Exceeding any cap gives `pii.status = error`, `error_code = pii_limit_exceeded`, with **no partial matches** (all or nothing). The 180 s request deadline, the 25 MB body cap, the 20-page cap, the worker kill and `host.json` are unchanged; PII runs after the barcode passes of the same page, inside the page's time. `re` cannot be interrupted, so ReDoS is controlled by construction: patterns have no nested quantifiers, lines are capped, and a registry test runs each pattern on adversarial inputs of the cap length under a time bound. A hang is still bounded by the worker kill (pages become `not_processed`). Response size is bounded by 500 matches per page. **Targets are proposals, not facts:** at most 10% added p95 time per page and no material peak-memory change with all types selected (AS-31). They are measured with a harness on the synthetic corpus, reported next to every recall figure (SM-C5), and authoritative only on the Linux target (AD-6, OQ-22); Windows runs are indicative.
- **Rejected:** a separate PII deadline or per-type budgets (no way to interrupt `re`; the worker kill is the control); silently truncating long lines (silent misses).

### AD-30 - Test strategy: synthetic only, privacy canary first, regression baseline before any change

- **Binds:** FR-25, FR-22, FR-23, FR-21, SM-8 to SM-15, SM-C4, SM-C5, AD-17 (extends)
- **Prevents:** real documents in tests, accuracy claims from the detector's own output (SM-C3 circularity), regression of barcode behaviour, privacy tests that leak on failure
- **Rule:**
  1. **Baseline first:** before any production change, capture the current `detect` output for a fixed synthetic set (barcodes, other lines, scanned-style, rotated) as golden JSON test fixtures with `elapsed_s` removed; SM-14 compares everything that existed in 1.0 against it with PII off.
  2. **Generator:** `tests/pii_corpus.py`, built on `tests/pdfgen.py` (kept dependency-light; `scripts/` import it), deterministic, writes in memory only, extends `Page` with an optional crop box and computes expected text boxes from standard Helvetica width metrics, so expected positions come from the generator, not the detector. Corpus: every type with checksum-valid fake values, rotated 90/180/270, cropped, image-only (no text layer) pages, multi-page mixed files, pre-masked values, and a **PII-free canary set** of look-alikes (Luhn-failing 16 digits, ABA-failing 9 digits, dates, balances, reference numbers, ZIP-like amounts) for false positives (SM-C4).
  3. **Unit:** validators with public test vectors; masking properties (never more than 4 alphanumerics of the raw survive; length preserved); registry invariants and ReDoS timing; `request.parse` table tests for every error code.
  4. **Geometry:** matched box IoU against generator positions at least 0.85 (SM-11) on rotated and cropped pages.
  5. **Contract:** schema validation of default, PII, raw, `not_available`, `error`, limit and 400 responses; `schema_version` equals `1.1`; the existing test asserting `"1.0"` changes to `"1.1"` as an intended consequence.
  6. **Privacy canary** (`tests/test_pii_privacy.py`), extending `test_decoded_text_never_reaches_logs_or_output`: fixed fake values for every type (distinct enough that the raw, separator-free and masked renderings are unique strings), run with raw on and off, isolated and inline, capturing `caplog` at DEBUG for all loggers and `capfd` (not only `capsys`, because the worker is a spawned process whose output bypasses `capsys`); inline fault injection raises an exception whose text is the canary; the isolated path is covered by limit-trip and corrupt-text-layer cases because a monkeypatch does not cross `spawn`; assertions use a helper returning a boolean so a failing assert cannot print the leaked text. A post-run scan step greps JUnit output, `.pytest_cache` and temp directories for raw and masked renderings.
  7. **No retention:** extend `test_no_files_are_left_behind_by_a_request` to PII requests.
  8. **Static tests:** AST import-boundary test for `pii/` (AD-19), `reveal()` caller test and no-logging/no-dynamic-raise test (AD-26), and a grep test that `qa.js` has no `localStorage`, `sessionStorage`, `cookie`, `indexedDB`, `innerHTML` or `console.`.
  9. **Auth and routes:** `pii_types` is FUNCTION; no new anonymous route; route list gains `api/pii-types`; with the switch off the PII paths answer `pii_not_enabled`.
  10. **Accuracy and cost:** `scripts/pii_benchmark.py` prints recall, precision and box IoU per type, `not_available` correctness, and p95 time and peak memory with PII on versus off; output is counts and metrics only and deterministic. Recall targets (SM-8, SM-9) become test thresholds only after OQ-16 is accepted; SM-12, SM-13, SM-14 and SM-15 are hard gates from the start.
  11. **Packaging:** `scripts/package_check.py` adds the `pii/` files and `textlayer.py`, `sensitive.py` to the required list, asserts `schemas/` and `tests/` do not ship, calls detect with `pii` and checks a masked match and no `value`; `scripts/smoke_test.py` adds: types endpoint refused without a key and listing `account_number` with one, a synthetic text page returning a masked match with no `value`, `pii=bogus` giving 400 `invalid_pii_type`, `pii_raw=true` alone giving 400, an image-only page giving `not_available`, and a `--pii` flag (like `--qa-page`) that expects `pii_not_enabled` when absent; the script prints check names only, never values.
- **Rejected:** real or Sample Set documents in any automated test (OQ-17); expected positions taken from detector output; a monkeypatch-only fault injection claimed to cover the worker.

### AD-31 - Deployment and observability: no new storage, new switch and limits, OCR seam only

- **Binds:** CON-5, CON-6, FR-22, FR-23, AD-11, AD-18
- **Prevents:** PII processing reachable in production by accident, a new store, an unreviewed telemetry field
- **Rule:** No storage, queue, secret or Azure resource is added; the host's own storage account remains the only one. New app settings (names proposed): `BD_ENABLE_PII` (default **unset = off**; `1` only on the QA app; OD-3), `BD_PII_MAX_PAGE_CHARS`, `BD_PII_MAX_LINE_CHARS`, `BD_PII_MAX_MATCHES_PER_PAGE`. None selects PII types (FR-23). `BD_ISOLATE` must stay unset or `1`. Log fields added: `pii_counts` (type to count) and `pii_raw` (boolean) in the parent `request done` record only. `DEPLOYMENT.md` changes on approval: routes list gains `GET /api/pii-types` (function key) and the query options; app settings table gains the four settings; errors list gains the four 400 codes; "What ships" file count and list updated (the `pii/` package, `textlayer.py`, `sensitive.py`; `schemas/` excluded by `.funcignore`); Auth row states that responses can now contain masked or raw PII, so Entra plus network restriction is a precondition for real documents (CON-6); Monitoring row notes query strings may appear in platform logs (names only; keys belong in the header); readiness checklist gains rows: PII on Linux not verified, PII accuracy on real documents not measured (synthetic only), Compliance and Security sign-off (OQ-21) open. `host.json` is unchanged. **OCR deferral:** scanned pages report `not_available`; the seam is AD-20; no OCR component, licence decision, setting or route exists in this change.

### AD-32 - Release gate and security envelope

- **Binds:** CON-6, OQ-21, OQ-4, FR-24, R-1 to R-10
- **Prevents:** real consumer documents reaching a PII-capable endpoint under function-key-only protection; the QA page becoming a production surface
- **Rule:** Real documents are blocked by process and by switch, not by code alone: `BD_ENABLE_PII` is off wherever Entra authentication, network restriction and the OQ-21 sign-off are not in place; the QA page remains the only PII client in release 1 and only where `BD_ENABLE_QA_PAGE=1` (never production). Authentication for `/api/pii-types` and `/api/detect` is the function key now (AD-16 seam unchanged); the Entra/network decision stays at the deployment gate. QA CSP is unchanged (`default-src 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'none'`). No CORS. Residual risks recorded for the owner: rule-based recall misses names, addresses and unlabelled PII and "no matches" must not be read as "PII-free" (limitations text everywhere results appear); scanned pages return nothing; a hidden OCR layer is treated as a text layer; masked last-4 values and the raw option widen exposure on a function-key-only endpoint; a client that puts the key in `?code=` may have it logged by the platform; `BD_ISOLATE=0` would keep text in the host process; browser memory holds results until the tab is closed; synthetic accuracy does not predict real-document accuracy.

## Amendments to approved ADs (take effect only on approval; the base file is updated afterwards, not by this draft)

| AD | Amendment |
| --- | --- |
| AD-5 | The text-layer gate becomes the shared `TextLayer.usable` (AD-20), used by `other_lines` and PII; `other_lines` output unchanged |
| AD-7 | Response is 1.1 with the `pii` objects (AD-25); error code table gains four 400 codes (AD-23); a schema file is created (OD-5) |
| AD-9 | No-retention rule extends to PII text, matches and options (AD-27); worker-kill-per-request is the process-level guarantee |
| AD-10 | `Sensitive` is introduced in the real code for PII values (AD-26); barcode text migration deferred |
| AD-13 | The QA page's PII controls fall under the existing recorded CON-4 exception (AD-28); the local UI is not extended |
| AD-16 | One more route, `/api/pii-types`, at `FUNCTION` (AD-24) |
| AD-17 | Adds PII canary, corpus, baseline, static tests (AD-30) |
| AD-18 | Log fields gain `pii_counts` and `pii_raw` (AD-27) |

## Consistency Conventions (delta)

| Concern | Convention |
| --- | --- |
| Naming | PII type ids `snake_case`, permanent, closed list; JSON fields `snake_case`; new error codes `invalid_pii_type`, `invalid_pii_option`, `pii_raw_requires_type`, `pii_not_enabled`; page-level `pii_failed`, `pii_limit_exceeded` |
| Data and formats | PII geometry identical to `detections` (Page Points, top-left origin, `polygon_pt`, `bbox_pt` dict, 0.01 precision); confidence in [0, 1], 2 decimals; matches sorted by bbox y, x, type |
| State and cross-cutting | Options in `PiiRequest`, never in `Config`; values only as `Sensitive` until the serialiser; counts per type only in logs; no new mutable global state; PII code uses only the standard library |

## Capability to Architecture Map and PRD Traceability

| PRD item | Realised in | Decision |
| --- | --- | --- |
| FR-16 per-call selection, off by default, closed list, `all`, 4xx on bad option | `pii/request.py`, `adapters/handler.py`, `function_app.py` | AD-23, AD-24 |
| FR-17 match fields, geometry, empty list vs unavailable, one per line, cross-type, dedupe, confidence | `pii/engine.py`, `pii/locate.py`, `textlayer.py`, `geometry.py` | AD-20, AD-22, AD-25 |
| FR-18 masked by default, raw on request, raw only in body, raw needs a type | `pii/masking.py`, `sensitive.py`, handler serialiser | AD-23, AD-26 |
| FR-19 text layer only, status values, same gate, precedence, hidden OCR layer | `textlayer.py`, `other_lines.py` (gate), `pipeline.py` | AD-20, AD-25 |
| FR-20 rules and checksums only, limitations text, determinism, pre-masked | `pii/registry.py`, `validators.py`, `engine.py` | AD-19, AD-21, AD-22, AD-24 |
| FR-21 contract, version, errors | `schemas/response.schema.json`, `__init__.py`, handler | AD-23, AD-25 |
| FR-22 no PII in logs, traces, telemetry | handler log record, `sensitive.py`, canary | AD-26, AD-27, AD-30 |
| FR-23 nothing retained, no server-side configuration | `PiiRequest` outside `Config`, worker kill, no state | AD-23, AD-27 |
| FR-24 QA page | `qa_ui/qa.html`, `qa.js`, `qa.css` | AD-28 |
| FR-25 synthetic corpus and benchmark | `tests/pii_corpus.py`, `scripts/pii_benchmark.py` | AD-30 |
| CON-6 real-document gate | `BD_ENABLE_PII`, DEPLOYMENT.md, QA-only | AD-31, AD-32 |
| CON-1, CON-3, FR-10 | stdlib only; pdfium text layer; no network | AD-19, AD-20 |
| SM-8, SM-9, SM-10, SM-11 | corpus, benchmark, geometry test | AD-21, AD-22, AD-30 |
| SM-12 | canary test, static tests | AD-26, AD-27, AD-30 |
| SM-13 | `TextLayer.usable`, schema, image-only corpus pages | AD-20, AD-25, AD-30 |
| SM-14 | baseline fixtures, additive schema, no work when off | AD-23, AD-25, AD-30 |
| SM-15 | no state, worker kill, retention test | AD-27, AD-30 |
| SM-C4 | `emit_floor`, PII-free canary set | AD-21, AD-30 |
| SM-C5 | benchmark timing and memory harness | AD-29, AD-30 |

| Assumption | Realised in |
| --- | --- |
| AS-18 off by default | AD-23 |
| AS-19 `all` | AD-23 |
| AS-20 query parameters | AD-23 |
| AS-21 one match per line | AD-22 |
| AS-22 cross-type overlap | AD-22 |
| AS-23 confidence | AD-21, AD-22 |
| AS-24 last-4 masking | AD-26 |
| AS-25 status values | AD-25 (OD-1 adds `error`) |
| AS-26 pre-masked | AD-21, AD-22 |
| AS-27 1.1 always emitted | AD-25 (OD-2) |
| AS-28 names in URL logs | AD-27, AD-32 |
| AS-29 raw control on QA page | AD-28 (OD-8) |
| AS-30 synthetic corpus | AD-30 |
| AS-31 10% target | AD-29 (to be measured) |
| AS-32 US plus IBAN | AD-21 |
| AS-33 payload PII out of scope | AD-19 |

| Open question | Architecture position |
| --- | --- |
| OQ-14 type list | Seeded with the PRD list; changes are registry entries (AD-21) |
| OQ-15 locale | US plus IBAN; new locales are new ids (AD-21) |
| OQ-16 targets | Reported; recall thresholds become tests after acceptance (AD-30) |
| OQ-17 test data | Synthetic only (AD-30) |
| OQ-18 / OQ-19 | 1.1 always emitted; query parameters (AD-25, AD-23) |
| OQ-20 | Uniform last-4; raw option exists, QA page shows it unticked (AD-26, AD-28) |
| OQ-21 / OQ-4 | Gate: switch off and QA-only until signed off (AD-32); not decided here |
| OQ-22 | Measured on Linux with the harness (AD-29) |
| OQ-23 / OQ-24 | One per line; pre-masked only with keyword (AD-22) |
| OQ-25 | Local UI, Ground Truth, benchmark unchanged (AD-19) |
| OQ-26 / OQ-6 | `TextLayer` seam for OCR; nothing built (AD-20) |

## Structural Seed (delta)

```text
Barcode_detector/
  function_app.py              # + route api/pii-types (FUNCTION); query map passed to handler; no-store headers
  schemas/response.schema.json # NEW (OD-5), tests only, not shipped
  src/barcode_detector/
    textlayer.py               # NEW: TextLayer port, PdfiumTextLayer, usable gate
    sensitive.py               # NEW: Sensitive wrapper
    pii/                       # NEW: __init__ (public API), request, registry, validators, engine, masking, locate
    other_lines.py             # changed only to use TextLayer.usable (output identical)
    pipeline.py                # process_page: optional PII branch; assemble: pii objects, complete rule
    isolation.py               # job carries PiiRequest
    config.py                  # + pii_max_* limits
    adapters/handler.py        # options in, counts to log, Sensitive-aware serialiser
    __init__.py                # SCHEMA_VERSION = "1.1"
  qa_ui/qa.html, qa.js, qa.css # PII controls and results
  tests/                       # + pii_corpus.py, golden baseline, test_pii_*.py, static tests
  scripts/                     # + pii_benchmark.py; package_check.py and smoke_test.py updated
```

## Implementation Order (suggestion; no work is authorised by this draft)

| Step | Content | Exit evidence |
| --- | --- | --- |
| P0 | Spikes (list below) and capture the golden baseline before touching code | Spike notes; baseline fixtures committed after review |
| P1 | `textlayer.py`; `other_lines` gate change; `sensitive.py`; pure `pii` modules (registry, validators, masking, engine, request) with unit tests | SM-14 baseline still green; validators and masking tests pass |
| P2 | `pii.locate`, `process_page` branch, `isolation` job argument, `assemble`, schema 1.1 and schema file, handler options and errors, limits | Contract tests; geometry IoU test; `not_available` tests |
| P3 | `api/pii-types` route, headers, switch, auth tests | Route and auth tests |
| P4 | Privacy canary, static tests, no-retention test | SM-12, SM-15 green |
| P5 | QA page changes | Route test, static `qa.js` checks, manual check with synthetic files |
| P6 | Corpus growth, benchmark and timing harness, `package_check`, `smoke_test`, `DEPLOYMENT.md` | Metrics report; package check; smoke test (staging only when authorised) |
| P7 | Acceptance against SM-8 to SM-15 on synthetic data and a review pass | Evidence table; no claim about real documents |

**Spikes before behaviour is frozen:** S1 text-index and character-box alignment in pypdfium2 (generated newlines, surrogate pairs, soft hyphens); S2 character-box height for standard and embedded fonts versus generator metrics (decides the IoU method for SM-11); S3 `pdfgen` crop box and rotated-page text positions; S4 spawn-worker behaviour and added time on Linux Flex (still open from the base work); S5 how `req.url` carries repeated and key (`code`) parameters under Core Tools and Flex; S6 licence record for the dev-only schema validator if OD-5 is accepted; S7 behaviour on scans with a hidden OCR layer.

## Decisions needing owner choice (recommendation first)

| # | Decision | Recommendation | If rejected |
| --- | --- | --- | --- |
| OD-1 | Add a fourth `pii.status`, `error`, so a PII-only fault or limit does not turn a good barcode page into a failed page (an addition to AS-25) | Add it; `complete` becomes false when it occurs | PII faults mark the whole page `error` (PRD-literal), barcode results for that page are lost |
| OD-2 | Read SM-14 and FR-16 "byte-for-byte identical" as covering every field that existed in 1.0, with the new `pii` objects always present (`not_requested`) | Yes (one shape per version; `elapsed_s` already prevents literal byte equality) | Omit `pii` when off; two shapes per version |
| OD-3 | Add deployment switch `BD_ENABLE_PII`, default off, on only for the QA app | Yes (makes CON-6 enforceable and testable) | PII reachable wherever the app is deployed |
| OD-4 | `/api/pii-types` at `FUNCTION`, not anonymous | `FUNCTION` | Anonymous would also work; the QA page could then load types before the key |
| OD-5 | Create `schemas/response.schema.json` (AD-7 requires it; missing today) and validate with a dev-only JSON Schema library, not shipped; licence and version check first | Yes | Hand-written structural checks in tests, no new dev dependency, weaker contract guarantee |
| OD-6 | QA "Raw JSON" panel and "Download JSON" omit raw `value` | Omit | Raw values can be saved to disk from the page |
| OD-7 | Report matches in hidden or white text-layer text (no ink check) | Report, and document it | Add an ink check like `other_lines` (hides real PII in the file) |
| OD-8 | QA raw-value checkbox resets to unticked after every Process | Reset | Persists for the page session |
| OD-9 | Add `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` to `/api/detect` responses (header only; also applies to barcode responses) | Add | Responses carrying PII may be cached by intermediaries |

## Deferred

- OCR engine, licence and `OcrTextLayer` (OQ-4, OQ-6); scanned-page PII.
- Entra authentication, network restriction, Compliance and Security sign-off (OQ-21): gates for real documents; not decided here.
- Migration of barcode decoded `text` to `Sensitive`, a central telemetry module and a repository-wide AST ban on free-form logging (AD-10 as written is not implemented); this change adds them for PII code only.
- Header-above-value keyword context for table layouts, exact keyword lists, windows, confidence constants, `emit_floor` values, EIN/ITIN prefix tables and the IBAN length table: set in the spec against the synthetic corpus and SM-C4.
- Locale beyond US plus IBAN; PII in barcode payloads and Other-type lines; PII in the local Validation UI, Ground Truth and benchmark (OQ-25).
- Reconciling AD-8 (concurrency 1) with `host.json` (`maxConcurrentRequests` 2) and the `response-contract.md` differences listed in the reading guide; unrelated to this change, recorded so they are not mistaken for decisions here.
- Real-document accuracy (needs Compliance, OQ-5, OQ-17); recall targets as hard thresholds (after OQ-16).

## Verification record

Read for this draft (2026-12-11): the PII PRD change, base architecture, `DEPLOYMENT.md`, `function_app.py`, `pipeline.py`, `other_lines.py`, `geometry.py`, `config.py`, `isolation.py`, `render.py`, `adapters/handler.py`, `adapters/ui_app.py`, head of `adapters/ui_server.py` and `benchmark.py`, `qa_ui/qa.html` and `qa.js`, `host.json`, `.funcignore`, `pyproject.toml`, `requirements.txt`, `tests/pdfgen.py`, `tests/test_api.py`, `test_hardening.py`, `test_other_lines.py`, `scripts/package_check.py`, `scripts/smoke_test.py`, `docs/spec-barcode-detector/response-contract.md`, `conventions.md`, and the plan index. The base PRD itself was not read; it is known only through the PII addendum's references to it. Not read in full: `passes.py`, `fusion.py`, `groundtruth.py`, `qa.css`, `ui/`, `test_detection.py`, `test_ui_server.py`, `test_groundtruth_benchmark.py`. Nothing was run: no tests, no code, no installs. Statements about pypdfium2 text behaviour (index alignment, character boxes) come from reading `other_lines.py` and are to be proven by spikes S1 and S2. No new technology is bound: standard-library `re` and `dataclasses` only; a dev-only JSON Schema library (OD-5) is **unverified** (version, licence, wheels) and must be checked before adoption.

## Change log

- 2026-12-11: Drafted (status DRAFT - PENDING OWNER APPROVAL) from the approved PRD change. Adds AD-19 to AD-32 and OD-1 to OD-9; amends no approved text. Approval record intentionally blank.
