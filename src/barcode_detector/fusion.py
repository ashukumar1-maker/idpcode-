"""Fusion: the only stage that merges, drops or scores candidates (raw pixel polygons in, one per code out)."""
from __future__ import annotations

from .geometry import bbox_of, containment, iou

_ORDER = {"pass1": 0, "strips": 1, "tiles": 2, "pass2": 3, "roi": 4}


def _same_code(a: dict, b: dict, thr: float) -> bool:
    ba, bb = bbox_of(a["poly"]), bbox_of(b["poly"])
    same_text = a["decoded"] and b["decoded"] and a["text"] == b["text"]
    either_undecoded = not (a["decoded"] and b["decoded"])
    if iou(ba, bb) >= thr and (same_text or either_undecoded):
        return True
    small, big = (ba, bb) if (ba[2] - ba[0]) * (ba[3] - ba[1]) <= (bb[2] - bb[0]) * (bb[3] - bb[1]) else (bb, ba)
    if containment(small, big) >= 0.8 and (same_text or either_undecoded):
        return True
    return False


def _rank(c: dict):
    # decoded first, then pass order (native scale is the least distorted), then larger score
    return (not c["decoded"], _ORDER.get(c["source"], 9), -c["score"])


def fuse(cands: list[dict], iou_thr: float = 0.5) -> list[dict]:
    groups: list[list[dict]] = []
    for c in sorted(cands, key=_rank):
        for g in groups:
            if _same_code(c, g[0], iou_thr):
                g.append(c)
                break
        else:
            groups.append([c])
    fused = []
    for g in groups:
        best = g[0]
        hits = len({m["source"] + str(round(bbox_of(m["poly"])[0], -1)) for m in g})
        conf = best["score"]
        if best["decoded"]:
            conf = min(1.0, 0.9 + 0.03 * min(3, hits - 1))
        fused.append({**best, "confidence": round(conf, 3), "hits": len(g)})
    # absorb: undecoded boxes that overlap a decoded code, and decoded sub-codes of another decoded symbology
    decoded = [d for d in fused if d["decoded"]]
    keep = []
    for d in fused:
        bd = bbox_of(d["poly"])
        drop = False
        for o in decoded:
            if o is d:
                continue
            bo = bbox_of(o["poly"])
            if not d["decoded"] and (iou(bd, bo) >= 0.3 or containment(bd, bo) >= 0.5):
                drop = True
            elif d["decoded"] and d["type"] != o["type"] and containment(bd, bo) >= 0.9 and \
                    (bo[2] - bo[0]) * (bo[3] - bo[1]) > 1.5 * (bd[2] - bd[0]) * (bd[3] - bd[1]):
                drop = True
        if not drop:
            keep.append(d)
    keep.sort(key=lambda d: (round(bbox_of(d["poly"])[1], 1), round(bbox_of(d["poly"])[0], 1)))
    return keep
