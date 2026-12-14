import importlib.metadata as md, re, zipfile
DENY = {"pymupdf", "fitz", "dynamsoft-barcode-reader-bundle", "dynamsoft-capture-vision-bundle", "barcode-qr-code-sdk"}

_EXT_MODULE = re.compile(r"\.pyd$|\.abi3\.so$|\.cpython-[^/]*\.so$")
_STRIP = re.compile(r"[-_][0-9a-f]{8}.*$|\.so.*$|\.dll$")

def _native_name(path: str) -> str | None:
    """Library name (version suffix stripped) if `path` is a shared library that is not a Python extension module.

    Counts anything inside a *.libs folder (auditwheel/delvewheel layout) and any loose .dll/.so elsewhere,
    because the Windows OpenCV wheel ships FFmpeg as cv2/opencv_videoio_ffmpeg*.dll, outside a *.libs folder.
    """
    parts = path.replace("\\", "/").split("/")
    base = parts[-1]
    if _EXT_MODULE.search(base):
        return None
    in_libs = any(p.endswith(".libs") for p in parts[:-1])
    loose = bool(re.search(r"\.dll$|\.so(\.|$)", base))
    return _STRIP.sub("", base) if (in_libs or loose) else None

def bundled_native_libs(dist_name: str) -> list[str]:
    """Names of shared libraries shipped inside an installed wheel."""
    return sorted({n for f in md.files(dist_name) or [] if (n := _native_name(str(f)))})

def native_files_in_wheel_zip(fileobj) -> list[str]:
    """Same listing for a wheel file that is not installed (used for the Linux wheel)."""
    with zipfile.ZipFile(fileobj) as z:
        return sorted({n for p in z.namelist() if (n := _native_name(p))})
