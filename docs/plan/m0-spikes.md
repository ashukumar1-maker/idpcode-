# M0 — Spikes and decision records

**Part of:** `docs/plan/plan-index.md` (read its Conventions and legend first). **Depends on:** plan approval only. **Blocks:** every later milestone (exit gate M0-T16).

**Goal.** Answer the architecture's "Spikes before behaviour is frozen" list with evidence, verify and choose every dependency and tool, and record each result as a decision record `docs/decisions/DR-0NN-*.md`. Spike code is throwaway: it lives in `spikes/`, is not packaged, and is removed at the end of M0 only after the owner accepts the records (deletion needs user confirmation).

**Rules for every spike task.** Timebox 30 minutes; if the hypothesis is false, the test is changed to characterise what actually happens and the record states the consequence. Spikes use synthetic data only; no Sample Set PDF is opened. A spike may change AD-4 or AD-8 only through an architecture change request (M0-T16), never by editing `docs/architecture-barcode-detector.md`. Network use in M0 is limited to downloading public packages and querying public vulnerability data with public package names and versions only; nothing from this project or any document is sent.

**Exit criteria.** DR-001 to DR-013 exist, are complete, and carry `Status: accepted` by the owner; `docs/decisions/architecture-change-requests.md` exists; architecture file hash unchanged.

Decision record template (created in M0-T02) sections: `## Question`, `## Method`, `## Result`, `## Decision`, `## Affects`, `## Status`. A line `Status: proposed` becomes `Status: accepted` only when the owner says so.

---

### M0-T01 Spike workspace and environment probe

**Required skills/MCPs:** provana-tdd; [SPIKE]. Tool presence checks are read-only.
**Files:** Create `spikes/requirements-spike.txt`, `spikes/conftest.py`, `spikes/pytest.ini`, `spikes/test_s00_env.py`.
**AC:** The spike venv runs Python 3.12 with the three architecture-pinned libraries at exactly the pinned versions, and the presence of `node` and `func` is recorded. **Covers:** AD-15, CON-2.

- Step 1 (failing test) `spikes/test_s00_env.py`:
```python
import importlib.metadata as md, shutil, sys
import pytest

PINS = {"pypdfium2": "5.15.2", "zxing-cpp": "3.2.0.post1", "opencv-python-headless": "5.1.0.95"}

def test_python_is_312():
    assert sys.version_info[:2] == (3, 12)

@pytest.mark.parametrize("name,version", sorted(PINS.items()))
def test_pinned_distribution_installed(name, version):
    assert md.version(name) == version

def test_native_modules_import():
    import cv2, numpy, pypdfium2, zxingcpp  # noqa: F401

def test_optional_tools_recorded(record_property):
    for tool in ("node", "func", "git"):
        record_property(tool, bool(shutil.which(tool)))
```
`spikes/pytest.ini`: `[pytest]` with `testpaths = .`, `addopts = -ra`. `spikes/conftest.py` is empty except `import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent))`.
- Step 2 (RED): `python -m pytest spikes/test_s00_env.py -q` in a fresh shell without the venv: fails with `PackageNotFoundError` (or wrong Python version).
- Step 3 (implement): `spikes/requirements-spike.txt` = the three pins above plus `numpy` (any version resolving with OpenCV 5.1.0.95; record it) and `pytest`. Then `py -3.12 -m venv .venv`, activate, `python -m pip install -r spikes/requirements-spike.txt`. If Python 3.12 is not installed, stop and report to the user (installing Python is a user action).
- Step 4 (GREEN): `python -m pytest spikes/test_s00_env.py -q` passes; note which of `node`/`func` are absent (M7 JS tests need `node`; M0-T13 needs `func`).
- Step 5: checkpoint. Commit only on user authorisation (`chore(spikes): spike workspace`).

### M0-T02 Decision-record template and completeness gate

**Required skills/MCPs:** provana-tdd; [SPIKE].
**Files:** Create `docs/decisions/_template.md`, `spikes/dr_check.py`, `spikes/test_decision_records.py`.
**AC:** A decision record is accepted by the gate only if all six sections exist, it contains no `TBD`, and it has a `Status:` line. **Covers:** process (AD-4/AD-8 change path).

- Step 1 `spikes/test_decision_records.py`:
```python
import pathlib, pytest
from dr_check import check_record

DEC = pathlib.Path(__file__).resolve().parents[1] / "docs" / "decisions"
REQUIRED: list[str] = []          # each spike task appends its id (DR-001 ...)
GOOD = "\n".join(["## Question", "q", "## Method", "m", "## Result", "r", "## Decision", "d",
                  "## Affects", "AD-4", "## Status", "Status: proposed"])

def test_good_record_has_no_problems():
    assert check_record(GOOD) == []

@pytest.mark.parametrize("bad,needle", [
    (GOOD.replace("## Result", "## Results"), "## Result"),
    (GOOD + "\nTBD", "TBD"),
    (GOOD.replace("Status: proposed", ""), "Status:"),
])
def test_bad_records_are_reported(bad, needle):
    assert any(needle in p for p in check_record(bad))

@pytest.mark.parametrize("dr", REQUIRED)
def test_required_record_complete(dr):
    files = list(DEC.glob(f"{dr}-*.md"))
    assert len(files) == 1, f"{dr} missing"
    assert check_record(files[0].read_text(encoding="utf-8")) == []
```
- Step 2 (RED): `python -m pytest spikes/test_decision_records.py -q` -> `ModuleNotFoundError: No module named 'dr_check'`.
- Step 3 `spikes/dr_check.py`:
```python
import re
SECTIONS = ("## Question", "## Method", "## Result", "## Decision", "## Affects", "## Status")

def check_record(text: str) -> list[str]:
    problems = [f"missing section {s}" for s in SECTIONS if s not in text]
    if "TBD" in text:
        problems.append("contains TBD")
    if not re.search(r"^Status: (proposed|accepted)\s*$", text, re.M):
        problems.append("missing Status: line")
    return problems
```
Write `docs/decisions/_template.md` with the six headings and `Status: proposed`.
- Step 4 (GREEN): same command passes.
- Step 5: checkpoint (`docs(decisions): record template and gate`).

### M0-T03 Wheel availability for both platforms (DR-001)

