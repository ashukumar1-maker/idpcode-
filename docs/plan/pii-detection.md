# PII Detection — Provana Implementation Plan
**Story:** docs/spec-barcode-detector/spec-pii-detection.md | **PRD:** docs/prd-barcode-detector-pii-addendum.md | **Azure Board:** not linked
**Domain:** backend (Azure Functions, Python) / web (static QA page) / CLI (benchmark, smoke)
**FDE type:** Technical
**Date:** 2026-12-11

> **Execution:** Use `provana-superpowers:delivery-execution` task-by-task, sequentially by default. Delegation requires explicit authorization; isolation requires consent.

**Goal:** Let a caller request, per `POST /api/detect`, rule-based PII and account-number detection from the PDF text layer, returning type, page, Page-Point geometry, confidence and a masked value (raw only on explicit request), with no logging, retention or server-side configuration of PII, and with 1.0 barcode output unchanged when PII is off.
**Architecture:** One `pii` package (pure registry, validators, masking, engine; `locate` is the only pdfium-facing module) behind a `TextLayer` port, run inside the existing spawned worker as an optional text-only branch of `process_page`; schema 1.1 (additive, always emitted); QA page controls; see `docs/architecture-barcode-detector-pii-addendum.md` (AD-19 to AD-32, OD-1 to OD-9).
**Tech stack:** Python 3.12, standard-library `re`/`dataclasses` (no new runtime dependency), pypdfium2 5.15.2 text layer, Azure Functions v4 Python v2 model, static JS (no framework, no new JS tooling); dev-only `jsonschema` (installed in `.venv`, not yet declared; licence record first, OD-5).

---

## Status and approval record

**Status: APPROVED - 2026-12-11.** Approved for local development of M0 to M6 only. This plan does not authorise push, deployment, app-setting change, real documents, or Compliance/Security/Legal sign-off. A local baseline commit (no push) is authorised per D-P3.

| Field | Value |
| --- | --- |
| Approver (name, role) | The requesting owner (session user, hrushikesh.pradhan), approving in the Copilot chat session. Role/title not stated. |
| Decision (approved / approved with changes / rejected) | Approved as written |
| Date | 2026-12-11 |
| SHA-256 of this plan as reviewed | 2e9f5facf221e6c956c0d5cead910f8830ca35cbb9a152e58cf449012e929f39 (before this record was filled) |
| Decisions D-P1 to D-P6 below: accepted / changed | Accepted at the recommended defaults (D-P4 stays unverified) |
| Execution authorised from (milestone), sequential, no commit/push/deploy unless stated | M0, sequential. Local baseline commit allowed (D-P3); no push, no deploy |

## Classification and reused artifacts

- **Classification:** brownfield. Requirements and architecture are already approved; discovery is not restarted. Feature impact: new optional capability on the existing endpoint; a new route; schema 1.0 to 1.1; QA page; tests, scripts, docs. Existing barcode behaviour must not change.
- **Reused (read at drafting, 2026-12-11), SHA-256 of the files as they are now:**

