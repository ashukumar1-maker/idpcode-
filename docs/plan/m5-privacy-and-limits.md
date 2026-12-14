# M5 — Isolation, limits, privacy and offline proofs

**Part of:** `docs/plan/plan-index.md`. **Depends on:** M3 and M4. **Blocks:** M6 (the benchmark runs through the isolated runner), M8.

**Goal.** Make the detector safe to run on consumer-PII documents: page work in a spawned worker subprocess (hard kill, memory ceiling, no network, no crash dumps), a request deadline, a stateless proof, the privacy canary with fault injection, and the dependency policy. Nothing in this milestone changes what is detected.

**Exit criteria.** A hung, crashed or memory-hungry page becomes a page error and later pages still run; trailing pages become `not_processed` when the deadline passes; the F1 behaviours pass with sockets blocked; no decoded canary appears in stdout, stderr, logs, JUnit XML, `.pytest_cache` or error bodies even when exceptions contain it; no file is written by a request.

**Execution notes.**
- The worker is started with `multiprocessing.get_context("spawn")`. Tests inject fault behaviour through `entry` functions in `tests/support/faults.py` (no production backdoor, no environment switch). Production code calls `page_pipeline.process_page` through the module so tests can patch it in the child.
- Tests that spawn processes take several seconds each; they use tiny pages and 72 to 200 DPI.
- Linux-only and Windows-only checks use the markers from M1-T21 and appear once per platform; M8-T09 requires both platforms to run green.
- Fault entry functions must stay importable in the child (`tests` is on `sys.path` through `pythonpath`).

---

### M5-T01 Network guard

**Required skills/MCPs:** provana-tdd; [SEC]; [PII-NONE].
**Files:** Create `src/barcode_detector/core/netguard.py`, `tests/test_netguard.py`.
**AC:** After `block_network()`, `socket.create_connection`, `getaddrinfo`, `gethostbyname`, `socket.connect`, `connect_ex` and `sendto` raise an `OSError` subclass with a fixed message, while `socket.socketpair()` still works; `block_network(patch)` accepts a patch function so tests can undo it. **Covers:** FR-10, AD-12.

- Step 1 `tests/test_netguard.py`:
```python
import os, pathlib, subprocess, sys
import pytest

pytestmark = pytest.mark.req("FR-10", "AD-12")
SRC = str(pathlib.Path(__file__).resolve().parents[1] / "src")
CODE = """
import socket
from barcode_detector.core.netguard import NetworkBlocked, block_network
block_network()
calls = [lambda: socket.create_connection(("127.0.0.1", 9)), lambda: socket.getaddrinfo("example.invalid", 80),
         lambda: socket.gethostbyname("example.invalid"), lambda: socket.socket().connect(("127.0.0.1", 9)),
         lambda: socket.socket().connect_ex(("127.0.0.1", 9)), lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("127.0.0.1", 9))]
blocked = 0
for c in calls:
    try:
        c()
    except NetworkBlocked as e:
        assert "blocked" in str(e)
        blocked += 1
a, b = socket.socketpair(); a.close(); b.close()
print(blocked)
"""

def test_network_calls_are_blocked_but_socketpair_works():
    out = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, env={**os.environ, "PYTHONPATH": SRC})
    assert out.returncode == 0, out.stderr[-300:]
    assert out.stdout.strip() == "6"

def test_patch_function_is_used(monkeypatch):
    import socket
    from barcode_detector.core.netguard import NetworkBlocked, block_network
    block_network(monkeypatch.setattr)
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("127.0.0.1", 9))
```
- Step 2 (RED): `python -m pytest tests/test_netguard.py -q` -> `ModuleNotFoundError: ...netguard`.
- Step 3 `core/netguard.py`:
```python
"""Defence in depth for AD-12: the worker blocks network I/O even though the core never opens a connection."""
import socket


class NetworkBlocked(OSError):
    pass


def _deny(*args, **kwargs):
    raise NetworkBlocked("network access is blocked")


def block_network(patch=setattr) -> None:
    for name in ("create_connection", "getaddrinfo", "gethostbyname", "gethostbyname_ex"):
        patch(socket, name, _deny)
    for name in ("connect", "connect_ex", "sendto"):
        patch(socket.socket, name, _deny)
```
- Step 4 (GREEN): passes (the second test restores the patched attributes through `monkeypatch`).
- Step 5: checkpoint (`feat(core): network guard`).

### M5-T02 Worker loop over a pipe

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/worker.py`, `tests/test_worker_loop.py`.
**AC:** The worker answers `open` with the page count (or an error code), `page` with the `PageOutcome` (or an error code), and `close` by ending; exceptions map to stable codes and never carry text. **Covers:** AD-8, AD-10.

- Step 1 `tests/test_worker_loop.py`:
```python
import multiprocessing as mp, threading
import pytest
from barcode_detector.core.worker import worker_main
from support.pdfgen import PdfBuilder, not_a_pdf

pytestmark = pytest.mark.req("AD-8", "AD-10")

def _run(settings):
    parent, child = mp.Pipe()
    t = threading.Thread(target=worker_main, args=(child, settings), kwargs={"isolate": False}, daemon=True)
    t.start()
    return parent, t

def test_open_page_close(fast_settings):
    b = PdfBuilder(); b.add_page(width=100, height=100); b.add_page(width=100, height=100)
    parent, t = _run(fast_settings)
    parent.send(("open", b.build()))
    assert parent.recv() == ("opened", 2)
    parent.send(("page", 1))
    kind, outcome = parent.recv()
    assert kind == "page" and outcome.result.page == 2
    parent.send(("close",)); t.join(5)
    assert not t.is_alive()

def test_bad_input_and_bad_index_return_codes_only(fast_settings):
    parent, t = _run(fast_settings)
    parent.send(("open", not_a_pdf()))
    assert parent.recv() == ("error", "invalid_pdf")
    b = PdfBuilder(); b.add_page(width=100, height=100)
    parent.send(("open", b.build())); parent.recv()
    parent.send(("page", 99))
    assert parent.recv() == ("error", "page_failed")
    parent.send(("close",)); t.join(5)
```
- Step 2 (RED): `python -m pytest tests/test_worker_loop.py -q` -> `ModuleNotFoundError: ...worker`.
- Step 3 `core/worker.py`:
```python
"""Entry point of the page-processing subprocess (AD-8). One document per worker; native code runs only here."""
import os
import sys


def _loop(conn, settings) -> None:
    from barcode_detector.core import page_pipeline, render
    from barcode_detector.core.errors import DetectorError, ErrorCode
    doc = None
    try:
        while True:
            try:
                msg = conn.recv()
            except EOFError:
                return
            if msg[0] == "open":
                try:
                    doc = render.load_document(msg[1])
                    conn.send(("opened", len(doc)))
                except DetectorError as e:
                    conn.send(("error", e.code.value))
                except Exception:
                    conn.send(("error", ErrorCode.INVALID_PDF.value))
            elif msg[0] == "page":
                try:
                    conn.send(("page", page_pipeline.process_page(doc, msg[1], settings)))
                except DetectorError as e:
                    conn.send(("error", e.code.value))
                except MemoryError:
                    conn.send(("error", ErrorCode.PAGE_MEMORY_EXCEEDED.value))
                except Exception:
                    conn.send(("error", ErrorCode.PAGE_FAILED.value))
            elif msg[0] == "close":
                return
    finally:
        if doc is not None:
            doc.close()


