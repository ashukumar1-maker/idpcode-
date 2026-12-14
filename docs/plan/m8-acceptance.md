# M8 — Acceptance

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M1 to M7. This is the last milestone.

**Goal.** Close the loop: repository-wide guards (secret scan, import boundaries, licence manifest, no deployment artefacts), the CI gate script, the Windows/Linux parity plan, the requirements-to-evidence table, acceptance runs of SM-4, SM-5 and SM-6 on production settings, the operator acceptance template for the Sample Set, the deployment-gate checklist and the README.

**Exit criteria.** `python scripts/ci_checks.py` passes on Windows and on Linux; the evidence table shows evidence for every FR-1 to FR-15, CON-1 to CON-5 and AD-1 to AD-18; platform runs and parity are recorded; the operator has run the benchmark and the UI locally on the Sample Set and filled the coordinates-only template; the owner has the deployment-gate checklist. No deployment, infrastructure code or commit is performed by this plan unless the user authorises it.

**Execution notes.**
- Agent-run checks use synthetic data only. The Sample Set steps (M8-T11) are for the human operator.
- Skips allowed in an acceptance run: platform markers (`Windows only`, `Linux only`) and `BD_SAMPLE_DIR not set`. Any other skip (for example `node not installed`, `Azure Functions Core Tools not installed`) fails the gate (M8-T05).
- The Linux target environment (WSL, container or hosted agent) and the CI platform are open owner decisions (SQ-1). M8-T10 cannot complete until they are answered.

---

### M8-T01 Secret scan wrapper

**Required skills/MCPs:** provana-tdd; [SEC]. Tool per DR-004 (detect-secrets assumed; adapt the wrapper only).
**Files:** Create `scripts/secret_scan.py`, `tests/test_secret_scan.py`.
**AC:** The scan finds a planted fake credential in a temp tree, finds nothing in a clean temp tree, and reports zero findings for the repository (excluding git-ignored data directories); the fake credential is assembled at run time so no literal secret exists in the source. **Covers:** FR-11, SM-6, AD-11.

- Step 1 `tests/test_secret_scan.py`:
```python
import pathlib, sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from secret_scan import scan  # noqa: E402

pytestmark = pytest.mark.req("FR-11", "SM-6", "AD-11")

def test_planted_credential_is_found(tmp_path):
    key = "AKIA" + "IOSFODNN7" + "EXAMPLE"
    (tmp_path / "cfg.py").write_text(f'aws_access_key_id = "{key}"\n', encoding="utf-8")
    assert scan(tmp_path) >= 1

def test_clean_tree_has_no_findings(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    assert scan(tmp_path) == 0

def test_repository_has_no_findings():
    assert scan(ROOT) == 0
```
- Step 2 (RED): `python -m pytest tests/test_secret_scan.py -q` -> `ModuleNotFoundError: secret_scan`.
- Step 3 `scripts/secret_scan.py`:
```python
import json, pathlib, subprocess, sys

EXCLUDE = r"(^|/)(\.venv|\.git|Sample data|data|ground-truth|benchmark-output|__pycache__|\.pytest_cache|spikes/out)(/|$)"
DISABLED = ("Base64HighEntropyString", "HexHighEntropyString")        # content hashes in lock and pin files are not secrets


def scan(root) -> int:
    cmd = [sys.executable, "-m", "detect_secrets", "scan", "--all-files", "--exclude-files", EXCLUDE]
    for p in DISABLED:
        cmd += ["--disable-plugin", p]
    done = subprocess.run(cmd + ["."], cwd=pathlib.Path(root), capture_output=True, text=True)
    return sum(len(v) for v in json.loads(done.stdout)["results"].values())


if __name__ == "__main__":
    n = scan(pathlib.Path(__file__).resolve().parents[1])
    print(f"secret scan: {n} findings")
    sys.exit(1 if n else 0)
```
- Step 4 (GREEN): passes. A finding in the repository is a defect: remove the value (never allow-list a real secret).
- Step 5: checkpoint (`feat: secret scan`).

### M8-T02 Import-boundary rules per layer

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `tests/support/astscan.py`, `tests/support/boundary.py`, `tests/test_import_boundary.py`.
**AC:** Beyond the M3 rules, `groundtruth` may import only `core.models`; the UI server may import only `core.geometry`, `core.render`, `core.limits`, `core.errors`, `core.settings` and `groundtruth` (never `detect`, never the Azure adapter); the benchmark may import only `core.detect`, `core.geometry`, `core.models`, `core.settings`, `core.telemetry` and `groundtruth`; the Azure adapter may not import `groundtruth`, `benchmark` or `ui_server`; each rule is proven by a planted violation and the real tree is clean. **Covers:** AD-1, AD-13, AD-14.

