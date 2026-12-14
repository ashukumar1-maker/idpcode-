"""Spike-local mini PDF writer (synthetic only): /CropBox, /Rotate, a ToUnicode map, raw content streams.
Not used by production tests (tests/pdfgen.py is). Coordinates passed in `content` are PDF user space (bottom-left)."""
from __future__ import annotations

TOUNICODE = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /X def /CMapType 2 def "
             b"1 begincodespacerange <00> <FF> endcodespacerange "
             b"3 beginbfchar <01> <D83DDE00> <02> <FB01> <03> <00AD> endbfchar endcmap end end")


def mini_pdf(content: bytes, media=(300, 400, ), rotate: int = 0, crop=None, tounicode: bool = False,
             image: bool = False) -> bytes:
    """crop = (x0, y0, x1, y1) in user space. Font /F1 is Helvetica; with tounicode, codes 1..3 map to a non-BMP
    character, the 'fi' ligature and a soft hyphen."""
    w, h = media
    objs: list[bytes] = []
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objs.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    rot = f" /Rotate {rotate}" if rotate else ""
    cb = f" /CropBox [{crop[0]} {crop[1]} {crop[2]} {crop[3]}]" if crop else ""
    xo = " /XObject << /Im0 7 0 R >>" if image else ""
    objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}]{cb}{rot} /Contents 4 0 R "
                f"/Resources << /Font << /F1 5 0 R >>{xo} >> >>".encode())
    objs.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    tu = b" /ToUnicode 6 0 R" if tounicode else b""
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica" + tu + b" >>")
    objs.append(b"<< /Length %d >>\nstream\n" % len(TOUNICODE) + TOUNICODE + b"\nendstream")
    if image:
        objs.append(b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray "
                    b"/BitsPerComponent 8 /Length 4 >>\nstream\n\x00\xff\xff\x00\nendstream")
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


def text_op(x: float, y: float, size: float, s: str, render_mode: int = 0, fill: str = "0 g") -> bytes:
    """One Tj at user-space (x, y) baseline. `s` is written as Latin-1 bytes (so \\x01..\\x03 reach the ToUnicode map)."""
    s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return (f"{fill} BT /F1 {size} Tf {render_mode} Tr {x:.3f} {y:.3f} Td (".encode() + s.encode("latin-1") + b") Tj ET\n")


def expected_frame_point(x: float, y: float, rotate: int, crop) -> tuple[float, float]:
    """Analytic user-space -> visible-frame (top-left origin) mapping for /Rotate (clockwise) and a crop box."""
    cx0, cy0, cx1, cy1 = crop
    u, v, w, h = x - cx0, y - cy0, cx1 - cx0, cy1 - cy0
    return {0: (u, h - v), 90: (v, u), 180: (w - u, v), 270: (h - v, w - u)}[rotate]


def expected_frame_size(rotate: int, crop) -> tuple[float, float]:
    w, h = crop[2] - crop[0], crop[3] - crop[1]
    return (h, w) if rotate in (90, 270) else (w, h)
