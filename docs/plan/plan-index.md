# Barcode Detector — Provana Implementation Plan
**Story:** docs/spec-barcode-detector/spec-barcode-detector.md | **PRD:** docs/prd-barcode-detector.md | **Azure Board:** not linked
**Domain:** backend / CLI / web (local validation UI)
**FDE type:** Technical
**Date:** 2026-12-10

> **Execution:** Use `provana-superpowers:delivery-execution` task-by-task, sequentially by default. Delegation requires explicit authorization; isolation requires consent.

**Goal:** Give Provana engineers one synchronous endpoint that returns every barcode's page, tight polygon and bounding box (PDF points, top-left origin) with decode details, plus a local-only validation UI and a benchmark that measures recall, precision and IoU against a reviewed Ground Truth.
**Architecture:** Hexagonal pure core (`detect`) with thin Azure, UI-server and benchmark adapters; raster-first render-once pipeline (pypdfium2, zxing-cpp, OpenCV); see docs/architecture-barcode-detector.md (AD-1 to AD-18).
**Tech stack:** Python 3.12, Azure Functions v4 / Python v2 model (local Core Tools only), pypdfium2, zxing-cpp, opencv-python-headless, vendored static JS.


## Approval record

Approved by the designated owner (the requesting user, via explicit answer in session) on 2026-12-10, together with the recommended defaults listed under "Open decisions and risks" (base64 for non-text payloads; 422 `invalid_pdf` for a corrupt PDF; page width and height per page; upload-only UI; 30 s per-page budget; best-effort Windows memory ceiling). The owner authorised starting implementation at M0, sequentially, with no commit, push or deployment unless separately authorised. Approved file revisions (SHA-256, taken before this record was inserted into the plan index):

| File | SHA-256 |
| --- | --- |
| `docs/spec-barcode-detector/spec-barcode-detector.md` | `4aeed91b6315a95b6ea9973d0703ce5d88058c92a6938c8f8d8ce2a20f6c0a85` |
| `docs/spec-barcode-detector\compliance-references.md` | `5ecd14e60a834b9b1d06cbdd69aa21fd5f8574f5236378625952fa127fa7a38b` |
| `docs/spec-barcode-detector\conventions.md` | `6dbc804ac9fd91147d9d3da6315af08af811a004e0276c77896182743615c6e8` |
| `docs/spec-barcode-detector\failure-modes.md` | `d2ec678ab4ec12984be52690e8ef986b732ffe7c133c67acb56d372298b450b6` |
| `docs/spec-barcode-detector\response-contract.md` | `e3a1a9bdc03b9bcd74a46ca64f0f359dd5ec35a4baec4b4418c6de6c8cf1f476` |
| `docs/spec-barcode-detector\spec-barcode-detector.md` | `4aeed91b6315a95b6ea9973d0703ce5d88058c92a6938c8f8d8ce2a20f6c0a85` |
| `docs/spec-barcode-detector\stack.md` | `514ccd5d276d0398ffd830634056a13ffebe3fba23152d1a087e3a174ea48a79` |
| `docs/plan/plan-index.md` | `2a899ec43fccdafb16d0fd1a4ee144478e051b46918cdb6fa89ff6ae3e439454` |
| `docs/plan\m0-spikes.md` | `a737cf079c5db634086371e6841c8ae13e8d5d46e16794fb7661985b743e1333` |
| `docs/plan\m1-core-foundation.md` | `70fd55e6ae7966ca0b874f6791b76b97efcd7bb22a23b13a8f7c99fd7ecd1efd` |
| `docs/plan\m2-detection-passes.md` | `8c62314851a188020d93441bf5d29ca5c5fbc4966e03ce1aab0ac9b7f9cefa36` |
| `docs/plan\m3-fusion-lines-pipeline.md` | `0ec54e4d514c3af2edd4828d462e1350800bef134d875cc0f081505964dcf2d6` |
| `docs/plan\m4-contract-endpoint.md` | `0dddc2be8f74f034023f343b550c8dda82d6d2c24d6f16f6ce847e149b53786c` |
| `docs/plan\m5-privacy-and-limits.md` | `fd1f9c63502bcdf2daf790a0de708783fafc01627a75090bab6325c63b72d82e` |
| `docs/plan\m6-ground-truth-benchmark.md` | `de1ea7bcc0be7e884c852785e154a56c212566b43b8791a95131227f69bfa8ce` |
| `docs/plan\m7-validation-ui.md` | `aabf226f2679e793d2fcb97a0ad50ddd7893512a4f6a9e0164a0c4d621bcb183` |
| `docs/plan\m8-acceptance.md` | `00bce792c6e8f6299f782ddb7cb2e5e9c8fe484a0db2b44fbd104c48513311c8` |