def worker_main(conn, settings, *, isolate: bool = True) -> None:
    """`isolate=False` is the in-thread test mode: no environment pinning, no network guard, no hard exit."""
    if not isolate:
        _loop(conn, settings)
        return
    try:
        from barcode_detector.core import netguard, threads
        threads.pin_env()
        netguard.block_network()
        _loop(conn, settings)
    except BaseException:
        os._exit(70)               # never print exception text from the worker (AD-10)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): worker loop`).

### M5-T03 `SubprocessRunner` and the production default

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/runner.py`; Modify `src/barcode_detector/core/pipeline.py`, `src/barcode_detector/core/settings.py`; Create `tests/test_subprocess_runner.py`.
**AC:** `detect` through `SubprocessRunner` returns a result equal (except `request_id`) to the in-process result for a page with a QR and a MICR line; `Settings().isolation` is `"subprocess"` and `choose_factory` selects the runner from it. **Covers:** AD-8, AD-6.

- Step 1 `tests/test_subprocess_runner.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.pipeline import InProcessRunner, choose_factory, detect
from barcode_detector.core.runner import SubprocessRunner
from barcode_detector.core.settings import Settings
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("AD-8", "AD-6")

def _pdf():
    b = PdfBuilder(); p = b.add_page(width=240, height=240)
    draw_code(p, "qr", "SUB-1", (30, 30, 110, 110))
    p.add_text("0123456789012", 30, 160, size=12, font="MICRTest")
    p.add_text("Some ordinary statement text lives on this page for the length test.", 30, 200, size=8)
    b.add_page(width=100, height=100)
    return b.build()

def test_production_default_is_subprocess():
    assert Settings().isolation == "subprocess"
    assert choose_factory(Settings()) is SubprocessRunner
    assert choose_factory(dataclasses.replace(Settings(), isolation="inprocess")) is InProcessRunner

def test_subprocess_result_equals_in_process_result(fast_settings):
    s = dataclasses.replace(fast_settings, render_dpi=200)
    a = detect(_pdf(), s)
    b = detect(_pdf(), dataclasses.replace(s, isolation="subprocess"))
    assert dataclasses.replace(a, request_id="") == dataclasses.replace(b, request_id="")
    assert len(b.pages) == 2 and b.complete
```
- Step 2 (RED): `python -m pytest tests/test_subprocess_runner.py -q` -> `ModuleNotFoundError: ...runner`.
- Step 3 `core/runner.py`:
```python
import multiprocessing as mp

from barcode_detector.core.errors import DetectorError, ErrorCode
from barcode_detector.core.worker import worker_main


class SubprocessRunner:
    def __init__(self, pdf_bytes: bytes, settings, entry=None, ctx=None):
        self._bytes, self._s = pdf_bytes, settings
        self._entry = entry or worker_main
        self._ctx = ctx or mp.get_context("spawn")
        self._proc = self._conn = None
        self.page_count = 0

    def __enter__(self):
        self._start()
        self.page_count = self._open()
        return self

    def __exit__(self, *exc):
        self._stop()
        return False

    def _start(self):
        parent, child = self._ctx.Pipe()
        self._proc = self._ctx.Process(target=self._entry, args=(child, self._s), daemon=True)
        self._proc.start()
        child.close()
        self._conn = parent

    def _stop(self):
        if self._proc is None:
            return
        try:
            self._conn.send(("close",))
        except Exception:
            pass
        self._proc.join(2)
        if self._proc.is_alive():
            self._proc.kill()
            self._proc.join()
        self._conn.close()
        self._proc = None

    def _open(self) -> int:
        self._conn.send(("open", self._bytes))
        reply = self._conn.recv()
        if reply[0] == "error":
            raise DetectorError(ErrorCode(reply[1]))
        return reply[1]

    def page(self, index: int):
        self._conn.send(("page", index))
        reply = self._conn.recv()
        if reply[0] == "page":
            return reply[1]
        raise DetectorError(ErrorCode(reply[1]))
```
edit `core/pipeline.py`: import `SubprocessRunner`, add
```python
def choose_factory(settings):
    return SubprocessRunner if settings.isolation == "subprocess" else InProcessRunner
```
and use `factory = runner_factory or choose_factory(settings)`. Edit `Settings.isolation` default to `"subprocess"`.
- Step 4 (GREEN): passes. Then run the whole suite (`python -m pytest tests -q`): earlier tests use `fast_settings` (in-process), so nothing else changes.
- Step 5: checkpoint (`feat(core): subprocess runner and production default`).

### M5-T04 Isolation is applied inside the child, thread limits before import

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Modify `src/barcode_detector/core/worker.py`, `src/barcode_detector/core/runner.py`; Create `tests/support/faults.py`, `tests/test_worker_isolation.py`.
**AC:** A worker started through `spawn_worker` already sees `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and `MKL_NUM_THREADS` equal to `"1"` when its entry starts (before numpy and OpenCV are imported there), the parent's own environment is left unchanged, and socket connections in the child raise `NetworkBlocked` after `apply_isolation`. **Covers:** AD-6, AD-12, FR-10.

- Step 1 `tests/support/faults.py` (start of the module; later tasks add functions):
```python
import os
import time


def entry_report(conn, settings):
    """Report the environment as inherited, then apply the worker's isolation and report what changed."""
    before = {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")}
    from barcode_detector.core import worker
    worker.apply_isolation(settings)
    import socket
    from barcode_detector.core.netguard import NetworkBlocked
    try:
        socket.create_connection(("127.0.0.1", 9), timeout=1)
        blocked = False
    except NetworkBlocked:
        blocked = True
    except OSError:
        blocked = False
    conn.send({"before": before, "net_blocked": blocked})
```
`tests/test_worker_isolation.py`:
```python
import multiprocessing as mp, os
import pytest
from barcode_detector.core.runner import spawn_worker
from barcode_detector.core.settings import Settings
from support import faults

pytestmark = pytest.mark.req("AD-6", "AD-12", "FR-10")

def _report(entry=faults.entry_report):
    proc, conn = spawn_worker(mp.get_context("spawn"), entry, Settings())
    assert conn.poll(60)
    out = conn.recv()
    proc.join(5)
    return out

def test_child_sees_one_thread_before_imports_and_is_offline():
    before_parent = os.environ.get("OMP_NUM_THREADS")
    r = _report()
    assert r["before"] == {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
    assert r["net_blocked"] is True
    assert os.environ.get("OMP_NUM_THREADS") == before_parent             # the parent environment is restored
```
- Step 2 (RED): `python -m pytest tests/test_worker_isolation.py -q` -> `ImportError: cannot import name 'spawn_worker'`.
- Step 3 refactor `worker.py` (behaviour unchanged for T02/T03 tests):
```python
def apply_isolation(settings) -> None:
    from barcode_detector.core import netguard, threads
    threads.pin_env()
    netguard.block_network()
```
and in `worker_main` replace the three isolation lines with `apply_isolation(settings)`. In `runner.py` add (and make `SubprocessRunner._start` use it):
```python
import os

from barcode_detector.core.threads import THREAD_VARS


def spawn_worker(ctx, entry, settings):
    """Start a worker with the thread-limit variables already set in its inherited environment (numpy and OpenBLAS read
    them at import, which happens before any code of the worker runs). The parent environment is restored afterwards."""
    saved = {k: os.environ.get(k) for k in THREAD_VARS}
    for k in THREAD_VARS:
        os.environ[k] = "1"
    try:
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=entry, args=(child, settings), daemon=True)
        proc.start()
        child.close()
        return proc, parent
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
```
`_start` becomes `self._proc, self._conn = spawn_worker(self._ctx, self._entry, self._s)`.
- Step 4 (GREEN): passes; `python -m pytest tests/test_worker_loop.py tests/test_subprocess_runner.py -q` stays green.
- Step 5: checkpoint (`feat(core): pin worker threads before import, apply_isolation`).