**Required skills/MCPs:** provana-tdd; [SPIKE]. Public PyPI download only.
**Files:** Create `spikes/s03_wheels.py`, `spikes/test_s03_wheels.py`, `docs/decisions/DR-001-wheels.md`; Modify `spikes/test_decision_records.py` (add `"DR-001"` to `REQUIRED`).
**AC:** Each architecture pin has a cp312 binary wheel for `win_amd64` and for manylinux x86_64, with the wheel file names and SHA-256 recorded. **Covers:** AD-15, CON-2.

- Step 1 `spikes/test_s03_wheels.py`:
```python
import pytest
from s03_wheels import download_wheel

PINS = [("pypdfium2", "5.15.2"), ("zxing-cpp", "3.2.0.post1"), ("opencv-python-headless", "5.1.0.95")]
PLATFORMS = {"win_amd64": ["win_amd64"],
             "linux_x86_64": ["manylinux2014_x86_64", "manylinux_2_17_x86_64", "manylinux_2_28_x86_64"]}

@pytest.mark.parametrize("name,version", PINS)
@pytest.mark.parametrize("plat", sorted(PLATFORMS))
def test_binary_wheel_exists(name, version, plat, tmp_path):
    files = download_wheel(name, version, PLATFORMS[plat], tmp_path)
    assert files, f"no cp312 wheel for {plat}"
```
- Step 2 (RED): `python -m pytest spikes/test_s03_wheels.py -q` -> `ModuleNotFoundError: s03_wheels`.
- Step 3 `spikes/s03_wheels.py`:
```python
import hashlib, subprocess, sys

def download_wheel(name, version, platforms, outdir):
    cmd = [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
           "--python-version", "3.12", "--implementation", "cp", "--abi", "cp312", "-d", str(outdir),
           f"{name}=={version}"]
    for p in platforms:
        cmd += ["--platform", p]
    done = subprocess.run(cmd, capture_output=True, text=True)
    return [] if done.returncode else sorted(p.name for p in outdir.glob("*.whl"))

def sha256_of(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
```
Run with `-s` and print file names plus SHA-256 into the record. Write `DR-001-wheels.md`: table `package | version | win_amd64 file | linux file | sha256 | note`. If any pin lacks a wheel on a platform, the Decision section proposes an alternative pin and flags it for the owner (an architecture pin change goes through M0-T16). Add `"DR-001"` to `REQUIRED`.
- Step 4 (GREEN): both test files pass.
- Step 5: checkpoint (`docs(decisions): DR-001 wheel parity`).

### M0-T04 Vulnerability lookup for pins and bundled native libraries (DR-002)

**Required skills/MCPs:** provana-tdd; [SPIKE]. Queries carry public package names and versions only.
**Files:** Create `spikes/s04_audit.py`, `spikes/test_s04_audit.py`, `docs/decisions/DR-002-vulnerabilities.md`; Modify `spikes/test_decision_records.py`.
**AC:** Every vulnerability id reported by the audit tool for the pinned set appears in DR-002 with a disposition, or DR-002 states none were found, with the date and the tool versions. **Covers:** AD-15.

- Step 1 `spikes/test_s04_audit.py`:
```python
import pathlib
from s04_audit import audit_ids

DR = pathlib.Path(__file__).resolve().parents[1] / "docs" / "decisions"

def test_every_reported_vulnerability_is_dispositioned():
    ids = audit_ids()
    files = list(DR.glob("DR-002-*.md"))
    assert files, "DR-002 not written"
    text = files[0].read_text(encoding="utf-8")
    assert all(i in text for i in ids), [i for i in ids if i not in text]
    if not ids:
        assert "no vulnerabilities reported" in text.lower()
```
- Step 2 (RED): `python -m pytest spikes/test_s04_audit.py -q` -> `ModuleNotFoundError: s04_audit`.
- Step 3 `spikes/s04_audit.py` (install the audit tool into the spike venv first: `python -m pip install pip-audit`):
```python
import json, pathlib, subprocess, sys
REQ = pathlib.Path(__file__).parent / "requirements-spike.txt"

def audit_ids() -> list[str]:
    done = subprocess.run([sys.executable, "-m", "pip_audit", "-r", str(REQ), "--format", "json"],
                          capture_output=True, text=True)
    data = json.loads(done.stdout or "{}")
    return sorted({v["id"] for d in data.get("dependencies", []) for v in d.get("vulns", [])})
```
Then record the bundled native versions (print `pypdfium2` PDFium build from `pypdfium2.version`, `cv2.getBuildInformation()` library list, the zxing-cpp core version from its wheel metadata) and look up each against a public vulnerability database (OSV or NVD) by name and version. Write `DR-002` with: audit date, tool versions, table of native component, version, lookup source, finding, disposition. Add `"DR-002"` to `REQUIRED`.
- Step 4 (GREEN): the spike tests pass.
- Step 5: checkpoint (`docs(decisions): DR-002 vulnerability lookup`).

### M0-T05 Licence manifest draft and denylist (DR-003)

**Required skills/MCPs:** provana-tdd; [SPIKE]; [PII-NONE] (no document data). Legal makes the rulings; this task only records facts.
**Files:** Create `spikes/s05_licences.py`, `spikes/test_s05_licences.py`, `docs/decisions/DR-003-licences.md`; Modify `spikes/test_decision_records.py`.
**AC:** No installed distribution is on the commercial/AGPL denylist, every pinned package has a licence line in DR-003, and each bundled copyleft or LGPL component found in a wheel is listed for Legal. **Covers:** CON-1, CON-3, AD-12.