- Step 1 add to `tests/test_import_boundary.py`:
```python
@pytest.mark.parametrize("rel,text", [
    ("groundtruth/x.py", "from barcode_detector.core.settings import Settings\n"),
    ("groundtruth/x.py", "from barcode_detector.core import detect\n"),
    ("adapters/ui_server/x.py", "from barcode_detector.core import detect\n"),
    ("adapters/ui_server/x.py", "from barcode_detector.adapters.azure.handler import handle_detect\n"),
    ("adapters/ui_server/x.py", "from barcode_detector.benchmark.runner import run_benchmark\n"),
    ("benchmark/x.py", "from barcode_detector.adapters.azure.handler import handle_detect\n"),
    ("benchmark/x.py", "from barcode_detector.core.render import open_document\n"),
    ("adapters/azure/x.py", "from barcode_detector.groundtruth.model import GroundTruth\n"),
])
def test_layer_rules_report_planted_violations(tmp_path, rel, text):
    assert check_import_boundary(_plant(tmp_path, rel, text))

@pytest.mark.parametrize("rel,text", [
    ("groundtruth/x.py", "from barcode_detector.core.models import Symbology\nimport jsonschema\n"),
    ("adapters/ui_server/x.py", "from barcode_detector.core import geometry\nfrom barcode_detector.core.render import open_document\n"),
    ("benchmark/x.py", "from barcode_detector.core import detect, geometry\nfrom barcode_detector.core.telemetry import PageRecord\n"),
    ("adapters/azure/x.py", "from barcode_detector.core import detect\nfrom barcode_detector.core.serialise import encode_json\n"),
])
def test_permitted_imports_pass(tmp_path, rel, text):
    assert check_import_boundary(_plant(tmp_path, rel, text)) == []
```
- Step 2 (RED): `python -m pytest tests/test_import_boundary.py -q` -> the new violations are not reported.
- Step 3 change `find_imports` in `astscan.py` so `from a.b import c` yields only `a.b.c` (not the bare `a.b`), then extend `boundary.py`:
```python
def _layer_key(rel: str) -> str:
    parts = rel.split("/")
    return "/".join(parts[:2]) if parts[0] == "adapters" and len(parts) > 2 else parts[0]


LAYER_ALLOWED = {
    "groundtruth": ("barcode_detector.core.models", "barcode_detector.groundtruth"),
    "adapters/ui_server": ("barcode_detector.core.geometry", "barcode_detector.core.render", "barcode_detector.core.limits",
                           "barcode_detector.core.errors", "barcode_detector.core.settings", "barcode_detector.groundtruth",
                           "barcode_detector.adapters.ui_server"),
    "benchmark": ("barcode_detector.core.detect", "barcode_detector.core.geometry", "barcode_detector.core.models",
                  "barcode_detector.core.settings", "barcode_detector.core.telemetry", "barcode_detector.groundtruth",
                  "barcode_detector.benchmark"),
    "adapters/azure": ("barcode_detector.core", "barcode_detector.adapters.azure"),
}


def _allowed(mod: str, allowed) -> bool:
    return any(mod == a or mod.startswith(a + ".") for a in allowed)
```
and inside `check_import_boundary` add, for each import whose module starts with `barcode_detector.` and whose layer key is in `LAYER_ALLOWED`: `if not _allowed(mod, LAYER_ALLOWED[key]): bad.append(f"{rel}:{line} {key} imports {mod.split('.')[1]}")`. Keep the M3 rules; confirm the M3 planted tests still report (the entries are now `module.name` only).
- Step 4 (GREEN): passes, including `test_real_tree_has_no_violations`.
- Step 5: checkpoint (`test: per-layer import boundaries`).

### M8-T03 Licence manifest

**Required skills/MCPs:** provana-tdd; Legal decides CON-1 questions (SQ-3); this task records facts only.
**Files:** Create `scripts/licences.py`, `LICENCES.md`, `tests/test_licences.py`.
**AC:** `LICENCES.md` equals the table generated from the installed packages named in `requirements.lock` (name, version, licence from metadata), contains a "Legal ruling pending" section naming bundled LGPL or copyleft components recorded in DR-003, and no denylisted package appears. **Covers:** CON-1, CON-3, AD-12, AD-15.