Approval covers the plan as written; any change to scope, an architecture decision or a requirement goes through change control and owner approval.

---

## Active goal (sdlc.spec-goal)

One goal for the one approved specification `SPEC-barcode-detector`: deliver CAP-1 to CAP-13 so that the PRD acceptance criteria (FR-1 to FR-15, SM-1 to SM-7, SM-C1 to SM-C3 on the Sample Set) are demonstrated by passing tests and a benchmark report, without deployment. Planned evidence: the M8 requirements-to-evidence table, the benchmark report (coordinates and counts only), the privacy canary and no-network results, the secret and staged-file guard output. Repository: the parent `IDP_classification` git repository (no commits yet); branch: none created; work item: not linked. Status: in progress, M0 started 2026-12-10. The goal is complete only when all required verification and, if authorised, delivery evidence exist.

---

## Classification and reused artifacts

- **Classification:** greenfield. Discovery, PRD, project context and architecture gates are complete; this plan is the specification-planning gate.
- **PRD:** approved by the owner 2026-12-10 against draft SHA-256 `21a06f45d44568edf6c1abf9d51c39b214740ca60d95cf1d64504bd87a95164d`; a post-approval change log records the owner's later decisions. Current file SHA-256 `9b5d52505093ea34d02e9a47d75a58c8d5b9bae9e960ebf0bd15117953cb6a06`.
- **Architecture:** approved revision 2 against draft SHA-256 `127777bf4c80583d3d5c4b292c9e39e2ff2199494bf991af18f861103cea6a83`; the current file differs only by the inserted approval record. Current file SHA-256 `44146c8ec69295cb50d80e5ceb225bc12039a6b6c14baae131e39f0965ce48e3`.
- **Specification kernel:** `docs/spec-barcode-detector/spec-barcode-detector.md`, SHA-256 `4aeed91b6315a95b6ea9973d0703ce5d88058c92a6938c8f8d8ce2a20f6c0a85`, status draft until the owner approves this plan.

## Conventions and legend

- Task ids are `Mn-Tnn`. Every task has: required skills, exact files, one acceptance criterion (AC) with a `Covers:` list, then RED, GREEN and checkpoint steps.
- Tags: `[SPIKE]` timeboxed experiment on synthetic data with a decision record; `[PII]` the task touches decoded text or document content and must not leak it; `[SEC]` security-relevant control; `[PII-NONE]` explicitly checked and handles no document content.
- Strict TDD (`provana-tdd`): write the failing test, run it and see it fail for the right reason, write the minimal code, see it pass, refactor. Checkpoints are local only; **no commit or push happens unless the owner explicitly authorises it.**
- Real Sample data is used only by the human operator, locally, through the benchmark and UI; outputs hold coordinates and counts only. No agent views or reads a sample PDF; all automated tests use synthetic generated PDFs.
- Dependencies are installed only inside the project's own virtual environment and only by plan tasks, after plan approval. Nothing is deployed and no cloud resource is created (CON-5).

## Milestones

| Milestone | File | Scope | Tasks | Depends on |
| --- | --- | --- | --- | --- |
| M0 | `plan/m0-spikes.md` | Spikes and decision records | 16 | plan approval |
| M1 | `plan/m1-core-foundation.md` | Project scaffold, settings, limits, models, Sensitive, telemetry, geometry, synthetic PDF generator | 22 | M0 |
| M2 | `plan/m2-detection-passes.md` | Render, passes 1-3 | 17 | M1 |
| M3 | `plan/m3-fusion-lines-pipeline.md` | Fusion, text-layer lines, detect() pipeline | 15 | M2 |
| M4 | `plan/m4-contract-endpoint.md` | JSON Schema contract, Azure adapter, auth default-deny, error mapping | 16 | M3 |
| M5 | `plan/m5-privacy-and-limits.md` | Worker subprocess, deadline guard, canary and fault injection, no-network, stateless tests | 21 | M4 |
| M6 | `plan/m6-ground-truth-benchmark.md` | Ground Truth model, matcher, metrics, benchmark CLI | 19 | M3 (M5 for the guard rails) |
| M7 | `plan/m7-validation-ui.md` | Hardened loopback UI server and vendored static UI | 20 | M4, M6 |
| M8 | `plan/m8-acceptance.md` | Acceptance, evidence table, secret scan, parity plan | 13 | M1-M7 |
Total: 159 tasks. M0 exit gate (M0-T16) requires every decision record DR-001 to DR-013 accepted by the owner before M1 begins. Any spike result that changes an approved architecture decision goes through `docs/decisions/architecture-change-requests.md` and owner approval, not a silent edit.