- Step 1 `spikes/test_s05_licences.py`:
```python
import importlib.metadata as md, pathlib
from s05_licences import DENY, bundled_native_libs

DR = pathlib.Path(__file__).resolve().parents[1] / "docs" / "decisions"
PINNED = ["pypdfium2", "zxing-cpp", "opencv-python-headless"]

def test_denylist_absent():
    installed = {d.metadata["Name"].lower() for d in md.distributions()}
    assert not (installed & DENY)

def test_every_pin_has_a_licence_line():
    text = next(DR.glob("DR-003-*.md")).read_text(encoding="utf-8").lower()
    assert all(p in text for p in PINNED)

def test_bundled_libraries_are_listed():
    text = next(DR.glob("DR-003-*.md")).read_text(encoding="utf-8").lower()
    for lib in bundled_native_libs("opencv-python-headless"):
        assert lib.lower() in text
```
- Step 2 (RED): `python -m pytest spikes/test_s05_licences.py -q` -> `ModuleNotFoundError: s05_licences`.
- Step 3 `spikes/s05_licences.py`:
```python
import importlib.metadata as md, re
DENY = {"pymupdf", "fitz", "dynamsoft-barcode-reader-bundle", "dynamsoft-capture-vision-bundle", "barcode-qr-code-sdk"}

def bundled_native_libs(dist_name: str) -> list[str]:
    """Names of shared libraries shipped inside a wheel (the *.libs folder), version suffix stripped."""
    names = set()
    for f in md.files(dist_name) or []:
        parts = f.parts
        if any(p.endswith(".libs") for p in parts[:-1]):
            names.add(re.sub(r"[-_][0-9a-f]{8}.*$|\.so.*$|\.dll$", "", parts[-1]))
    return sorted(names)
```
Write `DR-003` with a table: package, version, licence (from wheel metadata `License`/classifiers), bundled native libraries (OpenCV wheels bundle FFmpeg, which is LGPL: record as found, not as a ruling), source of the data. State that Legal decides CON-1 against LGPL components (spec SQ-3). Add `"DR-003"` to `REQUIRED`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs(decisions): DR-003 licence facts`).

### M0-T06 Tool and remaining-dependency decisions (DR-004)

**Required skills/MCPs:** provana-tdd; [SPIKE]. Public PyPI/tool downloads only.
**Files:** Create `spikes/test_s06_tools.py`, `docs/decisions/DR-004-tools-and-pins.md`; Modify `spikes/requirements-spike.txt`, `spikes/test_decision_records.py`.
**AC:** For each candidate (lock tool, secret scanner, JSON Schema validator, azure-functions, numpy, pytest) the spike proves it installs on 3.12, has wheels for both platforms (or is pure Python), and works for its job; one choice per category is recorded with exact versions. **Covers:** AD-11, AD-15, FR-11.

- Step 1 `spikes/test_s06_tools.py`:
```python
import pathlib, re, subprocess, sys

def test_lock_tool_generates_hashes(tmp_path):
    req = tmp_path / "requirements.in"
    req.write_text("pypdfium2==5.15.2\nzxing-cpp==3.2.0.post1\n", encoding="utf-8")
    out = tmp_path / "lock.txt"
    done = subprocess.run([sys.executable, "-m", "piptools", "compile", "--generate-hashes",
                           "--quiet", "-o", str(out), str(req)], capture_output=True, text=True)
    assert done.returncode == 0, "pip-tools failed"
    assert len(re.findall(r"--hash=sha256:[0-9a-f]{64}", out.read_text())) >= 2

def test_jsonschema_draft_2020_12_checks_a_schema():
    import jsonschema
    jsonschema.Draft202012Validator.check_schema({"type": "object"})

def test_azure_functions_library_imports():
    import azure.functions as func
    assert hasattr(func, "FunctionApp") and hasattr(func, "AuthLevel")

def test_secret_scanner_finds_planted_secret_and_passes_clean_tree(tmp_path):
    bad = tmp_path / "bad"; bad.mkdir()
    (bad / "x.py").write_text('aws_key = "AKIAIOSFODNN7EXAMPLE"\nsecret = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"\n')
    good = tmp_path / "good"; good.mkdir()
    (good / "x.py").write_text("x = 1\n")
    def findings(d):
        done = subprocess.run([sys.executable, "-m", "detect_secrets", "scan", "--all-files", str(d)],
                              capture_output=True, text=True)
        import json
        return sum(len(v) for v in json.loads(done.stdout)["results"].values())
    assert findings(bad) >= 1 and findings(good) == 0
```
- Step 2 (RED): `python -m pytest spikes/test_s06_tools.py -q` -> `No module named piptools` / `detect_secrets` / `azure`.
- Step 3: `python -m pip install pip-tools detect-secrets jsonschema azure-functions`; keep the first candidate in each category unless it fails its test (then try `uv` for the lock, `gitleaks` for scanning, recording why). Pick numpy as the sibling pin `2.5.4` if it imports with OpenCV 5.1.0.95 (`python -c "import cv2, numpy"`), else the newest compatible; pick pytest `9.2.0` unless incompatible. Write `DR-004` with a table `category | choice | exact version | licence | wheel parity | note`, and an explicit "pins for pyproject" list that M1-T01 copies. Add `"DR-004"` to `REQUIRED`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs(decisions): DR-004 tools and pins`).

### M0-T07 zxing-cpp API surface and `return_errors` positions (DR-005)

**Required skills/MCPs:** provana-tdd; [SPIKE]. Synthetic images only.
**Files:** Create `spikes/s07_zxing.py`, `spikes/test_s07_zxing.py`, `docs/decisions/DR-005-zxing-api.md`; Modify `spikes/test_decision_records.py`.
**AC:** The exact zxing-cpp 3.2.0.post1 Python API names used by the plan (`read_barcodes` keyword arguments, result attributes for text, bytes, format, position corners, validity/error) are recorded, and the behaviour of `return_errors=True` on an undecodable symbol is recorded (position present or absent). **Covers:** AD-4, FR-5, CON-1.

