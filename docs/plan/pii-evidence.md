# PII backend evidence log (M1, M2, M3)

Run 2026-12-11, Windows, Python 3.12.10, pypdfium2 5.15.2, `.venv`. Synthetic data only. Scope: milestones M1 to M3 of `docs/plan/pii-detection.md` (backend, contract, privacy). M4 (QA page), M5 (benchmark, smoke test, DEPLOYMENT.md) and M6 are not started.

## Final gate

| Check | Result |
| --- | --- |
| Full suite `.venv\Scripts\python.exe -m pytest -q` | **941 passed**, 0 failed, 0 skipped (212 s). Before this work: 78 passed |
| M0 golden comparison (`tests/test_pii_baseline.py`, 14 tests) | pass: with PII off, every 1.0 field equals the golden baseline for all 9 cases |
| Same golden through `handle_detect` with a fresh worker per case (`tests/test_pii_api_e2e.py`) | 9/9 zero differences |
| `scripts\package_check.py` | OK: 32 files shipped (8 `pii/` files, `textlayer.py`, `sensitive.py`), no `schemas/`, no `tests/`, no PDF or extra JSON; child import from the package folder: detect, health, `api/pii-types` is FUNCTION and answers 404 `pii_not_enabled` when off, `pii=email` answers 400 `pii_not_enabled` when off, a masked match without `value` when on, UI off, QA page present |
| Post-run artifact scan `scripts\pii_artifact_scan.py` on the JUnit XML, `.pytest_cache`, pytest temp base | files scanned 15, skipped 0, **leaks 0** |
| Existing tests changed | `tests/test_api.py`: line 27 `"1.0"` to `"1.1"` (intended) and one added assertion `levels["pii_types"] == FUNCTION` in the anonymous-routes test. Nothing else in the 64 pre-existing tests changed |

New tests per file (863 added): `test_pii_rules` 123, `test_pii_redos` 354, `test_pii_pipeline` 45, `test_pii_engine` 39, `test_pii_request` 29, `test_pii_handler` 22, `test_pii_schema` 22, `test_pii_registry` 22, `test_pii_validators` 20, `test_pii_find` 19, `test_pii_geometry` 16, `test_pii_privacy` 15, `test_textlayer` 15, `test_pii_api_e2e` 14, `test_pii_masking` 12, `test_pii_api` 11, `test_pii_corpus` 11, `test_pii_static` 11, `test_pii_metrics` 6, `test_pii_fakes` 6, `test_pii_sensitive` 6, `test_pii_canary_values` 5, `test_pii_isolation` 5, `test_pdfgen_variants` 4, `test_pii_config` 4, `test_pii_limits` 4, `test_pii_retention` 4, `test_pii_artifact_scan` 4, `test_pii_contract` 3, `test_pii_canary_helper` 3, `test_pii_engine_corpus` 3, `test_pii_limits_dense` 3, `test_pii_lookalikes` 3.

## RED to GREEN (first run of the new tests, then after the implementation)

| Task group | RED observed | GREEN |
| --- | --- | --- |
| M1 core: sensitive, masking, validators, registry, engine, rules, request | 7 collection errors, `No module named 'barcode_detector.pii'` | 251 passed (1 pin placeholder, set after tuning) |
| M1 pdfgen crop box and hidden text | 3 failed (`hidden_text` missing, no `/CropBox`), default-build pin test passed | 4 passed; default build byte-identical (SHA-256 pinned before the change) |
| M1 `Config` fields + `textlayer.py` + shared gate in `other_lines` | collection `ImportError: cannot import name 'textlayer'` | 22 passed; `other_lines` output unchanged (`test_other_lines`, golden) |
| M2 `find_pii`, `locate`, `list_types` | `ImportError: cannot import name 'find_pii'` | 44 passed with registry and corpus tests |
| M2 pipeline branch, `assemble` | `TypeError: detect() takes from 1 to 2 positional arguments but 3 were given` | 43 of 45, then 2 failed on the date-of-birth box (the test metric listed `/` as a descender; measured descent 0.01 em), fixed in `tests/pii_metrics.py`: 45 passed |
| M2 schema version 1.1 | 2 failed (`"1.0"`) | pass; `test_api` assertion updated |
| M2 handler options, switch, counts, `to_json` | `ImportError: cannot import name 'to_json'` | 44 passed with contract and `test_api` |
| M2 `function_app` query map, headers, `/api/pii-types` | 10 failed of 11 | 30 passed with `test_api` |
| M2 schema file + validation tests | 22 failed (no schema file) | 21 passed, 1 failed on the pinned hash (CRLF), guard made newline-agnostic: 22 passed |
| M3 artifact scan script | 4 failed | 4 passed |
| M3 static guards | 2 failed: `isolation.py` and others imported `pii.<submodule>`; module-level `dict`/`list` constants | 11 passed after routing imports through the public package and using `MappingProxyType`/tuples |
| M2 isolation, e2e; M3 canary, privacy, ReDoS, retention, limits | written together with or after the code they guard, **green on the first run** (they are guards: no leak or slow pattern was found, so no production change followed from them). The planted-leak control test proves the channels do detect a value | all pass |

