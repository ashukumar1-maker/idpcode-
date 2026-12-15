"""Azure Storage source (adapters/storage.py) and the routes that use it, with a fake container client (no network)."""
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from barcode_detector.adapters import storage
from barcode_detector.config import BDError

azf = pytest.importorskip("azure.functions")
ROOT = Path(__file__).resolve().parents[1]


class ResourceNotFoundError(Exception):
    pass


class FakeBlob:
    def __init__(self, data):
        self.data = data

    def get_blob_properties(self):
        if self.data is None:
            raise ResourceNotFoundError("gone")
        return SimpleNamespace(size=len(self.data))

    def download_blob(self):
        return SimpleNamespace(readall=lambda: self.data)


class FakeContainer:
    def __init__(self, blobs):
        self.blobs = blobs              # name -> (bytes, last_modified)
        self.prefixes = []

    def list_blobs(self, name_starts_with=None):
        self.prefixes.append(name_starts_with)
        for name, (data, mod) in self.blobs.items():
            if not name_starts_with or name.startswith(name_starts_with):
                yield SimpleNamespace(name=name, size=len(data), last_modified=mod)

    def get_blob_client(self, name):
        return FakeBlob(self.blobs.get(name, (None, None))[0])


def _ts(day):
    return datetime(2026, 12, day, tzinfo=timezone.utc)


@pytest.fixture
def fake(monkeypatch):
    from pdfgen import Page, build_pdf
    pdf = build_pdf([Page(100, 100)])
    c = FakeContainer({"in/a.pdf": (pdf, _ts(1)), "in/b.PDF": (pdf, _ts(3)), "in/notes.txt": (b"x", _ts(2)),
                       "other/c.pdf": (pdf, _ts(2))})
    monkeypatch.setenv("BD_STORAGE_CONNECTION_STRING", "UseDevelopmentStorage=true")
    monkeypatch.setenv("BD_STORAGE_CONTAINER", "docs")
    monkeypatch.setenv("BD_STORAGE_PREFIX", "in/")
    monkeypatch.delenv("BD_STORAGE_REFRESH_S", raising=False)
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.setattr(storage, "container_factory", lambda cfg: c)
    c.pdf = pdf
    return c


@pytest.fixture
def off(monkeypatch):
    monkeypatch.delenv("BD_STORAGE_CONNECTION_STRING", raising=False)


# ----------------------------------------------------------------------------------------------- module
def test_list_returns_only_pdfs_under_the_prefix_newest_first(fake):
    out = storage.list_pdfs()
    assert [f["name"] for f in out["files"]] == ["in/b.PDF", "in/a.pdf"]
    assert out["container"] == "docs" and out["prefix"] == "in/" and out["refresh_s"] == 300 and not out["truncated"]
    assert fake.prefixes == ["in/"] and out["files"][0]["last_modified"].startswith("2026-12-03")


def test_refresh_interval_comes_from_env_with_a_floor(fake, monkeypatch):
    monkeypatch.setenv("BD_STORAGE_REFRESH_S", "120")
    assert storage.list_pdfs()["refresh_s"] == 120
    monkeypatch.setenv("BD_STORAGE_REFRESH_S", "1")
    assert storage.list_pdfs()["refresh_s"] == 30
    monkeypatch.setenv("BD_STORAGE_REFRESH_S", "abc")
    assert storage.list_pdfs()["refresh_s"] == 300


def test_not_configured_is_a_404_and_missing_container_a_500(off, monkeypatch):
    with pytest.raises(BDError) as e:
        storage.list_pdfs()
    assert e.value.code == "storage_not_configured" and e.value.status == 404 and not storage.is_enabled()
    monkeypatch.setenv("BD_STORAGE_CONNECTION_STRING", "x")
    monkeypatch.delenv("BD_STORAGE_CONTAINER", raising=False)
    with pytest.raises(BDError) as e:
        storage.list_pdfs()
    assert e.value.status == 500


@pytest.mark.parametrize("name", ["", "../in/a.pdf", "in/../other/c.pdf", "/in/a.pdf", "in//a.pdf", "in/a.txt",
                                  "other/c.pdf", "in\\a.pdf", "in/a.pdf\x00", "in/" + "a" * 2000 + ".pdf", None])
def test_download_rejects_names_outside_the_prefix_or_not_pdf(fake, name):
    with pytest.raises(BDError) as e:
        storage.download(name, 10 ** 9)
    assert e.value.code == "invalid_blob_name" and e.value.status == 400


def test_download_reads_the_blob_and_enforces_the_size_cap(fake):
    assert storage.download("in/a.pdf", 10 ** 9) == fake.pdf
    with pytest.raises(BDError) as e:
        storage.download("in/a.pdf", 10)
    assert e.value.code == "too_large" and e.value.status == 413