- Step 1 `spikes/test_s07_zxing.py`:
```python
import json, pathlib
import numpy as np, zxingcpp
from s07_zxing import make_qr, observe

OUT = pathlib.Path(__file__).parent / "out"

def test_api_surface_is_observed():
    obs = observe()
    OUT.mkdir(exist_ok=True)
    (OUT / "s07.json").write_text(json.dumps(obs, indent=2), encoding="utf-8")
    assert obs["read_barcodes_params"] and obs["result_attrs"]

def test_clean_qr_decodes_with_four_corner_position():
    img = make_qr("SPIKE-QR-0001")
    (res,) = zxingcpp.read_barcodes(img)
    assert res.text == "SPIKE-QR-0001"
    p = res.position
    assert all(hasattr(getattr(p, c), "x") for c in ("top_left", "top_right", "bottom_right", "bottom_left"))

def test_return_errors_on_damaged_qr_is_characterised():
    img = make_qr("SPIKE-QR-0002")
    img[: img.shape[0] // 2, : img.shape[1] // 2] = 255            # erase one quarter incl. a finder pattern
    res = zxingcpp.read_barcodes(img, return_errors=True)
    # The recorded answer (observe()["damaged_has_position"]) decides AD-4; this only pins that the call works.
    assert isinstance(res, list)
```
- Step 2 (RED): `python -m pytest spikes/test_s07_zxing.py -q` -> `ModuleNotFoundError: s07_zxing`.
- Step 3 `spikes/s07_zxing.py` (exploratory; adapt to the API the first test reveals):
```python
import inspect
import numpy as np, zxingcpp

def make_qr(text: str, scale: int = 8) -> np.ndarray:
    """uint8 image, 0 = dark, with a 4-module quiet zone, from the zxing-cpp writer (API probed below)."""
    if hasattr(zxingcpp, "write_barcode"):                       # 2.x style
        bm = zxingcpp.write_barcode(zxingcpp.BarcodeFormat.QRCode, text, quiet_zone=4)
        mods = np.array(bm, dtype=np.uint8)
    else:                                                          # 3.x style: create_barcode(...).to_image()
        mods = np.array(zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(), dtype=np.uint8)
    return np.kron(mods, np.ones((scale, scale), dtype=np.uint8))

def observe() -> dict:
    img = make_qr("SPIKE-QR-0003")
    clean = zxingcpp.read_barcodes(img)
    damaged = img.copy(); damaged[: img.shape[0] // 2, : img.shape[1] // 2] = 255
    err = zxingcpp.read_barcodes(damaged, return_errors=True)
    return {
        "module_names": sorted(n for n in dir(zxingcpp) if not n.startswith("_")),
        "read_barcodes_params": str(inspect.signature(zxingcpp.read_barcodes)),
        "result_attrs": sorted(n for n in dir(clean[0]) if not n.startswith("_")) if clean else [],
        "damaged_count": len(err),
        "damaged_has_position": bool(err) and hasattr(err[0], "position"),
        "damaged_error_attr": [n for n in dir(err[0]) if "err" in n.lower() or "valid" in n.lower()] if err else [],
    }
```
Run `python -m pytest spikes/test_s07_zxing.py -q -s`. Write `DR-005` with: the real signature string, result attribute names, the writer API that exists (used by M0-T08 and M1-T17), whether `try_invert`/`try_rotate`/`try_downscale` keywords exist, and the `return_errors` finding. **Decision:** if an undecodable symbol yields a position, propose an AD-4 change request (zxing-cpp can emit `decoded=false` directly); otherwise AD-4 stands (OpenCV pass 3 emits them). Add `"DR-005"` to `REQUIRED`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs(decisions): DR-005 zxing-cpp API`).

### M0-T08 Synthetic PDF generator decision (DR-006)

**Required skills/MCPs:** provana-tdd; [SPIKE]; licence check of any candidate (public metadata only).
**Files:** Create `spikes/tinypdf.py`, `spikes/test_s08_generator.py`, `docs/decisions/DR-006-synthetic-pdf-generator.md`; Modify `spikes/test_decision_records.py`.
**AC:** A candidate generator is chosen on written criteria: permissive licence, no new dependency preferred, vector and raster codes, `/Rotate` and `/CropBox`, a named non-embedded font, all of qr/datamatrix/code128/code39/pdf417 decode after render, deterministic bytes. **Covers:** AD-17, OQ-11.

- Step 1 `spikes/test_s08_generator.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest, zxingcpp
from tinypdf import tiny_pdf, modules_ops
from s07_zxing import make_modules          # writer-based module matrix (added in step 3)

CASES = [("QRCode", "S08-QR"), ("DataMatrix", "S08-DM"), ("Code128", "S08-C128"),
         ("Code39", "S08-C39"), ("PDF417", "S08-P417")]

@pytest.mark.parametrize("fmt,text", CASES)
def test_vector_code_decodes_after_render(fmt, text):
    m = make_modules(fmt, text)
    pdf = tiny_pdf(modules_ops(m, 20, 20, 160, 160 if m.shape[0] > 1 else 40), w=200, h=200)
    page = pdfium.PdfDocument(pdf)[0]
    arr = page.render(scale=300 / 72, grayscale=True).to_numpy()
    arr = arr[..., 0] if arr.ndim == 3 else arr
    assert any(r.text == text for r in zxingcpp.read_barcodes(arr))

def test_output_is_deterministic():
    assert tiny_pdf(b"0 g 10 10 50 50 re f") == tiny_pdf(b"0 g 10 10 50 50 re f")
