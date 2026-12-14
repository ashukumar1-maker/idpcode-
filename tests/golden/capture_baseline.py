"""Capture the golden 1.0 output from the unchanged code. Refuses to run once SCHEMA_VERSION is no longer "1.0",
so it cannot silently re-baseline after the PII change.

Run once from Barcode_detector\\:  .venv\\Scripts\\python.exe tests\\golden\\capture_baseline.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "src", ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import barcode_detector  # noqa: E402
from barcode_detector.config import Config  # noqa: E402
from barcode_detector.pipeline import detect  # noqa: E402
from pii_baseline_cases import build_cases  # noqa: E402

OUT = Path(__file__).with_name("baseline_1_0.json")


def _strip_elapsed(result: dict) -> dict:
    result = dict(result)
    result.pop("elapsed_s", None)
    result["pages"] = [{k: v for k, v in p.items() if k != "elapsed_s"} for p in result["pages"]]
    return result


def main() -> None:
    if barcode_detector.SCHEMA_VERSION != "1.0":
        raise SystemExit("Refusing to capture: the golden baseline is the 1.0 output of the unchanged code.")
    golden = {name: _strip_elapsed(detect(pdf, Config(isolate=False))) for name, pdf in build_cases().items()}
    OUT.write_text(json.dumps(golden, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