### M5-T05 F1 behaviours pass with network blocked

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Create `tests/support/netfix.py`, `tests/test_offline.py`.
**AC:** With sockets blocked in the test process (and always in the worker), a multi-page success, a non-PDF, a corrupt PDF, an encrypted PDF and an over-limit page count each produce their documented result. **Covers:** FR-10, AD-12.

- Step 1 `tests/support/netfix.py`:
```python
import pytest
from barcode_detector.core.netguard import block_network


@pytest.fixture
def no_network(monkeypatch):
    block_network(monkeypatch.setattr)
```
`tests/test_offline.py`:
```python
import dataclasses
import pytest
from support.http import body, call
from support.netfix import no_network  # noqa: F401
from support.pdfgen import PdfBuilder, draw_code, not_a_pdf, password_protected, truncated

pytestmark = pytest.mark.req("FR-10", "AD-12")

def _settings(base):
    return dataclasses.replace(base, isolation="subprocess", render_dpi=150)

def test_f1_behaviours_without_network(no_network, fast_settings):
    s = _settings(fast_settings)
    b = PdfBuilder()
    draw_code(b.add_page(width=200, height=200), "qr", "OFF-1", (30, 30, 110, 110)); b.add_page(width=200, height=200)
    ok = call(b.build(), s)
    assert ok.status == 200 and body(ok)["page_count"] == 2
    good = PdfBuilder(); good.add_page(width=50, height=50)
    assert call(not_a_pdf(), s).status == 422
    assert call(truncated(good.build()), s).status == 422
    assert call(password_protected(), s).status == 422
    many = PdfBuilder()
    for _ in range(21):
        many.add_page(width=50, height=50)
    assert body(call(many.build(), s))["error"]["code"] == "page_limit_exceeded"
```
- Step 2 (RED): `python -m pytest tests/test_offline.py -q` -> `ImportError: cannot import name 'no_network'` (before the file exists) and, once present, any accidental network use shows as `NetworkBlocked`.
- Step 3: create `netfix.py` as above (nothing else is needed if no code path uses the network). If a path fails with `NetworkBlocked`, that is a defect to report and fix in the offending module, not to weaken.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: F1 behaviours with network blocked`).

### M5-T06 Per-page time budget: kill, respawn, continue

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Modify `src/barcode_detector/core/runner.py`, `src/barcode_detector/core/limits.py`, `tests/support/faults.py`; Create `tests/test_runner_timeout.py`.
**AC:** A page that exceeds `page_budget_s` is reported as `status=error` with `page_timeout`, the worker is killed within 2 s of the budget, and the next page is processed by a fresh worker. **Covers:** AD-8, FR-1 (F-10).

- Step 1 add to `tests/support/faults.py`:
```python
def _patched(conn, settings, fake):
    from barcode_detector.core import page_pipeline, worker
    real = page_pipeline.process_page
    page_pipeline.process_page = lambda doc, index, s, source=None, **kw: fake(real, doc, index, s)
    worker.worker_main(conn, settings)


def hang_on_page_1(conn, settings):
    _patched(conn, settings, lambda real, doc, i, s: time.sleep(600) if i == 1 else real(doc, i, s))
```
`tests/test_runner_timeout.py`:
```python
import dataclasses, time
import pytest
from barcode_detector.core.limits import Limits
from barcode_detector.core.models import PageStatus
from barcode_detector.core.pipeline import detect
from barcode_detector.core.runner import SubprocessRunner
from support import faults
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("AD-8", "FR-1")

def test_hung_page_is_reported_and_the_next_page_still_runs(fast_settings):
    s = dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=72, limits=Limits(page_budget_s=1.5))
    b = PdfBuilder()
    for _ in range(3):
        b.add_page(width=60, height=60)
    t0 = time.time()
    r = detect(b.build(), s, runner_factory=lambda pdf, st: SubprocessRunner(pdf, st, entry=faults.hang_on_page_1))
    assert [p.status for p in r.pages] == [PageStatus.OK, PageStatus.ERROR, PageStatus.OK]
    assert r.pages[1].error_code.value == "page_timeout" and r.complete is False
    assert time.time() - t0 < 60
```
- Step 2 (RED): `python -m pytest tests/test_runner_timeout.py -q` -> the call hangs for the entire sleep (set `--timeout` via a shell timeout of 90 s) or `recv` blocks; abort the run: this is the expected RED.
- Step 3 edit `runner.py`:
```python
class _Timeout(Exception):
    pass


    def _request(self, msg, timeout: float):
        self._conn.send(msg)
        if not self._conn.poll(timeout):
            raise _Timeout
        return self._conn.recv()

    def _kill(self):
        self._proc.kill()
        self._proc.join()
        self._conn.close()
        self._proc = None

    def _restart(self):
        self._kill()
        self._start()
        self._open()

    def page(self, index: int):
        try:
            reply = self._request(("page", index), self._s.limits.page_budget_s)
        except _Timeout:
            self._restart()
            raise DetectorError(ErrorCode.PAGE_TIMEOUT) from None
        if reply[0] == "page":
            return reply[1]
        raise DetectorError(ErrorCode(reply[1]))
```
(replace the old `page`; `_open` also uses `_request`, with the new `open_budget_s` limit below, because a worker's start-up imports take seconds and must not count against the page budget). Add `open_budget_s: float = 30.0` to `Limits` (not part of `hashable()`). For any non-timeout error reply `page` raises `DetectorError(ErrorCode(reply[1]))`; `detect` already maps non-page codes to `page_failed`.
- Step 4 (GREEN): passes in well under 60 s.
- Step 5: checkpoint (`feat(core): per-page time budget with worker kill`).

### M5-T07 A crashing page becomes a page error

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/runner.py`, `tests/support/faults.py`; Create `tests/test_runner_crash.py`.
**AC:** A worker that exits abruptly while processing a page yields `status=error` with `page_crashed`, no stderr traceback, and the following page is processed. **Covers:** AD-8 (F-11).