## Requirements-to-task traceability

Generated from the `Covers:` lines of the task files (M8-T07 is the meta task that builds the requirements-to-evidence table for all of them). Every FR, CON and AD has at least one task.

| Requirement | Tasks | Task ids |
| --- | --- | --- |
| FR-1 | 17 | M0-T12, M0-T14, M1-T11, M1-T20, M2-T01, M2-T03, M3-T12, M4-T05, M4-T08, M4-T09, M4-T10, M4-T11, M4-T12, M4-T15, M4-T16, M5-T06, M5-T08 |
| FR-2 | 5 | M1-T09, M1-T10, M2-T05, M3-T10, M4-T03 |
| FR-3 | 9 | M0-T10, M1-T06, M1-T07, M1-T09, M1-T16, M1-T17, M2-T06, M3-T10, M3-T11 |
| FR-4 | 7 | M1-T09, M3-T01, M3-T02, M3-T03, M3-T14, M6-T09, M8-T08 |
| FR-5 | 9 | M0-T07, M0-T09, M2-T08, M2-T12, M2-T13, M2-T16, M3-T02, M3-T14, M6-T10 |
| FR-6 | 5 | M1-T04, M1-T10, M4-T04, M5-T17, M7-T17 |
| FR-7 | 9 | M0-T11, M1-T07, M1-T10, M1-T18, M1-T19, M3-T07, M3-T08, M3-T09, M3-T10 |
| FR-8 | 7 | M1-T05, M4-T01, M4-T02, M4-T03, M4-T06, M4-T09, M4-T14 |
| FR-9 | 17 | M1-T03, M1-T04, M1-T13, M1-T14, M1-T21, M4-T13, M5-T14, M5-T17, M5-T18, M5-T19, M5-T20, M6-T12, M6-T16, M6-T17, M7-T04, M7-T19, M8-T08 |
| FR-10 | 6 | M5-T01, M5-T04, M5-T05, M5-T21, M7-T08, M8-T09 |
| FR-11 | 8 | M0-T06, M1-T12, M1-T22, M4-T16, M8-T01, M8-T05, M8-T09, M8-T13 |
| FR-12 | 3 | M5-T15, M5-T16, M7-T06 |
| FR-13 | 14 | M7-T01, M7-T02, M7-T03, M7-T05, M7-T06, M7-T07, M7-T09, M7-T12, M7-T13, M7-T14, M7-T17, M7-T18, M7-T20, M8-T11 |
| FR-14 | 13 | M6-T01, M6-T02, M6-T03, M6-T04, M6-T10, M6-T13, M6-T18, M7-T10, M7-T11, M7-T15, M7-T16, M7-T20, M8-T11 |
| FR-15 | 16 | M3-T05, M3-T15, M6-T05, M6-T06, M6-T07, M6-T08, M6-T09, M6-T10, M6-T11, M6-T12, M6-T14, M6-T15, M6-T16, M6-T18, M6-T19, M8-T11 |
| CON-1 | 6 | M0-T05, M0-T07, M2-T04, M5-T21, M7-T18, M8-T03 |
| CON-2 | 4 | M0-T01, M0-T03, M1-T01, M8-T10 |
| CON-3 | 4 | M0-T05, M2-T02, M5-T21, M8-T03 |
| CON-4 | 7 | M7-T01, M7-T03, M7-T08, M7-T12, M7-T19, M7-T20, M8-T13 |
| CON-5 | 3 | M8-T06, M8-T12, M8-T13 |
| AD-1 | 5 | M3-T12, M3-T13, M4-T08, M7-T09, M8-T02 |
| AD-2 | 15 | M0-T10, M1-T06, M1-T07, M1-T08, M1-T09, M1-T16, M2-T01, M2-T02, M2-T06, M3-T06, M3-T07, M3-T10, M3-T11, M4-T07, M7-T13 |
| AD-3 | 7 | M0-T09, M2-T01, M2-T02, M2-T07, M2-T08, M2-T09, M2-T15 |
| AD-4 | 20 | M0-T02, M0-T07, M0-T16, M2-T04, M2-T05, M2-T07, M2-T08, M2-T09, M2-T10, M2-T12, M2-T13, M2-T14, M2-T15, M2-T16, M3-T01, M3-T02, M3-T03, M3-T04, M3-T05, M3-T14 |
| AD-5 | 8 | M0-T11, M1-T10, M2-T12, M3-T06, M3-T07, M3-T08, M3-T09, M3-T10 |
| AD-6 | 11 | M1-T02, M1-T12, M2-T17, M3-T05, M3-T15, M5-T03, M5-T04, M6-T14, M6-T15, M8-T04, M8-T10 |
| AD-7 | 14 | M0-T12, M1-T05, M1-T10, M2-T01, M3-T12, M4-T01, M4-T02, M4-T03, M4-T04, M4-T05, M4-T06, M4-T08, M4-T11, M4-T13 |
| AD-8 | 19 | M0-T02, M0-T14, M0-T15, M0-T16, M1-T11, M2-T03, M2-T11, M4-T10, M4-T12, M4-T16, M5-T02, M5-T03, M5-T06, M5-T07, M5-T08, M5-T09, M5-T10, M5-T12, M5-T13 |
| AD-9 | 6 | M0-T15, M5-T11, M5-T15, M5-T16, M7-T06, M7-T07 |
| AD-10 | 16 | M1-T03, M1-T04, M1-T05, M1-T13, M1-T14, M1-T21, M4-T06, M4-T13, M5-T02, M5-T17, M5-T18, M5-T19, M5-T20, M6-T17, M7-T04, M7-T19 |
| AD-11 | 8 | M0-T06, M1-T12, M1-T22, M6-T04, M6-T16, M6-T18, M7-T10, M8-T01 |
| AD-12 | 8 | M0-T05, M3-T13, M5-T01, M5-T04, M5-T05, M5-T21, M8-T03, M8-T09 |
| AD-13 | 18 | M6-T03, M7-T01, M7-T02, M7-T03, M7-T04, M7-T05, M7-T06, M7-T07, M7-T08, M7-T09, M7-T10, M7-T11, M7-T12, M7-T13, M7-T17, M7-T18, M7-T19, M8-T02 |
| AD-14 | 13 | M6-T01, M6-T02, M6-T03, M6-T04, M6-T05, M6-T12, M6-T14, M6-T18, M7-T10, M7-T11, M7-T15, M7-T16, M8-T02 |
| AD-15 | 9 | M0-T01, M0-T03, M0-T04, M0-T06, M1-T01, M1-T02, M5-T21, M8-T03, M8-T10 |
| AD-16 | 4 | M0-T13, M4-T14, M4-T15, M8-T12 |
| AD-17 | 13 | M0-T08, M1-T15, M1-T16, M1-T17, M1-T18, M1-T19, M1-T20, M1-T21, M1-T22, M6-T13, M6-T16, M8-T05, M8-T10 |
| AD-18 | 4 | M1-T13, M4-T16, M5-T14, M8-T12 |