```
- Step 2 (RED): `python -m pytest spikes/test_s08_generator.py -q` -> `ModuleNotFoundError: tinypdf`.
- Step 3 `spikes/tinypdf.py` (promoted to `tests/support/pdfgen.py` in M1-T15; keep it standard-library only):
```python
def tiny_pdf(content: bytes, w=200, h=200, page_extra=b"", resources=b"", trailer_extra=b"", extra_objs=()) -> bytes:
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 4 0 R /Resources << %s >> %s >>"
            % (w, h, resources, page_extra),
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream", *extra_objs]
    out, offs = bytearray(b"%PDF-1.7\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, trailer_extra, x)
    return bytes(out)

def modules_ops(m, x0, y0, w, h) -> bytes:
    """Vector squares for a 0/1 matrix m (1 = dark), top row first, placed in user space (y up)."""
    rows, cols = m.shape
    cw, ch = w / cols, h / rows
    ops = [b"0 g"]
    for r in range(rows):
        for c in range(cols):
            if m[r, c]:
                ops.append(b"%.3f %.3f %.3f %.3f re f" % (x0 + c * cw, y0 + (rows - 1 - r) * ch, cw, ch))
    return b"\n".join(ops)
```
In `spikes/s07_zxing.py` add `make_modules(fmt_name, text)` returning a 2-D `uint8` 0/1 matrix (1 = dark, no quiet zone, one pixel per module) from the writer API found in M0-T07 (for linear codes a single row is acceptable because `modules_ops` stretches the height). Also evaluate candidate B by `python -m pip install reportlab` in a scratch venv and checking: licence in wheel metadata, whether it can emit PDF417 (expected no, unverified), `setPageRotation`/`setCropBox`, and a non-embedded custom BaseFont name. Write `DR-006` with a criteria table scoring candidates A (stdlib writer + zxing writer modules), B (reportlab), C (reportlab + zxing writer). **Decision rule:** prefer A if every CASES entry passes and rotation/crop-box/font name are exercised in M0-T10/M0-T11 with the same writer; otherwise record which criterion failed and propose B or C (then M1-T15 to M1-T20 need a plan amendment before execution). Add `"DR-006"` to `REQUIRED`.
- Step 4 (GREEN): passes (record any case that fails and why).
- Step 5: checkpoint (`docs(decisions): DR-006 synthetic generator`).

### M0-T09 Small DataMatrix at 300 vs 400 DPI (DR-007)

**Required skills/MCPs:** provana-tdd; [SPIKE]. Synthetic vector codes only; the real ~18 pt code is never viewed.
**Files:** Create `spikes/test_s09_small_datamatrix.py`, `docs/decisions/DR-007-render-dpi.md`; Modify `spikes/test_decision_records.py`.
**AC:** A matrix of decode success for DataMatrix sizes 10x10 to 32x32 modules drawn at 18 pt x 18 pt (and 24 pt), rendered at 200, 300 and 400 DPI by full-page decode, is recorded with pixels per module, and a Render DPI default is proposed. **Covers:** AD-3 (DPI value deferred), FR-5, OQ-2.

- Step 1 `spikes/test_s09_small_datamatrix.py`:
```python
import json, pathlib, pypdfium2 as pdfium, zxingcpp
from tinypdf import tiny_pdf, modules_ops
from s07_zxing import make_modules

OUT = pathlib.Path(__file__).parent / "out"
PAYLOAD_LENGTHS = (1, 4, 8, 12, 16, 20, 28, 40)     # lengths chosen so the writer yields ECC200 sizes from 10x10 upward

def decode_at(m, payload, size_pt, dpi) -> bool:
    pdf = tiny_pdf(modules_ops(m, 30, 30, size_pt, size_pt), w=120, h=120)
    arr = pdfium.PdfDocument(pdf)[0].render(scale=dpi / 72, grayscale=True).to_numpy()
    arr = arr[..., 0] if arr.ndim == 3 else arr
    return any(r.text == payload for r in zxingcpp.read_barcodes(arr))

def test_record_decode_matrix():
    table = {}
    for n in PAYLOAD_LENGTHS:
        payload = "S" * n
        m = make_modules("DataMatrix", payload)
        for size_pt in (18, 24):
            for dpi in (200, 300, 400):
                table[f"{m.shape[0]}x{m.shape[1]}|{size_pt}pt|{dpi}dpi"] = {
                    "px_per_module": round(size_pt / m.shape[1] * dpi / 72, 2),
                    "decoded": decode_at(m, payload, size_pt, dpi)}
    OUT.mkdir(exist_ok=True)
    (OUT / "s09.json").write_text(json.dumps(table, indent=2), encoding="utf-8")
    assert len({k.split("|")[0] for k in table}) >= 4, "writer did not produce a range of symbol sizes"
```
- Step 2 (RED): `python -m pytest spikes/test_s09_small_datamatrix.py -q` -> fails at the final assertion if the writer yields fewer than four distinct symbol sizes for these payload lengths (record the real failure; adjust `PAYLOAD_LENGTHS` or pass an explicit size to the writer).
- Step 3: adjust `PAYLOAD_LENGTHS` or the writer call until at least four symbol sizes occur, run with `-s`, and write `DR-007` with the success matrix, the smallest px-per-module that decoded, and the proposed default `render_dpi` (300 unless the matrix shows missed codes at 300 that 400 recovers, in which case 400 plus the cost: a 522x1008 pt page at 400 DPI is about 2900x5600 px). State that the real code's module count is unknown and that the operator confirms on the Sample Set (task M8-T10). If zxing-cpp misses codes that a tile-upscale pass would recover, note it for M2-T08/T09; pylibdmtx is added only if the matrix shows even upscaled decodes fail (then a plan amendment adds a licence-checked dependency). Add `"DR-007"` to `REQUIRED`.
- Step 4 (GREEN): passes; matrix file exists.
- Step 5: checkpoint (`docs(decisions): DR-007 render DPI`).

### M0-T10 Rotation and crop-box recipe with pdfium (DR-008)

**Required skills/MCPs:** provana-tdd; [SPIKE].
**Files:** Create `spikes/test_s10_rotation_crop.py`, `docs/decisions/DR-008-rotation-cropbox.md`; Modify `spikes/test_decision_records.py`.
**AC:** For `/Rotate` 0/90/180/270, with and without a non-zero-origin `/CropBox`, the pdfium page box and rotation values combined with the AD-2 recipe predict the rendered ink position of a marker square within 1.0 pt. **Covers:** AD-2, FR-3.

- Step 1 `spikes/test_s10_rotation_crop.py`:
```python
import numpy as np, pypdfium2 as pdfium, pytest
from tinypdf import tiny_pdf

MARK = (60.0, 80.0, 90.0, 110.0)                         # x0, y0, x1, y1 in user space, y up
CROP = (20.0, 30.0, 180.0, 170.0)                        # l, b, r, t

def to_pt(x, y, box, rot):
    l, b, r, t = box; u, v = x - l, y - b; w0, h0 = r - l, t - b
    return {0: (u, h0 - v), 90: (v, u), 180: (w0 - u, v), 270: (h0 - v, w0 - u)}[rot]

@pytest.mark.parametrize("rot", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [None, CROP], ids=["nocrop", "crop"])
def test_recipe_predicts_rendered_marker(rot, crop):
    extra = b"/Rotate %d" % rot + (b" /CropBox [%d %d %d %d]" % CROP if crop else b"")
    pdf = tiny_pdf(b"0 g %d %d %d %d re f" % (MARK[0], MARK[1], MARK[2] - MARK[0], MARK[3] - MARK[1]),
                   w=200, h=200, page_extra=extra)
    page = pdfium.PdfDocument(pdf)[0]
    box = tuple(page.get_bbox()); assert page.get_rotation() == rot
    arr = page.render(scale=2.0, grayscale=True).to_numpy(); arr = arr[..., 0] if arr.ndim == 3 else arr
    ys, xs = np.where(arr < 128)
    sx, sy = page.get_size()[0] / arr.shape[1], page.get_size()[1] / arr.shape[0]
    got = (xs.min() * sx, ys.min() * sy, (xs.max() + 1) * sx, (ys.max() + 1) * sy)
    pts = [to_pt(MARK[0], MARK[1], box, rot), to_pt(MARK[2], MARK[3], box, rot)]
    want = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    assert all(abs(a - b) <= 1.0 for a, b in zip(got, want)), (got, want, box)
```
- Step 2 (RED): `python -m pytest spikes/test_s10_rotation_crop.py -q`. If the recipe in `to_pt` is wrong the assertion fails with `(got, want, box)`; if it is right the first run is GREEN and the spike is a pure confirmation (write that in the record). If `page.get_bbox()` or `get_rotation()` do not exist in 5.15.2 the test errors with `AttributeError`: record the real names.
- Step 3: fix `to_pt` and the page-API names until the test passes; do not change the assertion tolerance. Write `DR-008` with the final recipe (box source, rotation source, per-rotation formulas, the observed `get_size` for rotated pages, whether the render honours the crop box), plus the observed raster size versus `ceil(frame_pt * dpi / 72)`. Add `"DR-008"` to `REQUIRED`.
- Step 4 (GREEN): all eight cases pass.
- Step 5: checkpoint (`docs(decisions): DR-008 rotation and crop box`).

### M0-T11 pdfium text-layer character boxes and font names (DR-009)

**Required skills/MCPs:** provana-tdd; [SPIKE].
**Files:** Create `spikes/test_s11_text_fonts.py`, `docs/decisions/DR-009-text-layer.md`; Modify `spikes/test_decision_records.py`.
**AC:** On a synthetic page using a non-embedded font named `MICRTest`, pypdfium2/pdfium returns the font name per character, character boxes in unrotated user space, and (on a `/Rotate 90` page) the AD-2 recipe maps those boxes onto the rendered ink within 1.5 pt. **Covers:** AD-5, FR-7.

- Step 1 `spikes/test_s11_text_fonts.py`:
```python
import ctypes, numpy as np, pypdfium2 as pdfium, pypdfium2.raw as raw, pytest
from tinypdf import tiny_pdf

FONT = b"/Font << /F1 << /Type /Font /Subtype /Type1 /BaseFont /MICRTest >> /F2 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> >>"
TEXT = b"BT /F1 14 Tf 40 100 Td (0123456789) Tj ET BT /F2 10 Tf 40 60 Td (hello world) Tj ET"

def font_name(textpage, i) -> str:
    buf = ctypes.create_string_buffer(128); flags = ctypes.c_int(0)
    raw.FPDFText_GetFontInfo(textpage.raw, i, buf, 128, ctypes.byref(flags))
    return buf.value.decode("latin-1")

def test_font_name_is_available_per_character():
    page = pdfium.PdfDocument(tiny_pdf(TEXT, resources=FONT))[0]
    tp = page.get_textpage()
    names = {font_name(tp, i) for i in range(tp.count_chars())}
    assert any("MICR" in n.upper() for n in names), names

@pytest.mark.parametrize("rot", [0, 90])
def test_char_boxes_map_to_rendered_ink(rot):
    page = pdfium.PdfDocument(tiny_pdf(TEXT, resources=FONT, page_extra=b"/Rotate %d" % rot))[0]
    tp = page.get_textpage()
    l, b, r, t = tp.get_charbox(0)                      # first digit
    u, v = (l + r) / 2, (b + t) / 2
    w0, h0 = 200.0, 200.0
    x, y = (u, h0 - v) if rot == 0 else (v, u)
    arr = page.render(scale=2.0, grayscale=True).to_numpy(); arr = arr[..., 0] if arr.ndim == 3 else arr
    ys, xs = np.where(arr[int(y * 2) - 12: int(y * 2) + 12, int(x * 2) - 12: int(x * 2) + 12] < 128)
    assert xs.size > 0, "no ink near the mapped character centre"
```
- Step 2 (RED): `python -m pytest spikes/test_s11_text_fonts.py -q` -> expect a mismatch in font-name decoding (buffer type, return convention) or an `AttributeError` until the real call shape is found.
- Step 3: adjust the `FPDFText_GetFontInfo` call to the real signature (it may return a byte count or need a two-call length query; UTF-8 vs latin-1), then re-run. Record: the name returned for a non-embedded font and for an embedded subset (prefix `ABCDEF+`), character box coordinate space on rotated pages, behaviour of `get_text_range()` on an image-only page (empty string expected). Write `DR-009` with the working call and the chosen matching approach for AD-5 (regex on name, case-insensitive). Add `"DR-009"` to `REQUIRED`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs(decisions): DR-009 text layer and fonts`).

