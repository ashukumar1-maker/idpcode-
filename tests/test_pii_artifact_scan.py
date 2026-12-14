import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import pii_canary as c

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "pii_artifact_scan.py"


@pytest.fixture
def tmp_path():
    """Overrides pytest's tmp_path: these tests plant canary values, so the directory is removed immediately and
    never stays in the pytest temp base that the post-run artifact scan reads."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


def _run(*paths):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, paths)], capture_output=True, text=True, timeout=120)


def test_scan_reports_a_planted_canary_and_exits_1(tmp_path):
    (tmp_path / "a.log").write_text("line " + c.VALUES["account_number"] + " end", encoding="utf-8")
    (tmp_path / "b.txt").write_bytes(("x " + c.simple_mask(c.VALUES["payment_card"])).encode("utf-16-le"))
    (tmp_path / "clean.txt").write_text("nothing to see", encoding="utf-8")
    done = _run(tmp_path)
    assert done.returncode == 1
    assert "a.log" in done.stdout and "b.txt" in done.stdout and "clean.txt" not in done.stdout.split("LEAK")[-1]


def test_scan_exits_0_on_a_clean_directory(tmp_path):
    (tmp_path / "ok.txt").write_text("all clear", encoding="utf-8")
    done = _run(tmp_path)
    assert done.returncode == 0 and "leaks: 0" in done.stdout


def test_scan_output_contains_counts_and_paths_only_never_the_value(tmp_path):
    (tmp_path / "a.log").write_text(" ".join(c.VALUES.values()), encoding="utf-8")
    done = _run(tmp_path)
    assert done.returncode == 1
    assert not c.leaks(done.stdout + done.stderr, c.renderings())


def test_scan_skips_nothing_silently(tmp_path):
    (tmp_path / "ok.txt").write_text("fine", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "deep.txt").write_text("fine too", encoding="utf-8")
    done = _run(tmp_path, tmp_path / "missing-path")
    assert "files scanned: 2" in done.stdout and "skipped: 1" in done.stdout
    assert done.returncode == 0