## Measurements (synthetic only; not claims about real documents)

- Box IoU against generator positions (`tests/pii_metrics.py`, not detector output): minimum **0.936** over 14 types on each of 5 documents (unrotated, rotated 90, 180, 270, cropped). Threshold 0.85.
- Engine recall on the corpus lines, 25 seeds x 14 types: 25/25 for every type (consistency check: the rules were written against these lines).
- Look-alike set: 42 lines on 3 pages; **4 false matches** (1.33 per page), all from the 4 structurally valid look-alikes (ABA-valid 9 digits, SSN-shaped, phone-shaped, EIN-shaped part numbers). Ceiling pinned at 4.
- ReDoS: 14 rules x 25 adversarial lines of 2,000 characters: slowest single scan 0.01 s (bound 1 s); all rules together per line 0.04 s total; no nested unbounded quantifier shape (the heuristic is itself tested against `(a+)+$`).
- 500 matches on one page: response **148,241 bytes** (bound in test 400,000); 501 matches trip `pii_limit_exceeded` with no partial matches.
- Not measured here: p95 time and peak memory with PII on versus off, Linux timing (M5, SM-C5).

## Privacy results (SM-12, SM-15)

- Canary of 14 fixed fake values (raw, separator-free and masked renderings, UTF-8 and UTF-16): 0 occurrences in `caplog` at DEBUG, `capfd` (also for the spawned worker), `repr`/`str` of the payload, exception paths (engine, masker, `find_pii`, detection call, serialiser hook), error bodies, option values, the `code` parameter and a file name, with raw on and off, inline and isolated, limit-trip and a malformed text stream.
- The malformed-text-stream case produced no deterministic fault in pdfium; the deterministic isolated fault is `pii_max_line_chars=1` (both are in `tests/test_pii_privacy.py`).
- No files are created in the working or temp directory by a PII request (inline and isolated); options do not persist between requests.
- No `print`, `logging`, `warnings` or non-constant `raise` argument in `pii/`, `sensitive.py`, `textlayer.py`; `reveal()` has one production caller (`adapters/handler.py`); no module-level mutable state; `Sensitive` is not a `str`.
- Runtime dependency lists unchanged; `jsonschema==4.26.0` added to the `dev` extra only (DR-006).

## Deviations and notes