- Step 1 add to `faults.py`: `def crash_on_page_1(conn, settings): _patched(conn, settings, lambda real, doc, i, s: os._exit(23) if i == 1 else real(doc, i, s))`.
`tests/test_runner_crash.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.limits import Limits
from barcode_detector.core.models import PageStatus
from barcode_detector.core.pipeline import detect
from barcode_detector.core.runner import SubprocessRunner
from support import faults
from support.pdfgen import PdfBuilder

pytestmark = pytest.mark.req("AD-8")

def test_crashed_page_is_an_error_and_processing_continues(fast_settings, capfd):
    s = dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=72, limits=Limits(page_budget_s=20))
    b = PdfBuilder()
    for _ in range(3):
        b.add_page(width=60, height=60)
    r = detect(b.build(), s, runner_factory=lambda pdf, st: SubprocessRunner(pdf, st, entry=faults.crash_on_page_1))
    assert [p.status for p in r.pages] == [PageStatus.OK, PageStatus.ERROR, PageStatus.OK]
    assert r.pages[1].error_code.value == "page_crashed"
    assert "Traceback" not in capfd.readouterr().err
```
- Step 2 (RED): `python -m pytest tests/test_runner_crash.py -q` -> `EOFError` propagates from `recv` and `detect` maps it to `page_failed` (assertion on `page_crashed` fails).
- Step 3 edit `runner.page`: catch `(EOFError, OSError)` around `_request` and raise `DetectorError(ErrorCode.PAGE_CRASHED)` after `self._restart()` (guard `_restart` with `try/except Exception: self._broken = True`; while `_broken`, `page` raises `PAGE_CRASHED` without restarting).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): contain worker crashes`).

### M5-T08 Crash or hang while opening the PDF is a request-level 4xx

**Required skills/MCPs:** provana-tdd; [PII]. Assumption A-3 (owner to confirm).
**Files:** Modify `src/barcode_detector/core/runner.py`, `tests/support/faults.py`; Create `tests/test_runner_open_failure.py`.
**AC:** A worker that crashes or hangs while opening a PDF makes `detect` raise `invalid_pdf` (HTTP 422 through the handler), not a 5xx and not a page error. **Covers:** FR-1, AD-8 (F-6).

- Step 1 add to `faults.py`:
```python
def crash_on_open(conn, settings):
    from barcode_detector.core import render, worker
    render.load_document = lambda data: os._exit(24)
    worker.worker_main(conn, settings)


def hang_on_open(conn, settings):
    from barcode_detector.core import render, worker
    render.load_document = lambda data: time.sleep(600)
    worker.worker_main(conn, settings)
```
`tests/test_runner_open_failure.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.limits import Limits
from support import faults
from support.http import body, call
from support.pdfgen import PdfBuilder
from barcode_detector.core.runner import SubprocessRunner

pytestmark = pytest.mark.req("FR-1", "AD-8")

@pytest.mark.parametrize("entry", [faults.crash_on_open, faults.hang_on_open])
def test_open_failure_is_422_invalid_pdf(entry, fast_settings):
    s = dataclasses.replace(fast_settings, isolation="subprocess", limits=Limits(page_budget_s=2.0, open_budget_s=4.0))
    b = PdfBuilder(); b.add_page(width=60, height=60)
    r = call(b.build(), s, runner_factory=lambda pdf, st: SubprocessRunner(pdf, st, entry=entry))
    assert r.status == 422 and body(r)["error"]["code"] == "invalid_pdf"
```
- Step 2 (RED): `python -m pytest tests/test_runner_open_failure.py -q` -> `EOFError`/hang from `_open` (500 `internal_error` or a hang).
- Step 3 edit `runner._open`: use `_request(("open", bytes), open_budget_s)`; on `_Timeout`, `EOFError` or `OSError` call `self._kill()` and `raise DetectorError(ErrorCode.INVALID_PDF) from None`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): worker failure at open is invalid_pdf`).

### M5-T09 Memory ceiling on Linux

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Modify `src/barcode_detector/core/limits.py`, `src/barcode_detector/core/worker.py`, `tests/support/faults.py`; Create `tests/test_memory_ceiling_linux.py`.
**AC:** With `worker_memory_mb` set, an allocation above it inside a page yields `page_memory_exceeded` and a normal page still renders under the same ceiling. **Covers:** AD-8 (F-12).

- Step 1 add to `faults.py`: `def alloc_on_page_1(conn, settings): _patched(conn, settings, lambda real, doc, i, s: bytearray(3 * 1024**3) if i == 1 else real(doc, i, s))`.
`tests/test_memory_ceiling_linux.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.limits import Limits
from barcode_detector.core.models import PageStatus
from barcode_detector.core.pipeline import detect
from barcode_detector.core.runner import SubprocessRunner
from support import faults
from support.pdfgen import PdfBuilder

pytestmark = [pytest.mark.req("AD-8"), pytest.mark.linux_only]

def test_allocation_above_the_ceiling_is_contained(fast_settings):
    s = dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=72, limits=Limits(worker_memory_mb=1500, page_budget_s=30))
    b = PdfBuilder()
    for _ in range(3):
        b.add_page(width=60, height=60)
    r = detect(b.build(), s, runner_factory=lambda pdf, st: SubprocessRunner(pdf, st, entry=faults.alloc_on_page_1))
    assert [p.status for p in r.pages] == [PageStatus.OK, PageStatus.ERROR, PageStatus.OK]
    assert r.pages[1].error_code.value == "page_memory_exceeded"
```
- Step 2 (RED): `python -m pytest tests/test_memory_ceiling_linux.py -q` -> on Linux: `TypeError: Limits.__init__() got an unexpected keyword argument 'worker_memory_mb'`; on Windows the test is skipped (recorded; M8-T09 requires a Linux run).
- Step 3 add `worker_memory_mb: int = 4096` to `Limits` (not in `hashable()`), and to `worker.apply_isolation`:
```python
    if sys.platform.startswith("linux"):
        import resource
        limit = settings.limits.worker_memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
```
(`RLIMIT_AS` counts virtual address space; if a normal page fails to render under 1500 MB, raise the ceiling in this test and record the measured need in the checkpoint message and risk R-6.)
- Step 4 (GREEN): passes on Linux (WSL, container or CI agent; SQ-1).
- Step 5: checkpoint (`feat(core): worker memory ceiling on Linux`).

### M5-T10 Memory ceiling on Windows (development parity)

**Required skills/MCPs:** provana-tdd; [SEC].
**Files:** Modify `src/barcode_detector/core/worker.py`; Create `src/barcode_detector/core/winjob.py`, `tests/test_memory_ceiling_windows.py`.
**AC:** On Windows the worker is placed in a Job Object with a per-process memory limit; the same containment test as M5-T09 passes. If the owner decides the Windows ceiling is best-effort (SQ-2), this task is replaced by a documented waiver and the test is removed. **Covers:** AD-8 (F-12, F-25).

- Step 1 `tests/test_memory_ceiling_windows.py`: identical to `tests/test_memory_ceiling_linux.py` with `pytest.mark.windows_only` and the limit `worker_memory_mb=1500`.
- Step 2 (RED): `python -m pytest tests/test_memory_ceiling_windows.py -q` -> on Windows the 3 GiB allocation succeeds (pagefile-backed) so page 2 is `ok`: assertion failure.
- Step 3 `core/winjob.py`:
```python
"""Windows only: put the current process in a Job Object with a per-process memory limit (development parity for RLIMIT_AS)."""
import ctypes
from ctypes import wintypes

_JOBS = []                                   # keep the handle alive for the life of the worker


class _IO(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("a", "b", "c", "d", "e", "f")]


class _BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _EXT(ctypes.Structure):
    _fields_ = [("Basic", _BASIC), ("Io", _IO), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def limit_process_memory(limit_bytes: int) -> None:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)
    info = _EXT()
    info.Basic.LimitFlags = 0x100                              # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    info.ProcessMemoryLimit = limit_bytes
    if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):   # 9 = ExtendedLimitInformation
        raise OSError("SetInformationJobObject failed")
    if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        raise OSError("AssignProcessToJobObject failed")
    _JOBS.append(job)
```
and in `apply_isolation`: `elif sys.platform == "win32": from barcode_detector.core import winjob; winjob.limit_process_memory(settings.limits.worker_memory_mb * 1024 * 1024)`.
- Step 4 (GREEN): passes on Windows. If Job Objects are unavailable in the environment (nested job restrictions), report to the owner for the SQ-2 waiver decision rather than skipping silently.
- Step 5: checkpoint (`feat(core): worker memory ceiling on Windows`).