- Step 1 `tests/test_licences.py`:
```python
import pathlib, sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from licences import render_table  # noqa: E402

pytestmark = pytest.mark.req("CON-1", "CON-3", "AD-12", "AD-15")

def test_manifest_matches_the_installed_lock():
    text = (ROOT / "LICENCES.md").read_text(encoding="utf-8")
    assert render_table() in text

def test_legal_section_and_no_denied_packages():
    text = (ROOT / "LICENCES.md").read_text(encoding="utf-8")
    assert "Legal ruling pending" in text and "FFmpeg" in text
    assert not any(n in text.lower() for n in ("pymupdf", "dynamsoft", "fitz"))
```
- Step 2 (RED): `python -m pytest tests/test_licences.py -q` -> `ModuleNotFoundError: licences`.
- Step 3 `scripts/licences.py`:
```python
import importlib.metadata as md, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _locked():
    text = (ROOT / "requirements.lock").read_text(encoding="utf-8").replace("\\\n", " ")
    return sorted({l.split("==")[0].strip() for l in text.splitlines() if "==" in l and not l.lstrip().startswith("#")}, key=str.lower)


def _licence(name: str) -> str:
    m = md.metadata(name)
    expr = m.get("License-Expression")
    if expr:
        return expr
    text = (m.get("License") or "").strip()
    if text and "\n" not in text and len(text) < 80:
        return text
    for c in m.get_all("Classifier") or []:
        if c.startswith("License ::"):
            return c.split("::")[-1].strip()
    return "UNVERIFIED"


def render_table() -> str:
    rows = [f"| {n} | {md.version(n)} | {_licence(n)} |" for n in _locked()]
    return "| Package | Version | Licence (from package metadata) |\n| --- | --- | --- |\n" + "\n".join(rows) + "\n"


if __name__ == "__main__":
    head = "# Licence manifest\n\nGenerated from package metadata for the packages in `requirements.lock`. Facts only; no legal conclusion.\n\n"
    tail = ("\n## Legal ruling pending\n\nBundled native components recorded in `docs/decisions/DR-003-licences.md` (for example FFmpeg inside OpenCV wheels, "
            "which is LGPL) need Legal's reading against PRD CON-1 (spec SQ-3). Release is blocked until Legal rules.\n")
    (ROOT / "LICENCES.md").write_text(head + render_table() + tail, encoding="utf-8")
```
Run `python scripts/licences.py` to create `LICENCES.md`; then add to the tail any further bundled components listed in DR-003.
- Step 4 (GREEN): passes in the venv built from the lock.
- Step 5: checkpoint (`docs: licence manifest`).

### M8-T04 Windows/Linux parity digest and comparison

**Required skills/MCPs:** provana-tdd; [PII] (digests hold type, geometry and a hash of decoded text, never the text).
**Files:** Create `scripts/parity.py`, `tests/test_parity.py`.
**AC:** `digest` reduces a response to per-page sorted `(type, decoded, text hash, rounded bbox)` records; `compare` reports differences in detection count, type, decoded state, text hash or any bbox coordinate beyond `parity_tol_pt` (default 0.5, provisional), and nothing for differences within tolerance; the CLI writes a digest of the synthetic corpus for the current platform. **Covers:** AD-6, SCN-3.

- Step 1 `tests/test_parity.py`:
```python
import copy, pathlib, sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from parity import compare, digest  # noqa: E402

pytestmark = pytest.mark.req("AD-6")

def _resp(x=10.0, text="t"):
    return {"pages": [{"page": 1, "status": "ok", "detections": [{"type": "qr", "decoded": True, "text": text, "bbox_pt": [x, 20.0, x + 30, 50.0]}]}]}

def test_digest_hides_text():
    d = digest(_resp(text="CANARY-secret"))
    assert "CANARY" not in str(d) and d[0][0][0] == "qr"

def test_compare_rules():
    a = digest(_resp())
    assert compare(a, digest(_resp(x=10.3))) == []                       # within 0.5 pt
    assert compare(a, digest(_resp(x=11.0)))                              # beyond tolerance
    assert compare(a, digest(_resp(text="other")))                        # different decoded text
    b = copy.deepcopy(_resp()); b["pages"][0]["detections"].append(b["pages"][0]["detections"][0])
    assert compare(a, digest(b))                                          # extra detection
```
- Step 2 (RED): `python -m pytest tests/test_parity.py -q` -> `ModuleNotFoundError: parity`.
- Step 3 `scripts/parity.py`:
```python
import hashlib, json, pathlib, platform, sys

TOL_PT = 0.5      # provisional; owner decides


def digest(resp: dict) -> list:
    pages = []
    for p in resp["pages"]:
        recs = sorted((d["type"], d["decoded"], hashlib.sha256((d["text"] or "").encode("utf-8")).hexdigest() if d["decoded"] else None,
                       tuple(round(v, 2) for v in d["bbox_pt"])) for d in p.get("detections", []))
        pages.append(recs)
    return pages


def compare(a: list, b: list, tol: float = TOL_PT) -> list:
    diffs = []
    if len(a) != len(b):
        return ["page count differs"]
    for i, (pa, pb) in enumerate(zip(a, b), 1):
        if len(pa) != len(pb):
            diffs.append(f"page {i}: detection count differs")
            continue
        for ra, rb in zip(pa, pb):
            if ra[:3] != rb[:3]:
                diffs.append(f"page {i}: type, decoded state or text hash differs")
            elif any(abs(x - y) > tol for x, y in zip(ra[3], rb[3])):
                diffs.append(f"page {i}: bbox differs by more than {tol} pt")
    return diffs


def main(argv) -> int:
    root = pathlib.Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root / "src"), str(root / "tests")]
    from barcode_detector.adapters.azure.handler import handle_detect
    from barcode_detector.core.settings import Settings
    from support.corpus import build_corpus
    from support.http import allow_all
    s = Settings()
    out = [digest(json.loads(handle_detect(pdf, {"Content-Type": "application/pdf"}, s, authenticate=allow_all).body)) for pdf, _ in build_corpus()]
    if len(argv) == 2 and argv[0] == "compare":
        other = json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8"))
        diffs = [d for a, b in zip(out, other["digests"]) for d in compare(a, b)] or []
        print(f"parity: {len(diffs)} differences")
        return 1 if diffs else 0
    name = f"parity-{platform.system().lower()}.json"
    pathlib.Path(name).write_text(json.dumps({"platform": platform.system(), "digests": out}), encoding="utf-8")
    print(f"parity: wrote {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```