1. `GET /api/pii-types` returns `{id, label, locale, recall, requires_keyword}` per the approved spec. The task text said "id/label/group"; `recall` is the grouping the QA page uses, so no separate `group` field was added.
2. `find_pii(layer, page_no, request, cfg)` reads only `pii_max_line_chars` and `pii_max_matches_per_page` from `cfg` (duck typed) so `pii/` imports nothing from `config`.
3. Added registry fields beyond the plan's list: `keyword_pattern` (a candidate shape that needs a keyword: 9 contiguous digits for `ssn_tax_id`, 10 contiguous digits for `phone`), `cased_keywords` (US state abbreviations for `postal_code`), `keyword_evidence` (`context` for ZIP). Rule constants and unverified tables are recorded in `docs/decisions/DR-007-pii-rule-constants.md` (status proposed). ITIN, EIN and the IBAN length table were written without web access and are marked unverified.
4. `tests/pii_metrics.py` does not list `/` and `\` as descenders (DR-004 does); measured with pdfium they descend 0.01 em. DR-004 was not edited.
5. Known rule gaps (by design, in the limitation text): a keyword on a previous line is not seen; contiguous 10-digit phones and 9-digit SSNs need a keyword; an IBAN directly followed by an upper-case word is swallowed and fails its checksum (missed); names only after a label.
6. The `schema` file hash is computed over newline-normalised bytes, so a Windows or Linux checkout gives the same pin.
7. Test helper modules (`pii_metrics`, `pii_fakes`, `pii_corpus`, `pii_canary`) were created together with their self-tests rather than test-first.
8. M5 items not done: `scripts/smoke_test.py` additions, `scripts/pii_benchmark.py`, DEPLOYMENT.md and README changes, `response-contract.md` amendment, QA page (M4). `.funcignore` gained `schemas`.
9. Not run: any deployment, Azure or git command that writes; no commit or push; `Sample data`, `ground-truth` and `local.settings.json` were not read.

---

# M4 and M5 addendum (QA page, smoke test, documentation)

Run 2026-12-11, Windows, `.venv`, Node v24 for syntax checks. Synthetic data only. Item 8 above is superseded as noted here.

## What was built

| Item | Result |
| --- | --- |
| M4 QA page (`qa_ui/qa.html`, `qa.js`, `qa.css` only) | Built. `function_app.py`, `_QA_FILES`, the CSP string and the route set are unchanged (guarded by tests). `ui/` (local UI) untouched and tested to contain no PII references |
| Static tests `tests/test_qa_page_static.py` | 25 tests: forbidden tokens, ids, hidden-by-default, no `checked` attribute, query parameter names against the server contract (`pii`, `pii_raw=true`), key header only (no `code` in URLs), raw reset in `finally`, no hard-coded type ids, `withoutRaw` on JSON panel and download, served under `BD_ENABLE_QA_PAGE`, `node --check` |
| Behaviour check outside the repo | `qa.js` was executed in jsdom (installed in a temp folder, not a repo dependency) with a stubbed `fetch`: 19 assertions passed (types load with key header, nothing ticked, groups, raw enable/disable/reset, exact detect URL `/api/detect?pii=email&pii_raw=true`, barcode-only URL unchanged, table with raw column on screen only, Raw JSON has no `value`, polygon drawn, page status, banner has counts only, select all/none). This is not a browser run and is not repeatable from the repo |
| M5 `scripts/smoke_test.py` | `run_checks(base, key, qa_page, pii, call, out)` split out; new `--pii` flag; PII on/off checks with a synthetic QR plus e-mail PDF; `tests/test_smoke_script.py` (6 tests) drives the real Function entry points in process with a key-enforcing fake `call` |
| M5 `scripts/package_check.py` | Already extended by the backend work (PII package files, `api/pii-types` auth level and 404 off, masked match); no change needed. Shipped file count recorded: 32 |
| M5 documentation | `DEPLOYMENT.md`, `README.md`, `docs/spec-barcode-detector/response-contract.md` ("Schema 1.1: PII addendum", authorised by the plan, D-P6). `tests/test_pii_docs.py` (4 tests) guards drift. PRD, architecture and spec were not edited |
| Not done | `scripts/pii_benchmark.py` and the timing/memory harness (M5-T01 to T05): **not measured**, so SM-8 to SM-11, SM-13 and SM-C5 have no benchmark evidence; `scripts/make_pii_qa_samples.py` (M4-T12); DR-007 remains `proposed` |

## Manual QA checklist (M4-T13): NOT YET RUN in a browser; record pass/fail here

Setup: a clean copy of the app with its own `local.settings.json` setting `BD_ENABLE_QA_PAGE=1` and `BD_ENABLE_PII=1` and **not** `BD_ENABLE_UI` (the repository's file sets it, which would serve the local UI at `/ui`; do not edit that file without consent). `func start --port 7071`, open `http://localhost:7071/ui`. Core Tools does not enforce keys, so any non-empty key works. Use synthetic PDFs only (the `tests/pdfgen.py` generator can write them to a folder outside the repo; delete them afterwards). Run a second pass with `BD_ENABLE_PII` unset.

| # | Check | Result |
| --- | --- | --- |
| C1 | Synthetic-only notice visible on load | |
| C2 | PII section hidden until a key is entered (and the box is left, which fires `change`) | |
| C3 | With the switch off: section hidden, "PII detection is not enabled on this deployment." shown, barcode flow works | |
| C4 | Key rejected message unchanged (staging only, needs a real key check) | |
| C5 | Nothing ticked, three recall groups shown, Select all / None work | |
| C6 | Raw box disabled with none ticked | |
| C7 | Raw box enabled once a type is ticked | |
| C8 | Raw box unticked and disabled after every Process; changing the selection enables it again | |
| C9 | DevTools network: `pii=...` (and `pii_raw=true` when ticked) in the query; key only in the `x-functions-key` header; nothing ticked gives plain `/api/detect` | |
| C10 | Table shows masked values and no raw column by default | |
| C11 | Raw column appears only after a Process with raw ticked | |
| C12 | A scanned-style (image-only) page shows "not available - scanned or no text layer" | |
| C13 | Banner shows counts per type and no values; limitations text and the "no matches is not PII-free" note shown | |
| C14 | Magenta dashed PII boxes drawn, distinct from barcode boxes; Show PII toggle hides them; legend visible | |
| C15 | Raw JSON panel has no `value` | |
| C16 | Downloaded file has no `value` and the generic name `barcode-results.json` | |
| C17 | DevTools Application tab: no local storage, session storage, cookies or IndexedDB entries | |
| C18 | Console shows no values | |
| C19 | Look-alike synthetic file: no or few false matches | |
| C20 | Multi-page file: statuses per page correct | |