## Verification commands (introduced by M1, run by every milestone and by M8)

- Unit and contract tests: `python -m pytest -q`
- Real-data benchmark (operator only, local): `python -m barcode_detector.benchmark` (marker `real_data`, skipped when data is absent; the skip count is reported)
- Import-boundary, no-network, stateless and privacy-canary tests run inside the default suite.
- Secret scan, staged-PDF/Ground-Truth guard and evidence table: `python scripts/ci_checks.py`

## Open decisions and risks carried by this plan

- **Security:** endpoint authentication scheme (OQ-4): only a default-deny seam is built.
- **Compliance:** whether the OneDrive sample-data location meets residency rules; whether labels may be committed (OQ-5).
- **Legal:** licence rulings including the LGPL FFmpeg bundled in OpenCV wheels against CON-1.
- **Owner values:** matching and IoU rules and the duplicate threshold (OQ-7); other-type rule values (OQ-6); confidence meaning (OQ-8); `unknown` type (OQ-9); render DPI 300 or 400 (spike DR-007).
- **Spec assumptions to confirm:** decoded bytes returned as base64 when not valid UTF-8; a worker crash at PDF open returns 422 `invalid_pdf`; page width and height are reported per page (FR-2 says per Detection, the architecture puts them at page level, the plan follows the architecture); upload-only for PDFs in the UI server (the architecture also mentions a configured root, the plan reads no server-side PDFs).
- **Open owner choices:** where the Linux target environment and CI live; the per-page time budget (30 s proposed); whether the Windows memory ceiling can be best-effort; whether to keep the zero-dependency PDF generator or accept a new dependency (DR-006).
- All code shown in the task files is an unexecuted draft; library API names are unverified until the M0 spikes, and the RED/GREEN steps catch mismatches.