### M5-T11 Crash dumps disabled in the worker

**Required skills/MCPs:** provana-tdd; [PII] (a dump could contain document bytes).
**Files:** Modify `src/barcode_detector/core/worker.py`, `tests/support/faults.py`, `tests/test_worker_isolation.py`.
**AC:** In a real spawned worker, Linux core files are limited to 0 bytes; on Windows the process error mode includes `SEM_NOGPFAULTERRORBOX`. **Covers:** AD-9.

- Step 1 extend `entry_report` in `faults.py` to add `"core_limit": resource.getrlimit(resource.RLIMIT_CORE)` on Linux and `"error_mode": ctypes.windll.kernel32.SetErrorMode(0)` on Windows (restore it by calling `SetErrorMode(prev)`); add to `tests/test_worker_isolation.py`:
```python
import sys

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")
def test_core_dumps_are_disabled_on_linux():
    assert _report()["core_limit"] == (0, 0)

@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_windows_error_reporting_dialog_and_dump_are_suppressed():
    assert _report()["error_mode"] & 0x0002            # SEM_NOGPFAULTERRORBOX
```
- Step 2 (RED): `python -m pytest tests/test_worker_isolation.py -q` -> assertion failure (`(−1, −1)` or mode `0`).
- Step 3 add to `apply_isolation`:
```python
    if sys.platform.startswith("linux"):
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    elif sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)       # FAILCRITICALERRORS | NOGPFAULTERRORBOX | NOOPENFILEERRORBOX
```
Record in the checkpoint that Windows Error Reporting registry settings and the pagefile are outside the application's control (accepted risk for Compliance, AD-9).
- Step 4 (GREEN): the platform-appropriate test passes.
- Step 5: checkpoint (`feat(core): disable crash dumps in the worker`).

### M5-T12 Request deadline between pages

**Required skills/MCPs:** provana-tdd.
**Files:** Create `src/barcode_detector/core/deadline.py`, `tests/support/stubs.py`; Modify `src/barcode_detector/core/pipeline.py`, `src/barcode_detector/adapters/azure/handler.py`; Create `tests/test_deadline_pages.py`.
**AC:** With an injected clock, pages after the deadline are `not_processed`, `complete` is false and the HTTP status stays 200; `Deadline.never()` processes every page. **Covers:** AD-8, OQ-13 (F-13).

- Step 1 `tests/support/stubs.py`:
```python
from barcode_detector.core.models import OtherLines, PageResult, PageStatus
from barcode_detector.core.page_pipeline import PageOutcome


class ManualClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class OkRunner:
    """Runner stub: every page is ok; each page advances the manual clock by `step` seconds."""
    def __init__(self, n, clock=None, step=0.0):
        self.page_count, self.clock, self.step = n, clock, step

    def __call__(self, pdf, settings):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def page(self, i, deadline=None):
        if self.clock is not None:
            self.clock.t += self.step
        return PageOutcome(PageResult(page=i + 1, status=PageStatus.OK, width_pt=1.0, height_pt=1.0, width_px=1, height_px=1,
                                      other_lines=OtherLines.CHECKED))
```
`tests/test_deadline_pages.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.deadline import Deadline
from barcode_detector.core.models import PageStatus
from barcode_detector.core.pipeline import detect
from support.contract import assert_valid
from support.http import body, call
from support.pdfgen import PdfBuilder
from support.stubs import ManualClock, OkRunner

pytestmark = pytest.mark.req("AD-8")

def test_trailing_pages_are_not_processed(fast_settings):
    clock = ManualClock()
    r = detect(b"x", fast_settings, runner_factory=OkRunner(4, clock, step=100.0), deadline=Deadline(250.0, clock=clock))
    assert [p.status for p in r.pages] == [PageStatus.OK, PageStatus.OK, PageStatus.OK, PageStatus.NOT_PROCESSED]
    assert r.complete is False

def test_never_processes_everything(fast_settings):
    r = detect(b"x", fast_settings, runner_factory=OkRunner(3), deadline=Deadline.never())
    assert r.complete and len(r.pages) == 3

def test_http_stays_200_with_complete_false(fast_settings):
    b = PdfBuilder()
    for _ in range(3):
        b.add_page(width=60, height=60)
    res = call(b.build(), dataclasses.replace(fast_settings, render_dpi=72), deadline=Deadline(0.0))
    doc = body(res)
    assert res.status == 200 and doc["complete"] is False and doc["pages"][-1]["status"] == "not_processed"
    assert_valid(doc)
```
- Step 2 (RED): `python -m pytest tests/test_deadline_pages.py -q` -> `ModuleNotFoundError: ...deadline`.
- Step 3 `core/deadline.py`:
```python
import time


class DeadlineExceeded(Exception):
    pass


class Deadline:
    def __init__(self, seconds, clock=time.monotonic):
        self._clock = clock
        self._end = None if seconds is None else clock() + seconds

    @classmethod
    def never(cls) -> "Deadline":
        return cls(None)

    def remaining(self) -> float:
        return float("inf") if self._end is None else self._end - self._clock()

    def expired(self) -> bool:
        return self.remaining() <= 0
```
edit `detect(..., deadline=None)`: `deadline = deadline or Deadline(settings.limits.request_deadline_s)`; inside the loop before each page: `if deadline.expired(): pages.append(PageResult(page=i + 1, status=PageStatus.NOT_PROCESSED)); continue`. In `handle_detect` add the keyword `deadline=None` and pass it to `detect`.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): request deadline between pages`).

### M5-T13 Request deadline between passes and while a worker runs

**Required skills/MCPs:** provana-tdd.
**Files:** Modify `src/barcode_detector/core/page_pipeline.py`, `src/barcode_detector/core/pipeline.py`, `src/barcode_detector/core/runner.py`, `src/barcode_detector/core/worker.py`, `tests/test_detect.py`; Create `tests/test_deadline_passes.py`.
**AC:** `process_page` raises `DeadlineExceeded` when the deadline expires between passes; `detect` maps it to a `not_processed` page and marks later pages `not_processed`; the subprocess runner bounds its wait by the remaining request time and maps that timeout to `not_processed`, not `page_timeout`. **Covers:** AD-8 (F-13).

- Step 1 `tests/test_deadline_passes.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.deadline import Deadline, DeadlineExceeded
from barcode_detector.core.models import PageStatus
from barcode_detector.core.page_pipeline import process_page
from barcode_detector.core.pipeline import detect
from barcode_detector.core.render import open_document
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("AD-8")

class Counting:
    """expires after N reads of the clock"""
    def __init__(self, n):
        self.n, self.reads = n, 0
    def __call__(self):
        self.reads += 1
        return 0.0 if self.reads <= self.n else 1e9

def _pdf(n=2):
    b = PdfBuilder()
    for _ in range(n):
        draw_code(b.add_page(width=200, height=200), "qr", "DL-1", (30, 30, 110, 110))
    return b.build()