The digest file holds hashes and coordinates only and is git-ignored by the `*.json`-free pattern: keep it outside the repository or add `parity-*.json` to `.gitignore` in this task.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat: parity digest`).

### M8-T05 CI gate script

**Required skills/MCPs:** provana-tdd; [SEC]. The CI platform is not chosen (SQ-1): this task produces a platform-neutral script; wiring it into a pipeline is the owner's decision.
**Files:** Create `scripts/ci_checks.py`, `tests/test_ci_checks.py`.
**AC:** `run_checks` runs the staged-file check, the secret scan and the test suite in order and returns non-zero if any fails; `unexpected_skips(junit)` flags skips whose reason is not a platform marker or `BD_SAMPLE_DIR not set`; the summary line shows the `real_data` skip count. **Covers:** AD-17, FR-11.

- Step 1 `tests/test_ci_checks.py`:
```python
import pathlib, sys
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from ci_checks import run_checks, unexpected_skips  # noqa: E402

pytestmark = pytest.mark.req("AD-17", "FR-11")
JUNIT = """<testsuites><testsuite><testcase classname="a" name="t1"><skipped message="Windows only"/></testcase>
<testcase classname="a" name="t2"><skipped message="BD_SAMPLE_DIR not set"/></testcase>
<testcase classname="a" name="t3"><skipped message="node not installed (plan risk R-9)"/></testcase></testsuite></testsuites>"""

def test_unexpected_skips_are_flagged():
    assert unexpected_skips(JUNIT) == ["a::t3"]

def test_checks_run_in_order_and_fail_fast_reporting():
    ran = []
    def runner(name):
        ran.append(name)
        return 0 if name != "secret_scan" else 1
    code = run_checks(runner)
    assert ran == ["staged", "secret_scan", "pytest"] and code == 1             # all steps still run; any failure -> non-zero

def test_all_green():
    assert run_checks(lambda name: 0) == 0
```
- Step 2 (RED): `python -m pytest tests/test_ci_checks.py -q` -> `ModuleNotFoundError: ci_checks`.
- Step 3 `scripts/ci_checks.py`:
```python
import pathlib, subprocess, sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
ALLOWED_SKIPS = ("Windows only", "Linux only", "BD_SAMPLE_DIR not set")
STEPS = ("staged", "secret_scan", "pytest")


def unexpected_skips(junit_xml: str) -> list:
    bad = []
    for case in ET.fromstring(junit_xml).iter("testcase"):
        sk = case.find("skipped")
        if sk is not None and not any(a in (sk.get("message") or "") for a in ALLOWED_SKIPS):
            bad.append(f"{case.get('classname')}::{case.get('name')}")
    return bad


def _real(name: str) -> int:
    junit = ROOT / "junit-ci.xml"
    cmds = {"staged": [sys.executable, "scripts/check_staged.py"], "secret_scan": [sys.executable, "scripts/secret_scan.py"],
            "pytest": [sys.executable, "-m", "pytest", "tests", "-q", f"--junitxml={junit}"]}
    code = subprocess.run(cmds[name], cwd=ROOT).returncode
    if name == "pytest" and code == 0:
        bad = unexpected_skips(junit.read_text(encoding="utf-8"))
        if bad:
            print(f"ci: {len(bad)} unexpected skipped tests")
            return 1
    return code


def run_checks(runner=_real) -> int:
    results = {name: runner(name) for name in STEPS}
    for name, code in results.items():
        print(f"ci: {name} {'ok' if code == 0 else 'FAILED'}")
    return 0 if all(c == 0 for c in results.values()) else 1


if __name__ == "__main__":
    sys.exit(run_checks())
```
(`junit-ci.xml` is already git-ignored by the `junit*.xml` pattern.)
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat: CI gate script`).

### M8-T06 Guard: no deployment or infrastructure artefacts (CON-5)

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/test_no_deployment_artifacts.py`.
**AC:** The repository (outside git-ignored and virtual-environment directories) contains no Bicep, Terraform, ARM template, Dockerfile, Azure pipeline, GitHub workflow or `azure.yaml` file. **Covers:** CON-5.

- Step 1 `tests/test_no_deployment_artifacts.py`:
```python
import pathlib, re
import pytest

pytestmark = pytest.mark.req("CON-5")
ROOT = pathlib.Path(__file__).resolve().parents[1]
SKIP_DIRS = {".venv", ".git", "Sample data", "data", "node_modules", "__pycache__", ".pytest_cache"}
DENY = re.compile(r"(\.bicep$|\.tf$|\.tfvars$|^azuredeploy.*\.json$|^Dockerfile|^docker-compose|^azure\.yaml$|^azure-pipelines.*\.ya?ml$)", re.I)

def _files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS):
            yield p

