r"""Scan files for the PII canary renderings (raw, separator-free, masked; UTF-8 and UTF-16LE).

    .venv\Scripts\python.exe scripts\pii_artifact_scan.py <file-or-directory> [...]

Output is counts and paths only, never a value. Exit 0 = no leak, 1 = at least one leak. Nothing is skipped silently:
unreadable or missing paths are counted and reported. Dev tool: not shipped (.funcignore).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import pii_canary  # noqa: E402

MAX_BYTES = 200 * 1024 * 1024


def _files(paths):
    for p in paths:
        p = Path(p)
        if p.is_dir():
            yield from (f for f in sorted(p.rglob("*")) if f.is_file())
        else:
            yield p


def scan(paths) -> tuple[int, int, list[tuple[str, int]]]:
    needles = [n for r in pii_canary.renderings() for n in (r.encode("utf-8"), r.encode("utf-16-le"))]
    scanned = skipped = 0
    leaks = []
    for f in _files(paths):
        try:
            if f.stat().st_size > MAX_BYTES:
                raise OSError
            data = f.read_bytes()
        except OSError:
            skipped += 1
            continue
        scanned += 1
        hits = sum(data.count(n) for n in needles)
        if hits:
            leaks.append((str(f), hits))
    return scanned, skipped, leaks


def main(argv: list[str]) -> int:
    paths = argv or ["."]
    missing = [p for p in paths if not Path(p).exists()]
    scanned, skipped, leaks = scan([p for p in paths if p not in missing])
    skipped += len(missing)
    for path, hits in leaks:
        print(f"LEAK {path} occurrences={hits}")
    print(f"files scanned: {scanned}")
    print(f"skipped: {skipped}")
    print(f"leaks: {len(leaks)}")
    return 1 if leaks else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
