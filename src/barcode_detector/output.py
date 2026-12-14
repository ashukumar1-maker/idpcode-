"""Per-request output options from the query string: output=json|image, page=<n>, dpi=<40..200>, images=true|false.

Pure and strict, like pii/request.py: every bad shape is an error with a stable code and a fixed message; the offending
value is never echoed. Repeated parameters are errors. `page` is checked here only for syntax (a positive integer); the
upper bound (page_count) is checked by the caller once the page count is known.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType

MIN_DPI, MAX_DPI, DEFAULT_DPI = 40.0, 200.0, 110.0
IMAGES_DEFAULT_DPI = 100.0      # default resolution of the pictures embedded by images=true
MAX_VALUE_CHARS = 16

_MESSAGES = MappingProxyType({
    "invalid_output": "The output option must be json or image.",
    "invalid_page": "The page option must be a whole page number within the document.",
    "invalid_dpi": "The dpi option must be a number from 40 to 200.",
    "invalid_images": "The images option must be true or false, and cannot be combined with output=image.",
})
MESSAGES = _MESSAGES
_PAGE = re.compile(r"[1-9][0-9]{0,5}")
_DPI = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3})?")


class OutputOptionError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code
        self.message = _MESSAGES[code]


@dataclass(frozen=True)
class OutputOptions:
    output: str = "json"
    page: int = 1
    dpi: float = DEFAULT_DPI
    images: bool = False        # images=true: plain page pictures embedded in the JSON response (default dpi 100)

    @property
    def image(self) -> bool:
        return self.output == "image"


def _single(values, name: str, code: str):
    """The one value of a parameter, or None when absent. Repeats, empty and over-long values are errors."""
    if name not in values:
        return None
    got = values[name]
    if len(got) != 1 or not isinstance(got[0], str) or not got[0] or len(got[0]) > MAX_VALUE_CHARS:
        raise OutputOptionError(code)
    return got[0]


def parse_output(query) -> OutputOptions:
    values = query or {}
    output = _single(values, "output", "invalid_output")
    if output is not None and output not in ("json", "image"):
        raise OutputOptionError("invalid_output")
    images_raw = _single(values, "images", "invalid_images")
    if images_raw is not None and images_raw not in ("true", "false"):
        raise OutputOptionError("invalid_images")
    images = images_raw == "true"
    if images and output == "image":
        raise OutputOptionError("invalid_images")
    page = _single(values, "page", "invalid_page")
    if page is not None and not _PAGE.fullmatch(page):
        raise OutputOptionError("invalid_page")
    dpi = _single(values, "dpi", "invalid_dpi")
    if dpi is not None and not _DPI.fullmatch(dpi):
        raise OutputOptionError("invalid_dpi")
    dpi_value = float(dpi) if dpi is not None else (IMAGES_DEFAULT_DPI if images else DEFAULT_DPI)
    if not MIN_DPI <= dpi_value <= MAX_DPI:
        raise OutputOptionError("invalid_dpi")
    return OutputOptions(output or "json", int(page) if page is not None else 1, dpi_value, images)