def test_scanner_matches_examples():
    assert all(DENY.search(n) for n in ("main.bicep", "Dockerfile", "azure-pipelines.yml", "azure.yaml", "x.tf"))

def test_no_infrastructure_files():
    assert [str(p.relative_to(ROOT)) for p in _files() if DENY.search(p.name)] == []
    assert not (ROOT / ".github" / "workflows").exists()
```
- Step 2 (RED): `python -m pytest tests/test_no_deployment_artifacts.py -q`. A guard task that passes at once on a compliant tree (convention C-7); the planted-name test proves the pattern.
- Step 3: only if the scan finds a file: remove it (deployment is not authorised) and tell the owner.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: no deployment artefacts`).

### M8-T07 Requirements-to-evidence table with completeness check

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/support/evidence.py`, `scripts/evidence.py`, `docs/evidence/requirements-evidence.md` (generated); Modify `tests/conftest.py`, `scripts/ci_checks.py`, `tests/test_evidence.py` (create).
**AC:** Every test's `req` markers are recorded during a run; `render_table` lists FR-1 to FR-15, CON-1 to CON-5 and AD-1 to AD-18 with passed, failed and skipped counts and test modules, marking a requirement `NO EVIDENCE` unless at least one test passed and none failed; `scripts/evidence.py` runs the suite, writes the table and fails on any `NO EVIDENCE`; CI uses it instead of the bare pytest step. **Covers:** all requirements (evidence gate).

- Step 1 `tests/test_evidence.py`:
```python
import pytest
from support.evidence import REQUIRED, render_table

pytestmark = pytest.mark.req("AD-17")

def test_required_ids_are_complete():
    assert len(REQUIRED) == 15 + 5 + 18 and REQUIRED[0] == "FR-1" and REQUIRED[-1] == "AD-18"

def test_table_marks_missing_and_failing_requirements():
    ev = {"FR-1": {"passed": 3, "failed": 0, "skipped": 0, "modules": {"test_a"}},
          "FR-2": {"passed": 1, "failed": 1, "skipped": 0, "modules": {"test_b"}}}
    md, missing = render_table(ev)
    assert "| FR-1 | 3 | 0 | 0 | test_a | evidence |" in md
    assert "FR-2" in missing and "FR-3" in missing and "FR-1" not in missing
    assert "NO EVIDENCE" in md
```
- Step 2 (RED): `python -m pytest tests/test_evidence.py -q` -> `ModuleNotFoundError: support.evidence`.
- Step 3 `tests/support/evidence.py`:
```python
REQUIRED = [f"FR-{i}" for i in range(1, 16)] + [f"CON-{i}" for i in range(1, 6)] + [f"AD-{i}" for i in range(1, 19)]
_EMPTY = {"passed": 0, "failed": 0, "skipped": 0, "modules": set()}


def render_table(evidence: dict, required=REQUIRED):
    rows, missing = [], []
    for rid in required:
        e = evidence.get(rid, _EMPTY)
        ok = e["passed"] > 0 and e["failed"] == 0
        if not ok:
            missing.append(rid)
        rows.append(f"| {rid} | {e['passed']} | {e['failed']} | {e['skipped']} | {', '.join(sorted(e['modules']))} | "
                    f"{'evidence' if ok else 'NO EVIDENCE'} |")
    head = "| Requirement | Passed | Failed | Skipped | Test modules | Status |\n| --- | --- | --- | --- | --- | --- |\n"
    return head + "\n".join(rows) + "\n", missing
```
add to `tests/conftest.py`:
```python
from support.evidence import render_table

EVIDENCE: dict = {}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "call" or (rep.when == "setup" and rep.skipped):
        key = "skipped" if rep.skipped else ("passed" if rep.passed else "failed")
        for m in item.iter_markers("req"):
            for rid in m.args:
                e = EVIDENCE.setdefault(rid, {"passed": 0, "failed": 0, "skipped": 0, "modules": set()})
                e[key] += 1
                e["modules"].add(item.module.__name__)


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("BD_EVIDENCE_OUT")
    if out:
        pathlib.Path(out).write_text("# Requirements-to-evidence table\n\nGenerated by `scripts/evidence.py`.\n\n" + render_table(EVIDENCE)[0], encoding="utf-8")
```
`scripts/evidence.py`:
```python
import os, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    out = ROOT / "docs" / "evidence" / "requirements-evidence.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    code = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", f"--junitxml={ROOT / 'junit-ci.xml'}"], cwd=ROOT,
                          env={**os.environ, "BD_EVIDENCE_OUT": str(out)}).returncode
    missing = re.findall(r"^\| ([A-Z]+-\d+) \|.*NO EVIDENCE", out.read_text(encoding="utf-8"), re.M)
    print(f"evidence: {len(missing)} requirements without evidence")
    return 1 if (code or missing) else 0


if __name__ == "__main__":
    sys.exit(main())