def test_expiry_between_passes_raises(fast_settings):
    dl = Deadline(1.0, clock=Counting(3))               # created (read 1), pass-1 check (read 2), pass-2 check (read 3), pass-3 check expires
    with open_document(_pdf()) as doc:
        with pytest.raises(DeadlineExceeded):
            process_page(doc, 0, dataclasses.replace(fast_settings, render_dpi=150), deadline=dl)

def test_detect_marks_the_interrupted_and_later_pages_not_processed(fast_settings):
    s = dataclasses.replace(fast_settings, render_dpi=150)
    r = detect(_pdf(3), s, deadline=Deadline(1.0, clock=Counting(3)))
    assert [p.status for p in r.pages] == [PageStatus.NOT_PROCESSED] * 3 and not r.complete

def test_subprocess_wait_is_bounded_by_the_request_deadline(fast_settings):
    from barcode_detector.core.limits import Limits
    from barcode_detector.core.runner import SubprocessRunner
    from support import faults
    s = dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=72, limits=Limits(page_budget_s=60.0))
    r = detect(_pdf(3), s, deadline=Deadline(12.0), runner_factory=lambda pdf, st: SubprocessRunner(pdf, st, entry=faults.hang_on_page_1))
    assert [p.status for p in r.pages] == [PageStatus.OK, PageStatus.NOT_PROCESSED, PageStatus.NOT_PROCESSED]    # not page_timeout
```
Also change the `Stub.page` in `tests/test_detect.py` to `def page(self, i, deadline=None)`.
- Step 2 (RED): `python -m pytest tests/test_deadline_passes.py -q` -> `TypeError: process_page() got an unexpected keyword argument 'deadline'`.
- Step 3 edits: `process_page(doc, index, settings, source=None, deadline=None)` calls `_check(deadline)` (`if deadline is not None and deadline.expired(): raise DeadlineExceeded`) before pass 1, before pass 2, before pass 3. `InProcessRunner.page(index, deadline=None)` forwards it. `detect` calls `run.page(i, deadline)` and handles `except DeadlineExceeded:` by appending `NOT_PROCESSED` for this page and every remaining page, then breaking. `SubprocessRunner.page(index, deadline=None)` sends `("page", index, remaining_seconds_or_None)`, waits `min(page_budget_s, remaining)`, and on timeout raises `DeadlineExceeded` if `deadline.remaining() <= 0.05` else `PAGE_TIMEOUT` (after restart); the worker builds `Deadline(remaining)` and passes it to `process_page`, replying `("expired",)` on `DeadlineExceeded`, which the runner re-raises as `DeadlineExceeded`.
- Step 4 (GREEN): passes; `tests/test_detect.py`, `tests/test_runner_timeout.py` stay green.
- Step 5: checkpoint (`feat(core): deadline between passes and workers`).

### M5-T14 Content-free telemetry: per-page and per-request records, peak memory

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `src/barcode_detector/core/metrics.py`; Modify `src/barcode_detector/core/telemetry.py`, `src/barcode_detector/core/page_pipeline.py`, `src/barcode_detector/core/pipeline.py`, `tests/test_telemetry.py`; Create `tests/test_telemetry_flow.py`.
**AC:** `detect` emits one `PageRecord` per page (status, duration, peak memory, detection, clamp and capped counts) and one `RequestRecord`, calls `on_page_record` for each, and the emitted lines contain no content. **Covers:** FR-9, AD-18, SM-C1, SM-C2 (F-9).

- Step 1 `tests/test_telemetry_flow.py`:
```python
import dataclasses, json, logging
import pytest
from barcode_detector.core.metrics import peak_rss_mb
from barcode_detector.core.pipeline import detect
from support.pdfgen import PdfBuilder, draw_code

pytestmark = pytest.mark.req("FR-9", "AD-18")

def test_peak_memory_is_positive():
    assert isinstance(peak_rss_mb(), int) and peak_rss_mb() > 0

def test_records_per_page_and_request(fast_settings, caplog):
    caplog.set_level(logging.INFO, logger="barcode_detector.telemetry")
    b = PdfBuilder(); draw_code(b.add_page(width=200, height=200), "qr", "TEL-CANARY-1", (30, 30, 110, 110)); b.add_page(width=200, height=200)
    seen = []
    r = detect(b.build(), dataclasses.replace(fast_settings, render_dpi=150), on_page_record=seen.append)
    events = [json.loads(m) for m in (rec.getMessage() for rec in caplog.records if rec.name == "barcode_detector.telemetry")]
    pages = [e for e in events if e["event"] == "PageRecord"]
    assert [e["page"] for e in pages] == [1, 2] and sum(e["event"] == "RequestRecord" for e in events) == 1
    assert pages[0]["detections"] >= 1 and pages[0]["peak_mem_mb"] > 0 and pages[0]["duration_ms"] >= 0 and "capped" in pages[0]
    assert len(seen) == 2 and "TEL-CANARY" not in caplog.text
```
In `tests/test_telemetry.py` add `capped=0` to the `PageRecord(...)` call.
- Step 2 (RED): `python -m pytest tests/test_telemetry_flow.py -q` -> `ModuleNotFoundError: ...metrics`.
- Step 3 `core/metrics.py`:
```python
import sys


def peak_rss_mb() -> int:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        pmc = PMC()
        pmc.cb = ctypes.sizeof(pmc)
        psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return int(pmc.PeakWorkingSetSize / 2**20)
    import resource
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)          # Linux reports KiB
```
Add `capped: int` to `PageRecord`; add `duration_ms: int = 0` and `peak_mem_mb: int = 0` to `PageOutcome`, set in `process_page` (`time.perf_counter()` around the body; `peak_rss_mb()`); in `detect` build a `PageRecord` from each outcome (zeros for error/not-processed pages), call `emit`, call `on_page_record(record)` if given, and emit a `RequestRecord` (`duration_ms`, `complete`) after the loop; add the `on_page_record=None` keyword.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): per-page and per-request telemetry`).

### M5-T15 Stateless: nothing is written by a request

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/test_stateless.py`.
**AC:** With the working directory and every temp-directory variable pointing at fresh empty directories, a successful request and a corrupt-PDF request (both through the subprocess runner) leave both directories empty. **Covers:** FR-12, AD-9.

- Step 1 `tests/test_stateless.py`:
```python
import dataclasses, os, tempfile
import pytest
from support.http import call
from support.pdfgen import PdfBuilder, draw_code, truncated

pytestmark = pytest.mark.req("FR-12", "AD-9")

def _listing(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if "__pycache__" not in p.parts)

def test_requests_leave_no_files(tmp_path, monkeypatch, fast_settings):
    work, tmp = tmp_path / "cwd", tmp_path / "tmp"
    work.mkdir(); tmp.mkdir()
    monkeypatch.chdir(work)
    for var in ("TMP", "TEMP", "TMPDIR"):
        monkeypatch.setenv(var, str(tmp))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp))
    s = dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=150)
    b = PdfBuilder(); draw_code(b.add_page(width=200, height=200), "qr", "STATE-1", (30, 30, 110, 110))
    pdf = b.build()
    assert call(pdf, s).status == 200
    assert call(truncated(pdf), s).status == 422
    assert _listing(work) == [] and _listing(tmp) == []
```
- Step 2 (RED): `python -m pytest tests/test_stateless.py -q`. This is a characterisation test of AD-9: it is expected to pass at once if no code writes to disk; if a listing is not empty the listing names the offending file: fix the writer (convention C-7).
- Step 3: only if a write is found.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: stateless processing`).