After the run: `.venv\Scripts\python.exe scripts\pii_artifact_scan.py <host log folder, if any>` and delete the sample folder.

## Final gate (M4/M5 work)

Full suite `.venv\Scripts\python.exe -m pytest -q`: **976 passed**, 0 failed (218 s); 941 before, plus 25 (`test_qa_page_static`), 6 (`test_smoke_script`) and 4 (`test_pii_docs`). `scripts\package_check.py`: OK, 32 files. `node --check qa_ui\qa.js` and `ui\simple.js`: OK.

## SAS URL input (FR-26, change record docs/change-sas-url-input.md), 2026-12-14

Test-first: new tests 	est_fetch_url (allow-list, resolver, fetch outcomes), 	est_url_input_handler (switch, shape, order, privacy canary over responses, caplog and capfd for every failure code and the success path, import boundary: core/worker do not import etch_url), plus updates to 	est_qa_page_static and 	est_smoke_script. The network call and the resolver are injected, so no test opens a socket. Raw-PDF behaviour unchanged (976 existing tests still pass). Final gate: full suite 1157 passed; scripts\package_check.py: OK, 33 files (adds dapters/fetch_url.py); 
ode --check qa_ui\qa.js: OK. Not yet verified: a real SAS fetch on QA (needs BD_ENABLE_URL_INPUT=1 on IDP-Barcode-detector-qa and smoke_test.py --sas-url with a synthetic blob). Nothing deployed.

## Three routes, always-visible configuration and image output (docs/change-endpoints-and-render.md), 2026-12-14

Test-first: `tests/test_three_routes.py` (exactly three functions and auth levels, `/ui` 404 unless `BD_ENABLE_QA_PAGE=1`, `BD_ENABLE_UI` has no effect, `/ui?asset=` allow-list, the 14 type ids embedded and HTML-escaped with no key, the "not enabled" state) and `tests/test_output_image.py` (PNG signature, size ~ page_pt x dpi/72, mark colours at the detection boxes on a rich page, rotated 90/270 and cropped synthetic pages from `tests/pdfgen.py`, dark-pixel location check independent of the overlay, `pii` / `pii=all` / `pii_raw`, SAS body through the injected fetcher, invalid values and fixed 400 codes validated before any PDF work or fetch, `page_not_available` 422, `render_failed` 500, raster cap, privacy canaries for logs, headers, PNG body and SAS URL, `output=json` byte-identical regression) were written first and seen failing (67 failed / 7 passed before the implementation). Tests that exercised the removed routes were rewritten (`test_api`, `test_pii_api`, `test_url_input_handler`, `test_qa_page_static`, `test_smoke_script`, `test_pii_docs`); the golden baseline and all barcode/PII/URL tests pass unchanged. Final gate: full suite **1229 passed** (was 1157); `scripts\package_check.py`: OK, 35 files; `node --check qa_ui\qa.js`: OK. The picture is drawn in the parent process after the detection worker finishes (spawned-worker protocol unchanged); a visual check of a synthetic page showed green/orange/blue/magenta boxes with numbers and no added text. Manual checklist impact: C2 and C3 now read "the PII section is shown at once from the embedded list, without a key" and "with the switch off: no checkboxes and the not-enabled notice". Still not run in a browser; nothing deployed.

## Page pictures in the JSON: `images=true` (docs/change-endpoints-and-render.md section 3b), 2026-12-14

Problem: the QA page drew its boxes on blank sheets. Fix: `POST /api/detect?images=true[&dpi=100]` adds `pages[i].image` (`{mime, dpi, width_px, height_px, data_b64}`, a plain base64 PNG with no marks) to every `ok` page; the QA page always asks for it (also with `pii` / `pii_raw`, and for SAS bodies), draws the picture under its SVG overlay and removes `image` together with the raw values and barcode text from the Raw JSON panel and the Download JSON. Test-first: the new tests in `test_output_image.py` (option parsing and `invalid_images`, fields and sizes against page_pt x dpi / 72, plain picture versus `output=image` marks, pii and SAS fetcher, one failing page omitting only its image, `BD_MAX_RASTER_PX` cap with effective dpi, 20-page size, privacy canary over logs and non-image JSON, default responses byte-identical) and the updated static tests were written and seen failing first. Privacy: pictures are rendered in the parent process after detection, logs carry counts only (`images=true`, number of pictures), picture data is never logged, nothing is stored in the browser. Manual checklist: the QA page should now show the real page under the boxes; to be confirmed in a browser on QA (not yet run). Nothing deployed.