```
In `ci_checks._real` replace the `pytest` command by `[sys.executable, "scripts/evidence.py"]` (keep the junit skip check). Run `python scripts/evidence.py`; any `NO EVIDENCE` row names a requirement whose tests are missing or failing: fix by adding the missing marker or test in the owning milestone, not by editing the table.
- Step 4 (GREEN): `python -m pytest tests/test_evidence.py -q` passes; `python scripts/evidence.py` exits 0 and the generated table has no `NO EVIDENCE`.
- Step 5: checkpoint (`feat: requirements-to-evidence table`).

### M8-T08 SM-4 and SM-5 on production settings

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/acceptance/test_sm4_sm5.py` (and an empty `tests/acceptance/__init__.py` is not needed: pytest rootdir discovery covers it).
**AC:** With production defaults (subprocess isolation, default Render DPI), the synthetic corpus whose codes decode to canaries yields zero duplicate detections (SM-4) and zero canary occurrences in stdout, stderr, logs and the benchmark report (SM-5), while every canary is present in its response (positive control). **Covers:** SM-4, SM-5, FR-4, FR-9.

- Step 1 `tests/acceptance/test_sm4_sm5.py`:
```python
import json, logging
import pytest
from barcode_detector.adapters.azure.handler import handle_detect
from barcode_detector.benchmark.config import BenchmarkConfig
from barcode_detector.benchmark.metrics import count_duplicates
from barcode_detector.benchmark.matcher import Box
from barcode_detector.benchmark.metrics import PageEval
from barcode_detector.core.settings import Settings
from support.canary import new_canary
from support.http import allow_all
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("SM-4", "SM-5", "FR-4", "FR-9")

def _canary_doc(canary):
    b = PdfBuilder()
    p1, p2 = b.add_page(width=240, height=240), b.add_page(width=240, height=240)
    draw_code(p1, "qr", canary + "-A", (20, 20, 100, 100)); draw_code(p1, "datamatrix", canary + "-B", (140, 40, 200, 100))
    draw_code(p2, "code128", canary + "-C", (20, 40, 200, 80)); draw_code(p2, "qr", canary + "-D", (20, 120, 100, 200))
    return b.build()

def test_no_duplicates_and_no_canary_leak_with_production_defaults(capfd, caplog):
    canary = new_canary()
    caplog.set_level(logging.DEBUG)
    r = handle_detect(_canary_doc(canary), {"Content-Type": "application/pdf"}, Settings(), authenticate=allow_all)
    assert r.status == 200
    doc = json.loads(r.body)
    assert all(canary + suffix in r.body.decode() for suffix in ("-A", "-B", "-C", "-D"))                  # positive control
    pages = [PageEval(f"p{i}", "born_digital", tuple(Box(d["type"], tuple(d["bbox_pt"]), d["decoded"]) for d in p["detections"]), ())
             for i, p in enumerate(doc["pages"])]
    assert count_duplicates(pages, BenchmarkConfig()) == 0 and sum(len(p.dets) for p in pages) == 4
    out = capfd.readouterr()
    assert canary not in out.out + out.err + caplog.text
```
- Step 2 (RED): `python -m pytest tests/acceptance/test_sm4_sm5.py -q`. This is an acceptance characterisation over finished code (convention C-7): it passes when M2 to M7 are correct, and any failure (an extra detection, a missed code, a leak) is a defect to fix in the owning module.
- Step 3: only if needed.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: SM-4 and SM-5 acceptance`).

### M8-T09 SM-6: no outbound calls or secrets during a benchmark run

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `tests/acceptance/test_sm6.py`.
**AC:** The benchmark CLI runs the synthetic corpus to exit code 0 with sockets blocked in the test process (the worker is always blocked), and the repository secret scan finds zero findings in the same session. **Covers:** SM-6, FR-10, FR-11, AD-12.

- Step 1 `tests/acceptance/test_sm6.py`:
```python
import json, pathlib, sys
import pytest
from barcode_detector.benchmark.cli import main
from barcode_detector.groundtruth.io import write_gt
from support.corpus import build_corpus
from support.netfix import no_network  # noqa: F401

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from secret_scan import scan  # noqa: E402

pytestmark = pytest.mark.req("SM-6", "FR-10", "FR-11", "AD-12")

def test_benchmark_runs_offline_and_the_repository_is_secret_free(tmp_path, no_network):
    for d in ("s", "g", "o"):
        (tmp_path / d).mkdir()
    manifest = {}
    for n, (pdf, gt) in enumerate(build_corpus()):
        (tmp_path / "s" / f"{n}.pdf").write_bytes(pdf)
        manifest[gt.doc_id] = str(tmp_path / "s" / f"{n}.pdf")
        write_gt(gt, tmp_path / "g")
    (tmp_path / "m.json").write_text(json.dumps(manifest), encoding="utf-8")
    env = {"BD_SAMPLE_DIR": str(tmp_path / "s"), "BD_GROUND_TRUTH_DIR": str(tmp_path / "g"), "BD_MANIFEST_PATH": str(tmp_path / "m.json"),
           "BD_BENCHMARK_OUT_DIR": str(tmp_path / "o"), "BD_ISOLATION": "subprocess", "BD_RENDER_DPI": "200"}
    assert main([], env) == 0
    assert scan(ROOT) == 0