| Artifact | Status | SHA-256 |
| --- | --- | --- |
| `docs/prd-barcode-detector-pii-addendum.md` | APPROVED (requirements only) 2026-12-11 | `b2dceaafacd3bbbcaa696f700f0b1df4b4838c0470b430ee8055462698da0ed5` |
| `docs/architecture-barcode-detector-pii-addendum.md` | APPROVED (architecture only) 2026-12-11; OD-1 to OD-9 at the recommended defaults | `94c1a5f33703fff24ec1720ee9aad33e3c1a6af8f3b57d1263c83a71acb77de4` |
| `docs/prd-barcode-detector.md` | approved 2026-12-10 | `9b5d52505093ea34d02e9a47d75a58c8d5b9bae9e960ebf0bd15117953cb6a06` |
| `docs/architecture-barcode-detector.md` | approved revision 2 | `44146c8ec69295cb50d80e5ceb225bc12039a6b6c14baae131e39f0965ce48e3` |
| `docs/spec-barcode-detector/spec-pii-detection.md` | DRAFT (this epic's spec) | recorded at owner approval |

- **Observation to surface:** `docs/spec-barcode-detector/spec-barcode-detector.md` now hashes to `6e3131f40ae1d89fd0fb3509715829aba7384709a3e33d3a38c55fc2befd7c0d` but the plan-index approval record lists `4aeed91b6315a95b6ea9973d0703ce5d88058c92a6938c8f8d8ce2a20f6c0a85` for it (edited after approval, status now `approved`). Not caused by this change; the owner should know the base record is stale.
- **Real code, read at drafting:** `function_app.py`, `src/barcode_detector/{pipeline,other_lines,isolation,config,geometry,__init__}.py`, `adapters/handler.py`, `adapters/ui_app.py` (calls `handle_detect` with no options, so PII stays off in the local UI), `qa_ui/{qa.html,qa.js}`, `tests/{pdfgen,test_api,test_hardening,test_other_lines,conftest}.py`, `scripts/{package_check,smoke_test}.py`, `host.json`, `.funcignore`, `DEPLOYMENT.md`. The real repository is flat (no `core/`), has no `schemas/` directory, no `scripts/ci_checks.py`, and **no git commit exists** (branch `master`, nothing committed).
- **Existing suite:** the owner states 64 tests; a static count finds 52 `def test_` functions (parametrisation accounts for the rest). PII-M0-T01 records the real collected count; it is the baseline for "must keep passing".

## Required skills and MCPs (with reasons)

| Item | Why | Notes |
| --- | --- | --- |
| `provana-superpowers` (entry) and `provana-superpowers:delivery-execution` | Execute this plan task-by-task, sequentially | Isolation, worktrees, delegation, commit/push each need explicit consent |
| `provana-tdd` | Every code task: RED, then GREEN, then REFACTOR, with recorded evidence | Spikes (`[SPIKE]`) and documentation tasks are not TDD; they produce decision records and doc-drift tests |
| AI-independent code review | Required before acceptance (PII-M6-T07); the author cannot review their own work | The parent dispatches it with a different agent/context; exact reviewer skill name is **not verified** here |
| Not needed | `provana-grilling`, `provana-domain-modeling`, `provana-codebase-design` (no unresolved gap), Atlassian/Azure Boards MCP (no board link; creating items needs approval) | Revisit only if a decision below is reopened |
| Azure CLI / Functions Core Tools | Only in the deployment runbook (Appendix A), and only on a separate explicit authorisation | Not used by M0 to M6 tasks |

**Data constraint (all milestones).** Real documents are never used: not Sample Set PDFs, not any consumer document, not for spikes, tests, the benchmark, the QA page or the smoke test. Every fixture is a generated synthetic PDF with fake values, produced in memory (the only exception is PII-M4-T12, which writes synthetic files to a folder outside the repository for the operator's manual QA). No agent opens `Sample data\`. Fake values come from a fixed seed and checksum algorithms, never from real people.

## Conventions and legend

- Task ids `PII-Mn-Tnn` (the existing plan uses `Mn-Tnn`; the prefix avoids collision). Each task: skills, files, depends, RED, GREEN, REFACTOR, command(s), acceptance evidence, covers, risk.
- **No code is written in this plan** (per instruction). RED lines name the failing tests and what they assert; the implementer writes them. Test files use `pytestmark` style of the existing tests (no custom markers exist; `req` markers are **not** used because `pyproject.toml` registers none).
- Run from `Barcode_detector\`. Shorthand `PYT` = `.venv\Scripts\python.exe -m pytest`; commands are written out in full.
- Tags: `[SPIKE]` timeboxed experiment on synthetic data with a decision record; `[PII]` task touches PII values or text and must not leak them; `[SEC]` security control; `[REG]` regression guard for 1.0 behaviour; `[OWNER]` needs an owner decision or approval first; `[OP]` operator step.
- A RED step is only valid if it fails for the stated reason; record the actual output line in the evidence log (Appendix B). A GREEN step is minimal. REFACTOR keeps all tests green and adds no behaviour.
- Checkpoints are local. **No commit or push unless the owner explicitly authorises it (D-P3).** Never `git add -f`; never stage a PDF, image, ground-truth or benchmark-output file.
- Existing tests are never edited except the one intended assertion `"1.0"` to `"1.1"` (PII-M2-T13). New behaviour goes in new test files.
- Dependencies: none are installed by this plan. The only candidate is declaring `jsonschema` in `pyproject.toml` `[project.optional-dependencies] dev` (PII-M0-T11, after licence record; the installed version 4.26.0 is already in `.venv`).

## Milestones

| Milestone | Scope | Tasks | Depends on |
| --- | --- | --- | --- |
| M0 | Golden 1.0 baseline, pre-change snapshot, spikes, decision records | 13 | plan approval |
| M1 | `Sensitive`, masking, validators, registry, engine, request parsing, synthetic PDF generator, `TextLayer`, shared gate | 35 | M0 exit gate |
| M2 | `locate`/`find_pii`, pipeline branch, isolation, schema 1.1, schema file, switch, options, `/api/pii-types`, errors | 23 | M1 |
| M3 | Privacy canary (logs, `capfd` for the worker), artifact scan, retention, static tests, limits | 14 | M2 |
| M4 | QA page (checkboxes from `/api/pii-types`, per-request, raw reset, `textContent`, no persistence) | 13 | M2 (M3 for the artifact scan) |
| M5 | Benchmark and timing harness, `package_check`, `smoke_test`, `DEPLOYMENT.md`, README, contract doc, decision record | 12 | M2, M3, M4 |
| M6 | Verification, AI-independent review, evidence table, acceptance, deployment runbook (not executed) | 9 | M0 to M5 |

Total 119 tasks. Milestones run sequentially. M3 and M4 touch disjoint files (M3: `tests/`; M4: `qa_ui/`) and could run in parallel only after a dependency/ownership analysis and explicit authorisation; sequential is the default.

**File ownership by milestone (no two milestones edit the same production file except as listed):**

| File | Owner milestone(s) | Note |
| --- | --- | --- |
| `src/barcode_detector/sensitive.py`, `pii/*` (except `locate.py`, `__init__.py` API) | M1 | |
| `src/barcode_detector/textlayer.py`, `other_lines.py` (gate only) | M1 | one-line gate change, output byte-identical |
| `pii/locate.py`, `pii/__init__.py` (public API), `pipeline.py`, `isolation.py`, `config.py`, `__init__.py` | M2 | M3 adds tests only |
| `adapters/handler.py`, `function_app.py`, `schemas/response.schema.json`, `.funcignore`, `pyproject.toml` (dev extra only, if DR-006 accepted) | M2 | M5 reads `.funcignore` for package check |
| `qa_ui/qa.html`, `qa.js`, `qa.css` | M4 | |
| `tests/pdfgen.py` | M1 (backward-compatible additions only) | |
| `scripts/pii_benchmark.py`, `scripts/package_check.py`, `scripts/smoke_test.py`, `DEPLOYMENT.md`, `README.md`, `docs/...` | M5 | |
| `tests/golden/*`, `tests/test_pii_baseline.py` | M0 | read-only afterwards (changing the golden needs owner approval) |

## Decisions needing owner choice (recommendation first)

| # | Decision | Recommendation | If rejected |
| --- | --- | --- | --- |
| D-P1 | The deployment switch is a `Config` field `enable_pii` (env `BD_ENABLE_PII`, default false); the architecture left the location open (spec A-14) | Yes: consistent with `BD_*` limits; allow-listed in the "no PII selector in config" test | Read `os.environ` in the adapters like `BD_ENABLE_QA_PAGE`; the handler then needs the value passed in |
| D-P2 | QA page behaviour is evidenced by static tests plus a manual checklist; no JS test runner is added (Node tooling or `jsdom` would be a new, unreviewed dev dependency) | Static + manual | Approve a JS test harness and its licence check as a new task before M4 |
| D-P3 | No git commit exists, so "pre-change output" cannot be recovered from history. Authorise one local baseline commit (or an out-of-tree copy) of the current tree before M1, excluding PDFs, `Sample data\`, `local.settings.json` and `.venv` | Authorise a local-only baseline commit (no push) before M1; otherwise rely on the golden JSON and the hash manifest only | Work proceeds with the golden fixtures as the only baseline; a regression in a non-golden path is unrecoverable by diff |
| D-P4 | `DEPLOYMENT.md` says "deploy to a staging slot first"; Flex Consumption may not offer deployment slots (**unverified**) | Verify before authorising deployment; if absent use a separate staging app or deploy with the switch off | A deployment with PII on and no staging check |
| D-P5 | Golden comparison is exact on Windows; if the same fixtures are compared on Linux, allow a 0.01 pt float tolerance | Exact on the capture platform; tolerance only for cross-platform runs | Linux comparison may fail on last-digit float differences |
| D-P6 | This plan edits two documents whose hashes are in the approved plan-index record: `docs/spec-barcode-detector/response-contract.md` (1.1 section) and `docs/plan/plan-index.md` (pointer to this plan) | Approve both edits at plan approval (docs only) | Keep the 1.1 contract only in `schemas/response.schema.json` and this plan; contract doc stays at 1.0 |

Open from the PRD/architecture and not decided here: OQ-4/OQ-21 (Entra, network, Compliance/Security sign-off) gate any real document or non-QA deployment; OQ-6 (OCR); OQ-16 (targets as thresholds); OQ-17; OQ-22; OQ-26.

## Risks

| # | Risk | Effect | Mitigation | Task |
| --- | --- | --- | --- | --- |
| PR-1 | Raw PII or masked last-4 reaches a log, exception, URL or artefact | Policy breach (SM-12) | `Sensitive`, parent-only counts, canary with `capfd`, artifact scan, AST tests, constant-message exceptions in `pii/` | M1-T01, M3 |
| PR-2 | `other_lines` output changes when it adopts the shared gate | Barcode regression (SM-14) | Golden baseline first; one-line gate change; baseline test after every milestone | M0-T02..T04, M1-T34 |
| PR-3 | pdfium text index and character boxes misalign (generated newlines, surrogate pairs, soft hyphens, ligatures) | Wrong polygons | Spike S1/S2 before freezing `polygon()`; drop spans with no usable boxes | M0-T06, T07, M1-T33 |
| PR-4 | Rules too loose (false positives on balances, dates, reference numbers) or too tight | SM-C4/SM-8 failure | Look-alike set, `emit_floor`, `keyword_required` tuned on corpus; thresholds only after OQ-16 | M1-T35, M5 |
| PR-5 | ReDoS or very large text layers starve the worker | Hung pages | No nested quantifiers, line cap, adversarial timing test, caps all-or-nothing, worker kill | M2-T10, M3-T11, T13 |
| PR-6 | Synthetic corpus overstates real accuracy; Helvetica-metric expected boxes differ from pdfium boxes | Misleading metrics | Evidence gap stated; IoU method decided by spike S2; no real-document claim | M0-T07, M5 |
| PR-7 | Worker spawn/timing on Linux Flex unverified; Windows runs only indicative | Surprise in staging | Linux measurement only at staging (Appendix A); report Windows numbers as indicative | M5-T04, App. A |
| PR-8 | Hidden OCR text layer on a scan is treated as a text layer | Coordinates only as good as that layer | Documented residual risk; spike S7; limitation text | M0-T09 |
| PR-9 | Local `local.settings.json` has `BD_ENABLE_UI=1`, which makes `/ui` serve the local UI instead of the QA page | Manual QA of the QA page looks wrong | Run manual QA from a clean package copy with its own settings; do not edit the repo file without consent | M4-T13 |
| PR-10 | Browser behaviour is only manually evidenced | Weaker TDD for JS | Static checks, manual checklist, D-P2 | M4 |
| PR-11 | `jsonschema` licence/version not yet recorded | Release blocker for the dev dependency | DR-006 before declaring it; fallback hand-written structural checks | M0-T11 |
| PR-12 | IBAN length, EIN/ITIN prefix tables mistranscribed | Wrong validity | Public sources recorded; published example vectors; self-consistency tests | M1-T05, T06 |
| PR-13 | Query string or key logged by the platform | Key leakage | Key in `x-functions-key`; docs; options carry names only | M5-T09 |
| PR-14 | No commit history (D-P3) | Cannot diff against pre-change code | Golden fixtures, hash manifest, baseline commit if authorised | M0-T05 |

---

# M0 — Golden baseline, snapshot and spikes

**Depends on:** plan approval. **Blocks:** M1 (exit gate PII-M0-T13).
**Goal.** Freeze what 1.0 does today before anything changes, and replace the architecture's assumptions about pdfium text behaviour with recorded observations on synthetic data.
**Exit criteria.** Existing suite green with its real count recorded; golden 1.0 baseline fixtures reviewed and a passing comparison test; hash manifest written; spikes S1, S2, S3, S5, S6, S7 and a cost micro-measure recorded; DR-004 to DR-006 accepted by the owner; any observation that contradicts AD-20/AD-22/AD-25 raised to the parent as an architecture change (dependent tasks stop).

### PII-M0-T01 Record environment and the existing-suite baseline `[REG] [OP]`
- **Skills:** provana-tdd (verification only). **Depends:** plan approval. **Files:** none changed; evidence log entry.
- **Run:** `.venv\Scripts\python.exe --version` ; `.venv\Scripts\python.exe -m pytest --collect-only -q` ; `.venv\Scripts\python.exe -m pytest -q` ; `git status --short`.
- **Evidence/AC:** collected count, passed/failed/skipped, interpreter version and the `git status` summary recorded. Expected: all pass (owner states 64). If any test fails or the count differs materially, stop: the baseline is not green; report to the parent. **Covers:** SM-14 baseline. **Risk:** tests spawn worker processes and take minutes; flaky timing tests would be recorded, not hidden.

### PII-M0-T02 Baseline case set (synthetic) `[REG]`
- **Skills:** provana-tdd. **Depends:** T01. **Files:** Create `tests/pii_baseline_cases.py`; Create `tests/test_pii_baseline.py`.
- **RED:** `test_cases_are_deterministic_and_synthetic` asserts a function returns an ordered mapping of case name to PDF bytes with exactly: `qr_image`, `code128_vector`, `datamatrix_small`, `pdf417`, `qr_rotated_90`, `other_line_ocrb` (six filler text lines plus an OCRB digit line, like `test_other_lines.py`), `plain_text_page` (digits and dates, no barcode; `other_lines = checked`), `blank_page` (`not_available`), `multi_page_mixed` (3 pages); building twice gives byte-identical output; every value starts with `%PDF`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_baseline.py -q -k cases` → `ModuleNotFoundError: pii_baseline_cases`.
- **GREEN:** builders over `pdfgen.Page`, `barcode_matrix`, `build_pdf`; fixed text, no randomness. **REFACTOR:** none.
- **Evidence/AC:** test passes; no file is written. **Covers:** SM-14, FR-25. **Risk:** pdfgen output must stay byte-identical when M1-T25 extends it (guard in that task).

### PII-M0-T03 Capture the golden 1.0 output (before any production change) `[REG] [OWNER]`
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Create `tests/golden/capture_baseline.py`; Create `tests/golden/baseline_1_0.json` (generated).
- **RED:** in `tests/test_pii_baseline.py`: `test_golden_file_has_every_case_and_no_elapsed_fields` (fails: file missing) and `test_capture_refuses_when_schema_version_is_not_1_0` (monkeypatch `barcode_detector.SCHEMA_VERSION` to `"1.1"`, expect `SystemExit`; fails: script missing).
- **GREEN:** the script runs `detect(pdf, Config(isolate=False))` for each case, removes top-level and per-page `elapsed_s`, and writes sorted-key JSON; it refuses to run unless `SCHEMA_VERSION == "1.0"`, so it cannot re-capture after the change. Run once: `.venv\Scripts\python.exe tests\golden\capture_baseline.py`. **REFACTOR:** none.
- **Evidence/AC:** both tests pass; the JSON holds only synthetic decoded strings and geometry; a reviewer other than the author skims it. After this task the golden file is read-only; changing it needs owner approval. **Covers:** SM-14, FR-16. **Risk:** floats are captured on Windows (D-P5).

### PII-M0-T04 Baseline comparison test, with a mutation proof `[REG]`
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `tests/test_pii_baseline.py`.
- **RED:** `test_comparator_detects_a_changed_coordinate` (in-memory copy of one golden case with one coordinate altered by 0.5 must be reported as different) and `test_comparator_ignores_schema_version_and_pii_objects` (a copy with `schema_version = "1.1"`, a top-level `pii` and per-page `pii` objects compares equal). Fails: no comparator.
- **GREEN:** `normalise()` removes `elapsed_s`, `schema_version`, top-level `pii` and page `pii`; `test_output_matches_golden[case]` compares exact equality for each case against `detect(...)`. It passes immediately on unchanged code (characterization); the mutation test is the RED proof.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_baseline.py -q`. **Evidence/AC:** all pass. **Covers:** SM-14, FR-16, FR-21. **Risk:** over-normalising could hide a real change; the normaliser removes only the four named keys.

### PII-M0-T05 Pre-change hash manifest and baseline-commit decision `[OWNER]`
- **Skills:** none (documentation). **Depends:** T04. **Files:** Create `docs/plan/pii-baseline-manifest.md`.
- **Steps:** list SHA-256 of `function_app.py`, `host.json`, `.funcignore`, `requirements.txt`, `pyproject.toml`, `DEPLOYMENT.md`, every `src/barcode_detector/**/*.py`, `qa_ui/*`, `tests/*.py`, `scripts/*.py` (not `local.settings.json`, not `.venv`, not `Sample data\`), via `Get-FileHash`. Ask the owner D-P3: authorise one local baseline commit (no push) before M1.
- **Evidence/AC:** manifest exists; D-P3 answer recorded. **Covers:** PR-14. **Risk:** a hash list cannot restore code; without a commit a regression outside the golden cases cannot be diffed.

### PII-M0-T06 [SPIKE] S1: text index and character-box alignment in pypdfium2 `[PII-NONE]`
- **Skills:** none (spike); timebox half a day. **Depends:** T04. **Files:** Create `spikes/s08_pii_textlayer.py`; Create `spikes/test_s08_pii_textlayer.py`; output `spikes/out/s08.json` (synthetic text only).
- **Questions:** which characters separate lines in `get_text_range`; whether `count_chars` equals `len(get_text_range(0, n))` and char index equals string index (generated newlines, non-BMP characters, soft hyphen, ligatures, NBSP); whether `get_charbox` returns a blank or zero box for spaces and newlines.
- **Run:** `.venv\Scripts\python.exe -m pytest spikes\test_s08_pii_textlayer.py -q`. **Evidence/AC:** observations table feeds DR-004. If index alignment fails for common text, raise an AD-20 change. **Covers:** AD-20, FR-17. **Risk:** `tests\pdfgen.py` writes text via UTF-8 `str.encode()`; non-ASCII cases may need spike-local raw bytes.

### PII-M0-T07 [SPIKE] S2: character-box height and width versus Helvetica metrics
- **Skills:** none (spike). **Depends:** T06. **Files:** Create `spikes/s09_pii_boxes.py`; `spikes/test_s09_pii_boxes.py`.
- **Questions:** for sizes 8, 10, 12 and 18, do pdfium boxes follow font ascent/descent or cap height; width error versus the Helvetica advance widths for ASCII; which expected-box convention makes an honest IoU of at least 0.85 (SM-11) possible without taking positions from the detector.
- **Run:** `.venv\Scripts\python.exe -m pytest spikes\test_s09_pii_boxes.py -q`. **Evidence/AC:** a ratio table and the chosen convention (feeds DR-004 and PII-M1-T26). **Covers:** SM-11, AD-30. **Risk:** if no convention reaches 0.85, SM-11's IoU method becomes an owner decision.

### PII-M0-T08 [SPIKE] S3: crop box and `/Rotate` text positions
- **Skills:** none (spike). **Depends:** T06. **Files:** Create `spikes/s10_pdf_variants.py` (spike-local mini PDF writer with `/CropBox`; not reused by production tests); `spikes/test_s10_pdf_variants.py`.
- **Questions:** for rotate 0/90/180/270 and a crop box offset from the media box, are `get_charbox` values in unrotated user space (as `other_lines.py` assumes) and does `geometry.user_to_frame` return the analytically expected top-left coordinates for the visible frame?
- **Run:** `.venv\Scripts\python.exe -m pytest spikes\test_s10_pdf_variants.py -q`. **Evidence/AC:** a table of expected versus observed corners; feeds DR-004 and PII-M1-T25, T26. **Covers:** FR-17 (FR-3 geometry), AD-20. **Risk:** if crop handling differs from barcodes' assumptions, AD-2 reuse needs a change request.

### PII-M0-T09 [SPIKE] S7: hidden text, scanned pages with a text layer, and the gate boundary
- **Skills:** none (spike). **Depends:** T06. **Files:** Create `spikes/s11_pii_hidden_text.py`; `spikes/test_s11_pii_hidden_text.py`.
- **Questions:** are render-mode-3 (invisible) and white-fill text counted by `count_chars` and returned (OD-7 expects yes); does an image-only page give 0 characters; a page with 19 versus 20 non-space characters at the `text_layer_min_chars` boundary (note `count_chars` counts all characters, including whitespace: the real gate is on character count, not non-space count); behaviour on an image plus invisible text layer.
- **Run:** `.venv\Scripts\python.exe -m pytest spikes\test_s11_pii_hidden_text.py -q`. **Evidence/AC:** observations for DR-004; the exact meaning of `usable` is fixed from them. **Covers:** FR-19, OD-7, PR-8. **Risk:** the PRD and AD-20 say "characters"; if the real gate counts whitespace, state it so it is not mistaken for a bug.

### PII-M0-T10 [SPIKE] S5: how the Azure `HttpRequest` exposes repeated and `code` parameters
- **Skills:** none (spike). **Depends:** T04. **Files:** Create `spikes/s12_request_params.py`; `spikes/test_s12_request_params.py`.
- **Questions (in-process, `azure.functions.HttpRequest`):** `req.url` keeps the full query; `req.params` collapses repeated names; `urllib.parse.parse_qs(urlparse(req.url).query, keep_blank_values=True)` keeps repeats and blanks; a `code=` value (use the literal `NOT-A-REAL-KEY`) is present in the URL and must be ignored. Optional `[OP]`: repeat with Core Tools (`run_func.cmd`) if installed; Flex behaviour is verified only at staging (Appendix A).
- **Run:** `.venv\Scripts\python.exe -m pytest spikes\test_s12_request_params.py -q`. **Evidence/AC:** booleans recorded; feeds DR-005 and PII-M2-T21. **Covers:** AD-23, FR-16, S5. **Risk:** local host behaviour may differ from the platform.

### PII-M0-T11 [SPIKE] S6: licence and version record for the dev-only JSON Schema library `[OWNER]`
- **Skills:** none (documentation). **Depends:** T01. **Files:** none changed.
- **Steps:** read `jsonschema` 4.26.0 metadata in `.venv` (licence field, transitive packages via `pip show jsonschema`); record in the same style as DR-002/DR-003. A vulnerability lookup (as in DR-002) uses package names only; it needs the owner's consent because it calls a public service.
- **Evidence/AC:** licence, transitive licences and decision recorded for DR-006. Decision: declare `jsonschema` in `pyproject.toml` `[project.optional-dependencies] dev` (tests only; not in `requirements.txt`; not shipped). If the licence or audit is unacceptable, fall back to hand-written structural checks (OD-5 alternative). **Covers:** OD-5, CON-1, R-8, PR-11. **Risk:** it is installed but undeclared today.

### PII-M0-T12 [SPIKE] Text-extraction cost micro-measure (indicative, Windows)
- **Skills:** none (spike). **Depends:** T06. **Files:** Create `spikes/s13_pii_cost.py`; `spikes/test_s13_pii_cost.py`.
- **Questions:** time for `count_chars`, one `get_text_range`, and `get_charbox` for 100 characters on synthetic pages of 5k, 50k and 200k characters, compared with the time `find_other_lines` takes on the same page; sanity of the caps (200,000 characters per page; 500 matches).
- **Run:** `.venv\Scripts\python.exe -m pytest spikes\test_s13_pii_cost.py -q`. **Evidence/AC:** numbers recorded as indicative only (authoritative on Linux, AD-29). **Covers:** AD-29, SM-C5, PR-5, PR-7. **Risk:** none for production; do not over-read Windows timings.

### PII-M0-T13 Decision records and M0 exit gate `[OWNER]`
- **Skills:** none (documentation). **Depends:** T06 to T12. **Files:** Create `docs/decisions/DR-004-pii-textlayer.md` (S1, S2, S3, S7, S12: separators, index alignment, box convention, gate meaning, hidden text, crop/rotate), `DR-005-pii-request-parameters.md` (S5), `DR-006-jsonschema-dev-dependency.md` (S6), each using `docs/decisions/_template.md` headings, status `proposed`.
- **Evidence/AC:** owner marks DR-004 to DR-006 accepted; no observation contradicts AD-20/22/25, or a change request has been raised and answered. Until then M1-T25 and later tasks that depend on box conventions do not start; pure-Python M1 tasks (T01 to T24) may start after plan approval. **Covers:** AD-20, AD-22, AD-23, AD-30. **Risk:** spike results may change the plan; update this file by change control, not silently.

---

# M1 — Pure PII modules, synthetic generator, TextLayer and shared gate

**Depends on:** M0 (T01 to T05 for T01 to T24; full exit gate for T25 onward). **Blocks:** M2.
**Goal.** Build everything that needs no pipeline: `Sensitive`, masking, validators, registry, engine, request parsing, the synthetic PDF corpus and the `TextLayer` port. Nothing in this milestone changes request behaviour.
**Exit criteria.** All new unit tests pass; the existing suite and the golden comparison still pass; `find_other_lines` output unchanged with the shared gate; 14 rule ids exist with fixtures; look-alike false matches per page measured.
**Execution notes.** Every `pii/*` module (except `locate.py`, M2) uses the standard library only and contains no `print`, `logging`, `warnings` or `raise` with a non-constant argument (enforced in M3-T10; write to that rule now). Fixtures are inline fake values. Rule constants follow spec A-8 to A-13 and are recorded in DR-007 (M5-T12). Run the guard `.venv\Scripts\python.exe -m pytest tests\test_pii_baseline.py -q` at the end of each task that touches `src\`.

### PII-M1-T01 `Sensitive` wrapper `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** M0-T04. **Files:** Create `src/barcode_detector/sensitive.py`; Create `tests/test_pii_sensitive.py`.
- **RED:** `test_is_not_a_str_subclass`; `test_repr_str_format_and_fstring_are_a_fixed_placeholder` (never contain the wrapped value); `test_json_dumps_raises_type_error`; `test_pickle_roundtrip_keeps_value_for_reveal` (needed for the worker pipe); `test_reveal_returns_the_original`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_sensitive.py -q` → `ModuleNotFoundError: barcode_detector.sensitive`.
- **GREEN:** minimal slotted class with fixed `<redacted>` outputs and one `reveal()`. **REFACTOR:** none.
- **Evidence/AC:** 5 tests pass; assertion helpers never print the secret. **Covers:** FR-18, FR-22; AD-26. **Risk:** the placeholder text must not look like a masked value.

### PII-M1-T02 Masking `[PII]`
- **Skills:** provana-tdd. **Depends:** T01. **Files:** Create `src/barcode_detector/pii/__init__.py` (docstring only for now); Create `src/barcode_detector/pii/masking.py`; Create `tests/test_pii_masking.py`.
- **RED:** table tests: `4111 1111 1111 1111` shape gives `**** **** **** 1111`; values with 4 or fewer alphanumerics are fully masked; separators and length preserved; email and name examples keep only the last 4 alphanumerics; property test with a fixed-seed generator over random alphanumeric/separator strings: at most 4 alphanumerics survive, length equal, separator positions equal. "Alphanumeric" is `str.isalnum`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_masking.py -q` → import error.
- **GREEN:** pure function over the original (unfolded) text. **REFACTOR:** none.
- **Evidence/AC:** tests pass. **Covers:** FR-18 (A-24); AD-26. **Risk:** Unicode letters count as alphanumerics (accented names); documented in the test.

### PII-M1-T03 Luhn validator
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Create `src/barcode_detector/pii/validators.py` (immutable `VALIDATORS` mapping, `luhn`); Create `tests/test_pii_validators.py`.
- **RED:** `test_luhn_accepts_published_test_numbers_13_to_19_digits`; `test_luhn_rejects_a_single_changed_digit_in_each_position`; `test_luhn_rejects_lengths_12_and_20`; `test_validator_never_raises_on_non_digits`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_validators.py -q -k luhn` → import/attribute error.
- **GREEN / REFACTOR:** pure function over digits only (callers strip separators); returns bool; no exception text.
- **Evidence/AC:** pass. **Covers:** FR-20, `payment_card`. **Risk:** none.

### PII-M1-T04 ABA routing validator
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `pii/validators.py`; Modify `tests/test_pii_validators.py`.
- **RED:** `test_aba_accepts_generated_valid_numbers` (valid numbers are built in the test from a made-up 8-digit prefix plus computed check digit, not copied from real banks); `test_aba_rejects_wrong_check_digit_and_wrong_length`; weights 3-7-1 and mod 10. Command: `... -k aba` → attribute error.
- **GREEN / REFACTOR:** pure function. **Evidence/AC:** pass. **Covers:** FR-20, `routing_number`. **Risk:** about 1 in 10 random 9-digit strings pass; precision handled by keyword and the look-alike set (T35).

### PII-M1-T05 IBAN validator `[OWNER-visible table]`
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `pii/validators.py`; Modify `tests/test_pii_validators.py`.
- **RED:** `test_iban_accepts_published_example_ibans_for_at_least_ten_countries` (public registry examples written into the test); `test_iban_rejects_bad_check_digits`; `test_iban_rejects_wrong_length_for_country_and_unknown_country`; `test_every_table_entry_is_self_consistent` (length within 15 to 34; country code two letters). mod-97 with the ISO 13616 length table (A-12).
- **GREEN / REFACTOR:** pure function; table is a constant mapping; source noted in the module docstring. **Evidence/AC:** pass. **Covers:** FR-20, `iban`; PR-12. **Risk:** transcription errors; the published-example tests are the check.

### PII-M1-T06 SSN, ITIN and EIN structural validators `[OWNER-visible tables]`
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `pii/validators.py`; Modify `tests/test_pii_validators.py`.
- **Steps:** first verify the ITIN middle-digit ranges and the EIN valid-prefix list against the public IRS publications and the SSN rules against the public SSA statement; record sources in the module docstring and DR-007 (A-11 marks them **unverified** until then; if web access is not available, keep them marked unverified and report).
- **RED:** `test_ssn_rejects_area_000_666_900_to_999_group_00_serial_0000`; `test_ssn_accepts_generated_structurally_valid_values`; `test_itin_requires_leading_9_and_listed_middle_digits`; `test_ein_requires_a_listed_prefix`; `test_validators_return_bool_and_never_raise`. Command: `... -k "ssn or itin or ein"`.
- **GREEN / REFACTOR:** pure functions; constant tables. **Evidence/AC:** pass and sources recorded. **Covers:** FR-20, `ssn_tax_id`; PR-12. **Risk:** wrong tables silently drop or accept values; boundary tests on each range edge.

### PII-M1-T07 NANP phone and date-of-birth validators
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `pii/validators.py`; Modify `tests/test_pii_validators.py`.
- **RED:** `test_nanp_requires_area_and_exchange_first_digit_2_to_9_and_10_digits_or_leading_1`; `test_dob_accepts_calendar_valid_dates_1900_to_2099_including_leap_day`; `test_dob_rejects_feb_30_month_13_year_1899_and_2100`; `test_dob_has_no_clock_dependency` (the validator does not import `datetime.now`/`time`; same result on any day: A-11/SCN-3). Command: `... -k "nanp or dob"`.
- **GREEN / REFACTOR:** pure functions. **Evidence/AC:** pass. **Covers:** FR-20 (determinism), `phone`, `date_of_birth`. **Risk:** a future-date check is intentionally absent.

### PII-M1-T08 Registry model, version and fingerprint
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Create `src/barcode_detector/pii/registry.py`; Create `tests/test_pii_registry.py`.
- **RED:** `test_rule_is_frozen_with_architecture_fields` (`id, label, locale, recall, pattern, value_group, keywords, keyword_window, keyword_required, context, validator, base, keyword_bonus, checksum_bonus, premasked_factor, emit_floor`, plus an `allow_premasked` flag); `test_pattern_is_compiled_ascii_with_alnum_boundary_lookarounds`; `test_id_format_and_locale_and_recall_values_are_enforced`; `test_unknown_validator_name_is_rejected_at_construction`; `test_fingerprint_is_stable_and_changes_when_a_field_changes`; `test_ruleset_version_is_r1`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_registry.py -q` → import error.
- **GREEN:** dataclass + `RULES: tuple = ()` + `RULESET_VERSION = "r1"` + `fingerprint(rules)`. **REFACTOR:** none.
- **Evidence/AC:** pass. **Covers:** FR-20; AD-21. **Risk:** the version-vs-fingerprint guard test is enabled only in T22 (rules change daily until then).

### PII-M1-T09 Engine: length-preserving fold and candidate scan
- **Skills:** provana-tdd. **Depends:** T08. **Files:** Create `src/barcode_detector/pii/engine.py`; Create `tests/test_pii_engine.py`.
- **RED (test-local rule only, no registry rule yet):** `test_fold_preserves_length_for_nbsp_and_unicode_dashes_and_minus`; `test_match_indices_refer_to_the_original_text`; `test_boundary_rejects_a_20_digit_run_for_a_16_digit_rule`; `test_validator_failure_drops_the_candidate`; `test_candidate_has_type_span_confidence_evidence_and_raw`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_engine.py -q` → import error.
- **GREEN / REFACTOR:** `fold`, `scan_line(line, rules) -> list[Candidate]` (candidates hold the raw string in memory only; masking happens later). **Evidence/AC:** pass. **Covers:** FR-20, FR-17; AD-22 (1)(2)(3). **Risk:** folding must never change length (property test over a Unicode sample).

### PII-M1-T10 Engine: keyword gate
- **Skills:** provana-tdd. **Depends:** T09. **Files:** Modify `pii/engine.py`; Modify `tests/test_pii_engine.py`.
- **RED:** `test_keyword_before_candidate_within_40_chars_adds_keyword_evidence`; `test_keyword_at_distance_41_does_not_count`; `test_keyword_after_the_candidate_does_not_count`; `test_keyword_match_is_case_insensitive_and_word_bounded` ("Accounting" is not "Account"); `test_keyword_required_drops_candidates_without_keyword`; `test_same_or_previous_line_context_is_not_enabled_in_release_1` (field exists, engine only honours `same_line`).
- **GREEN / REFACTOR:** window default from rule (A-9). **Evidence/AC:** pass. **Covers:** FR-20; AD-21, AD-22. **Risk:** a keyword on a previous line is intentionally missed (documented gap).

### PII-M1-T11 Engine: confidence and emit floor
- **Skills:** provana-tdd. **Depends:** T10. **Files:** Modify `pii/engine.py`; Modify `tests/test_pii_engine.py`.
- **RED:** `test_confidence_is_base_plus_bonuses_clamped_to_0_1_and_rounded_to_2_decimals`; `test_ordering_checksum_plus_keyword_above_checksum_above_keyword_above_pattern_only` (A-8: 0.95 > 0.70 > 0.65 > 0.40 with the starting constants); `test_candidates_below_emit_floor_are_dropped`; `test_confidence_is_deterministic_for_equal_inputs`.
- **GREEN / REFACTOR:** formula per AD-22(3). **Evidence/AC:** pass. **Covers:** FR-17 (A-23), FR-20; AD-22. **Risk:** constants are provisional; recorded in DR-007.

### PII-M1-T12 Engine: de-duplication and cross-type overlap
- **Skills:** provana-tdd. **Depends:** T11. **Files:** Modify `pii/engine.py`; Modify `tests/test_pii_engine.py`.
- **RED:** `test_overlapping_candidates_of_one_type_collapse_by_validator_then_keyword_then_longer_then_earlier`; `test_two_types_on_the_same_span_are_both_reported`; `test_the_same_type_on_the_same_span_is_reported_once`; `test_candidates_never_cross_a_line` (one line at a time; OQ-23 default).
- **GREEN / REFACTOR:** collapse step with the AD-22(5) key. **Evidence/AC:** pass. **Covers:** FR-17 (A-21, A-22); AD-22 (1)(4)(5).

### PII-M1-T13 Engine: pre-masked values
- **Skills:** provana-tdd. **Depends:** T12. **Files:** Modify `pii/engine.py`; Modify `tests/test_pii_engine.py`.
- **RED:** `test_premasked_candidate_is_reported_only_when_rule_allows_it_and_keyword_adjacent`; `test_premasked_confidence_is_multiplied_by_the_rule_factor`; `test_premasked_without_keyword_is_dropped`; `test_premasked_forms_xxxx_and_asterisks_are_recognised`.
- **GREEN / REFACTOR:** per AD-22(6). **Evidence/AC:** pass. **Covers:** FR-20 (A-26), OQ-24. **Risk:** pre-masked text still contains last-4 digits (PII); it is treated as sensitive like any match.

### PII-M1-T14 Engine: ordering and determinism
- **Skills:** provana-tdd. **Depends:** T13. **Files:** Modify `pii/engine.py`; Modify `tests/test_pii_engine.py`.
- **RED:** `test_same_input_gives_identical_output_twice`; `test_requested_type_order_does_not_change_output`; `test_engine_output_order_is_line_start_type` (the final bbox-based order is applied in `find_pii`, M2-T04); `test_engine_holds_no_state_between_calls` (scan A, scan B, scan A again equal).
- **GREEN / REFACTOR:** stable sort key; no module-level mutable state. **Evidence/AC:** pass; `.venv\Scripts\python.exe -m pytest tests\test_pii_engine.py -q` all green. **Covers:** FR-20 (determinism), FR-23; AD-22 (8)(11).

### PII-M1-T15 Rules: `payment_card`, `routing_number`
- **Skills:** provana-tdd. **Depends:** T04, T14. **Files:** Modify `pii/registry.py`; Create `tests/pii_rule_fixtures.py`; Create `tests/test_pii_rules.py`.
- **RED:** fixture-driven parametrised test: for each rule at least 2 positive and 2 negative inline fixtures. `payment_card`: 13 to 19 digits, single space/hyphen groups, Luhn; keywords ("card", "visa", "mastercard", "card number") add confidence; positives include a Luhn-valid number in a sentence; negatives: Luhn-fail 16 digits, 20-digit run. `routing_number`: 9 digits, ABA; keywords ("routing", "ABA", "RTN"); negatives: ABA-fail 9 digits, 9 digits inside a longer run. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_rules.py -q -k "payment_card or routing_number"` → no such rule.
- **GREEN / REFACTOR:** add two `PiiRule` entries; whether `routing_number` needs `keyword_required` is decided in T35 from the look-alike set. **Evidence/AC:** pass. **Covers:** FR-20; AD-21. **Risk:** card numbers also match `account_number` after "Account" (cross-type overlap is allowed by design).

### PII-M1-T16 Rules: `iban`, `ssn_tax_id`
- **Skills:** provana-tdd. **Depends:** T05, T06, T15. **Files:** Modify `pii/registry.py`, `tests/pii_rule_fixtures.py`, `tests/test_pii_rules.py`.
- **RED:** `iban`: country letters, 2 check digits, up to 30 alphanumerics, optional groups of 4 separated by spaces, mod-97 and length (positive: published example; negative: one changed digit). `ssn_tax_id`: `NNN-NN-NNNN` and `NN-NNNNNNN` (EIN) forms; 9 contiguous digits only with a keyword ("SSN", "Social Security", "TIN", "EIN", "ITIN", "Tax ID"); structural validators from T06; negatives: area 000/666/9xx, `12-34-56789`-style non-prefix EIN, dates, phone numbers. Command: `... -k "iban or ssn"`.
- **GREEN / REFACTOR:** entries; `allow_premasked` for `ssn_tax_id` (`XXX-XX-1234`). **Evidence/AC:** pass. **Covers:** FR-20. **Risk:** date-like and phone-like strings look like SSN/EIN shapes: look-alike set (T30/T35).

### PII-M1-T17 Rules: `email`, `phone`
- **Skills:** provana-tdd. **Depends:** T07, T16. **Files:** Modify `pii/registry.py`, `tests/pii_rule_fixtures.py`, `tests/test_pii_rules.py`.
- **RED:** `email`: ASCII local part and domain with a dot and 2+ letter TLD; no validator; high base. Negatives: `a@b`, `@x.com`, text with spaces. `phone`: `(555) 123-4567`, `555-123-4567`, `555.123.4567`, `+1 555 123 4567`; NANP validator; keywords ("phone", "tel", "mobile", "cell", "fax") add confidence; negatives: invalid area code 055/155, 10-digit run inside a longer run, amounts. Command: `... -k "email or phone"`.
- **GREEN / REFACTOR:** entries. **Evidence/AC:** pass. **Covers:** FR-20. **Risk:** pattern-only phone is medium-high recall only; floor decided in T35.

### PII-M1-T18 Rules: `account_number`, `bank_loan_number`
- **Skills:** provana-tdd. **Depends:** T10, T17. **Files:** Modify `pii/registry.py`, `tests/pii_rule_fixtures.py`, `tests/test_pii_rules.py`.
- **RED:** `account_number`: 6 to 17 digits (optional separators) with a required keyword before it ("Account", "Acct", "Account No", "Account Number", "A/C"); premasked allowed. `bank_loan_number`: 6 to 20 alphanumerics with required keyword ("Loan", "Loan No", "Reference", "Ref", "Reference Number"). Negatives: the same digits without keyword; "Accounting" ; keyword after the value; digits longer than the maximum. Command: `... -k "account or loan"`.
- **GREEN / REFACTOR:** entries. **Evidence/AC:** pass (SM-8 recall is measured in T35/M5). **Covers:** FR-20, SM-8. **Risk:** highest-value type; keyword lists are seeds only (A-9).

### PII-M1-T19 Rules: `date_of_birth`, `drivers_license`, `passport`
- **Skills:** provana-tdd. **Depends:** T07, T18. **Files:** Modify `pii/registry.py`, `tests/pii_rule_fixtures.py`, `tests/test_pii_rules.py`.
- **RED:** `date_of_birth`: `MM/DD/YYYY`, `MM-DD-YYYY`, `YYYY-MM-DD`, `Mon D, YYYY` with the calendar validator and a required keyword ("DOB", "Date of Birth", "Birth Date", "Born"); `drivers_license`: 5 to 15 alphanumerics with required keyword ("Driver's License", "Driver License", "DL No", "DLN"); `passport`: 6 to 9 alphanumerics with required keyword ("Passport"). Negatives: dates without keyword, invalid dates, wrong lengths. Command: `... -k "date_of_birth or drivers or passport"`.
- **GREEN / REFACTOR:** entries. **Evidence/AC:** pass. **Covers:** FR-20 (medium recall).

### PII-M1-T20 Rules: `postal_code`, `street_address`
- **Skills:** provana-tdd. **Depends:** T10. **Files:** Modify `pii/registry.py`, `tests/pii_rule_fixtures.py`, `tests/test_pii_rules.py`.
- **RED:** `postal_code`: 5-digit or ZIP+4; a pattern-only 5-digit run is **below `emit_floor`** and not emitted; a preceding US state abbreviation or "ZIP"/"Postal" raises it above the floor (evidence `context`); negatives: `12345.67`, amounts, 5 digits inside longer runs. `street_address`: street number plus 1 to 4 words plus a street suffix (St, Street, Ave, Avenue, Rd, Road, Blvd, Dr, Drive, Ln, Lane, Ct, Court, Way, Pl, Place, Pkwy, Hwy), optional unit; lower recall by design. Command: `... -k "postal or street"`.
- **GREEN / REFACTOR:** entries. **Evidence/AC:** pass. **Covers:** FR-20 (`recall: lower` for `street_address`).

### PII-M1-T21 Rule: `person_name` (label only)
- **Skills:** provana-tdd. **Depends:** T10. **Files:** Modify `pii/registry.py`, `tests/pii_rule_fixtures.py`, `tests/test_pii_rules.py`.
- **RED:** captures 2 to 4 capitalised words only after a label ("Name:", "Customer Name", "Borrower", "Co-Borrower", "Account Holder", "Cardholder"); negatives: the same words with no label; labels followed by lower-case text or numbers; `test_no_dictionary_or_wordlist_is_used` (the rule's data has no name list; the dependency list is unchanged). Command: `... -k person_name`.
- **GREEN / REFACTOR:** entry with `keyword_required`. **Evidence/AC:** pass. **Covers:** FR-20 (documented accepted gap for unlabelled names). **Risk:** `recall: lower`.

### PII-M1-T22 Registry completeness, invariants and fingerprint guard
- **Skills:** provana-tdd. **Depends:** T15 to T21. **Files:** Modify `tests/test_pii_registry.py`, `tests/test_pii_rules.py`.
- **RED:** `test_exactly_the_14_release_1_ids_in_order`; `test_ids_unique_and_match_pattern`; `test_every_validator_name_resolves`; `test_every_rule_has_positive_and_negative_fixtures`; `test_locale_is_us_except_iban_intl`; `test_ruleset_fingerprint_is_pinned_to_ruleset_version_r1` (pins the fingerprint of the current rules; changing a rule requires changing `RULESET_VERSION` and the pinned value together). Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_registry.py tests\test_pii_rules.py -q`.
- **GREEN / REFACTOR:** add any missing fixtures; set the pinned fingerprint. **Evidence/AC:** pass. **Covers:** FR-20, OQ-14; AD-21. **Risk:** T35 will change rules; it must bump the pin or version in the same step.

### PII-M1-T23 Request parsing: success cases
- **Skills:** provana-tdd. **Depends:** T22. **Files:** Create `src/barcode_detector/pii/request.py`; Create `tests/test_pii_request.py`.
- **RED:** `test_no_parameters_gives_OFF` (`types=()`, `raw=False`); `test_pii_list_is_split_trimmed_sorted_and_deduplicated`; `test_all_expands_to_every_registry_id`; `test_pii_raw_true_with_types_sets_raw`; `test_pii_raw_false_alone_is_OFF`; `test_unrelated_parameters_are_ignored` (`code`, `foo`); input is a mapping of name to list of values (as `parse_qs` returns). Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_request.py -q` → import error.
- **GREEN / REFACTOR:** frozen `PiiRequest(types, raw)` with `OFF`; standard library plus `pii.registry` only. **Evidence/AC:** pass. **Covers:** FR-16 (A-18 to A-20); AD-23.

### PII-M1-T24 Request parsing: errors
- **Skills:** provana-tdd. **Depends:** T23. **Files:** Modify `pii/request.py`, `tests/test_pii_request.py`.
- **RED:** table test per rule: `invalid_pii_option` for empty `pii=`, empty token (`a,,b`), repeated `pii`, repeated `pii_raw`, `all` combined with another id, `pii_raw` not `true`/`false`, value longer than 512; `invalid_pii_type` for an unknown id and for wrong case (`Account_Number`); `pii_raw_requires_type` for `pii_raw=true` alone. Error precedence (spec): option-format errors, then unknown id, then raw-without-type. `test_error_messages_are_fixed_and_do_not_contain_the_value` (offending value is a canary string). Error class is local to `pii/request.py` with a code and a constant message (no import of adapters or `config`).
- **GREEN / REFACTOR:** `PiiRequestError(code)` with constant messages. **Evidence/AC:** pass. **Covers:** FR-16, FR-21; AD-23; SM-12 (no echo). **Risk:** the handler maps these to 400 in M2-T17.

### PII-M1-T25 `pdfgen` additions: crop box and hidden text `[REG]`
- **Skills:** provana-tdd. **Depends:** M0-T13 (DR-004). **Files:** Modify `tests/pdfgen.py` (backward-compatible optional arguments only); Create `tests/test_pdfgen_variants.py`.
- **RED:** `test_default_pages_have_no_cropbox_and_output_is_unchanged` (build of a fixed page equals a pinned SHA-256 computed before the change, so all existing tests that use pdfgen are unaffected); `test_crop_box_sets_the_visible_size_in_pdfium` (`pdf[0].get_size()` equals the crop size); `test_hidden_text_uses_render_mode_3_and_is_in_the_text_layer` (per DR-004/S7). Command: `.venv\Scripts\python.exe -m pytest tests\test_pdfgen_variants.py -q`; then `.venv\Scripts\python.exe -m pytest -q`.
- **GREEN / REFACTOR:** optional `crop=(x, y, w, h)` in top-left page coordinates written as `/CropBox`; `Page.hidden_text(...)`. **Evidence/AC:** pass; the full existing suite and golden comparison still pass. **Covers:** FR-25; AD-30. **Risk:** any byte change in default output would invalidate the golden; the pin test guards it.

### PII-M1-T26 Helvetica metrics and expected-box helper
- **Skills:** provana-tdd. **Depends:** T25. **Files:** Create `tests/pii_metrics.py`; Create `tests/test_pii_metrics.py`.
- **RED:** `test_widths_for_known_strings` (e.g. "iiii" narrower than "WWWW"; width of a pinned string equals the sum of advances times size/1000); `test_expected_box_matches_the_convention_chosen_in_DR_004` (x from text start offset, y from baseline and the convention); `test_rotate_box_for_0_90_180_270_matches_hand_computed_corners`; `test_expected_box_is_within_tolerance_of_pdfium_for_one_line` (agreement bound from S2, the evidence that generator positions are independent yet realistic).
- **GREEN / REFACTOR:** an ASCII 32 to 126 width table from the public Adobe Core-14 Helvetica AFM (source and licence note in the file header and DR-004); no detector code is imported. **Evidence/AC:** pass. **Covers:** FR-25, SM-11; AD-30. **Risk:** table transcription; the pdfium agreement test is the check. SM-C3-style circularity is avoided because expected boxes never come from the detector.

### PII-M1-T27 Fake value factories `[PII]`
- **Skills:** provana-tdd. **Depends:** T22, T25. **Files:** Create `tests/pii_fakes.py`; Create `tests/test_pii_fakes.py`.
- **RED:** `test_each_fake_passes_its_validator` (card Luhn, ABA, IBAN, SSN/ITIN/EIN structure, NANP, DOB); `test_fakes_are_deterministic_for_a_seed_and_distinct_per_type`; `test_names_come_from_a_fixed_synthetic_list`; `test_fakes_carry_no_real_issuer_or_bank_data` (card numbers use a documented test-range prefix; routing and IBAN values are computed from made-up bases; emails use `example.test`).
- **GREEN / REFACTOR:** seeded factory. **Evidence/AC:** pass. **Covers:** FR-25, CON-6 (synthetic only). **Risk:** random structurally valid SSNs can coincide with real ones by chance; documented, never labelled as real.

### PII-M1-T28 Corpus: one born-digital document per type
- **Skills:** provana-tdd. **Depends:** T26, T27. **Files:** Create `tests/pii_corpus.py`; Create `tests/test_pii_corpus.py`.
- **RED:** `test_corpus_covers_all_14_types`; `test_each_document_has_a_usable_text_layer_and_known_expected_boxes` (the expected box comes from `pii_metrics`, never from the detector); `test_expected_boxes_lie_inside_the_page`; `test_corpus_is_deterministic_and_in_memory` (nothing written to disk).
- **GREEN / REFACTOR:** `build_corpus()` returns documents with expected matches (page, type, box, value held only in memory). Each page carries enough filler text for the gate. **Evidence/AC:** pass. **Covers:** FR-25; AD-30.

### PII-M1-T29 Corpus variants: rotated, cropped, image-only, multi-page, pre-masked, hidden, low-text
- **Skills:** provana-tdd. **Depends:** T28. **Files:** Modify `tests/pii_corpus.py`, `tests/test_pii_corpus.py`.
- **RED:** `test_rotated_90_180_270_documents_have_rotated_expected_boxes`; `test_cropped_document_expected_boxes_use_the_visible_frame`; `test_image_only_page_has_no_text_layer`; `test_multi_page_mixed_has_checked_not_available_checked_pages`; `test_premasked_document_exists`; `test_hidden_text_document_exists`; `test_page_below_the_gate_boundary_has_fewer_than_20_characters`.
- **GREEN / REFACTOR:** variants built via T25/T26. **Evidence/AC:** pass. **Covers:** FR-25, FR-19, SM-13, OD-7.

### PII-M1-T30 PII-free look-alike set
- **Skills:** provana-tdd. **Depends:** T28. **Files:** Create `tests/pii_lookalikes.py`; Create `tests/test_pii_lookalikes.py`.
- **RED:** `test_no_lookalike_value_passes_a_checksum_it_is_meant_to_fail` (Luhn-fail 16-digit strings, ABA-fail 9-digit strings, invalid IBAN); `test_lookalike_documents_cover_dates_balances_reference_numbers_zip_like_amounts_phone_like_runs_and_version_strings`; `test_every_lookalike_page_has_a_usable_text_layer` (so false positives are measurable); expected PII matches: none.
- **GREEN / REFACTOR:** builders. **Evidence/AC:** pass. **Covers:** FR-25, SM-C4. **Risk:** a hand-made look-alike may accidentally be valid; the first test catches it.

### PII-M1-T31 `TextLayer` port and the shared gate
- **Skills:** provana-tdd. **Depends:** M0-T13, T22. **Files:** Create `src/barcode_detector/textlayer.py`; Create `tests/test_textlayer.py`.
- **RED:** `test_text_layer_usable_boundary` (`count >= text_layer_min_chars` per DR-004; 19 false, 20 true with the default `Config`); `test_port_has_exactly_usable_text_lines_polygon`; `test_select_text_layer_returns_none_for_a_blank_page_and_a_layer_for_a_text_page` (real synthetic PDFs, `Config(isolate=False)`).
- **GREEN / REFACTOR:** `TextLayer` protocol, `text_layer_usable(count, cfg)`, `select_text_layer(page, frame, cfg)` returning `PdfiumTextLayer` or `None`. **Evidence/AC:** pass. **Covers:** FR-19; AD-20. **Risk:** the gate counts characters as pdfium reports them (DR-004); state this in the docstring.

### PII-M1-T32 `PdfiumTextLayer`: text and lines
- **Skills:** provana-tdd. **Depends:** T31, T29. **Files:** Modify `src/barcode_detector/textlayer.py`; Modify `tests/test_textlayer.py`.
- **RED:** `test_text_is_read_once` (spy: one `count_chars`, one `get_text_range` per layer); `test_lines_split_at_cr_lf_and_crlf_as_one_separator` (per DR-004); `test_empty_lines_are_skipped_and_ranges_index_the_text`; `test_text_is_not_modified`.
- **GREEN / REFACTOR:** minimal implementation. **Evidence/AC:** pass. **Covers:** FR-17, AD-20, AD-29. **Risk:** index alignment as measured in M0-T06.

### PII-M1-T33 `PdfiumTextLayer`: polygon
- **Skills:** provana-tdd. **Depends:** T32. **Files:** Modify `src/barcode_detector/textlayer.py`; Modify `tests/test_textlayer.py`.
- **RED:** `test_char_boxes_are_fetched_only_for_non_blank_characters_in_the_span` (spy count equals matched non-blank characters; zero for others; no font-name calls); `test_polygon_has_four_clockwise_points_in_page_points_top_left_origin`; `test_span_of_blanks_returns_none`; `test_span_whose_boxes_jump_more_than_0_6_char_heights_returns_none`; `test_unrotated_polygon_iou_with_generator_box_is_at_least_0_85`. Conversion only through `geometry.user_to_frame`; box dicts through `bbox_dict(bbox_of(...))` later (M2-T03).
- **GREEN / REFACTOR:** constructor takes `(page, frame, cfg)`. **Evidence/AC:** pass. **Covers:** FR-17, SM-11; AD-2, AD-20. **Risk:** rotated and cropped pages are covered in M2-T08.

### PII-M1-T34 `other_lines` adopts the shared gate `[REG]`
- **Skills:** provana-tdd. **Depends:** T31. **Files:** Modify `src/barcode_detector/other_lines.py` (the `n < cfg.text_layer_min_chars` check only); Modify `tests/test_textlayer.py`.
- **RED:** `test_other_lines_and_textlayer_share_one_gate` (monkeypatch `barcode_detector.textlayer.text_layer_usable` to return `False`: both `find_other_lines` and `select_text_layer` report not available; fails because `other_lines` has its own inline check; `other_lines` must call it through the module so the patch applies).
- **GREEN / REFACTOR:** replace the inline comparison with the shared function call. **Run:** `.venv\Scripts\python.exe -m pytest tests\test_textlayer.py tests\test_other_lines.py tests\test_pii_baseline.py -q`.
- **Evidence/AC:** `test_other_lines.py` unchanged and green; golden comparison green (SM-14). **Covers:** FR-19, SM-14; AD-20, AD-5 amendment. **Risk:** highest regression risk of M1; nothing else in `other_lines.py` changes.

### PII-M1-T35 Tune rules on the corpus and look-alike set (SM-C4 first measurement)
- **Skills:** provana-tdd. **Depends:** T29, T30, T34. **Files:** Modify `pii/registry.py` (constants only: bases, floors, keyword lists, `keyword_required`); Modify `tests/test_pii_rules.py`, `tests/test_pii_corpus.py`; Create `tests/test_pii_engine_corpus.py`.
- **RED:** `test_engine_finds_every_expected_value_in_the_corpus_lines` (recall over the 14 types on the corpus text lines, engine level, not PDFs; reported per type; fails until rules are tuned); `test_lookalike_lines_produce_no_more_false_matches_than_the_recorded_ceiling` (initial ceiling is the first measured value and may only be lowered; final threshold is set with OQ-16); `test_registry_fingerprint_bumped_with_version` (any constant change here requires a new `RULESET_VERSION` and pinned fingerprint). Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_engine_corpus.py tests\test_pii_rules.py tests\test_pii_registry.py -q`.
- **GREEN / REFACTOR:** adjust constants minimally; record before/after numbers in the evidence log. **Evidence/AC:** pass; per-type recall and false matches per look-alike page recorded. **Covers:** SM-8, SM-9, SM-C4; FR-20. **Risk:** tuning to the synthetic corpus overfits it (PR-6); thresholds are not claims about real documents.

**M1 gate:** `.venv\Scripts\python.exe -m pytest -q` (existing suite + all new tests) green; golden comparison green.

---

# M2 — Pipeline integration, schema 1.1, switch, options, `/api/pii-types`, errors

**Depends on:** M1. **Blocks:** M3, M4, M5.
**Goal.** Wire the PII branch into the existing request path without changing barcode behaviour, and publish the 1.1 contract.
**Exit criteria.** With PII off the golden comparison passes (only `schema_version` and the new `pii` objects differ); with PII on, matches carry correct geometry on rotated and cropped pages; a PII-only fault or limit never fails a page; options and errors behave per AD-23; `/api/pii-types` is function-key protected; the schema file validates every shape; the existing suite passes with exactly one intended assertion change.
**Execution notes.** Signature changes are backward compatible (new trailing optional parameters: `process_page(pdf, index, cfg, pii=None)`, `iter_pages(data, cfg, pii=None)`, `detect(data, cfg=None, pii=None)`, `detect_isolated(data, cfg=None, pii=None)`, `assemble(page_count, pages, cfg, elapsed, pii=None)`, `handle_detect(body, content_type=None, cfg=None, query=None)`), so the existing tests keep their call shapes. The Azure tests share one `app.get_functions()` call per process: new Azure-level tests import `_call` and `_builders` from `tests/test_api.py` instead of calling it again. Run `.venv\Scripts\python.exe -m pytest tests\test_pii_baseline.py -q` after every task that touches `src\` or `function_app.py`.

### PII-M2-T01 `Config`: switch and limits `[SEC]`
- **Skills:** provana-tdd. **Depends:** M1 gate, D-P1. **Files:** Modify `src/barcode_detector/config.py`; Create `tests/test_pii_config.py`.
- **RED:** `test_defaults` (`enable_pii=False`, `pii_max_page_chars=200000`, `pii_max_line_chars=2000`, `pii_max_matches_per_page=500`); `test_env_overrides` (`BD_ENABLE_PII=1`, `BD_PII_MAX_PAGE_CHARS=10`); `test_config_has_no_pii_type_selector` (the set of `Config` fields and of `BD_PII*`/`BD_ENABLE_PII` names read anywhere under `src\` equals exactly the four allow-listed names); `test_config_roundtrips_through_asdict_for_the_worker`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_config.py -q` → attribute error.
- **GREEN / REFACTOR:** four dataclass fields (existing `from_env` maps `BD_<FIELD>` automatically). **Evidence/AC:** pass; `.venv\Scripts\python.exe -m pytest tests\test_api.py -q` still green. **Covers:** FR-23, CON-6; AD-23, AD-29, AD-31. **Risk:** none; `PiiRequest` stays out of `Config`.

### PII-M2-T02 Type list and limitation text (public API, part 1)
- **Skills:** provana-tdd. **Depends:** M1-T22. **Files:** Modify `src/barcode_detector/pii/__init__.py`; Create `tests/test_pii_types.py`.
- **RED:** `test_list_types_returns_14_entries_with_id_label_locale_recall_requires_keyword`; `test_limitations_is_the_exact_fr20_sentence`; `test_ruleset_version_exposed`; `test_payload_contains_no_values`.
- **GREEN / REFACTOR:** `list_types()`, `LIMITATIONS`, `RULESET_VERSION` re-export. **Evidence/AC:** pass. **Covers:** FR-20, FR-24; AD-24.

### PII-M2-T03 `pii.locate`: spans to Page-Point geometry `[PII]`
- **Skills:** provana-tdd. **Depends:** M1-T33, T02. **Files:** Create `src/barcode_detector/pii/locate.py`; Create `tests/test_pii_locate.py`.
- **RED (stub `TextLayer`, no PDF):** `test_candidate_with_polygon_becomes_polygon_pt_and_bbox_pt_dict` (`bbox_pt` is `{x,y,width,height}`, built with `bbox_dict(bbox_of(polygon))`); `test_candidate_with_no_polygon_is_dropped`; `test_precision_is_0_01`; `test_line_offsets_are_translated_to_page_text_indices`.
- **GREEN / REFACTOR:** the only `pii` module importing `geometry`. **Evidence/AC:** pass. **Covers:** FR-17; AD-19, AD-20.

### PII-M2-T04 `find_pii`: the public detection API `[PII]`
- **Skills:** provana-tdd. **Depends:** T03, M1-T14, M1-T02, M1-T01. **Files:** Modify `pii/__init__.py`; Modify `tests/test_pii_locate.py` (or Create `tests/test_pii_find.py`).
- **RED (stub layer):** `test_value_masked_is_sensitive_and_masked_per_rule`; `test_raw_value_key_absent_unless_raw_requested`; `test_raw_value_present_and_sensitive_when_requested`; `test_result_has_type_polygon_bbox_confidence_evidence_source_textlayer`; `test_results_sorted_by_bbox_y_x_type_start`; `test_only_requested_types_are_scanned`; `test_line_longer_than_cap_raises_the_constant_limit_error`; `test_more_than_500_matches_raises_the_limit_error_with_no_partial_result`; `test_no_raw_string_is_kept_when_raw_not_requested` (the returned structure holds no plain `str` copy of the value).
- **GREEN / REFACTOR:** mask at creation, discard raw unless requested (AD-26); `PiiLimitExceeded` with a constant message. **Evidence/AC:** pass. **Covers:** FR-17, FR-18, FR-22; AD-19, AD-26, AD-29. **Risk:** an accidental `repr` of a match containing a plain string would leak; the no-plain-copy test guards it.

### PII-M2-T05 `process_page`: PII not requested
- **Skills:** provana-tdd. **Depends:** T01, T04. **Files:** Modify `src/barcode_detector/pipeline.py` (`process_page`, `iter_pages`, `detect` signatures; page output); Create `tests/test_pii_pipeline.py`.
- **RED:** `test_ok_pages_carry_pii_status_not_requested_when_off`; `test_pii_machinery_is_not_entered_when_off` (monkeypatch `pii.find_pii` and `textlayer.select_text_layer` to raise: the page is still `ok`); `test_error_pages_carry_no_pii_field` (forced page failure). Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_pipeline.py -q` → `KeyError: 'pii'`.
- **GREEN / REFACTOR:** `pii = {"status": "not_requested"}` added to `ok` pages; optional `pii` argument threaded through. **Evidence/AC:** pass; golden comparison green. **Covers:** FR-16, SM-14; AD-25. **Risk:** the page dict gains one key; the golden normaliser removes it.

### PII-M2-T06 `process_page`: `not_available` and the shared gate
- **Skills:** provana-tdd. **Depends:** T05, M1-T29. **Files:** Modify `pipeline.py`; Modify `tests/test_pii_pipeline.py`.
- **RED:** `test_scanned_page_is_not_available_and_has_no_matches_key`; `test_pii_status_is_not_available_exactly_when_other_lines_is_not_available_on_every_corpus_page`; `test_page_below_20_characters_is_not_available`; `test_barcode_on_a_scanned_page_is_still_detected` (QR image page, PII requested); `test_hidden_text_page_is_checked_and_reported` (OD-7).
- **GREEN / REFACTOR:** `select_text_layer(...)` returns `None` → `not_available`. **Evidence/AC:** pass. **Covers:** FR-19, SM-13; AD-20, AD-25. **Risk:** consistency with `other_lines` relies on M1-T34.

### PII-M2-T07 `process_page`: `checked` with matches (and the empty list)
- **Skills:** provana-tdd. **Depends:** T06, M1-T28. **Files:** Modify `pipeline.py`; Modify `tests/test_pii_pipeline.py`.
- **RED:** `test_text_page_without_pii_is_checked_with_empty_matches`; `test_matches_key_exists_only_when_checked`; `test_each_match_has_page_type_geometry_confidence_masked_value_source`; `test_every_expected_corpus_value_is_found_on_the_unrotated_born_digital_documents` (recall sanity, per-type numbers go to the benchmark); `test_pre_masked_and_cross_type_cases`.
- **GREEN / REFACTOR:** branch builds `{status: "checked", matches: [...]}`; match `page` = 1-based page. **Evidence/AC:** pass. **Covers:** FR-17, FR-19; AD-25.

### PII-M2-T08 Geometry on rotated and cropped pages (SM-11)
- **Skills:** provana-tdd. **Depends:** T07, M1-T26, M1-T29. **Files:** Create `tests/test_pii_geometry.py`.
- **RED:** parametrised over rotate 0/90/180/270 and the cropped document: `test_match_box_iou_with_generator_box_is_at_least_0_85`; `test_polygon_has_4_points_inside_the_frame_and_bbox_encloses_it`; `test_precision_is_0_01`. Expected to pass if M1-T33 is right; if not, the failing numbers drive a fix inside `PdfiumTextLayer.polygon` only (record in the evidence log).
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_geometry.py -q`. **Evidence/AC:** pass with the per-case IoU values recorded. **Covers:** FR-17 (FR-3), SM-11; AD-2, AD-20. **Risk:** if no honest convention reaches 0.85, escalate (M0-T07).

### PII-M2-T09 A PII fault never fails the page `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** T07. **Files:** Modify `pipeline.py`; Modify `tests/test_pii_pipeline.py`.
- **RED:** `test_pii_fault_leaves_page_ok_barcodes_intact_and_pii_status_error_pii_failed` (monkeypatch `pii.find_pii` to raise an exception whose text is a canary; QR detections unchanged); `test_page_output_contains_no_exception_text` (boolean helper, never prints the canary).
- **GREEN / REFACTOR:** the PII branch has its own `try/except Exception` that returns `{status: "error", error_code: "pii_failed"}` and drops the exception. **Evidence/AC:** pass. **Covers:** FR-19, FR-22; AD-25 (OD-1), AD-26. **Risk:** the existing page-level catch-all stays as is.

### PII-M2-T10 Limits: `pii_limit_exceeded` (all-or-nothing)
- **Skills:** provana-tdd. **Depends:** T09, T01. **Files:** Modify `src/barcode_detector/textlayer.py` (page-character cap in `PdfiumTextLayer`, checked before `get_text_range`); Modify `pipeline.py`; Modify `tests/test_pii_pipeline.py`.
- **RED:** `test_page_over_page_char_cap_gives_pii_error_pii_limit_exceeded_and_no_matches_key`; `test_char_count_is_checked_before_get_text_range` (spy: PII adds no `get_text_range` call beyond the one made by `other_lines`); `test_line_over_line_cap_trips`; `test_matches_over_cap_trips_with_no_partial_matches`; `test_barcodes_are_unaffected_by_a_limit_trip`. Use small caps through `Config(pii_max_page_chars=..., ...)`.
- **GREEN / REFACTOR:** constant-message exceptions mapped to `error_code`. **Evidence/AC:** pass. **Covers:** FR-19, FR-22; AD-29. **Risk:** `re` cannot be interrupted; line cap and pattern design are the control (M3-T11).

### PII-M2-T11 Isolation and the worker job `[REG]`
- **Skills:** provana-tdd. **Depends:** T10. **Files:** Modify `src/barcode_detector/isolation.py` (job carries the request as a plain dict, `_worker`/`_run_job` take it; `detect_isolated(data, cfg=None, pii=None)`); Modify `tests/test_pii_pipeline.py` (or Create `tests/test_pii_isolation.py`).
- **RED:** `test_isolated_equals_inline_with_pii_requested` (matches revealed and compared per page, `elapsed_s` removed); `test_prewarmed_worker_accepts_the_job_with_options`; `test_two_argument_detect_isolated_still_works`; `test_pii_options_are_not_part_of_the_config_dict_sent_to_the_worker`; `test_sensitive_values_survive_the_pipe_and_do_not_appear_in_repr`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_isolation.py tests\test_api.py -q` (spawn tests take seconds each).
- **GREEN / REFACTOR:** options dict `{"types": [...], "raw": bool}` as a separate job argument; absent means OFF. **Evidence/AC:** pass; existing isolation tests unchanged. **Covers:** FR-23, AD-8; AD-19, AD-23, AD-26. **Risk:** the warm worker reads one job tuple; changing its arity must not break `prewarm`.

### PII-M2-T12 `assemble`: top-level `pii` object and `complete` rule
- **Skills:** provana-tdd. **Depends:** T11. **Files:** Modify `pipeline.py`; Modify `tests/test_pii_pipeline.py`.
- **RED:** `test_default_top_level_pii_is_empty_types_raw_false_and_ruleset_r1`; `test_requested_types_and_raw_are_echoed_sorted`; `test_complete_is_false_when_any_page_has_pii_status_error`; `test_not_processed_placeholder_pages_carry_no_pii`; `test_existing_four_argument_assemble_call_still_works` (the existing test in `tests/test_api.py` passes unchanged).
- **GREEN / REFACTOR:** per AD-25. **Evidence/AC:** pass. **Covers:** FR-19, FR-21; AD-25 (OD-1, OD-2).

### PII-M2-T13 `SCHEMA_VERSION = "1.1"` (the one intended change to an existing test) `[REG]`
- **Skills:** provana-tdd. **Depends:** T12. **Files:** Modify `src/barcode_detector/__init__.py`; Create `tests/test_pii_contract.py`; Modify `tests/test_api.py` (**line 27 only**, `"1.0"` to `"1.1"`).
- **RED:** `test_schema_version_is_1_1_in_detect_and_health_responses`. Then the bump makes `test_valid_pdf_returns_the_contract_fields` fail on `"1.0"`: that is the intended consequence; update that single assertion.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_contract.py tests\test_api.py -q`. **Evidence/AC:** pass; the evidence log states that exactly one existing test line changed. **Covers:** FR-21; AD-25. **Risk:** a strict 1.0 consumer sees the new version (accepted, OQ-18).

### PII-M2-T14 `schemas/response.schema.json`: success shapes `[OWNER: OD-5]`
- **Skills:** provana-tdd. **Depends:** T13, M0-T11. **Files:** Create `schemas/response.schema.json`; Create `tests/test_pii_schema.py`; Modify `.funcignore` (add `schemas`); Modify `pyproject.toml` (`dev` extra: pinned `jsonschema`, only if DR-006 accepted).
- **RED:** `test_default_response_validates`; `test_pii_requested_response_validates`; `test_raw_requested_response_validates_and_value_is_allowed_only_with_matches`; `test_not_available_page_validates`; `test_page_with_pii_status_error_and_error_code_validates`; `test_matches_are_rejected_unless_status_checked`; `test_pii_field_is_rejected_on_error_and_not_processed_pages`; `test_funcignore_excludes_schemas`. Test helper converts `Sensitive` with `reveal()` before validation (tests are an allowed caller). If DR-006 is rejected, the validator is a hand-written structural check in the test module.
- **GREEN / REFACTOR:** schema follows the real shapes (`bbox_pt` object, page `error_code`, `raster_px`), not the array draft in `response-contract.md` (A-16). **Evidence/AC:** pass. **Covers:** FR-21; AD-25, AD-7. **Risk:** `package_check` flags any shipped `.json` other than `host.json`; the `.funcignore` entry is part of this task.

### PII-M2-T15 Schema: error bodies and the types payload
- **Skills:** provana-tdd. **Depends:** T14. **Files:** Modify `schemas/response.schema.json`; Modify `tests/test_pii_schema.py`.
- **RED:** `test_every_existing_error_code_body_validates` (`empty_body`, `too_large`, `too_many_pages`, `invalid_pdf`, `unsupported_media_type`, `deadline_exceeded`, `internal_error`); `test_new_400_codes_validate` (`invalid_pii_type`, `invalid_pii_option`, `pii_raw_requires_type`, `pii_not_enabled`); `test_pii_types_payload_validates`; `test_error_body_has_no_extra_fields`.
- **GREEN / REFACTOR:** schema `$defs` for the three response families. **Evidence/AC:** pass. **Covers:** FR-21, FR-8; AD-23, AD-24.

### PII-M2-T16 Schema change requires a version change
- **Skills:** provana-tdd. **Depends:** T15. **Files:** Modify `tests/test_pii_schema.py`.
- **RED:** `test_schema_file_hash_is_pinned_to_the_current_schema_version` (a dict `{version: sha256}` in the test; fails until the pin is added) and `test_guard_fails_when_the_schema_changes_without_a_version_change` (in-memory altered schema bytes with the same version make the guard function report a failure).
- **GREEN / REFACTOR:** add the pin for `"1.1"`. **Evidence/AC:** pass. **Covers:** FR-21; AD-7 (rule stated in `response-contract.md`). **Risk:** the pin must be updated together with `SCHEMA_VERSION` on any later edit.

### PII-M2-T17 Handler: option errors `[SEC]`
- **Skills:** provana-tdd. **Depends:** M1-T24, T12. **Files:** Modify `src/barcode_detector/adapters/handler.py`; Create `tests/test_pii_handler.py`.
- **RED:** table test `test_bad_options_return_400_with_the_stable_code_and_fixed_message` for every case of M1-T24 (`invalid_pii_type`, `invalid_pii_option`, `pii_raw_requires_type`); `test_a_bad_option_runs_no_detection` (monkeypatch the handler's `detect_isolated` to raise: never called); `test_validation_order_is_media_type_then_options_then_body` (bad media type plus bad option gives 415; empty body plus bad option gives the option error); `test_message_never_contains_the_offending_value` (canary as the value). Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_handler.py -q`.
- **GREEN / REFACTOR:** map `PiiRequestError` to `BDError(code, fixed message, 400)`. **Evidence/AC:** pass; `.venv\Scripts\python.exe -m pytest tests\test_api.py -q` green. **Covers:** FR-16, FR-21, FR-22; AD-23. **Risk:** error log lines carry the code only (existing pattern).

### PII-M2-T18 Handler: deployment switch and request pass-through
- **Skills:** provana-tdd. **Depends:** T17, T01. **Files:** Modify `adapters/handler.py`; Modify `tests/test_pii_handler.py`.
- **RED:** `test_pii_requested_while_switch_off_is_400_pii_not_enabled_with_no_detection`; `test_pii_off_request_is_unaffected_by_the_switch`; `test_valid_pii_request_with_switch_on_reaches_detection_with_the_parsed_request` (inline `Config(isolate=False, enable_pii=True)`); `test_default_call_without_query_still_works` (existing call shape). Switch check runs after option parsing and before the body.
- **GREEN / REFACTOR:** pass `PiiRequest` to `detect_isolated`. **Evidence/AC:** pass. **Covers:** FR-16, CON-6; AD-23, AD-31 (OD-3).

### PII-M2-T19 Handler: counts-only logging `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** T18. **Files:** Modify `adapters/handler.py`; Modify `tests/test_pii_handler.py`.
- **RED:** `test_request_done_record_has_pii_counts_per_type_and_pii_raw_boolean_only` (`caplog` record attributes; counts computed by the parent from match `pii_type`); `test_no_pii_fields_logged_when_pii_is_off_or_keep_them_empty` (decide and pin one behaviour); `test_log_message_has_no_values_masked_values_or_filenames`.
- **GREEN / REFACTOR:** extend the existing `request done` call only. **Evidence/AC:** pass. **Covers:** FR-22; AD-27, AD-18 amendment.

### PII-M2-T20 Handler: `Sensitive`-aware serialiser (fail closed) `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** T19. **Files:** Modify `adapters/handler.py` (add `to_json`); Modify `tests/test_pii_handler.py`.
- **RED:** `test_to_json_reveals_masked_values_and_raw_only_when_present`; `test_plain_json_dumps_of_a_pii_payload_raises_type_error` (fail closed); `test_to_json_raises_for_unknown_object_types`; `test_raw_value_key_is_absent_not_null_when_not_requested`.
- **GREEN / REFACTOR:** `json.dumps(payload, default=hook)` with a reveal hook, the only production `reveal()` caller (AST check in M3-T10). **Evidence/AC:** pass. **Covers:** FR-18, FR-22; AD-26. **Risk:** barcode `text` stays a plain `str` (deferred by the architecture).

### PII-M2-T21 `function_app.py`: query map, serialiser, headers `[SEC]`
- **Skills:** provana-tdd. **Depends:** T20, M0-T13 (DR-005). **Files:** Modify `function_app.py` (`detect` function only); Create `tests/test_pii_api.py`.
- **RED:** `test_query_parameters_reach_the_handler_including_repeated_names` (`pii=a&pii=b` gives `invalid_pii_option`: `req.params` would hide the repeat; uses `req.url` per DR-005); `test_unrelated_and_code_parameters_are_ignored` (literal `NOT-A-REAL-KEY`); `test_detect_responses_have_cache_control_no_store_and_nosniff_on_200_and_on_errors`; `test_serialisation_failure_returns_500_internal_error_with_fixed_message`; the existing `test_azure_function_entry_point` still passes.
- **GREEN / REFACTOR:** `parse_qs(urlparse(req.url).query, keep_blank_values=True)`; `to_json`; headers (OD-9); catch serialisation errors. **Evidence/AC:** pass. **Covers:** FR-16, FR-22; AD-23, AD-27 (OD-9).

### PII-M2-T22 Route `GET /api/pii-types`
- **Skills:** provana-tdd. **Depends:** T02, T21. **Files:** Modify `function_app.py` (new function `pii_types`); Modify `tests/test_pii_api.py`.
- **RED:** `test_route_exists_and_is_function_level_and_not_anonymous`; `test_returns_payload_with_schema_version_ruleset_limitations_and_types_when_enabled`; `test_returns_404_pii_not_enabled_when_the_switch_is_off`; `test_response_is_no_store_and_nosniff`; `test_route_list_contains_api_pii_types_and_existing_routes_are_unchanged`; the existing anonymous-routes test and `test_ui_routes_are_concrete_with_no_placeholders` still pass.
- **GREEN / REFACTOR:** route `api/pii-types`, `GET`, `auth_level` FUNCTION (the app default), reads `Config.from_env().enable_pii`. **Evidence/AC:** pass. **Covers:** FR-24, FR-20; AD-24, AD-16 amendment. **Risk:** the QA page loads the list only after the key is entered.

### PII-M2-T23 End-to-end API tests and PII-off regression `[REG]`
- **Skills:** provana-tdd. **Depends:** T22. **Files:** Create `tests/test_pii_api_e2e.py`.
- **RED:** `test_pii_on_returns_masked_match_and_no_value_through_the_azure_entry_point`; `test_pii_raw_true_returns_value`; `test_all_selects_every_type`; `test_default_request_equals_golden_after_normalisation_through_handle_detect` (second path to SM-14); `test_local_ui_detect_path_never_requests_pii` (`UiApp._detect` result pages are `not_requested`); `test_over_limit_and_corrupt_inputs_still_give_the_existing_error_codes`.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_api_e2e.py tests\test_ui_server.py -q`; then the M2 gate. **Evidence/AC:** pass. **Covers:** FR-16, FR-21, SM-14; AD-23, AD-25.

**M2 gate:** `.venv\Scripts\python.exe -m pytest -q` green (existing suite + new tests); exactly one existing test line changed (`tests/test_api.py:27`).

---

# M3 — Privacy canary, retention, static guards and limits

**Depends on:** M2. **Blocks:** M5 (artifact scan used by the gate), M6.
**Goal.** Prove that no PII value, masked value or file name leaves the HTTP response body (SM-12), that nothing is retained (SM-15), and that bounded-work controls hold, before any UI or benchmark relies on the feature.
**Exit criteria.** The extended canary and artifact scan find 0 occurrences; static tests pass; limits and adversarial-input tests pass; the existing `test_decoded_text_never_reaches_logs_or_output` still passes unchanged.
**Execution notes.** All assertions that could print a leaked value use a boolean helper and a fixed failure message (so a failing run cannot leak). Faults for the spawned worker are data-driven (limits, corrupt text layer); a monkeypatch does not cross `spawn`, and no production backdoor or environment switch is added. This milestone adds tests and one script; production files change only if a test finds a leak (then fix with TDD and record it).

### PII-M3-T01 Canary values `[PII]`
- **Skills:** provana-tdd. **Depends:** M2 gate. **Files:** Create `tests/pii_canary.py`; Create `tests/test_pii_canary_values.py`.
- **RED:** `test_every_type_has_a_fixed_fake_value_with_unique_raw_separator_free_and_masked_renderings`; `test_no_rendering_is_a_substring_of_another_type_s_renderings`; `test_values_are_valid_for_their_validators_so_the_detector_will_find_them`; `test_masked_renderings_come_from_an_independent_simple_function_not_the_production_masker`; a canary file name constant exists.
- **GREEN / REFACTOR:** constants and renderings. **Evidence/AC:** pass. **Covers:** FR-22, SM-12; AD-30(6). **Risk:** values must stay unique enough that a leak is unambiguous.

### PII-M3-T02 Leak-safe assertion helper
- **Skills:** provana-tdd. **Depends:** T01. **Files:** Modify `tests/pii_canary.py`; Create `tests/test_pii_canary_helper.py`.
- **RED:** `test_helper_returns_true_when_any_rendering_is_present`; `test_failure_message_is_fixed_and_never_contains_the_value` (call the assertion on a planted leak under `pytest.raises`, inspect the message); `test_helper_checks_utf8_and_utf16_forms`.
- **GREEN / REFACTOR:** `leaks(haystack, renderings) -> bool` and an assertion that raises a fixed-text `AssertionError`. **Evidence/AC:** pass. **Covers:** FR-22; AD-30(6).

### PII-M3-T03 Canary matrix, inline: logs and stdout/stderr `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Create `tests/test_pii_privacy.py`.
- **RED:** `test_no_value_masked_value_or_file_name_reaches_any_channel_except_the_response[raw=false|true]` over a synthetic document carrying all 14 canary values, `handle_detect(..., Config(isolate=False, enable_pii=True), query=...)`, with `caplog.set_level(logging.DEBUG)` on the root logger, `capfd` and `capsys`, and a request header carrying the canary file name. Assertions: the response body (through `to_json`) contains the masked renderings (and raw renderings only when `pii_raw=true`); `caplog.text`, captured stdout and stderr, `repr(payload)` and `str(payload)` contain none of the renderings.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_privacy.py -q -k "channel"`. **Evidence/AC:** pass (a leak found here is a defect to fix in production code with its own RED test). **Covers:** FR-22, FR-18, SM-12; AD-26, AD-27. **Risk:** pytest keeps captured output in failure reports; the helper prevents the value from reaching them.

### PII-M3-T04 Canary: fault injection, inline `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `tests/test_pii_privacy.py`.
- **RED:** `test_exception_text_containing_a_canary_never_reaches_output_or_logs[where]` for `where` in the engine scan, the masker, `find_pii`, the handler's `detect_isolated`, and the serialiser hook: each raises `RuntimeError` whose text is a raw canary rendering; expected: HTTP 200 with page `pii.status = error`/`pii_failed` or 500 `internal_error` with the fixed message; logs and output contain no rendering.
- **GREEN / REFACTOR:** only if a leak is found. **Evidence/AC:** pass. **Covers:** FR-22, FR-8; AD-26, AD-27. **Risk:** the existing catch-alls drop exception text; this proves it for the new code.

### PII-M3-T05 Canary: isolated worker, `capfd` `[PII] [SEC]`
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Modify `tests/test_pii_privacy.py`.
- **RED:** `test_isolated_request_leaks_nothing_to_the_inherited_stdout_stderr_or_logs[raw=false|true]` (`Config(isolate=True, enable_pii=True)`; `capfd` captures the spawned child's descriptors); `test_isolated_limit_trip_leaks_nothing` (`pii_max_page_chars` small through `Config`); `test_isolated_corrupt_text_layer_leaks_nothing` (a synthetic page whose text content stream is malformed; if the M0 spikes show no deterministic fault, use `pii_max_line_chars=1` instead and record why).
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_privacy.py -q -k isolated` (takes minutes). **Evidence/AC:** pass. **Covers:** FR-22, SM-12; AD-27, AD-30(6). **Risk:** the child's warm start can write to the same descriptors; `capfd` is required, `capsys` alone is insufficient.

### PII-M3-T06 Canary: option values, `code` and file names are not echoed or logged `[SEC]`
- **Skills:** provana-tdd. **Depends:** M2-T21. **Files:** Modify `tests/test_pii_privacy.py`.
- **RED:** `test_invalid_option_values_are_not_echoed_or_logged` (`pii=<canary>`, `pii_raw=<canary>`); `test_code_parameter_value_is_not_logged_or_echoed` (a canary as `code`); `test_content_disposition_file_name_is_not_logged_or_echoed`; all through the Azure entry point with `caplog` DEBUG and `capfd`.
- **GREEN / REFACTOR:** only if a leak is found. **Evidence/AC:** pass. **Covers:** FR-21, FR-22; AD-23, AD-27. **Risk:** platform request logging is outside this test (documented in M5-T09).

### PII-M3-T07 Post-run artifact scan `[SEC]`
- **Skills:** provana-tdd. **Depends:** T03. **Files:** Create `scripts/pii_artifact_scan.py`; Create `tests/test_pii_artifact_scan.py`.
- **RED:** `test_scan_reports_a_planted_canary_and_exits_1` (temp file with a rendering in UTF-8 and another in UTF-16LE); `test_scan_exits_0_on_a_clean_directory`; `test_scan_output_contains_counts_and_paths_only_never_the_value`; `test_scan_skips_nothing_silently` (prints the count of files scanned and skipped).
- **GREEN / REFACTOR:** imports renderings from `tests/pii_canary.py`; scans files under the given paths. **Run (the sequence evidences SM-12):** `.venv\Scripts\python.exe -m pytest tests\test_pii_privacy.py -q --junitxml=%TEMP%\pii-junit.xml` then `.venv\Scripts\python.exe scripts\pii_artifact_scan.py %TEMP%\pii-junit.xml .pytest_cache` and the pytest temp base directory. **Evidence/AC:** pass; scan reports 0 leaks and the number of files scanned. **Covers:** FR-22, SM-12; AD-30(6). **Risk:** `scripts\` is not shipped (`.funcignore`).

### PII-M3-T08 No retention and no mutable state `[SEC]`
- **Skills:** provana-tdd. **Depends:** M2 gate. **Files:** Create `tests/test_pii_retention.py`.
- **RED:** `test_no_files_are_left_behind_by_a_pii_request[inline|isolated]` (working-directory and temp-directory listings identical before and after; extends the pattern of `test_no_files_are_left_behind_by_a_request` without editing it); `test_pii_modules_have_no_module_level_mutable_state` (AST: module-level names in `pii/*.py`, `textlayer.py`, `sensitive.py` are limited to literals of immutable types, tuples, compiled patterns, frozen dataclass instances and mapping proxies; no list/dict/set); `test_request_options_are_not_stored_on_any_module_or_config` (after a request with options, a second default request is `not_requested`).
- **GREEN / REFACTOR:** only if a test fails. **Evidence/AC:** pass. **Covers:** FR-23, SM-15; AD-27. **Risk:** `functools.lru_cache` or similar would count as state; none is used.

### PII-M3-T09 Static: import boundaries (AD-19)
- **Skills:** provana-tdd. **Depends:** M2 gate. **Files:** Create `tests/test_pii_static.py`.
- **RED:** `test_pure_pii_modules_import_only_stdlib_and_pii_siblings` (registry, validators, masking, engine, request; no logging, pdfium, numpy, cv2, adapters; uses `sys.stdlib_module_names`); `test_only_locate_imports_pdfium_or_geometry_within_pii`; `test_pii_does_not_import_pipeline_passes_render_fusion_isolation_or_adapters`; `test_pipeline_imports_pii_only_through_the_public_package`; `test_runtime_dependency_lists_are_unchanged` (`requirements.txt` and `pyproject.toml` `dependencies` equal the pinned lists from the M0-T05 manifest). Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_static.py -q`.
- **GREEN / REFACTOR:** fix imports if violations. **Evidence/AC:** pass. **Covers:** FR-20, CON-1; AD-19. **Risk:** none.

### PII-M3-T10 Static: no free-form output, one `reveal()` caller `[SEC]`
- **Skills:** provana-tdd. **Depends:** T09. **Files:** Modify `tests/test_pii_static.py`.
- **RED:** `test_no_print_logging_or_warnings_in_pii_sensitive_and_textlayer`; `test_no_raise_with_a_non_constant_argument_in_pii_sensitive_and_textlayer` (only constant messages or no-argument raises; `from None` allowed); `test_reveal_has_exactly_one_production_caller_the_handler_serialiser` (AST search of `src\`; tests excluded); `test_sensitive_is_not_a_str_subclass`.
- **GREEN / REFACTOR:** fix violations. **Evidence/AC:** pass. **Covers:** FR-22; AD-26. **Risk:** an overly strict `raise` rule may flag legitimate constant f-strings; the rule is "no names or f-string fields in raise arguments".

### PII-M3-T11 Adversarial input timing (ReDoS) for every rule `[SEC]`
- **Skills:** provana-tdd. **Depends:** M1-T22. **Files:** Create `tests/test_pii_redos.py`.
- **RED:** `test_every_rule_scans_adversarial_lines_of_cap_length_within_1_second[rule x input]` (inputs of `Config().pii_max_line_chars` characters: long digit runs, alternating digit/separator, `a` repeated then `@`, repeated hyphens and spaces, repeated near-miss keywords, long alphanumeric runs); `test_no_nested_quantifier_shapes_in_patterns` (heuristic over `pattern.pattern`).
- **GREEN / REFACTOR:** rewrite any slow pattern with possessive-style structure or bounded quantifiers (`RULESET_VERSION` bump). **Evidence/AC:** pass; slowest case time recorded. **Covers:** FR-20; AD-29. **Risk:** wall-clock bounds can flake on loaded machines; the bound is generous and the nested-quantifier check is the structural control.

### PII-M3-T12 Limits through the environment and the isolated path
- **Skills:** provana-tdd. **Depends:** M2-T10. **Files:** Modify `tests/test_pii_privacy.py` or Create `tests/test_pii_limits.py`.
- **RED:** `test_env_limits_reach_the_worker_and_trip_pii_limit_exceeded` (`monkeypatch.setenv("BD_PII_MAX_PAGE_CHARS", ...)`, `Config.from_env()` via the handler with no `cfg`, isolated); `test_limit_trip_leaves_barcode_results_and_marks_complete_false`; `test_deadline_and_page_caps_are_unchanged_by_pii`.
- **GREEN / REFACTOR:** none expected. **Evidence/AC:** pass. **Covers:** FR-19, AD-8; AD-29. **Risk:** a non-numeric `BD_*` value raises in `Config.from_env()` outside the handler's `try` (existing behaviour for every `BD_*` field, no document text involved); noted, not changed here.

### PII-M3-T13 Match cap boundary and response size
- **Skills:** provana-tdd. **Depends:** M2-T10. **Files:** Modify `tests/pii_corpus.py` (dense page builder); Create `tests/test_pii_limits_dense.py`.
- **RED:** `test_exactly_500_matches_on_a_page_are_returned`; `test_501_matches_trip_the_cap_with_no_partial_matches`; `test_response_size_with_500_matches_is_below_a_recorded_bound`.
- **GREEN / REFACTOR:** none expected. **Evidence/AC:** pass; response byte size recorded. **Covers:** AD-29, SM-C5. **Risk:** a dense page needs a tall synthetic page and small font; the builder is test-only.

### PII-M3-T14 M3 gate `[REG]`
- **Skills:** provana-tdd (verification). **Depends:** T01 to T13. **Files:** none changed.
- **Run:** `.venv\Scripts\python.exe -m pytest -q`; the T07 sequence (junit XML plus `scripts\pii_artifact_scan.py`). **Evidence/AC:** full suite green; 0 leaks; the existing canary test unchanged and passing. **Covers:** SM-12, SM-15.

---

# M4 — QA page controls

**Depends on:** M2 (M3 provides the artifact scan used in T13). **Blocks:** M5-T09 (docs), M6.
**Goal.** Add per-request PII controls and results to the existing QA page at `/ui` with no persistence, no markup injection and no new private path.
**Exit criteria.** Static tests pass; the QA served files, routes and CSP are unchanged; the manual checklist (T13) passes on synthetic files; the existing QA-page test still passes.
**Execution notes.** Only `qa_ui\qa.html`, `qa.js`, `qa.css` change (plus `scripts\make_pii_qa_samples.py` and tests). **TDD is weaker here (D-P2):** RED is a static test over file text that fails first; behaviour is evidenced by the manual checklist, not a JS runner. If the owner approves a JS test harness, add it as a new task before T04. Read the existing `qa.js` helpers (`$`, `banner`, `buildPages`, `hot`, `kindOf`) before editing; keep the barcode flow untouched.

### PII-M4-T01 Static guard on the QA files (characterization) `[REG] [SEC]`
- **Skills:** provana-tdd. **Depends:** M2 gate. **Files:** Create `tests/test_qa_page_static.py`.
- **RED:** `test_forbidden_token_finder_detects_planted_tokens` (unit test of the finder: `localStorage`, `sessionStorage`, `cookie`, `indexedDB`, `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `eval(`, `new Function`, `document.write`, `console.`); `test_qa_js_has_no_forbidden_tokens_today`; `test_qa_html_has_no_inline_script_or_inline_event_handlers`; `test_qa_assets_reference_only_same_origin_paths`. The last three pass on the current files (baseline) and then guard every later task.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_qa_page_static.py -q`. **Evidence/AC:** pass. **Covers:** FR-24; AD-28. **Risk:** token search is textual; comments containing a forbidden word must be avoided.

### PII-M4-T02 `qa.html`: notice and PII section markup
- **Skills:** provana-tdd. **Depends:** T01. **Files:** Modify `qa_ui/qa.html`; Modify `tests/test_qa_page_static.py`.
- **RED:** `test_synthetic_only_notice_text_is_present_and_always_visible` (exact: "QA use with synthetic or non-PII test files only. Do not upload real documents."); `test_pii_section_exists_hidden_by_default_with_ids` (`piiSection`, `piiTypes`, `piiAll`, `piiNone`, `piiRaw`, `piiRawWarning`, `piiLimits`, `piiTable`, `piiPageStatus`); `test_no_input_in_the_page_has_a_checked_attribute`; `test_raw_checkbox_is_disabled_in_markup`; the existing QA served-page test still passes.
- **GREEN / REFACTOR:** markup only; no inline handlers. **Evidence/AC:** pass. **Covers:** FR-24; AD-28. **Risk:** none.

### PII-M4-T03 `qa.css`: styles for PII elements
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Modify `qa_ui/qa.css`; Modify `tests/test_qa_page_static.py`.
- **RED:** `test_css_defines_the_pii_classes_used_by_html_and_js` (`.box.pii`, `.tag.pii`, `.pii-group`, `.warn`); `test_css_has_no_external_urls` (CSP `style-src 'self'`).
- **GREEN / REFACTOR:** minimal styling distinct from barcode colours. **Evidence/AC:** pass. **Covers:** FR-24; AD-28.

### PII-M4-T04 `qa.js`: load the type list after the key is entered
- **Skills:** provana-tdd. **Depends:** T03, M2-T22. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_types_are_fetched_from_api_pii_types_with_the_key_header_on_the_key_change_event`; `test_404_pii_not_enabled_hides_the_pii_section_with_the_fixed_message` ("PII detection is not enabled on this deployment"); `test_401_403_reuses_the_existing_key_message`; `test_no_hard_coded_type_ids_in_qa_js` (the list is never duplicated in JS).
- **GREEN / REFACTOR:** `change` handler on `#key`, `fetch("/api/pii-types", {headers: {"x-functions-key": ...}})`. **Evidence/AC:** static pass; manual checklist item C2 to C4 (T13). **Covers:** FR-24; AD-24, AD-28. **Risk:** the `input` handler for Process enabling stays on `oninput`.

### PII-M4-T05 `qa.js`: checkboxes from the endpoint, grouped, nothing ticked
- **Skills:** provana-tdd. **Depends:** T04. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_checkboxes_are_built_with_createElement_and_textContent`; `test_types_are_grouped_by_recall_value`; `test_select_all_and_select_none_handlers_exist`; `test_no_checkbox_is_ticked_while_rendering_the_list` (no `checked = true` inside the render function). **Manual:** C5 (T13).
- **GREEN / REFACTOR:** `renderTypes(list)`. **Evidence/AC:** static pass; manual item recorded. **Covers:** FR-24; AD-28. **Risk:** labels come from the endpoint and are inserted with `textContent`.

### PII-M4-T06 `qa.js`: raw-value control and its reset (OD-8)
- **Skills:** provana-tdd. **Depends:** T05. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_raw_checkbox_enabled_state_is_driven_by_any_type_ticked`; `test_raw_checkbox_is_unticked_and_disabled_in_the_process_finally_block`; `test_raw_warning_text_mentions_synthetic_files_only`. **Manual:** C6 to C8.
- **GREEN / REFACTOR:** `updateRaw()`; reset in the `finally` of the Process handler. **Evidence/AC:** static pass; manual items. **Covers:** FR-24, FR-18; AD-28 (OD-8).

### PII-M4-T07 `qa.js`: build the detect request per call, key in the header only
- **Skills:** provana-tdd. **Depends:** T06. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_query_is_built_with_URLSearchParams_from_ticked_ids_only`; `test_pii_raw_true_is_added_only_when_the_raw_box_is_ticked`; `test_no_code_query_parameter_anywhere_in_qa_js` (the key never goes in a URL); `test_both_calls_send_x_functions_key_as_a_header`; `test_no_free_text_pii_input`. **Manual:** C9.
- **GREEN / REFACTOR:** `detect(body, query)` appends `?` + params only when types are ticked; no ticked type gives the unchanged barcode-only URL. **Evidence/AC:** static pass; manual. **Covers:** FR-16, FR-24; AD-23, AD-28. **Risk:** the existing `detect()` signature changes; the barcode-only path must stay identical.

### PII-M4-T08 `qa.js`: PII table, per-page status, counts-only banner
- **Skills:** provana-tdd. **Depends:** T07. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_pii_table_columns_and_conditional_raw_column`; `test_page_status_texts_checked_not_available_no_text_layer_error`; `test_banner_shows_counts_per_type_and_never_values`; `test_all_pii_text_is_set_with_textContent`; `test_limitations_text_from_the_endpoint_is_shown_with_results`. **Manual:** C10 to C13.
- **GREEN / REFACTOR:** `showPii()` called from `show()`; table cells via `textContent`. **Evidence/AC:** static pass; manual. **Covers:** FR-17, FR-19, FR-20, FR-24; AD-28. **Risk:** table cells hold masked values: no `title` attribute copies of raw values.

### PII-M4-T09 `qa.js`: PII polygons on the page canvases
- **Skills:** provana-tdd. **Depends:** T08. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_pii_boxes_use_a_separate_data_attribute_and_class_namespace_from_barcodes`; `test_pii_polygon_points_come_from_polygon_pt`. **Manual:** C14.
- **GREEN / REFACTOR:** extend `buildPages` with a PII layer; barcode ids unchanged. **Evidence/AC:** static pass; manual. **Covers:** FR-17, FR-24; AD-28.

### PII-M4-T10 `qa.js`: Raw JSON and download omit raw values (OD-6)
- **Skills:** provana-tdd. **Depends:** T08. **Files:** Modify `qa_ui/qa.js`; Modify `tests/test_qa_page_static.py`.
- **RED (static):** `test_raw_json_panel_and_download_use_a_copy_without_value_fields`; `test_download_file_name_is_a_string_literal_not_derived_from_the_pdf_name`. **Manual:** C15, C16.
- **GREEN / REFACTOR:** `withoutRaw(result)` deep copy removing `value` from PII matches. **Evidence/AC:** static pass; manual. **Covers:** FR-18, FR-22, FR-24; AD-28 (OD-6). **Risk:** the on-screen table remains the only place raw values appear.

### PII-M4-T11 Server-side QA invariants `[REG] [SEC]`
- **Skills:** provana-tdd. **Depends:** T10. **Files:** Modify `tests/test_qa_page_static.py`.
- **RED:** `test_qa_served_file_set_and_csp_string_are_unchanged` (`_QA_FILES` keys and the exact CSP from `function_app.py`); `test_no_new_static_file_or_route_was_added_for_the_qa_page` (the registered static route names equal the current set); `test_pii_types_is_the_only_new_route` (against the route list); the existing `test_qa_page_is_served_only_when_enabled_and_keeps_detection_behind_the_key` and the anonymous-routes test pass. Pins are taken from the manifest of M0-T05.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_qa_page_static.py tests\test_api.py tests\test_pii_api.py -q`. **Evidence/AC:** pass. **Covers:** FR-24, CON-4 exception; AD-16, AD-28, AD-32.

### PII-M4-T12 Synthetic sample generator for manual QA (outside the repository) `[PII-NONE]`
- **Skills:** provana-tdd. **Depends:** M1-T29, M1-T30. **Files:** Create `scripts/make_pii_qa_samples.py`; Create `tests/test_pii_qa_samples_script.py`.
- **RED:** `test_refuses_an_output_folder_inside_the_repository`; `test_writes_the_expected_files_to_a_temp_folder` (born-digital all-types, rotated, scanned-style, multi-page, look-alike; each starts `%PDF`); `test_stdout_lists_file_names_only_never_values`.
- **GREEN / REFACTOR:** writes only to a caller-given folder outside the repo (`.gitignore` already blocks `*.pdf`); this is the only task that writes synthetic PDFs to disk. **Run (operator):** `.venv\Scripts\python.exe scripts\make_pii_qa_samples.py --out %TEMP%\bd-pii-qa`. **Evidence/AC:** pass. **Covers:** FR-25, CON-6. **Risk:** keep the files out of the repo and delete them after QA.

### PII-M4-T13 Manual QA checklist on synthetic files `[OP]`
- **Skills:** none (operator step). **Depends:** T12, M3-T07. **Files:** none; results in the evidence log.
- **Setup:** use a clean copy of the app (as `package_check.py` builds one) with its own `local.settings.json` that sets `BD_ENABLE_QA_PAGE=1` and `BD_ENABLE_PII=1` and **does not** set `BD_ENABLE_UI` (the repository's `local.settings.json` sets `BD_ENABLE_UI=1`, which would serve the local UI at `/ui` instead of the QA page; do not edit that file without consent). Start `func start --port 7071`; Core Tools does not enforce function keys locally, so any non-empty key text works for the UI; open `http://localhost:7071/ui`. Run a second pass with `BD_ENABLE_PII` unset.
- **Checklist (record pass/fail):** C1 notice visible on load; C2 PII section hidden until a key is entered; C3 with the switch off the section is hidden and the message shown, barcode flow works; C4 key rejected message unchanged (staging only, needs a real key check); C5 nothing ticked, groups shown, Select all/none work; C6 raw box disabled with none ticked; C7 raw box enabled once a type is ticked; C8 raw box unticked and disabled after every Process; C9 DevTools network shows `pii` and optionally `pii_raw` in the query and the key only as a header; C10 table shows masked values, no raw column by default; C11 raw column appears only after Process with raw ticked; C12 scanned-style page shows "not available - no text layer"; C13 banner shows counts per type; C14 PII polygons drawn and distinct from barcodes; C15 Raw JSON panel has no `value`; C16 downloaded file has no `value` and a generic name; C17 DevTools Application tab shows no local storage, session storage, cookies or IndexedDB entries; C18 console shows no values; C19 look-alike file shows no or few false matches; C20 multi-page file statuses per page.
- **Evidence/AC:** all items recorded; failures go back to the owning task with a RED test where static detection is possible. After the run: `.venv\Scripts\python.exe scripts\pii_artifact_scan.py <host log folder, if any>` and delete the sample folder. **Covers:** FR-24, FR-22; AD-28. **Risk:** manual evidence only (PR-10).

**M4 gate:** `.venv\Scripts\python.exe -m pytest -q` green; manual checklist recorded.

---

# M5 — Benchmark, packaging, smoke test, documentation

**Depends on:** M2, M3, M4. **Blocks:** M6.
**Goal.** Measure accuracy and cost on synthetic data (counts and metrics only), make the deployment package, smoke test and documents match the new behaviour. Nothing is deployed.
**Exit criteria.** `scripts\pii_benchmark.py` is deterministic and prints per-type metrics; `package_check.py` passes with the PII files and without `schemas/`; `smoke_test.py` logic is unit-tested against scripted responses; `DEPLOYMENT.md`, `README.md`, the 1.1 contract section and DR-007 are written and drift-tested.
**Execution notes.** `scripts\` is not shipped (`.funcignore`). Benchmark output goes to `benchmark-output\` (already gitignored and funcignored) or stdout, never into `docs\` with values. Windows timings are indicative only (AD-29).

### PII-M5-T01 Benchmark core: matching and metrics
- **Skills:** provana-tdd. **Depends:** M1-T29. **Files:** Create `scripts/pii_benchmark.py` (library functions first); Create `tests/test_pii_benchmark.py`.
- **RED (hand-built expected/detected lists, no PDFs):** `test_perfect_match_gives_recall_precision_1_and_iou_1`; `test_missed_expected_lowers_recall_only`; `test_extra_detection_lowers_precision_only`; `test_matching_is_one_to_one_per_page_and_type`; `test_iou_threshold_for_matching_is_a_parameter_default_0_5_and_the_0_85_share_is_reported_separately`; `test_not_available_correctness_counts_scanned_pages_that_are_not_available`; `test_false_matches_per_page_on_the_lookalike_set`. Command: `.venv\Scripts\python.exe -m pytest tests\test_pii_benchmark.py -q` → import error.
- **GREEN / REFACTOR:** pure functions using `barcode_detector.geometry.iou`. **Evidence/AC:** pass. **Covers:** FR-25, SM-8 to SM-11, SM-13, SM-C4; AD-30(10). **Risk:** expected positions come only from the generator (no circularity).

### PII-M5-T02 Benchmark run over the corpus; report without values `[PII]`
- **Skills:** provana-tdd. **Depends:** T01, M3-T02. **Files:** Modify `scripts/pii_benchmark.py` (CLI); Modify `tests/test_pii_benchmark.py`.
- **RED:** `test_cli_prints_per_type_recall_precision_iou_and_not_available_correctness`; `test_report_never_contains_expected_or_detected_values_or_masked_values` (canary corpus run, `leaks` helper); `test_report_lists_corpus_size_and_pages_checked`.
- **Run:** `.venv\Scripts\python.exe scripts\pii_benchmark.py`. **GREEN / REFACTOR:** runs inline `detect(..., pii=all)` over corpus, rotated, cropped, image-only, multi-page and look-alike documents. **Evidence/AC:** pass; the first real table recorded. **Covers:** FR-25, SM-8 to SM-11, SM-13, SM-C4; AD-30(10). **Risk:** numbers are synthetic-only (evidence gap).

### PII-M5-T03 Determinism of the benchmark
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Modify `tests/test_pii_benchmark.py`.
- **RED:** `test_two_runs_give_identical_metrics` (timing fields excluded; JSON equality). **GREEN / REFACTOR:** fix any ordering or float nondeterminism. **Evidence/AC:** pass. **Covers:** FR-25; AD-30. 

### PII-M5-T04 Timing and memory harness (SM-C5)
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Modify `scripts/pii_benchmark.py` (`--timing`); Modify `tests/test_pii_benchmark.py`.
- **RED:** `test_timing_report_has_p95_per_page_and_peak_python_memory_for_off_and_all_and_their_ratio`; `test_timing_report_labels_windows_numbers_indicative`; `test_timing_run_does_not_assert_thresholds`.
- **Run:** `.venv\Scripts\python.exe scripts\pii_benchmark.py --timing`. **GREEN / REFACTOR:** repeated runs over the corpus pages with PII off and `all`; p95 of per-page `elapsed_s`; `tracemalloc` peak (Python allocations only; pdfium native memory is not visible; a Linux `resource` reading belongs to the staging run, Appendix A6). **Evidence/AC:** numbers recorded next to the recall table. **Covers:** SM-C5, OQ-22; AD-29. **Risk:** the 10% target is a proposal (A-31); report, do not claim.

### PII-M5-T05 Gates and enforcement switch
- **Skills:** provana-tdd. **Depends:** T02. **Files:** Modify `scripts/pii_benchmark.py` (`--enforce`, `--targets-accepted`); Modify `tests/test_pii_benchmark.py`.
- **RED:** `test_enforce_fails_if_any_scanned_page_is_not_reported_not_available` (SM-13 = 100%); `test_recall_targets_are_reported_but_not_enforced_by_default`; `test_recall_targets_are_enforced_only_with_targets_accepted` (SM-8 at least 98% for `account_number`; SM-9 at least 95% each for the six structured types; SM-10 never enforced); `test_exit_code_is_nonzero_on_a_failed_gate`.
- **GREEN / REFACTOR:** thresholds as data in one place. **Evidence/AC:** pass. **Covers:** SM-8, SM-9, SM-10, SM-13; AD-30(10). **Risk:** `--targets-accepted` is set only after the owner accepts OQ-16.

### PII-M5-T06 `package_check.py` `[SEC]`
- **Skills:** provana-tdd. **Depends:** M2-T14, M4 gate. **Files:** Modify `scripts/package_check.py`; Create `tests/test_package_check.py`.
- **RED:** `test_required_files_include_pii_package_textlayer_and_sensitive` (pure `check_shipped(list)` function split out of `main()`); `test_check_flags_schemas_and_tests_directories_if_shipped`; `test_check_flags_json_files_other_than_host_json`. Command: `.venv\Scripts\python.exe -m pytest tests\test_package_check.py -q`.
- **GREEN / REFACTOR:** expose `REQUIRED` and `check_shipped`; extend the child script: set `BD_ENABLE_PII=1`, call detect with `?pii=account_number` on a synthetic text-layer PDF and assert a masked match and no `value`; find the `pii_types` route, assert it is `FUNCTION`, and that with the switch off it answers 404; keep the existing assertions. **Run:** `.venv\Scripts\python.exe scripts\package_check.py`. **Evidence/AC:** the unit tests pass and the script prints its OK line; the shipped file count is recorded for `DEPLOYMENT.md`. **Covers:** CON-5 (package only), FR-24; AD-30(11), AD-31. **Risk:** `-I` isolated mode in the child means `BD_*` must be set inside it (as the existing QA check does).

### PII-M5-T07 `smoke_test.py` (logic unit-tested; the run itself is staging-only) `[SEC]`
- **Skills:** provana-tdd. **Depends:** T06. **Files:** Modify `scripts/smoke_test.py` (split `main()` into `run_checks(base, key, flags, call)`); Create `tests/test_smoke_script.py`.
- **RED (scripted fake `call`, no network):** `test_without_pii_flag_expects_pii_not_enabled_400_and_types_404`; `test_with_pii_flag_expects_types_refused_without_key_and_listed_with_key`; `test_masked_match_and_no_value_for_a_synthetic_text_page`; `test_pii_bogus_gives_400_invalid_pii_type`; `test_pii_raw_alone_gives_400`; `test_image_only_page_gives_not_available`; `test_output_prints_check_names_only_never_values_or_the_key`.
- **GREEN / REFACTOR:** keep existing checks and flags; add `--pii`. **Evidence/AC:** unit tests pass. The real run happens only at staging (Appendix A). **Covers:** FR-16, FR-18, FR-19, FR-21; AD-30(11). **Risk:** Core Tools does not enforce keys locally, so the "refused without a key" check is meaningful only against Azure; `--key` on a command line can appear in process listings.

### PII-M5-T08 Documentation drift test (RED for T09 and T10)
- **Skills:** provana-tdd. **Depends:** T06. **Files:** Create `tests/test_pii_docs.py`.
- **RED:** `test_deployment_md_lists_the_new_route_options_settings_codes_and_readiness_rows` (`GET /api/pii-types`, `pii`, `pii_raw`, `BD_ENABLE_PII`, `BD_PII_MAX_PAGE_CHARS`, `BD_PII_MAX_LINE_CHARS`, `BD_PII_MAX_MATCHES_PER_PAGE`, the four 400 codes, `x-functions-key`, Entra, "PII on Linux not verified", "synthetic", the new shipped-file count from T06); `test_readme_describes_options_statuses_limitations_sentence_and_synthetic_only_warning`; `test_every_config_pii_field_env_name_is_documented`. Fails until T09 and T10.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_docs.py -q`. **Evidence/AC:** fails for the stated reason, then passes after T09, T10. **Covers:** FR-20, FR-22, FR-23; AD-31.

### PII-M5-T09 `DEPLOYMENT.md` update `[OWNER-visible]`
- **Skills:** none (documentation); provana-tdd drives it through T08. **Depends:** T08. **Files:** Modify `DEPLOYMENT.md`.
- **Edits:** What ships (new file list and measured count; `schemas/` excluded); Routes (`GET /api/pii-types`, function key; options `pii`, `pii_raw`); Auth row (responses can now contain masked or raw PII, so Entra plus network restriction is a precondition for real documents, CON-6; send the key in `x-functions-key`, not `?code=`); Monitoring row (query strings may appear in platform logs, names only; counts-only app logging); App settings table (`BD_ENABLE_PII` unset = off, `1` on the QA app only; the three `BD_PII_MAX_*` limits; `BD_ISOLATE` must stay unset or `1`); Deploy section (`smoke_test.py ... --pii`); Readiness rows (PII on Linux **not verified**; PII accuracy on real documents **not measured**, synthetic only; Compliance and Security sign-off OQ-21 **open**; QA page may process synthetic files only); Operations (the four new 400 codes; PII statuses; nothing retained). Keep the opening statement that nothing has been run against Azure.
- **Evidence/AC:** `tests\test_pii_docs.py` deployment test passes. **Covers:** CON-6, FR-22, FR-23; AD-31, AD-32. **Risk:** the document must not claim anything verified that is not.

### PII-M5-T10 `README.md` update
- **Skills:** none; driven by T08. **Depends:** T09. **Files:** Modify `README.md`.
- **Edits:** a short "PII detection (optional)" section: how to request it, masked by default, raw only with `pii_raw=true`, statuses, the exact limitation sentence, the synthetic-only warning, that it is off unless `BD_ENABLE_PII=1`, and the pointer to the spec.
- **Evidence/AC:** README test passes. **Covers:** FR-20, FR-24.

### PII-M5-T11 Contract document 1.1 section and plan-index pointer `[OWNER: D-P6]`
- **Skills:** none (documentation). **Depends:** M2-T16, T09. **Files:** Modify `docs/spec-barcode-detector/response-contract.md` (add "Schema 1.1: PII addendum"); Modify `docs/plan/plan-index.md` (one pointer line to this plan). Both hashes are in the approved record: edit only if D-P6 is approved.
- **Content:** the request options, new fields and statuses, new error codes with HTTP status, `complete` rule, `Cache-Control`; states that `schemas/response.schema.json` is the single source and that the array notation in the 1.0 draft is superseded by the real `{x,y,width,height}` shape.
- **Evidence/AC:** a drift test checks that the contract document names `1.1` and the four 400 codes; the owner reviews. **Covers:** FR-21; AD-25. **Risk:** if D-P6 is declined, skip this task and note it in the evidence table.

### PII-M5-T12 Decision record DR-007: rule constants and sources `[OWNER]`
- **Skills:** none (documentation). **Depends:** M1-T35, T05. **Files:** Create `docs/decisions/DR-007-pii-rule-constants.md`.
- **Content:** final confidence constants, keyword lists, windows, `emit_floor`, `keyword_required` per rule, the verified sources for EIN/ITIN/SSN and IBAN tables, `RULESET_VERSION` and fingerprint, per-type recall and look-alike false matches per page from the benchmark, and the explicit "synthetic only" caveat. Status `proposed` for owner review (this is the architecture's deferred item).
- **Evidence/AC:** owner decision recorded. **Covers:** FR-20, SM-C4; AD-21 (deferred values). **Risk:** none.

**M5 gate:** `.venv\Scripts\python.exe -m pytest -q` green; `.venv\Scripts\python.exe scripts\package_check.py` OK; `.venv\Scripts\python.exe scripts\pii_benchmark.py --enforce` exits 0.

---

# M6 — Verification, independent review, acceptance, deployment runbook (not executed)

**Depends on:** M0 to M5. **Goal.** Prove every requirement with evidence, get an independent review, and prepare (not perform) the deployment steps. **Exit criteria.** Evidence table complete; review findings resolved; owner acceptance recorded; the runbook (Appendix A) reviewed and unexecuted.

### PII-M6-T01 Full suite
- **Skills:** provana-tdd (verification). **Depends:** M5 gate. **Files:** none.
- **Run:** `.venv\Scripts\python.exe -m pytest -q`. **Evidence/AC:** 0 failed; the count is the M0-T01 baseline plus the new tests; the skip count equals the baseline's; exactly one existing test line differs from the manifest (`tests\test_api.py:27`), no other existing test file changed. **Covers:** "existing 64-test suite keeps passing".

### PII-M6-T02 1.0 output unchanged with PII off (SM-14)
- **Skills:** provana-tdd (verification). **Depends:** T01. **Files:** none.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_baseline.py tests\test_pii_api_e2e.py -q -k "golden or baseline or default"`; re-hash the files listed in `docs\plan\pii-baseline-manifest.md` and list every file that differs. **Evidence/AC:** 0 differences against the golden after normalisation; the set of changed files is exactly the set in the file-ownership table, and `requirements.txt` is unchanged. **Covers:** SM-14, FR-16, FR-21. **Risk:** an unexpected changed file blocks acceptance until explained.

### PII-M6-T03 Hard gates: SM-12, SM-13, SM-15
- **Skills:** provana-tdd (verification). **Depends:** T01. **Files:** none.
- **Run:** `.venv\Scripts\python.exe -m pytest tests\test_pii_privacy.py -q --junitxml=%TEMP%\pii-junit.xml`; `.venv\Scripts\python.exe scripts\pii_artifact_scan.py %TEMP%\pii-junit.xml .pytest_cache`; `.venv\Scripts\python.exe -m pytest tests\test_pii_retention.py tests\test_pii_pipeline.py -q -k "not_available or retention or left_behind"`. **Evidence/AC:** 0 leaks and the scanned-file count; SM-13 100%; SM-15 0. **Covers:** SM-12, SM-13, SM-15.

### PII-M6-T04 Final benchmark on synthetic data (SM-8 to SM-11, SM-C4, SM-C5)
- **Skills:** provana-tdd (verification). **Depends:** T01. **Files:** none (report to stdout or `benchmark-output\`, gitignored).
- **Run:** `.venv\Scripts\python.exe scripts\pii_benchmark.py --enforce` and `.venv\Scripts\python.exe scripts\pii_benchmark.py --timing`. **Evidence/AC:** per-type recall, precision, IoU; false matches per page on the look-alike set; p95 and memory on versus off. Report statement: "synthetic documents only; real-document accuracy unproven". **Covers:** SM-8 to SM-11, SM-C4, SM-C5; FR-25.

### PII-M6-T05 Package, secrets and staged-file guards
- **Skills:** none (verification). **Depends:** T01. **Files:** none.
- **Run:** `.venv\Scripts\python.exe scripts\package_check.py`; `.venv\Scripts\detect-secrets.exe scan` over `src`, `qa_ui`, `tests`, `scripts`, `docs`, `function_app.py` (the tool is in the venv; report the findings count; exclude `Sample data\`); `git status --short` (no `*.pdf`, no `Sample data\`, no `local.settings.json` in any staging area; no commit exists unless D-P3 was authorised). **Evidence/AC:** package OK; 0 new secret findings; no PDF or settings file staged; runtime dependency files unchanged. **Covers:** FR-11, CON-1, CON-5.

### PII-M6-T06 Requirements-to-evidence table
- **Skills:** none (documentation). **Depends:** T02 to T05. **Files:** Create `docs/plan/pii-detection-evidence.md`.
- **Content:** a row for each of FR-16 to FR-25, CON-6, AD-19 to AD-32, OD-1 to OD-9, SM-8 to SM-15, SM-C4, SM-C5: the test names or commands, the actual output, and status. An explicit "unproven" section: Linux behaviour, real-document accuracy, scanned-page PII (OCR), Entra/network/Compliance/Security sign-off, p95 target on the target SKU.
- **Evidence/AC:** no FR, CON or AD without evidence. **Covers:** all.

### PII-M6-T07 AI-independent review `[OWNER/PARENT]`
- **Skills:** an independent reviewer agent dispatched by the parent (not the author, no shared context); self-review cannot replace it. **Depends:** T06. **Files:** none (findings recorded in the evidence table).
- **Brief for the reviewer:** read the spec, the two approved addenda, this plan, the diff against the manifest, and run the commands in T01 to T05. Focus: any path by which a PII value, masked value or file name can reach a log, exception, URL, cache or file; the `other_lines` gate change (SM-14); import boundaries; the serialiser and `Sensitive`; the option parser (order, echo); schema and version guard; QA page static and manual evidence; the file-ownership table. Reviewer must not open any real document.
- **Evidence/AC:** a review report; each blocker fixed with a RED test first, re-run of the affected gates; unresolved findings listed for the owner. **Covers:** acceptance gate.

### PII-M6-T08 Owner acceptance and follow-ups `[OWNER]`
- **Skills:** none. **Depends:** T07. **Files:** none changed by the agent.
- **Steps:** owner reviews the evidence table, DR-004 to DR-007 and open items; decides OQ-16 (turn recall targets into enforced thresholds), the AD-8 vs `host.json` mismatch (out of scope), and base-document follow-ups proposed as separate, owner-approved docs-only tasks: fill the "Follow-up" field of the architecture approval record; fold AD-19 to AD-32 into the base architecture; record the QA-page CON-4 exception in the base PRD change log (PRD addendum section 11); refresh the base plan-index hashes (observation in "Classification"). Acceptance covers synthetic-data behaviour only.
- **Evidence/AC:** decision recorded. **Covers:** CON-6, OQ-16, OQ-21.

### PII-M6-T09 Deployment readiness pack (no execution) `[OWNER]`
- **Skills:** none. **Depends:** T08. **Files:** none (Appendix A of this plan).
- **Steps:** confirm Appendix A is complete; resolve D-P4 (slot availability on Flex); confirm app name and resource group with the owner; confirm no deployment, app-setting change or Azure resource action has been taken. Deployment itself needs a separate explicit authorisation.
- **Evidence/AC:** owner acknowledges the runbook. **Covers:** CON-5, CON-6; AD-31, AD-32.

---

## Appendix A — Deployment runbook (NOT EXECUTED; separate explicit authorisation required)

Nothing below was run, and the planner took no Azure action. CON-5 says no deployment is authorised today; approving this plan does not change that. Every step needs a go-ahead from the owner at that moment.

**Preconditions (all must hold):** (1) written owner authorisation naming the target app `IDP-Barcode-detector-qa` (the resource group and subscription are not known to the planner and must be supplied by the owner); (2) M6 gates passed and the independent review resolved; (3) the owner confirms only synthetic or non-PII files will be used (CON-6; Entra, network restriction and the OQ-21 sign-off are not in place); (4) the staging approach decided (D-P4); (5) a rollback artefact exists (a previous package; without a baseline commit or archive from D-P3 there is none); (6) US region confirmed.

**Azure resource and app-setting actions (listed, not executed):**

| # | Action | Resource | Effect | Consent and rollback |
| --- | --- | --- | --- | --- |
| A1 | Read current app settings (names only; do not paste values) | `IDP-Barcode-detector-qa` | none | Read-only; the output contains secrets, so keep it out of the repo and chat |
| A2 | `func azure functionapp publish IDP-Barcode-detector-qa --python --build remote` (as `DEPLOYMENT.md` says) | the QA function app | replaces code; PII still **off** because `BD_ENABLE_PII` is unset | Owner go; rollback: republish the previous package |
| A3 | Smoke test, PII off: `.venv\Scripts\python.exe scripts\smoke_test.py --url https://<qa-host> --key <key> --qa-page` | HTTP only | expects `pii_not_enabled` for PII options and 404 for `/api/pii-types` | Use a key that can be rotated; the key on a command line may appear in process listings |
| A4 | Set `BD_ENABLE_PII=1` and `BD_ENABLE_QA_PAGE=1` (confirm from A1 whether the latter is already set): `az functionapp config appsettings set -g <resource-group> -n IDP-Barcode-detector-qa --settings BD_ENABLE_PII=1 BD_ENABLE_QA_PAGE=1` | app settings | the app restarts; PII becomes reachable for anyone holding the function key; QA page served | Separate owner go; consent that only synthetic files will be used; rollback A7 |
| A5 | Smoke test, PII on: same command with `--pii --qa-page`; manual QA page checklist (M4-T13) with synthetic files from `scripts\make_pii_qa_samples.py` | HTTP / browser | evidence of behaviour on the Linux host (S4, SM-C5, OQ-22) | Record p95 time and memory with PII on versus off |
| A6 | Privacy check in the monitoring workspace (read-only): search recent traces for the synthetic canary values and file name | Application Insights of the QA app | expect 0 hits; only counts per type | Any hit: execute A7 at once and report |
| A7 | Rollback: delete `BD_ENABLE_PII` (`az functionapp config appsettings delete -g <resource-group> -n IDP-Barcode-detector-qa --setting-names BD_ENABLE_PII`) | app settings | PII off after restart | Immediate; to also switch the QA page off, delete `BD_ENABLE_QA_PAGE` |
| A8 | Code rollback: republish the previous package | the QA function app | prior behaviour | Needs the previous artefact (D-P3) |

**Do not:** use any real document; put the key in a URL (`?code=`); change Entra, network restriction, storage, or any production app; create Azure Boards items; set `BD_ENABLE_UI`; disable `BD_ISOLATE`. No setting selects PII types (FR-23). No cost is expected beyond the existing app.

## Appendix B — Evidence log (fill in during execution)

| Task | Command | Expected RED reason | Actual RED line | GREEN result | Date | Executor |
| --- | --- | --- | --- | --- | --- | --- |
| (one row per task) | | | | | | |

## Appendix C — Requirements-to-task traceability

| Requirement | Tasks |
| --- | --- |
| FR-16 | M1-T23, T24; M2-T05, T17, T18, T21, T23; M3-T06; M4-T07 |
| FR-17 | M1-T09, T12, T14, T28, T29, T32, T33; M2-T03, T04, T07, T08 |
| FR-18 | M1-T01, T02; M2-T04, T20; M3-T03; M4-T06, T10 |
| FR-19 | M0-T09; M1-T29, T31, T34; M2-T06, T09, T10, T12; M5-T05 |
| FR-20 | M1-T03 to T22, T35; M2-T02; M3-T09, T11; M5-T12 |
| FR-21 | M1-T24; M2-T12 to T16, T21; M5-T11 |
| FR-22 | M1-T01; M2-T09, T19, T20; M3-T01 to T07, T10; M5-T02 |
| FR-23 | M2-T01, T11; M3-T08 |
| FR-24 | M2-T22; M4-T01 to T13 |
| FR-25 | M0-T02; M1-T25 to T30; M5-T01 to T05 |
| CON-6 | M2-T18; M4-T12, T13; M5-T09; M6-T08, T09; Appendix A |
| SM-8, SM-9 | M1-T35; M5-T02, T05; M6-T04 |
| SM-10 | M5-T02; M6-T04 |
| SM-11 | M0-T07; M1-T33; M2-T08; M5-T02 |
| SM-12 | M3-T01 to T07; M6-T03 |
| SM-13 | M2-T06; M5-T05; M6-T03 |
| SM-14 | M0-T02 to T04; M1-T34; M2-T05, T23; M6-T02 |
| SM-15 | M3-T08; M6-T03 |
| SM-C4 | M1-T30, T35; M5-T02 |
| SM-C5 | M0-T12; M5-T04; M6-T04 |
| AD-19 | M1 (pure modules); M3-T09 |
| AD-20 | M0-T06 to T09; M1-T31 to T34; M2-T03, T10 |
| AD-21 | M1-T08, T15 to T22; M5-T12 |
| AD-22 | M1-T09 to T14 |
| AD-23 | M0-T10; M1-T23, T24; M2-T17, T18, T21 |
| AD-24 | M2-T02, T22 |
| AD-25 | M2-T05 to T16 |
| AD-26 | M1-T01, T02; M2-T04, T20; M3-T10 |
| AD-27 | M2-T19, T21; M3-T03 to T08 |
| AD-28 | M4-T01 to T11 |
| AD-29 | M0-T12; M2-T10; M3-T11 to T13; M5-T04 |
| AD-30 | M0-T02 to T04; M1-T25 to T30; M3; M5-T01 to T07 |
| AD-31 | M2-T01, T18; M5-T06, T09; Appendix A |
| AD-32 | M4-T11; M5-T09; M6-T08, T09; Appendix A |
| OD-1 | M2-T09, T12 |
| OD-2 | M2-T05, T12, T23 |
| OD-3 | M2-T18, T22 |
| OD-4 | M2-T22 |
| OD-5 | M0-T11; M2-T14 |
| OD-6 | M4-T10 |
| OD-7 | M0-T09; M2-T06 |
| OD-8 | M4-T06 |
| OD-9 | M2-T21, T22 |

## Verification commands (summary)

- Whole suite: `.venv\Scripts\python.exe -m pytest -q` (the existing suite must keep passing; baseline count recorded at M0-T01; 1.0 barcode output with PII off must be unchanged: `.venv\Scripts\python.exe -m pytest tests\test_pii_baseline.py -q`).
- Privacy gate: `.venv\Scripts\python.exe -m pytest tests\test_pii_privacy.py -q --junitxml=%TEMP%\pii-junit.xml` then `.venv\Scripts\python.exe scripts\pii_artifact_scan.py %TEMP%\pii-junit.xml .pytest_cache`.
- Benchmark: `.venv\Scripts\python.exe scripts\pii_benchmark.py [--timing] [--enforce]`.
- Package: `.venv\Scripts\python.exe scripts\package_check.py`.
- Smoke test: staging only, Appendix A.
