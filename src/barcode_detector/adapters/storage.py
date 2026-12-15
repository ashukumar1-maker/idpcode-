"""Azure Storage source: list the PDFs in one configured container (optional prefix) and download one of them.

Settings (all read per call, so a restart is not needed after a change in tests):
  BD_STORAGE_CONNECTION_STRING  storage account connection string; unset = feature off (404 storage_not_configured)
  BD_STORAGE_CONTAINER          container name (required when the connection string is set)
  BD_STORAGE_PREFIX             optional folder prefix, e.g. "incoming/"
  BD_STORAGE_REFRESH_S          how often the pages re-list the container, default 300 (5 minutes)

The connection string, blob names and contents are never logged or put into an error message.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Callable

from barcode_detector.config import BDError

_LOG = logging.getLogger("barcode_detector")
# The SDK logs every request URL (which contains the blob name) at INFO; this app never logs blob names.
logging.getLogger("azure.core.pipeline.policies.http_logging_policy").setLevel(logging.WARNING)
MAX_LIST = 5000
MAX_NAME = 1024
DEFAULT_REFRESH_S = 300


@dataclass(frozen=True)
class StorageConfig:
    connection_string: str
    container: str
    prefix: str = ""
    refresh_s: int = DEFAULT_REFRESH_S

    @classmethod
    def from_env(cls) -> "StorageConfig | None":
        conn = os.environ.get("BD_STORAGE_CONNECTION_STRING", "").strip()
        if not conn:
            return None
        container = os.environ.get("BD_STORAGE_CONTAINER", "").strip()
        if not container:
            raise BDError("storage_not_configured", "BD_STORAGE_CONTAINER is not set.", 500)
        try:
            refresh = int(os.environ.get("BD_STORAGE_REFRESH_S", str(DEFAULT_REFRESH_S)))
        except ValueError:
            refresh = DEFAULT_REFRESH_S
        return cls(conn, container, os.environ.get("BD_STORAGE_PREFIX", "").strip().lstrip("/"), max(30, refresh))


def is_enabled() -> bool:
    return bool(os.environ.get("BD_STORAGE_CONNECTION_STRING", "").strip())


def _default_factory(cfg: StorageConfig) -> Any:
    from azure.storage.blob import BlobServiceClient   # imported lazily: only needed when the feature is on
    return BlobServiceClient.from_connection_string(cfg.connection_string).get_container_client(cfg.container)


# Tests replace this with a fake container client.
container_factory: Callable[[StorageConfig], Any] = _default_factory


def _require() -> StorageConfig:
    cfg = StorageConfig.from_env()
    if cfg is None:
        raise BDError("storage_not_configured", "Azure Storage is not configured on this app.", 404)
    return cfg


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (str(value) if value is not None else None)


def list_pdfs() -> dict:
    """The PDFs under the prefix, newest first: {container, prefix, refresh_s, truncated, files: [{name, size, last_modified}]}."""
    cfg = _require()
    files, truncated = [], False
    try:
        for b in container_factory(cfg).list_blobs(name_starts_with=cfg.prefix or None):
            name = b["name"] if isinstance(b, dict) else b.name
            if not name.lower().endswith(".pdf"):
                continue
            if len(files) >= MAX_LIST:
                truncated = True
                break
            get = (lambda k: b.get(k)) if isinstance(b, dict) else (lambda k: getattr(b, k, None))
            files.append({"name": name, "size": get("size"), "last_modified": _iso(get("last_modified"))})
    except BDError:
        raise
    except Exception as e:
        _LOG.warning("storage list failed kind=%s", type(e).__name__)
        raise BDError("storage_error", "The storage container could not be listed.", 502) from None
    files.sort(key=lambda f: f["last_modified"] or "", reverse=True)
    return {"container": cfg.container, "prefix": cfg.prefix, "refresh_s": cfg.refresh_s,
            "truncated": truncated, "files": files}


def validate_name(name: str | None, cfg: StorageConfig) -> str:
    if not name or len(name) > MAX_NAME or name.startswith("/") or "\\" in name or "\x00" in name \
            or any(part in ("", ".", "..") for part in name.split("/")) \
            or not name.lower().endswith(".pdf") or not name.startswith(cfg.prefix):
        raise BDError("invalid_blob_name", "The blob name is not a PDF in the configured container.", 400)
    return name


def download(name: str | None, max_bytes: int) -> bytes:
    """The blob's bytes, after checking the name and that it is not larger than max_bytes."""
    cfg = _require()
    name = validate_name(name, cfg)
    try:
        blob = container_factory(cfg).get_blob_client(name)
        props = blob.get_blob_properties()
        size = props["size"] if isinstance(props, dict) else props.size
        if size is not None and size > max_bytes:
            raise BDError("too_large", f"The PDF is larger than {max_bytes // (1024 * 1024)} MB.", 413)
        data = blob.download_blob().readall()
    except BDError:
        raise
    except Exception as e:
        if type(e).__name__ == "ResourceNotFoundError":
            raise BDError("blob_not_found", "The blob does not exist (it may have been removed).", 404) from None
        _LOG.warning("storage download failed kind=%s", type(e).__name__)
        raise BDError("storage_error", "The blob could not be downloaded.", 502) from None
    if len(data) > max_bytes:
        raise BDError("too_large", f"The PDF is larger than {max_bytes // (1024 * 1024)} MB.", 413)
    return data