```
- Step 2 (RED): `python -m pytest tests/acceptance/test_sm6.py -q`. Acceptance characterisation (convention C-7).
- Step 3: only if needed.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: SM-6 acceptance`).

### M8-T10 Windows and Linux runs recorded (gate)

**Required skills/MCPs:** provana-tdd; [SEC]. Needs the owner's answer to SQ-1 (where the Linux target environment and CI live).
**Files:** Create `docs/evidence/platform-runs.md`, `tests/test_platform_runs_recorded.py`.
**AC:** `docs/evidence/platform-runs.md` records, for Windows and for Linux, the date, the Python version, the result of `python -m pip install --require-hashes -r requirements.lock`, the `python scripts/ci_checks.py` result and the parity result (`scripts/parity.py compare`), and the test fails until both platform sections say `PASS`. **Covers:** SCN-3, AD-6, AD-15, CON-2, AD-17.

- Step 1 `tests/test_platform_runs_recorded.py`:
```python
import pathlib, re
import pytest

pytestmark = pytest.mark.req("AD-6", "AD-15", "CON-2", "AD-17")
DOC = pathlib.Path(__file__).resolve().parents[1] / "docs" / "evidence" / "platform-runs.md"

def _section(text, name):
    m = re.search(rf"^## {name}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1) if m else ""

@pytest.mark.parametrize("platform", ["Windows", "Linux"])
def test_platform_run_is_recorded_and_passed(platform):
    sec = _section(DOC.read_text(encoding="utf-8"), platform)
    for field in ("Date:", "Python:", "Lock install:", "CI checks:", "Parity:"):
        assert field in sec, f"{platform}: {field}"
    assert len(re.findall(r"PASS", sec)) >= 3 and "FAIL" not in sec
```
- Step 2 (RED): `python -m pytest tests/test_platform_runs_recorded.py -q` -> `FileNotFoundError`.
- Step 3 (human and environment steps, recorded by the executor): on Windows run `python -m pip install --require-hashes -r requirements.lock`, `python scripts/ci_checks.py`, `python scripts/parity.py` (writes `parity-windows.json`). On the Linux target environment (WSL, container or hosted agent per SQ-1) run the same and `python scripts/parity.py compare parity-windows.json` after copying the Windows digest across (the digest holds hashes and coordinates only). Include the in-host check from DR-013 on Linux if a Linux Functions host is available (spawn works inside the host). Write `docs/evidence/platform-runs.md` with `## Windows` and `## Linux` sections, each listing `Date:`, `Python:`, `Lock install: PASS`, `CI checks: PASS`, `Parity: PASS`. A platform that cannot be run stays unrecorded and the gate stays RED: report to the owner.
- Step 4 (GREEN): passes once both sections are recorded.
- Step 5: checkpoint (`docs: platform runs`).

### M8-T11 Operator acceptance template (Sample Set, coordinates only)

**Required skills/MCPs:** provana-tdd (documentation check); [PII]. These steps are for the human operator.
**Files:** Create `docs/evidence/operator-acceptance.md`, `tests/test_operator_template.py`.
**AC:** The template lists the operator steps (benchmark at 300 and 400 DPI, the known small DataMatrix located, edge-mark and shape-rule tuning, overlay check on a known code position, review of all 16 files) with fields for coordinates-only results and an explicit prohibition on file names, decoded values and page images; a test checks the required headings and statements. **Covers:** FR-13, FR-14, FR-15, SM-1 to SM-3, SM-7, SM-C3, OQ-2, OQ-6, OQ-7, OQ-11.

- Step 1 `tests/test_operator_template.py`:
```python
import pathlib
import pytest

pytestmark = pytest.mark.req("FR-13", "FR-14", "FR-15", "OQ-11")
T = (pathlib.Path(__file__).resolve().parents[1] / "docs" / "evidence" / "operator-acceptance.md").read_text(encoding="utf-8")

def test_template_has_the_steps_and_the_prohibitions():
    for needle in ("## Environment", "## Review of all 16 files", "## Benchmark at 300 DPI", "## Benchmark at 400 DPI", "## Small DataMatrix",
                   "## Overlay check", "## Tuning", "## Open owner decisions", "Do not record file names", "decoded values", "page images",
                   "on the Sample Set", "BD_RENDER_DPI"):
        assert needle in T, needle
```
- Step 2 (RED): `python -m pytest tests/test_operator_template.py -q` -> `FileNotFoundError`.
- Step 3 write `docs/evidence/operator-acceptance.md`: header "Operator acceptance (coordinates and counts only)" with the rule "Do not record file names, decoded values or page images; use document counts, the first 12 characters of content hashes, page counts and coordinates". Sections: Environment (data locations set per the Compliance ruling, non-synced encrypted folder, date, config hash); Review of all 16 files (pages reviewed N of 64; share confirmed unchanged, operator-added, corrected; SM-C3 re-check done Y/N); Benchmark at 300 DPI and Benchmark at 400 DPI (`BD_RENDER_DPI=300` then `400`; recall, precision, IoU min and mean, duplicates, p95 ms per page, peak memory, per-type counts, per-page-kind split; results labelled "on the Sample Set"); Small DataMatrix (located yes/no at each DPI, as coordinates or box count only; decision on `render_dpi`, link to DR-007); Overlay check (one known page: box sits on the code yes/no); Tuning (edge-mark and shape-rule settings changed, with before and after false detections per page); Open owner decisions (OQ-6 other-type rule, OQ-7 matching and IoU mode and duplicate threshold, OQ-8 confidence meaning, OQ-9 `unknown` type, whether the Windows memory ceiling is best-effort SQ-2).
- Step 4 (GREEN): passes. Filling in the template is the operator's step; the plan does not mark it complete.
- Step 5: checkpoint (`docs: operator acceptance template`).