def test_missing_blob_is_404_and_other_failures_502_without_leaking_details(fake, monkeypatch, caplog):
    with pytest.raises(BDError) as e:
        storage.download("in/missing.pdf", 10 ** 9)
    assert e.value.code == "blob_not_found" and e.value.status == 404

    def boom(cfg):
        raise RuntimeError("AccountKey=SECRET in/a.pdf")
    monkeypatch.setattr(storage, "container_factory", boom)
    for call in (storage.list_pdfs, lambda: storage.download("in/a.pdf", 10 ** 9)):
        with pytest.raises(BDError) as e:
            call()
        assert e.value.code == "storage_error" and e.value.status == 502 and "SECRET" not in e.value.message
    assert "SECRET" not in caplog.text and "in/a.pdf" not in caplog.text


def test_the_sdk_request_logger_is_silenced_so_blob_names_never_reach_the_logs():
    import logging
    assert logging.getLogger("azure.core.pipeline.policies.http_logging_policy").getEffectiveLevel() >= logging.WARNING


# ----------------------------------------------------------------------------------------------- root app routes
def _root(name, method, url, body=b""):
    import function_app
    req = azf.HttpRequest(method=method, url=url, body=body, headers={})
    return getattr(function_app, name)._function.get_user_function()(req)


def test_root_storage_files_lists_and_is_404_when_off(fake):
    r = _root("storage_files", "GET", "/api/storage/files")
    assert r.status_code == 200 and [f["name"] for f in json.loads(r.get_body())["files"]] == ["in/b.PDF", "in/a.pdf"]
    assert r.headers["Cache-Control"] == "no-store"


def test_root_storage_files_404_when_not_configured(off):
    r = _root("storage_files", "GET", "/api/storage/files")
    assert r.status_code == 404 and json.loads(r.get_body())["error"]["code"] == "storage_not_configured"


def test_root_storage_detect_runs_detection_on_the_blob(fake):
    r = _root("storage_detect", "POST", "/api/storage/detect?name=in%2Fa.pdf")
    body = json.loads(r.get_body())
    assert r.status_code == 200 and body["page_count"] == 1 and body["schema_version"] == "1.1"
    img = _root("storage_detect", "POST", "/api/storage/detect?name=in%2Fa.pdf&output=image")
    assert img.status_code == 200 and img.mimetype == "image/png"


@pytest.mark.parametrize("query", ["", "?name=other%2Fc.pdf", "?name=in%2Fa.pdf&name=in%2Fb.PDF"])
def test_root_storage_detect_rejects_bad_names(fake, query):
    r = _root("storage_detect", "POST", "/api/storage/detect" + query)
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "invalid_blob_name"


# ----------------------------------------------------------------------------------------------- viewer app routes
@pytest.fixture(scope="module")
def viewer():
    sys.path.insert(0, str(ROOT / "viewer_app"))
    spec = importlib.util.spec_from_file_location("viewer_function_app", ROOT / "viewer_app" / "function_app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _v(mod, name, method, url, body=b"", headers=None):
    req = azf.HttpRequest(method=method, url=url, body=body, headers=headers or {})
    return getattr(mod, name)._function.get_user_function()(req)


def test_viewer_lists_storage_and_health_reports_it(viewer, fake):
    r = _v(viewer, "storage_files", "GET", "/api/storage/files")
    assert r.status_code == 200 and len(json.loads(r.get_body())["files"]) == 2
    assert json.loads(_v(viewer, "health", "GET", "/api/health").get_body())["storage"] is True


def test_viewer_process_and_redact_read_the_blob(viewer, fake):
    r = _v(viewer, "process", "POST", "/api/process?dpi=72&blob=in%2Fa.pdf")
    j = json.loads(r.get_body())
    assert r.status_code == 200 and j["page_count"] == 1 and j["pages"][0]["original"]
    r = _v(viewer, "redact", "POST", "/api/redact?dpi=72&blob=in%2Fa.pdf")
    assert r.status_code == 200 and json.loads(r.get_body())["pdf"]


def test_viewer_blob_errors(viewer, fake):
    r = _v(viewer, "process", "POST", "/api/process?blob=in%2Fa.pdf", body=fake.pdf, headers={"content-type": "application/pdf"})
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "ambiguous_input"
    r = _v(viewer, "process", "POST", "/api/process?blob=..%2Fx.pdf")
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "invalid_blob_name"
    r = _v(viewer, "process", "POST", "/api/process?blob=in%2Fa.pdf&dpi=9999")
    assert r.status_code == 400 and json.loads(r.get_body())["error"]["code"] == "invalid_dpi"


def test_viewer_storage_off(viewer, off):
    assert _v(viewer, "storage_files", "GET", "/api/storage/files").status_code == 404
    assert json.loads(_v(viewer, "health", "GET", "/api/health").get_body())["storage"] is False
    r = _v(viewer, "process", "POST", "/api/process?blob=in%2Fa.pdf")
    assert r.status_code == 404


def test_viewer_page_has_the_refresh_button_and_auto_refresh(viewer):
    page = _v(viewer, "viewer", "GET", "/viewer").get_body().decode()
    assert 'id="refresh"' in page and "/api/storage/files" in page and "refreshS * 1000" in page