### M5-T16 Guard: no disk writes or temp files in the core

**Required skills/MCPs:** provana-tdd.
**Files:** Create `tests/test_no_disk_in_core.py`.
**AC:** An AST scan fails when `src/barcode_detector/core` imports `tempfile` or `shutil` or calls `open`, `Path.write_text`, `Path.write_bytes`, `mkstemp`, `touch` or the `os` file-mutation functions. **Covers:** AD-9, FR-12.

- Step 1 `tests/test_no_disk_in_core.py`:
```python
import pathlib, re
import pytest
from support.astscan import find_calls, find_imports

pytestmark = pytest.mark.req("AD-9", "FR-12")
CORE = pathlib.Path(__file__).resolve().parents[1] / "src" / "barcode_detector" / "core"
BANNED_CALL = re.compile(r"(^open$|^os\.(replace|remove|rename|makedirs|mkdir|unlink)$|\.(write_text|write_bytes|mkstemp|touch)$|^shutil\.)")

def test_scanner_detects_planted_writes(tmp_path):
    (tmp_path / "a.py").write_text("import tempfile\nopen('x', 'w')\nPath('p').write_text('t')\n")
    assert find_calls(tmp_path, BANNED_CALL.search) and any(m.startswith(("tempfile", "shutil")) for _, _, m in find_imports(tmp_path))

def test_core_never_writes_to_disk():
    assert find_calls(CORE, BANNED_CALL.search) == []
    assert [i for i in find_imports(CORE) if i[2].split(".")[0] in ("tempfile", "shutil")] == []
```
- Step 2 (RED): `python -m pytest tests/test_no_disk_in_core.py -q`. A guard task: the planted-violation test proves the scanner; the real-tree test passes at once if the core is clean (convention C-7).
- Step 3: tighten the pattern only if needed.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: forbid disk writes in core`).

### M5-T17 Canary fixture and the success path

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/support/canary.py`, `tests/test_canary_success.py`.
**AC:** For a PDF whose QR code decodes to a per-run canary, the response body contains the canary (positive control) while stdout, stderr (including the worker's), the logging records and telemetry contain no occurrence. **Covers:** FR-6, FR-9, SM-5, AD-10.

- Step 1 `tests/support/canary.py`:
```python
import secrets

from support.pdfgen import PdfBuilder, draw_code


def new_canary() -> str:
    return "CANARY-" + secrets.token_hex(6).upper()


def canary_pdf(text: str, pages: int = 2) -> bytes:
    b = PdfBuilder()
    for i in range(pages):
        p = b.add_page(width=200, height=200)
        draw_code(p, "qr", text, (30, 30, 110, 110))
    return b.build()
```
`tests/test_canary_success.py`:
```python
import dataclasses, logging
import pytest
from support.canary import canary_pdf, new_canary
from support.http import call

pytestmark = pytest.mark.req("FR-6", "FR-9", "AD-10")

def test_canary_is_in_the_body_and_nowhere_else(fast_settings, caplog, capfd):
    canary = new_canary()
    caplog.set_level(logging.DEBUG)
    r = call(canary_pdf(canary), dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=150))
    assert r.status == 200 and canary.encode() in r.body                         # positive control: the value really was decoded
    out = capfd.readouterr()
    assert canary not in out.out and canary not in out.err
    assert canary not in caplog.text and all(canary not in str(rec.args) for rec in caplog.records)
```
- Step 2 (RED): `python -m pytest tests/test_canary_success.py -q` -> `ModuleNotFoundError: support.canary`.
- Step 3: create `canary.py` as above.
- Step 4 (GREEN): passes. A positive-control failure (`canary not in body`) means the fixture does not decode; fix the fixture, never skip.
- Step 5: checkpoint (`test: canary success path`).

### M5-T18 Canary fault injection, in-process

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/test_canary_faults.py`.
**AC:** When a pass raises an exception whose text contains the canary, the response is 200 with a `page_failed` page (or 500 `internal_error` for request-level faults), and the canary appears in no body, log record, stdout or stderr. **Covers:** FR-9, AD-10 (F-14, F-15).

- Step 1 `tests/test_canary_faults.py`:
```python
import dataclasses, logging
import pytest
from barcode_detector.core.passes import pass1
from support.canary import canary_pdf, new_canary
from support.http import body, call

pytestmark = pytest.mark.req("FR-9", "AD-10")

def test_exception_text_with_the_canary_is_never_emitted(fast_settings, monkeypatch, caplog, capfd):
    canary = new_canary()
    def boom(*a, **k):
        raise RuntimeError(f"decode failed for {canary}")
    monkeypatch.setattr(pass1, "run", boom)
    caplog.set_level(logging.DEBUG)
    r = call(canary_pdf(canary, pages=1), dataclasses.replace(fast_settings, render_dpi=150))
    doc = body(r)
    assert r.status == 200 and doc["pages"][0]["error"]["code"] == "page_failed"
    out = capfd.readouterr()
    assert canary not in r.body.decode() and canary not in caplog.text and canary not in out.out + out.err

def test_request_level_fault_is_content_free(fast_settings, caplog, capfd):
    canary = new_canary()
    class Boom:
        def __call__(self, pdf, settings):
            raise ValueError(canary)
    r = call(canary_pdf(canary, pages=1), fast_settings, runner_factory=Boom())
    out = capfd.readouterr()
    assert r.status == 500 and canary not in r.body.decode() and canary not in caplog.text + out.out + out.err
```
- Step 2 (RED): `python -m pytest tests/test_canary_faults.py -q`. These pass at once if M3-T12 and M4-T13 are correct (they are the production catch-alls); this task is the regression proof for AD-10 and its failure would identify a leak (convention C-7).
- Step 3: fix any leak found (never weaken the assertion).
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: canary fault injection`).

### M5-T19 Canary fault injection inside the worker

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Modify `tests/support/faults.py`; Create `tests/test_canary_worker.py`.
**AC:** Exceptions containing the canary raised inside the worker (in a page, at worker start-up) never reach stdout or stderr; a start-up fault is reported as 422 `invalid_pdf`. **Covers:** FR-9, AD-10 (F-15).

- Step 1 add to `faults.py`:
```python
def leak_in_page(conn, settings):
    def fake(real, doc, i, s):
        raise RuntimeError("worker page fault " + os.environ["CANARY_FOR_TEST"])
    _patched(conn, settings, fake)


def leak_at_startup(conn, settings):
    raise RuntimeError("worker startup fault " + os.environ["CANARY_FOR_TEST"])
```
`tests/test_canary_worker.py`:
```python
import dataclasses
import pytest
from barcode_detector.core.limits import Limits
from barcode_detector.core.runner import SubprocessRunner
from support import faults
from support.canary import canary_pdf, new_canary
from support.http import body, call

pytestmark = pytest.mark.req("FR-9", "AD-10")

def _go(entry, fast_settings, monkeypatch, capfd):
    canary = new_canary()
    monkeypatch.setenv("CANARY_FOR_TEST", canary)
    s = dataclasses.replace(fast_settings, isolation="subprocess", render_dpi=100, limits=Limits(page_budget_s=15))
    r = call(canary_pdf(canary, pages=1), s, runner_factory=lambda pdf, st: SubprocessRunner(pdf, st, entry=entry))
    out = capfd.readouterr()
    assert canary not in r.body.decode() and canary not in out.out + out.err
    return r

def test_fault_in_a_page(fast_settings, monkeypatch, capfd):
    r = _go(faults.leak_in_page, fast_settings, monkeypatch, capfd)
    assert r.status == 200 and body(r)["pages"][0]["error"]["code"] == "page_failed"

def test_fault_at_startup(fast_settings, monkeypatch, capfd):
    r = _go(faults.leak_at_startup, fast_settings, monkeypatch, capfd)
    assert r.status == 422 and body(r)["error"]["code"] == "invalid_pdf"
```
- Step 2 (RED): `python -m pytest tests/test_canary_worker.py -q` -> the start-up fault test fails: the child prints a traceback containing the canary to stderr (the entry raises outside `worker_main`'s catch-all).
- Step 3: `leak_at_startup` is a test-only entry that bypasses `worker_main`; to make the production guarantee real, wrap every entry the runner launches: in `runner._start` use `target=_guarded, args=(self._entry, child, self._s)` with
```python
def _guarded(entry, conn, settings):
    try:
        entry(conn, settings)
    except BaseException:
        import os
        os._exit(70)               # no traceback text from the child, ever (AD-10)
```
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`feat(core): guard every worker entry`).

