"""Zero-dependency synthetic PDF writer for tests. Draws barcodes (raster image or vector rects) at KNOWN positions
so detection coordinates can be checked against ground truth. No real documents are ever used in automated tests."""
from __future__ import annotations

import zlib

import numpy as np
import zxingcpp


def barcode_matrix(fmt: str, text: str) -> np.ndarray:
    """Tight symbol (no quiet zone) as a uint8 array, 0 = black, 255 = white."""
    b = zxingcpp.create_barcode(text, getattr(zxingcpp.BarcodeFormat, fmt))
    return np.array(b.to_image(scale=1, add_quiet_zones=False), dtype=np.uint8)


class Page:
    def __init__(self, width=522, height=1008, rotate=0, crop=None):
        self.w, self.h, self.rotate = width, height, rotate
        self.crop = crop   # optional (x, y, w, h) in top-left page points; written as /CropBox
        self.ops: list[str] = []
        self.images: list[tuple[int, int, bytes]] = []
        self.fonts: set[str] = {"Helvetica"}

    # coordinates here are TOP-LEFT origin points of the unrotated page, like the detector's frame
    def image(self, gray: np.ndarray, x, y, w, h):
        idx = len(self.images)
        self.images.append((gray.shape[1], gray.shape[0], zlib.compress(gray.tobytes())))
        self.ops.append(f"q {w:.3f} 0 0 {h:.3f} {x:.3f} {self.h - y - h:.3f} cm /Im{idx} Do Q")

    def vector(self, gray: np.ndarray, x, y, w, h, linear=False):
        rows, cols = gray.shape
        mw, mh = w / cols, h / rows
        self.ops.append("0 g")
        if linear:   # one row of bars at full height
            row = gray[rows // 2]
            c = 0
            while c < cols:
                if row[c] == 0:
                    s = c
                    while c < cols and row[c] == 0:
                        c += 1
                    self.ops.append(f"{x + s * mw:.3f} {self.h - y - h:.3f} {(c - s) * mw:.3f} {h:.3f} re f")
                else:
                    c += 1
            return
        for r in range(rows):
            c = 0
            while c < cols:
                if gray[r, c] == 0:
                    s = c
                    while c < cols and gray[r, c] == 0:
                        c += 1
                    self.ops.append(f"{x + s * mw:.3f} {self.h - y - (r + 1) * mh - 0.15:.3f} "
                                    f"{(c - s) * mw:.3f} {mh + 0.3:.3f} re f")
                else:
                    c += 1

    def text(self, x, y, size, s, font="Helvetica"):
        self.fonts.add(font)
        s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.ops.append(f"BT /{font} {size} Tf {x:.3f} {self.h - y - size:.3f} Td ({s}) Tj ET")

    def hidden_text(self, x, y, size, s, font="Helvetica"):
        """Text in render mode 3 (invisible): present in the text layer, not on the page."""
        self.fonts.add(font)
        s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        self.ops.append(f"BT /{font} {size} Tf 3 Tr {x:.3f} {self.h - y - size:.3f} Td ({s}) Tj 0 Tr ET")


def build_pdf(pages: list[Page]) -> bytes:
    objs: list[bytes] = []

    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    add(b"")  # 1: catalog placeholder
    add(b"")  # 2: pages placeholder
    font_ids: dict[str, int] = {}
    for p in pages:
        for f in sorted(p.fonts):
            if f not in font_ids:
                font_ids[f] = add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{f} >>".encode())
    page_ids = []
    for p in pages:
        img_ids = [add(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                       b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (w, h, len(d)) + d
                       + b"\nendstream") for (w, h, d) in p.images]
        content = "\n".join(p.ops).encode()
        cid = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        xo = " ".join(f"/Im{i} {n} 0 R" for i, n in enumerate(img_ids))
        fo = " ".join(f"/{f} {font_ids[f]} 0 R" for f in sorted(p.fonts))
        rot = f" /Rotate {p.rotate}" if p.rotate else ""
        if p.crop:
            cx, cy, cw, ch = p.crop
            rot += f" /CropBox [{cx} {p.h - cy - ch} {cx + cw} {p.h - cy}]"
        pid = add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {p.w} {p.h}]{rot} /Contents {cid} 0 R "
                  f"/Resources << /Font << {fo} >> /XObject << {xo} >> >> >>".encode())
        page_ids.append(pid)
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objs[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def iou_xywh(a, b) -> float:
    ax0, ay0, ax1, ay1 = a[0], a[1], a[0] + a[2], a[1] + a[3]
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    ix = max(0, min(ax1, bx1) - max(ax0, bx0))
    iy = max(0, min(ay1, by1) - max(ay0, by0))
    inter = ix * iy
    return inter / (a[2] * a[3] + b[2] * b[3] - inter)
