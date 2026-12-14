# DR-006 `jsonschema` as a dev-only dependency (licence and version record)

## Question

May `jsonschema` (already installed in `.venv`, undeclared) be declared as a dev-only dependency for schema-validation tests (OD-5, CON-1, R-8)?

## Method

PII-M0-T11, executed 2026-12-11. Facts only, read from the installed distributions' `METADATA` (`pip show`, `License-Expression`) in `.venv`. **No vulnerability lookup was run:** DR-002's lookup calls a public service and needs the owner's consent first. Legal makes any ruling (spec SQ-3).

## Result

| Distribution | Version | Licence (`License-Expression`) | Note |
| --- | --- | --- | --- |
| jsonschema | 4.26.0 | MIT | the direct dependency; requires attrs, jsonschema-specifications, referencing, rpds-py |
| jsonschema-specifications | 2025.9.1 | MIT | |
| referencing | 0.37.0 | MIT | requires attrs, rpds-py, typing-extensions |
| rpds-py | 2026.9.1 | MIT | native (Rust) wheel; dev-only |
| attrs | 26.1.0 | MIT | |
| typing_extensions | 4.16.0 | PSF-2.0 | permissive |

No copyleft or commercial licence appears. None of these is added to `requirements.txt` or shipped: `tests/`, `schemas/` and dev extras are excluded from the package (`.funcignore`). Existing spike `spikes/test_s06_tools.py` already checks that `jsonschema.Draft202012Validator` works in this environment.

## Decision

Recommended: declare `jsonschema` in `pyproject.toml` under `[project.optional-dependencies] dev` (tests only, version pinned to the recorded 4.26.0), after the owner accepts this record and consents to (or declines) a vulnerability lookup by package name. If the owner declines the dependency, fall back to hand-written structural checks (OD-5 alternative). **Not applied:** `pyproject.toml` is owned by M2 (plan file-ownership table) and nothing has been declared or installed by M0 or M1.

## Affects

OD-5, CON-1, R-8, PR-11; PII-M2-T14 (schema file validation).

## Status

Status: proposed