### M8-T12 Deployment-gate checklist

**Required skills/MCPs:** provana-tdd (documentation check). No deployment is performed or prepared (CON-5).
**Files:** Create `docs/deployment-gate-checklist.md`, `tests/test_deployment_checklist.py`.
**AC:** The checklist names every item deferred by the PRD and architecture and every open spec question, each with an owner role, and states that none is done by this build. **Covers:** CON-5, OQ-4, OQ-5, AD-16, AD-18.

- Step 1 `tests/test_deployment_checklist.py`:
```python
import pathlib
import pytest

pytestmark = pytest.mark.req("CON-5", "AD-16", "AD-18")
T = (pathlib.Path(__file__).resolve().parents[1] / "docs" / "deployment-gate-checklist.md").read_text(encoding="utf-8")

def test_every_deferred_item_is_listed():
    for needle in ("OQ-4", "OQ-5", "SQ-1", "SQ-2", "SQ-3", "hosting plan", "telemetry sink", "Application Insights", "OCR adapter",
                   "authenticate", "host-level request body limit", "Security", "Legal", "Compliance", "not done by this build"):
        assert needle in T, needle
```
- Step 2 (RED): `python -m pytest tests/test_deployment_checklist.py -q` -> `FileNotFoundError`.
- Step 3 write `docs/deployment-gate-checklist.md`: a table `Item | Owner | Source | State` with rows: endpoint authentication scheme and replacing the default-deny `authenticate` hook (Security; OQ-4, AD-16); hosting plan and environments (Platform; architecture Deferred); telemetry sink and whether Application Insights may be used without capturing content (Security; AD-18); host-level request body limit confirmation from DR-012 (Platform); Linux in-host subprocess check from DR-013 (Platform); Sample-data residency and label commit rules (Compliance; OQ-5); licence rulings for ZXing-C++, OpenCV (bundled FFmpeg), pypdfium2 dependencies and the CON-1 wording (Legal; SQ-3); OCR adapter and its licence review (second build; OQ-6); CI platform and Linux target environment (owner; SQ-1); Windows memory ceiling policy (owner; SQ-2); UI proxy credential handling once auth exists (Security). Every `State` cell reads `not done by this build`. State at the top that approval of the plan or code does not authorise deployment.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs: deployment-gate checklist`).

### M8-T13 README

**Required skills/MCPs:** provana-tdd (documentation check).
**Files:** Create `README.md`, `tests/test_readme.py`.
**AC:** The README states what the project is, how to set up the environment from the hash-locked file, run the tests, run the function locally in development mode, run the UI and the benchmark, the data-handling rules, and links the spec, plan, PRD, architecture and runbooks; a test checks the required content. **Covers:** FR-11, CON-4, CON-5.

- Step 1 `tests/test_readme.py`:
```python
import pathlib
import pytest

pytestmark = pytest.mark.req("FR-11", "CON-4", "CON-5")
T = (pathlib.Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")

def test_readme_has_the_commands_and_rules():
    for needle in ("pip install --require-hashes -r requirements.lock", "python -m pytest", "func start", "python -m barcode_detector.adapters.ui_server",
                   "python -m barcode_detector.benchmark", "BD_DEV_ANONYMOUS", "Sample data", "never commit", "not authorised",
                   "docs/spec-barcode-detector/spec-barcode-detector.md", "docs/plan/plan-index.md", "docs/runbook-benchmark.md",
                   "docs/runbook-validation-ui.md", "docs/deployment-gate-checklist.md"):
        assert needle in T, needle
```
- Step 2 (RED): `python -m pytest tests/test_readme.py -q` -> `FileNotFoundError`.
- Step 3 write `README.md`: purpose (find barcodes in PDFs, tight coordinates, local validation UI, benchmark); status (first build; Azure deployment is not authorised); setup (`py -3.12 -m venv .venv`, activate, `pip install --require-hashes -r requirements.lock`); tests (`python -m pytest`, `python scripts/ci_checks.py`); run locally (copy `local.settings.sample.json`, set `BD_DEV_ANONYMOUS=1` and `BD_BIND_HOST=127.0.0.1`, `func start`); UI and benchmark commands; data rules (the Sample data folder holds consumer PII, never commit it, never print file names or decoded values, results are "on the Sample Set"); document map with the five required links.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`docs: README`).
