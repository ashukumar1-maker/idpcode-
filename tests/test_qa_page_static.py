"""Static guards for the QA page (no JS runner): forbidden tokens, ids, request contract, and server invariants.

Behaviour is evidenced by the manual checklist in docs/plan/pii-evidence.md (C1..C20), not here.
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "qa_ui"
JS = (QA / "qa.js").read_text(encoding="utf-8")
HTML = (QA / "qa.html").read_text(encoding="utf-8")
CSS = (QA / "qa.css").read_text(encoding="utf-8")

FORBIDDEN = ["localStorage", "sessionStorage", "cookie", "indexedDB", "innerHTML", "outerHTML", "insertAdjacentHTML",
             "eval(", "new Function", "document.write", "console."]


def find_forbidden(text: str) -> list[str]:
    return [t for t in FORBIDDEN if t.lower() in text.lower()]


def _function_body(name: str) -> str:
    m = re.search(r"(?:async )?function " + name + r"\([^)]*\) \{(.*?)\n\}", JS, re.S)
    assert m, name
    return m.group(1)


def test_forbidden_token_finder_detects_planted_tokens():
    for t in FORBIDDEN:
        assert find_forbidden("x " + t + " y") == [t]
    assert find_forbidden("textContent only") == []


def test_qa_js_has_no_forbidden_tokens():
    assert find_forbidden(JS) == []


def test_qa_html_and_css_have_no_forbidden_tokens_or_inline_script_or_handlers():
    assert find_forbidden(HTML) == [] and find_forbidden(CSS) == []
    assert not re.search(r"<script(?![^>]*\bsrc=)", HTML)
    assert not re.search(r"\son[a-z]+\s*=", HTML)
    assert not re.search(r"\sstyle\s*=", HTML)


def test_assets_reference_only_same_origin_paths():
    urls = re.findall(r"https?://[^\s\"']+", HTML + CSS + JS)
    assert urls == ["http://www.w3.org/2000/svg"]                    # the SVG namespace identifier, not a request
    refs = re.findall(r'(?:src|href)="([^"]+)"', HTML)
    assert sorted(refs) == ["/ui?asset=qa.css", "/ui?asset=qa.js"]  # the only two assets, served by GET /ui
    assert "/static/" not in HTML + JS + CSS


def test_synthetic_only_notice_is_present():
    assert "QA use with synthetic or non-PII test files only. Do not upload real documents." in HTML
    assert 'id="synthNotice"' in HTML and "hidden" not in re.search(r'<p id="synthNotice"[^>]*>', HTML).group(0)
    assert "Use synthetic files only on QA" in HTML


def test_pii_section_ids_exist_and_section_hidden_by_default():
    for i in ("piiSection", "piiTypes", "piiAll", "piiNone", "piiRaw", "piiRawWarning", "piiLimits", "piiTable",
              "piiPageStatus", "piiResults", "piiLegend", "showPii", "piiMsg", "piiBanner", "piiNote",
              "configCard", "barcodeOn", "keyHint", "inputCard"):
        assert f'id="{i}"' in HTML, i
    assert re.search(r'<fieldset id="piiSection"[^>]*\bhidden\b', HTML)       # shown by qa.js from the embedded config
    assert re.search(r'<div id="piiResults" hidden>', HTML)


def test_configure_card_is_clearly_titled_and_holds_the_pii_controls_and_the_server_placeholder():
    card = re.search(r'<section class="card" id="configCard" data-pii-config="__PII_CONFIG__">(.*?)</section>', HTML, re.S)
    assert card, "configuration block with the server-side placeholder"
    body = card.group(1)
    assert re.search(r'<h2 class="card-title">Configure what to detect</h2>', body)
    assert "always on" in re.search(r'id="barcodeOn"[^>]*>(.*?)</p>', body, re.S).group(1)
    for i in ("piiTypes", "piiAll", "piiNone", "piiRaw", "piiRawWarning", "piiMsg"):
        assert f'id="{i}"' in body, i
    assert HTML.count("__PII_CONFIG__") == 1 and 'id="sasUrl"' not in body    # the SAS URL stays with the input card


def test_key_hint_says_local_hosts_do_not_check_keys():
    hint = re.search(r'id="keyHint"[^>]*>(.*?)</p>', HTML, re.S).group(1)
    assert "Local hosts" in hint and "do not check the key" in hint and "only when this box is not empty" in hint


def test_no_input_in_the_page_has_a_checked_attribute_and_raw_is_disabled_in_markup():
    inputs = re.findall(r"<input\b[^>]*>", HTML)
    assert inputs and not [i for i in inputs if re.search(r"\bchecked\b", i)]
    assert re.search(r'<input id="piiRaw"[^>]*\bdisabled\b', HTML)


def test_raw_warning_mentions_synthetic_files_only():
    assert "synthetic files only" in re.search(r'id="piiRawWarning"[^>]*>(.*?)</p>', HTML, re.S).group(1).lower()


def test_css_defines_the_pii_classes_and_has_no_external_urls():
    for c in (".box.pii", ".tag.pii", ".pii-group", ".warn", ".chip.pii", ".hide-pii"):
        assert c in CSS, c
    assert "url(" not in CSS and "@import" not in CSS and "http" not in CSS


# --- request contract (names must match the server: src/barcode_detector/pii/request.py) -----------------------
def test_types_come_from_the_embedded_config_not_from_a_request():
    assert "pii-types" not in JS and "loadTypes" not in JS and "typesSeq" not in JS
    assert '$("key").onchange' not in JS and '$("key").oninput' not in JS     # no key-driven flow at all
    body = _function_body("loadConfig")
    assert '$("configCard").dataset.piiConfig' in body and "JSON.parse" in body
    assert "cfg.enabled === true" in body and "renderTypes(types)" in body
    assert "fetch(" not in body and "NOT_ENABLED" in body and "$(\"piiSection\").hidden = true" in body
    assert "PII detection is not enabled on this deployment" in JS
    assert re.search(r"^loadConfig\(\);", JS, re.M)                          # rendered at page load
    assert "r.status === 401 || r.status === 403" in JS and "The function key was rejected" in JS


def test_no_hard_coded_type_ids_in_qa_js():
    from barcode_detector.pii import list_types
    for t in list_types():
        assert t["id"] not in JS, t["id"]


def test_checkboxes_built_with_createElement_textContent_grouped_by_recall_and_never_ticked_in_render():
    body = _function_body("renderTypes")
    assert 'createElement("input")' in body and "textContent" in body and "recall" in body
    assert "checked" not in body
    assert "$(\"piiAll\").onclick" in JS and "$(\"piiNone\").onclick" in JS


def test_query_is_built_with_urlsearchparams_from_ticked_ids_with_server_parameter_names():
    body = _function_body("buildQuery")
    assert "URLSearchParams" in body and 'q.set("pii", ids.join(","))' in body
    assert 'q.set("pii_raw", "true")' in body and "$(\"piiRaw\").checked" in body
    assert 'q.set("images", "true")' in body                          # every request asks for the page pictures
    assert "if (ids.length)" in body and "return \"?\" + q.toString()" in body
    from barcode_detector.pii import request
    import inspect
    src = inspect.getsource(request)
    assert '"pii"' in src and '"pii_raw"' in src and '"true"' in src
    assert not re.search(r"[?&]code=|\"code\"|'code'", JS)           # the key never goes in a URL


def test_page_pictures_sit_under_the_svg_overlay_and_are_set_through_dom_properties():
    body = _function_body("buildPages")
    assert 'createElement("img")' in body and "data:image/png;base64," in body and ".src = " in body
    assert 'img.alt = "Page " + p.page' in body and "p.image" in body and "data_b64" in body
    assert body.index("wrap.appendChild(img)") < body.index("wrap.appendChild(svg)")     # picture first, SVG on top
    assert "setAttribute(\"src\"" not in JS and "innerHTML" not in JS
    assert "p.image.width_px + \" / \" + p.image.height_px" in body                     # wrapper follows the picture aspect
    assert 'svg.setAttribute("viewBox", "0 0 " + W + " " + H)' in body                  # boxes stay in points
    assert 'wrap.className = pic ? "wrap" : "wrap blank"' in body                       # blank sheet only without a picture
    assert "No page picture" in body                                                   # the fallback note


def test_the_old_blank_sheet_note_is_gone_and_the_pictures_are_described():
    assert "page picture itself is not shown" not in HTML and "page picture itself is not shown" not in JS
    assert "drawn over the page picture" in HTML


def test_withoutRaw_also_removes_the_page_pictures():
    body = _function_body("withoutRaw")
    assert "delete p.image" in body and "delete m.value" in body and "d.text = null" in body
    assert JS.count("withoutRaw(result)") == 2 and "JSON.stringify(result" not in JS


def test_wrapper_css_sizes_the_picture_to_the_width_and_overlay_fills_it():
    assert re.search(r"\.wrap img \{[^}]*width:100%[^}]*\}", CSS) and re.search(r"\.wrap svg \{[^}]*inset:0[^}]*\}", CSS)
    assert ".blank-note" in CSS


def test_the_only_requests_are_post_detect_and_the_storage_list_and_the_key_is_a_header_sent_only_when_typed():
    assert JS.count("fetch(") == 2 and JS.count('"x-functions-key"') == 2
    body = _function_body("detect")
    assert re.search(r'if \(key\) headers\["x-functions-key"\] = key;', body)           # only when the box is non-empty
    assert "query" in body and 'fetch((path || "/api/detect") + (query || "")' in JS
    listing = _function_body("listStorage")
    assert re.search(r'if \(key\) headers\["x-functions-key"\] = key;', listing)
    assert 'fetch("/api/storage/files", { headers })' in listing


def test_storage_blob_is_processed_through_the_storage_detect_route_and_list_refreshes():
    assert 'detect(null, query + "&name=" + encodeURIComponent(blobName), null, "/api/storage/detect")' in JS
    assert '$("blobRefresh").onclick = listStorage' in JS and "refreshS * 1000" in JS
    assert re.search(r'<select id="blob">', HTML) and 'id="blobRefresh"' in HTML and 'id="storageStatus"' in HTML


def test_no_free_text_pii_input():
    assert not re.search(r'<input[^>]*type="(text|search)"', HTML)


def test_raw_checkbox_enable_state_and_reset_after_every_process():
    assert "$(\"piiRaw\").disabled = !selectedIds().length" in JS
    assert re.search(r"finally \{ resetRaw\(\); clearSas\(\); busy\(false\); \}", JS)
    assert re.search(r'function resetRaw\(\) \{ \$\("piiRaw"\)\.checked = false; \$\("piiRaw"\)\.disabled = true;', JS)


# --- SAS URL input (FR-26) -------------------------------------------------------------------------------------
def test_sas_field_is_an_optional_password_input_with_a_label_and_no_default_value():
    tag = re.search(r'<input id="sasUrl"[^>]*>', HTML).group(0)
    assert 'type="password"' in tag and 'autocomplete="off"' in tag and 'spellcheck="false"' in tag
    assert "value=" not in tag and "required" not in tag and "name=" not in tag    # no form field name: never auto-saved
    assert re.search(r'<label for="sasUrl">SAS URL \(optional\)</label>', HTML)
    assert not re.search(r'<input[^>]*id="sasUrl"[^>]*type="(text|url|search)"', HTML)


def test_process_button_needs_only_a_file_a_sas_url_or_a_storage_blob_not_a_key():
    assert re.search(r'function refresh\(\) \{ \$\("process"\)\.disabled = !\(file \|\| sasValue\(\) \|\| blobName\); \}', JS)
    assert '$("sasUrl").oninput = refresh' in JS
    assert re.search(r'\$\("process"\)\.disabled = on \|\| !\(file \|\| sasValue\(\) \|\| blobName\)', _function_body("busy"))
    assert '$("key").value.trim() &&' not in JS


def test_a_sas_url_is_sent_as_json_to_the_same_endpoint_with_the_same_pii_query():
    assert 'JSON.stringify({ url })' in JS
    assert JS.count('"application/pdf"') == 1
    assert 'detect(JSON.stringify({ url }), query, "application/json")' in JS
    assert re.search(r'"Content-Type": ctype \|\| "application/pdf"', _function_body("detect"))
    assert JS.count('fetch((path || "/api/detect")') == 1                       # one endpoint, same query for both inputs
    assert JS.count("buildQuery();") == 1


def test_the_sas_url_is_cleared_after_every_process_and_never_persisted_or_displayed():
    assert re.search(r'function clearSas\(\) \{ \$\("sasUrl"\)\.value = ""; \}', JS)
    handler_src = re.search(r'\$\("process"\)\.onclick = async \(\) => \{(.*?)\n\};', JS, re.S).group(1)
    assert handler_src.index("clearSas()") < handler_src.index("await ")          # cleared before the request, not just after
    assert "const url = sasValue()" in handler_src
    for line in JS.splitlines():
        if "sasUrl" in line or "sasValue" in line or re.search(r"\burl\b", line):
            assert not re.search(r"textContent|innerText|setAttribute|dataset|\.title|\.href|\.src|download|"
                                 r"JSON\.stringify\(result|banner\(|piiMsg\(|\.append|href", line), line
    assert find_forbidden(JS) == []
    assert "url" not in _function_body("withoutRaw") and "url" not in _function_body("show")


def test_sas_help_text_names_read_only_short_lived_and_synthetic_only():
    text = re.search(r'id="sasHelp"[^>]*>(.*?)</p>', HTML, re.S).group(1).lower()
    assert "read-only" in text and "short-lived" in text and "synthetic" in text and "not stored" in text


def test_pii_table_status_texts_and_counts_only_banner():
    body = _function_body("showPii")
    for t in ("Raw value", "Masked value", "Confidence", "not available - scanned or no text layer", "not requested", "checked (", "error ("):
        assert t in body, t
    assert "counts" in body and "value_masked" in body
    assert "title" not in body                                        # no attribute copies of values
    assert "innerText" not in JS
    assert "limitations" in body and "free of personal information" in JS


def test_pii_boxes_use_separate_namespace_and_polygon_pt():
    assert "data-pii-box" in JS and "piiBox" in JS and '"box pii"' in JS
    assert "it.m.polygon_pt.map" in JS


def test_raw_json_panel_and_download_use_a_copy_without_value_fields():
    assert 'JSON.stringify(withoutRaw(result), null, 2)' in JS
    assert JS.count("withoutRaw(result)") == 2
    assert "delete m.value" in JS
    assert "JSON.stringify(result" not in JS
    assert 'a.download = "barcode-results.json"' in JS


def test_node_syntax_check_if_node_is_available():
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    assert subprocess.run([node, "--check", str(QA / "qa.js")], capture_output=True).returncode == 0


# --- server invariants -----------------------------------------------------------------------------------------
azf = pytest.importorskip("azure.functions")


def test_qa_served_file_set_and_csp_are_strict():
    import function_app
    assert set(function_app._QA_ASSETS) == {"qa.js", "qa.css"} and function_app._QA_HTML == "qa.html"
    assert "connect-src 'self'" in function_app._QA_CSP and "default-src 'self'" in function_app._QA_CSP
    assert "unsafe" not in function_app._QA_CSP and "http" not in function_app._QA_CSP


def test_function_app_has_exactly_the_expected_routes():
    from test_api import _builders
    routes = {fb.get_trigger().route for fb in _builders()}
    assert routes == {"api/detect", "api/health", "ui", "api/storage/files", "api/storage/detect"}


def test_qa_page_is_served_under_the_switch_with_the_config_block_and_not_otherwise(monkeypatch):
    from test_api import _call
    host = {"host": "idp-barcode-detector-qa.azurewebsites.net"}
    monkeypatch.delenv("BD_ENABLE_UI", raising=False)
    monkeypatch.delenv("BD_ENABLE_QA_PAGE", raising=False)
    assert _call("ui", "GET", "https://x.azurewebsites.net/ui", headers=host).status_code == 404
    monkeypatch.setenv("BD_ENABLE_QA_PAGE", "1")
    r = _call("ui", "GET", "https://x.azurewebsites.net/ui", headers=host)
    html = r.get_body().decode()
    assert r.status_code == 200 and 'id="piiSection"' in html and 'id="key"' in html and 'id="configCard"' in html
    js = _call("ui", "GET", "https://x.azurewebsites.net/ui?asset=qa.js", headers=host)
    assert js.status_code == 200 and b"/api/detect" in js.get_body() and b"/api/pii-types" not in js.get_body()


def test_comma_separated_ids_as_urlsearchparams_encodes_them_are_decoded_by_the_server(monkeypatch):
    from test_pii_api import _post
    monkeypatch.setenv("BD_ENABLE_PII", "1")
    monkeypatch.setenv("BD_ISOLATE", "0")
    body = json.loads(_post("/api/detect?pii=email%2Cphone&pii_raw=true").get_body())
    assert body["pii"]["requested_types"] == ["email", "phone"] and body["pii"]["raw_values"] is True


def test_local_ui_files_do_not_reference_pii():
    for name in ("simple.html", "simple.js", "review.html", "review.js"):
        assert "pii" not in (ROOT / "ui" / name).read_text(encoding="utf-8").lower(), name