### M0-T12 pdfium error behaviour for bad input (DR-010)

**Required skills/MCPs:** provana-tdd; [SPIKE].
**Files:** Create `spikes/test_s12_errors.py`, `docs/decisions/DR-010-pdfium-errors.md`; Modify `spikes/test_decision_records.py`.
**AC:** The exception type and `err_code` pdfium raises for a non-PDF, a truncated PDF and a PDF with an `/Encrypt` dictionary requiring a password are recorded, and the mapping to `invalid_pdf` / `encrypted_pdf` is proven. **Covers:** FR-1, AD-7.

- Step 1 `spikes/test_s12_errors.py`:
```python
import pypdfium2 as pdfium, pypdfium2.raw as raw, pytest
from tinypdf import tiny_pdf

O = U = b"<" + b"00" * 32 + b">"
ENC = dict(trailer_extra=b"/Encrypt 5 0 R /ID [<00112233445566778899aabbccddeeff> <00112233445566778899aabbccddeeff>]",
           extra_objs=(b"<< /Filter /Standard /V 1 /R 2 /O " + O + b" /U " + U + b" /P -4 >>",))

def err_code(data):
    with pytest.raises(pdfium.PdfiumError) as e:
        pdfium.PdfDocument(data)
    return getattr(e.value, "err_code", None)

def test_not_a_pdf_is_a_format_error():
    assert err_code(b"this is not a pdf at all") == raw.FPDF_ERR_FORMAT

def test_truncated_pdf_is_a_format_error():
    assert err_code(tiny_pdf(b"0 g")[:60]) == raw.FPDF_ERR_FORMAT

def test_password_required_is_a_password_error():
    assert err_code(tiny_pdf(b"0 g", **ENC)) == raw.FPDF_ERR_PASSWORD
```
- Step 2 (RED): `python -m pytest spikes/test_s12_errors.py -q` -> either an attribute error (`err_code` name) or a real mismatch.
- Step 3: correct the expectations to the observed behaviour (for example a truncated file may open and fail only on page load; an `/Encrypt` dict with a zero `/U` may be rejected as a format error, in which case record that a real encrypted fixture needs a different construction and flag M1-T20). Write `DR-010` with the observed table and the mapping rule used by M2-T01 (error code to `ErrorCode`). Add `"DR-010"` to `REQUIRED`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs(decisions): DR-010 pdfium errors`).

### M0-T13 Core Tools listener binding, key behaviour and storage need (DR-011)

**Required skills/MCPs:** provana-tdd; [SPIKE]; [AZ] (Microsoft Learn docs only; no Azure resource operations, CON-5). Installing Azure Functions Core Tools is a user-approved developer-machine action.
**Files:** Create `spikes/func_probe/function_app.py`, `spikes/func_probe/host.json`, `spikes/func_probe/requirements.txt`, `spikes/test_s13_core_tools.py`, `docs/decisions/DR-011-core-tools.md`; `spikes/func_probe/local.settings.json` is created locally and stays git-ignored; Modify `spikes/test_decision_records.py`.
**AC:** With `func start` on a Python v2 app whose route is `auth_level=FUNCTION`, the test records (a) which interface the listener accepts connections on, (b) the status of a POST without a key, (c) whether the host starts without a storage account. **Covers:** AD-16, OQ-4 (inputs only).

- Step 1 `spikes/test_s13_core_tools.py`:
```python
import json, pathlib, shutil, socket, subprocess, time, urllib.request, urllib.error
import pytest

