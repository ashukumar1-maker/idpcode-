# Companion: Conventions

Ratifies the architecture's Consistency Conventions and the sibling project conventions (read-only references: `IDP-ML-Preprocessing/pyproject.toml`, `src/idp_preprocess/pdf.py`, `config.py`, `tests/conftest.py`). Elaborates SCN-3, CAP-2 and CAP-7.

## Ratified from the sibling project

| Sibling convention | Ratified here | Difference and reason |
| --- | --- | --- |
| `setuptools>=68` build backend; `[tool.setuptools.packages.find] where=["src"]` | Same | none |
| `requires-python = ">=3.12,<3.13"` | Same | none |
| Exact `==` pins in `pyproject.toml`; image installs `requirements.lock` | Exact pins plus a hash-locked `requirements.lock` installed with `--require-hashes` | AD-15 requires hashes |
| pytest `testpaths=["tests"]`, `pythonpath=["src"]`, `real_data` marker that skips when data is absent | Same, plus a skip-count summary | AD-17: a skipped real-data suite must not go unnoticed |
| Frozen `Settings` dataclass | Frozen `Settings` with `from_env` and a config hash | AD-11 |
| `open_pdf(bytes)` context manager over `pypdfium2.PdfDocument` | Same: PDFs open from bytes, never from a path | AD-9 |
| Text-layer scanned test by non-space character count (`min_chars_text_layer`, default 50) | `text_layer_min_chars`, default 50 | AD-5 |
| pdfium rounds a bitmap size up | Per-axis pixel scale from the actual raster size | AD-2 |
| Test docs hold bytes only, no content in `repr`, never print file names | Same, plus content-hash ids in test ids | AD-10 |
| `pypdfium2==5.14.0`, `numpy==2.5.4` | `pypdfium2==5.15.2` (architecture pin); numpy chosen in M0-T06 | the sibling pins differ; do not share an environment |

## Naming and layout

- Python `snake_case`; package `src/barcode_detector`; JSON fields `snake_case`.
- Layout is the architecture's Structural Seed. Spike code lives in `spikes/` and is not packaged.
- Test files `tests/test_<module>.py`; every test module sets `pytestmark = pytest.mark.req("FR-3", "AD-2")` listing the requirement ids it evidences (used by the evidence table, M8-T06).

## Geometry

- Page Points, top-left origin, visible frame after `/Rotate` and crop box. Typed `Px`, `PdfUser`, `Pt`; only `core.geometry` converts.
- Pixel scale per axis: `frame_pt / raster_px` from the actual raster size.
- Serialised precision 0.01 pt (and 0.01 px). Polygon vertex order: clockwise, starting at the smallest `(y, x)`.
- Pages are 1-based in the API; 0-based `page_index` in Ground Truth files.

## Data handling in code and tests

- Decoded text is `Sensitive` bytes; only `core/serialise.py` calls `unwrap()`.
- Documents are identified by SHA-256 of the bytes. No filename in logs, URLs, CLI output, pytest ids or reports.
- No `print`, no `logging` calls and no `warnings` text outside `core.telemetry`; enforced by an AST test.
- Test PDFs are generated in memory by `tests/support/pdfgen.py`; none are written to disk. `.gitignore` already blocks `*.pdf`, images, `ground-truth/`, `benchmark-output/`, `manifest*.json`, `data/`.
- Canary values for privacy tests have the form `CANARY-<12 hex>` and are generated per run.

## Determinism

- Exact pins with hashes, fixed pass order, no randomness, `cv2.setNumThreads(1)`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` set to 1 before numpy is imported in the worker.
- Results sorted by `(page, bbox y_min, bbox x_min, type, decoded)` before serialisation.

## Task and commit conventions (plan)

- One acceptance criterion per task; RED then GREEN then REFACTOR.
- Commit messages `type(scope): summary`; a commit is made only when the user authorises it. Never `git add -f`; never stage a PDF, image, Ground Truth or manifest file.
