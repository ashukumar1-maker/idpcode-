"""Benchmark: recall, precision and box tightness (IoU) of detections against reviewed Ground Truth.

    python -m barcode_detector.benchmark --pdf-dir "Sample data" --gt-dir ground-truth            # score
    python -m barcode_detector.benchmark --pdf-dir "Sample data" --gt-dir ground-truth --propose  # write candidate labels

Reports hold counts and coordinates only. Documents are identified by hash prefix, never by filename.
Only pages marked reviewed in the Ground Truth are scored.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import groundtruth as gtm
from .config import Config
from .geometry import iou
from .pipeline import detect

TARGETS = {"recall": 0.98, "precision": 0.95, "iou": 0.85}


def _xyxy(b: dict):
    return (b["x"], b["y"], b["x"] + b["width"], b["y"] + b["height"])


def _cls(t: str) -> str:
    return "other" if t == "other" else "barcode"


def match(dets: list[dict], items: list[dict], thr: float = 0.5):
    """Greedy one-to-one matching by IoU within the same class (barcode / other). Returns (pairs, fp, fn)."""
    cand = []
    for i, d in enumerate(dets):
        for j, g in enumerate(items):
            if _cls(d["type"]) != _cls(g["type"]):
                continue
            v = iou(_xyxy(d["bbox_pt"]), _xyxy(g["bbox_pt"]))
            if v >= thr:
                cand.append((v, i, j))
    cand.sort(reverse=True)
    used_d, used_g, pairs = set(), set(), []
    for v, i, j in cand:
        if i in used_d or j in used_g:
            continue
        used_d.add(i), used_g.add(j)
        pairs.append((i, j, v))
    fp = [i for i in range(len(dets)) if i not in used_d]
    fn = [j for j in range(len(items)) if j not in used_g]
    return pairs, fp, fn


def score(results: dict[str, dict], gts: dict[str, dict], match_iou: float = 0.5) -> dict:
    tp = fp = fn = 0
    ious: list[float] = []
    per_type = defaultdict(lambda: Counter())
    page_times: list[float] = []
    undecoded = 0
    reviewed_pages = 0
    for did, gt in gts.items():
        res = results.get(did)
        if res is None:
            continue
        by_page = {p["page"]: p for p in res["pages"]}
        for gp in gt["pages"]:
            if not gp["reviewed"]:
                continue
            rp = by_page.get(gp["page"])
            if rp is None or rp["status"] != "ok":
                fn += len(gp["items"])
                continue
            reviewed_pages += 1
            page_times.append(rp.get("elapsed_s", 0.0))
            pairs, fps, fns = match(rp["detections"], gp["items"], match_iou)
            tp, fp, fn = tp + len(pairs), fp + len(fps), fn + len(fns)
            for i, j, v in pairs:
                ious.append(v)
                per_type[gp["items"][j]["type"]]["tp"] += 1
            for i in fps:
                per_type[rp["detections"][i]["type"]]["fp"] += 1
            for j in fns:
                per_type[gp["items"][j]["type"]]["fn"] += 1
            undecoded += sum(1 for d in rp["detections"] if not d["decoded"] and d["type"] != "other")
    recall = tp / (tp + fn) if tp + fn else None
    precision = tp / (tp + fp) if tp + fp else None
    tight = sum(v >= TARGETS["iou"] for v in ious) / len(ious) if ious else None
    p95 = (statistics.quantiles(page_times, n=20)[-1] if len(page_times) >= 2 else (page_times[0] if page_times else None))
    rep = {
        "reviewed_pages": reviewed_pages, "tp": tp, "fp": fp, "fn": fn,
        "recall": recall, "precision": precision,
        "iou_mean": statistics.mean(ious) if ious else None,
        "share_iou_at_least_target": tight,
        "false_detections_per_page": fp / reviewed_pages if reviewed_pages else None,
        "p95_seconds_per_page": p95,
        "undecoded_barcodes_reported": undecoded,
        "per_type": {k: dict(v) for k, v in sorted(per_type.items())},
        "targets": TARGETS,
    }
    rep["pass"] = {
        "recall": None if recall is None else recall >= TARGETS["recall"],
        "precision": None if precision is None else precision >= TARGETS["precision"],
        "iou": None if tight is None else tight >= 0.95,   # 95% of matched boxes at IoU >= 0.85
    }
    return rep


def run(pdf_dir: Path, gt_dir: Path, propose: bool, match_iou: float, cfg: Config) -> dict:
    results, gts = {}, {}
    for f in sorted(Path(pdf_dir).glob("*.pdf")):
        data = f.read_bytes()
        did = gtm.doc_id(data)
        gt = gtm.load(gt_dir, did)
        if gt is None and not propose:
            continue
        t0 = time.monotonic()
        res = detect(data, cfg)
        results[did] = res
        if gt is None:
            gtm.save(gt_dir, gtm.propose(did, res))
            print(f"proposed labels for {did[:8]} ({res['page_count']} pages, {time.monotonic() - t0:.1f}s)")
        else:
            gts[did] = gt
    return score(results, gts, match_iou) if gts else {"note": "no reviewed ground truth yet; run with --propose, then review in the UI"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdf-dir", required=True)
    ap.add_argument("--gt-dir", required=True)
    ap.add_argument("--propose", action="store_true", help="write candidate labels for PDFs that have none")
    ap.add_argument("--iou", type=float, default=0.5, help="IoU needed to match a detection to a label")
    ap.add_argument("--report", help="write the JSON report here (aggregates only)")
    a = ap.parse_args(argv)
    cfg = Config.from_env(isolate=False, deadline_s=1e9)
    rep = run(Path(a.pdf_dir), Path(a.gt_dir), a.propose, a.iou, cfg)
    text = json.dumps(rep, indent=2)
    print(text)
    if a.report:
        Path(a.report).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