pytestmark = pytest.mark.skipif(not shutil.which("func"), reason="Azure Functions Core Tools not installed")
PROBE = pathlib.Path(__file__).parent / "func_probe"
OUT = pathlib.Path(__file__).parent / "out"

def _post(url):
    req = urllib.request.Request(url, data=b"x", method="POST")
    try:
        return urllib.request.urlopen(req, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code

def test_record_binding_and_key_behaviour():
    proc = subprocess.Popen(["func", "start", "--port", "7071"], cwd=PROBE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", 7071), timeout=1).close(); break
            except OSError:
                time.sleep(1)
        else:
            pytest.fail("host did not start (record why: storage, runtime, port)")
        lan_ip = socket.gethostbyname(socket.gethostname())
        try:
            socket.create_connection((lan_ip, 7071), timeout=2).close(); lan = True
        except OSError:
            lan = False
        result = {"listener_reachable_on_non_loopback_address": lan,
                  "post_without_key_status": _post("http://127.0.0.1:7071/api/probe")}
        OUT.mkdir(exist_ok=True); (OUT / "s13.json").write_text(json.dumps(result, indent=2))
        assert "post_without_key_status" in result
    finally:
        proc.kill()
```
- Step 2 (RED): `python -m pytest spikes/test_s13_core_tools.py -q` -> skipped if `func` is absent (a skip is NOT done: install Core Tools or ask the user), else fails because `func_probe` has no app.
- Step 3: create `function_app.py`:
```python
import azure.functions as func
app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

@app.route(route="probe", methods=["POST"])
def probe(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(str(len(req.get_body())), status_code=200)
```
`host.json`: `{"version": "2.0"}`; `requirements.txt`: `azure-functions` (the version from DR-004); local `local.settings.json`: `{"IsEncrypted": false, "Values": {"FUNCTIONS_WORKER_RUNTIME": "python", "AzureWebJobsStorage": ""}}` (try with and without a storage value and record which starts). Run `func start --help` and record whether a listen-address option exists. Write `DR-011` stating: does the local listener accept non-loopback connections; are keys enforced locally; whether AD-16's "anonymous only when loopback" can be enforced by the app (it cannot if the listener is all-interfaces and keys are not enforced: record the mitigation options, for example a local firewall rule or a listen-address option, as an owner decision). Add `"DR-011"` to `REQUIRED`.
- Step 4 (GREEN): the test runs to completion and writes `spikes/out/s13.json`.
- Step 5: checkpoint (`docs(decisions): DR-011 Core Tools behaviour`).

### M0-T14 Host request-body limit, `functionTimeout` and concurrency (DR-012)

**Required skills/MCPs:** provana-tdd; [SPIKE]; [AZ] (docs only).
**Files:** Create `spikes/test_s14_host_limits.py`, `docs/decisions/DR-012-host-limits.md`; Modify `spikes/func_probe/function_app.py`, `spikes/func_probe/host.json`, `spikes/test_decision_records.py`.
**AC:** The recorded evidence states the largest body the host accepted among 1 MB, 26 MB and 105 MB, which setting (host.json or app setting) governs it, that `functionTimeout` `00:03:30` is accepted, and whether two simultaneous requests are serialised with `maxConcurrentRequests=1`. **Covers:** AD-8, FR-1.

- Step 1 `spikes/test_s14_host_limits.py` (same start/stop helper as M0-T13; skip if `func` absent):
```python
import json, pathlib, subprocess, threading, time, urllib.request, urllib.error
from test_s13_core_tools import PROBE, OUT, pytestmark  # reuse skip rule and paths
import pytest, shutil, socket

def post(url, size):
    req = urllib.request.Request(url, data=b"\0" * size, method="POST")
    try:
        return urllib.request.urlopen(req, timeout=60).status
    except urllib.error.HTTPError as e:
        return e.code

def test_record_limits_and_serialisation():
    proc = subprocess.Popen(["func", "start", "--port", "7071"], cwd=PROBE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try: socket.create_connection(("127.0.0.1", 7071), timeout=1).close(); break
            except OSError: time.sleep(1)
        url = "http://127.0.0.1:7071/api/probe"
        sizes = {f"{mb}MB": post(url, mb * 1024 * 1024) for mb in (1, 26, 105)}
        t0 = time.time(); ts = [threading.Thread(target=post, args=("http://127.0.0.1:7071/api/slow", 1)) for _ in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
        elapsed = time.time() - t0
        OUT.mkdir(exist_ok=True)
        (OUT / "s14.json").write_text(json.dumps({"statuses": sizes, "two_slow_calls_seconds": round(elapsed, 1)}, indent=2))
        assert sizes
    finally:
        proc.kill()
```
- Step 2 (RED): `python -m pytest spikes/test_s14_host_limits.py -q` -> 404 for `/api/slow` (route missing) so `two_slow_calls_seconds` is meaningless; the assertion on content below fails once added (see step 3).
- Step 3: add to the probe app a route `slow` that sleeps 2 s (`time.sleep(2)`), set `host.json` to `{"version": "2.0", "functionTimeout": "00:03:30", "extensions": {"http": {"maxConcurrentRequests": 1}}}`, and tighten the test to `assert 3.5 <= elapsed` when serialised (record the real elapsed whichever way it falls). Find and record the setting that governs the body limit (search Microsoft Learn for the Functions HTTP request-size setting; the likely candidates are an app setting for the Python worker or a host.json http extension key; this is unverified). Write `DR-012` with the three statuses, the governing setting, the `functionTimeout` outcome and the concurrency outcome, and the values M4-T17 must put into `host.json`. Add `"DR-012"` to `REQUIRED`.
- Step 4 (GREEN): passes; `spikes/out/s14.json` written.
- Step 5: checkpoint (`docs(decisions): DR-012 host limits`).

### M0-T15 Worker subprocess, hard kill and memory ceiling inside the Functions host (DR-013)

**Required skills/MCPs:** provana-tdd; [SPIKE]; [AZ] (docs only).
**Files:** Create `spikes/test_s15_spawn.py`, `docs/decisions/DR-013-subprocess-in-host.md`; Modify `spikes/func_probe/function_app.py`, `spikes/test_decision_records.py`.
**AC:** From inside the Functions Python worker, a `spawn` child process can be started, answers over a Pipe, is killed within 2 s on request, and a Linux `RLIMIT_AS` or Windows Job Object ceiling is demonstrated outside the host (inside the host on Linux is a plan risk to confirm in M8-T09). **Covers:** AD-8, AD-9.

- Step 1 `spikes/test_s15_spawn.py`:
```python
import multiprocessing as mp, os, sys, time
import pytest

def _child(conn):
    conn.send(os.getpid()); time.sleep(30)

def test_spawn_answer_and_hard_kill():
    ctx = mp.get_context("spawn")
    parent, child = ctx.Pipe()
    p = ctx.Process(target=_child, args=(child,)); p.start()
    assert parent.poll(15) and parent.recv() != os.getpid()
    t0 = time.time(); p.kill(); p.join(5)
    assert not p.is_alive() and time.time() - t0 < 2

@pytest.mark.skipif(sys.platform == "win32", reason="RLIMIT_AS is Linux only")
def test_linux_address_space_ceiling_stops_a_large_allocation():
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (512 * 2**20, 512 * 2**20))
    with pytest.raises(MemoryError):
        bytearray(1024 * 2**20)
```
- Step 2 (RED): `python -m pytest spikes/test_s15_spawn.py -q` -> on Windows the first test should pass (it is a pure environment check) and the Linux test skips; the missing piece that makes this task meaningful is the in-host check below.
- Step 3: add an HTTP route `spawncheck` to the probe app that spawns a child with the same `spawn` context, reads its pid, kills it, and returns `"ok"`; extend the test with an in-host call (skip when `func` is absent) and record the result. For the Windows ceiling, record only that M5-T10 will implement a Job Object. Write `DR-013`: spawn in host works or not, kill latency, and the recommended worker start method. If spawning inside the host fails, the decision is an architecture change request on AD-8 (threads cannot be killed) for the owner. Add `"DR-013"` to `REQUIRED`.
- Step 4 (GREEN): passes; DR-013 written.
- Step 5: checkpoint (`docs(decisions): DR-013 subprocess in host`).

### M0-T16 Architecture change requests and exit gate

**Required skills/MCPs:** provana-tdd; [SPIKE]. The owner (not the agent) accepts records and approves architecture changes.
**Files:** Create `docs/decisions/architecture-change-requests.md`, `spikes/test_exit_gate.py`; Modify `docs/decisions/DR-001..DR-013` (owner flips `Status: proposed` to `accepted`).
**AC:** Every DR whose `## Affects` names AD-4 or AD-8 (or any other AD) has a matching entry in the change-request file (disposition `none` or proposed text), the architecture file is unchanged (SHA-256 `44146c8ec69295cb50d80e5ceb225bc12039a6b6c14baae131e39f0965ce48e3` at plan time, unless the file records an approved revision), and all DRs are `accepted`. **Covers:** AD-4, AD-8 change path; gate for M1.

- Step 1 `spikes/test_exit_gate.py`:
```python
import hashlib, pathlib, re
DOCS = pathlib.Path(__file__).resolve().parents[1] / "docs"
ARCH_SHA = "44146c8ec69295cb50d80e5ceb225bc12039a6b6c14baae131e39f0965ce48e3"   # update only with an approved revision note

def test_architecture_file_unchanged():
    assert hashlib.sha256((DOCS / "architecture-barcode-detector.md").read_bytes()).hexdigest() == ARCH_SHA

def _records():
    return sorted((DOCS / "decisions").glob("DR-0*.md"))

def test_every_affected_ad_has_a_change_request_entry():
    acr = (DOCS / "decisions" / "architecture-change-requests.md").read_text(encoding="utf-8")
    for f in _records():
        ids = set(re.findall(r"AD-\d+", f.read_text(encoding="utf-8").split("## Affects")[1].split("##")[0]))
        for ad in ids:
            assert f"{f.name[:6]} {ad}" in acr, f"{f.name[:6]} affects {ad} with no change-request entry"

def test_all_records_accepted_by_owner():
    assert len(_records()) == 13
    assert all(re.search(r"^Status: accepted\s*$", f.read_text(encoding="utf-8"), re.M) for f in _records())
```
- Step 2 (RED): `python -m pytest spikes/test_exit_gate.py -q` -> missing change-request file and `proposed` statuses.
- Step 3: write `architecture-change-requests.md` with one line per (DR, AD) pair in the form `DR-005 AD-4: disposition: <none | proposed text>`. Present the file and the records to the owner; the owner flips each `Status:` line (the agent does not). Architecture edits happen only through a new approved architecture revision, after which `ARCH_SHA` is updated in this test.
- Step 4 (GREEN): all three tests pass after the owner has accepted. Then, with the owner's confirmation, delete the `spikes/` working files that are no longer needed (keep `docs/decisions/`).
- Step 5: checkpoint (`docs(decisions): M0 exit gate`).
