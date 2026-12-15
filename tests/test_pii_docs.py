"""Documentation drift guards for the PII addendum (DEPLOYMENT.md, README.md, response contract)."""
import dataclasses
from pathlib import Path

from barcode_detector.config import Config
from barcode_detector.pii import LIMITATIONS

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = (ROOT / "DEPLOYMENT.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
CONTRACT = (ROOT / "docs" / "spec-barcode-detector" / "response-contract.md").read_text(encoding="utf-8")
CODES = ("invalid_pii_type", "invalid_pii_option", "pii_raw_requires_type", "pii_not_enabled")
IMAGE_CODES = ("invalid_output", "invalid_page", "invalid_dpi", "page_not_available", "render_failed")


def test_deployment_md_lists_routes_options_settings_codes_and_readiness_rows():
    for t in ("GET /ui", "Azure Storage source", "BD_STORAGE_CONNECTION_STRING", "storage_not_configured", "pii=", "pii_raw", "output=image", "BD_ENABLE_PII", "BD_PII_MAX_PAGE_CHARS", "BD_PII_MAX_LINE_CHARS",
              "BD_PII_MAX_MATCHES_PER_PAGE", "x-functions-key", "Entra", "PII on Linux not verified", "synthetic",
              "schema", "1.1", "Rollback", "counts-only", "BD_ENABLE_QA_PAGE", "36 files", "--pii", "Preview",
              "run_ui.cmd", "/ui?asset=qa.js"):
        assert t in DEPLOY, t
    for c in CODES + IMAGE_CODES:
        assert c in DEPLOY, c
    assert "GET /api/pii-types" not in DEPLOY.replace("There is no `GET /api/pii-types`", "")     # no longer a live route
    assert "UI at `/review`" not in DEPLOY


def test_readme_describes_options_statuses_limitation_and_synthetic_warning():
    for t in ("pii_raw=true", "not_available", "not_requested", "BD_ENABLE_PII=1", "Synthetic or non-PII test files only",
              "Use synthetic or non-PII test files only on QA", "Show PII", "pii=all", "?output=image&page=1&dpi=110",
              "Preview", "Postman", "Select all", "Configure what to detect", "run_ui.cmd"):
        assert t in README, t
    assert LIMITATIONS.split(".")[0] in README
    for c in CODES + IMAGE_CODES:
        assert c in README, c
    assert "GET /api/pii-types" not in README and "/review" not in README.replace("no `/review`", "")


def test_readme_lists_the_three_routes_and_every_pii_type_id():
    from barcode_detector.pii import list_types
    for route in ("`/api/detect`", "`/api/health`", "`/ui`"):
        assert route in README, route
    for t in list_types():
        assert t["id"] in README, t["id"]


def test_contract_names_schema_1_1_the_four_codes_and_the_image_output():
    assert "Schema 1.1: PII addendum" in CONTRACT
    for c in CODES + IMAGE_CODES:
        assert c in CONTRACT, c
    for t in ("output=json|image", "image/png", "X-BD-Page-Count", "X-BD-Detections", "Removed endpoint", "dpi"):
        assert t in CONTRACT, t


def test_every_config_pii_field_env_name_is_documented():
    for f in dataclasses.fields(Config):
        if f.name.startswith(("pii_", "enable_pii")):
            assert "BD_" + f.name.upper() in DEPLOY, f.name