### M5-T20 Canary: JUnit XML, `.pytest_cache`, captured output

**Required skills/MCPs:** provana-tdd; [PII].
**Files:** Create `tests/canary_inner.py` (not collected by the normal run), `tests/test_canary_artifacts.py`.
**AC:** A nested pytest session that processes a canary PDF with fault injection, shows locals (`-l`) and fails on purpose produces JUnit XML, a cache directory, a base temp tree and captured output that contain no occurrence of the canary, while a positive-control test in the same session proves the canary was decoded. **Covers:** FR-9, SM-5, AD-10.

- Step 1 `tests/canary_inner.py`:
```python
"""Run only by tests/test_canary_artifacts.py. Deliberately holds the canary in no local variable."""
import dataclasses, os
from barcode_detector.core.passes import pass1
from support.canary import canary_pdf
from support.http import call


def _settings(fast_settings):
    return dataclasses.replace(fast_settings, render_dpi=150)


def test_positive_control(fast_settings):
    r = call(canary_pdf(os.environ["CANARY_FOR_TEST"], pages=1), _settings(fast_settings))
    assert os.environ["CANARY_FOR_TEST"].encode() in r.body


def test_deliberate_failure_with_a_fault(fast_settings, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("fault " + os.environ["CANARY_FOR_TEST"])
    monkeypatch.setattr(pass1, "run", boom)
    result = call(canary_pdf(os.environ["CANARY_FOR_TEST"], pages=1), _settings(fast_settings))
    assert result.status == 999, "deliberate failure"
```
`tests/test_canary_artifacts.py`:
```python
import os, pathlib, subprocess, sys
import pytest
from support.canary import new_canary

pytestmark = pytest.mark.req("FR-9", "SM-5", "AD-10")
ROOT = pathlib.Path(__file__).resolve().parents[1]

def test_no_canary_in_any_test_artifact(tmp_path):
    canary = new_canary()
    junit, cache, base = tmp_path / "junit.xml", tmp_path / "cache", tmp_path / "base"
    done = subprocess.run([sys.executable, "-m", "pytest", "tests/canary_inner.py", "-l", "-rA", "--tb=long", f"--junitxml={junit}",
                           "-o", f"cache_dir={cache}", f"--basetemp={base}"],
                          cwd=ROOT, capture_output=True, text=True,
                          env={**{k: v for k, v in os.environ.items() if k != "BD_EVIDENCE_OUT"}, "CANARY_FOR_TEST": canary})
    assert junit.exists() and 'failures="1"' in junit.read_text(encoding="utf-8")          # 1 deliberate failure, positive control passed
    blobs = [done.stdout, done.stderr, junit.read_text(encoding="utf-8")]
    for root in (cache, base):
        blobs += [p.read_bytes().decode("utf-8", "ignore") for p in root.rglob("*") if p.is_file()]
    assert all(canary not in b for b in blobs)
```
- Step 2 (RED): `python -m pytest tests/test_canary_artifacts.py -q` -> `AssertionError` on the junit check (the inner file is missing or the session errors).
- Step 3: create the inner file; fix any leak the test reveals (for example a test helper that puts decoded text in an assertion message) in the production code or the helper.
- Step 4 (GREEN): passes in under 60 s; the positive control proves the decode happened.
- Step 5: checkpoint (`test: canary across test artifacts`).

### M5-T21 Dependency policy test

**Required skills/MCPs:** provana-tdd; Legal rulings are not made here (SQ-3).
**Files:** Create `tests/dependency_allowlist.txt`, `tests/test_dependency_policy.py`.
**AC:** Every package in `requirements.lock` appears in the allow-list with a licence entry; none is on the denylist (PyMuPDF, Dynamsoft, any `*-sdk` network client); network-capable libraries are imported only in `core/netguard.py` and `adapters/ui_server`. **Covers:** CON-1, CON-3, FR-10, AD-12, AD-15.

- Step 1 `tests/test_dependency_policy.py`:
```python
import pathlib, re
import pytest
from support.astscan import find_imports

pytestmark = pytest.mark.req("CON-1", "CON-3", "FR-10", "AD-12", "AD-15")
ROOT = pathlib.Path(__file__).resolve().parents[1]
DENY = re.compile(r"^(pymupdf|fitz|dynamsoft.*|barcode-qr-code-sdk|pylibdmtx)$")
NET = ("socket", "requests", "httpx", "aiohttp", "urllib.request", "http.client", "http.server", "socketserver", "ssl")
NET_ALLOWED_PREFIX = ("core/netguard.py", "adapters/ui_server/")

def _lock_names():
    text = (ROOT / "requirements.lock").read_text(encoding="utf-8").replace("\\\n", " ")
    return {l.split("==")[0].strip().lower().replace("_", "-") for l in text.splitlines() if "==" in l and not l.lstrip().startswith("#")}

def _allow():
    rows = [l.split("|") for l in (ROOT / "tests" / "dependency_allowlist.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    return {r[0].strip().lower(): r[1].strip() for r in rows}

def test_every_locked_package_is_allow_listed_with_a_licence():
    allow = _allow()
    assert _lock_names() <= set(allow), sorted(_lock_names() - set(allow))
    assert all(allow[n] for n in _lock_names())

def test_nothing_denied_is_locked():
    assert not [n for n in _lock_names() if DENY.match(n)]

def _is_net(mod: str) -> bool:
    return any(mod == n or mod.startswith(n + ".") for n in NET)

def test_network_libraries_are_confined():
    src = ROOT / "src" / "barcode_detector"
    assert [(f, m) for f, _, m in find_imports(src) if _is_net(m) and not f.startswith(NET_ALLOWED_PREFIX)] == []
```
- Step 2 (RED): `python -m pytest tests/test_dependency_policy.py -q` -> `FileNotFoundError: dependency_allowlist.txt`.
- Step 3: create `tests/dependency_allowlist.txt` with one line per package in `requirements.lock`: `name | licence as recorded in docs/decisions/DR-003-licences.md | note`. Copy only recorded facts; unknown licences are written `UNVERIFIED (Legal)`, which still counts as an entry but is listed in the plan risks. Legal's rulings (SQ-3) are not decided here.
- Step 4 (GREEN): passes.
- Step 5: checkpoint (`test: dependency policy`).
