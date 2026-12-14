"""Constant-message errors of the PII code. They carry no document content."""
from __future__ import annotations


class PiiLimitExceeded(Exception):
    """A PII work cap was hit (page characters, line characters or matches per page); the page gets no matches."""

    def __init__(self):
        super().__init__("pii_limit_exceeded")
