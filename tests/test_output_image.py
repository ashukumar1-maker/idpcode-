"""POST /api/detect?output=image: a PNG of one page with the detected areas drawn (boxes and numbers only, never text).

Colours (BGR in the decoded array) match the QA page: decoded green, undecoded orange, numeric line blue, PII magenta."""
import json
import logging
from urllib.parse import quote

import cv2
import numpy as np
import pytest

from pdfgen import Page, barcode_matrix, build_pdf

azf = pytest.importorskip("azure.functions")
import function_app  # noqa: E402
from barcode_detector.adapters import handler  # noqa: E402
from barcode_detector.config import Config  # noqa: E402

GREEN, ORANGE, BLUE, MAGENTA = (80, 161, 18), (10, 113, 232), (220, 111, 29), (211, 38, 192)   # BGR of #12a150 etc.
EMAIL = "jane.doe@example.test"
QR_TEXT = "CANARY-IMG-QR-5521"
SAS = "https://zqimg.blob.core.windows.net/synthetic/f.pdf?sv=2024-11-04&sig=ZQIMGSIG"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("BD_ISOLATE", "0")
    monkeypatch.delenv("BD_ENABLE_URL_INPUT", raising=False)
    monkeypatch.delenv("BD_ENABLE_PII", raising=False)


@pytest.fixture
def pii_on(monkeypatch):
    monkeypatch.setenv("BD_ENABLE_PII", "1")


def qr_page(**kw):
    pg = Page(**kw)
    pg.image(barcode_matrix("QRCode", QR_TEXT), 100, 300, 90, 90)
    return pg


def rich_pdf():
    """QR (decoded), a damaged Code128 (found, not readable), an OCR numeric line, and an e-mail in the text layer."""
    m = barcode_matrix("Code128", "DAMAGED-128").copy()
    cols = m.shape[1]
    m[:, cols // 3: cols // 3 + 6] = 255 - m[:, cols // 3: cols // 3 + 6]
    pg = qr_page()
    pg.image(np.repeat(m[:1], 40, axis=0), 100, 500, 240, 60)
    for i in range(6):
        pg.text(40, 60 + i * 14, 10, "Statement text line that fills the text layer for the page")
    pg.text(72, 200, 12, "Email: " + EMAIL + " and more statement words")
    pg.text(100, 700, 12, "0123456789 0123456789 0123", font="OCRB")
    return build_pdf([pg])


def post(query, body=None, ctype="application/pdf"):
    url = "/api/detect" + (("?" + query) if query else "")
    req = azf.HttpRequest(method="POST", url=url, body=rich_pdf() if body is None else body, headers={"content-type": ctype})
    return function_app.detect._function.get_user_function()(req)


def err(r):
    return json.loads(r.get_body())["error"]


def decode(r):
    body = r.get_body()
    assert body[:8] == b"\x89PNG\r\n\x1a\n"
    return cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)


def coords(pdf, query=""):
    """The JSON coordinates for the same document (the existing contract), for locating marks."""
    return handler.handle_detect(pdf, "application/pdf", Config(isolate=False), query={})[1]


def near(img, colour, x, y, r=3):
    h, w = img.shape[:2]
    x0, x1, y0, y1 = max(0, int(x) - r), min(w, int(x) + r + 1), max(0, int(y) - r), min(h, int(y) + r + 1)
    return bool(np.all(img[y0:y1, x0:x1] == colour, axis=2).any())


def edge_marks(img, colour, bbox, scale):
    """True when the colour is present at the middle of the bottom edge and the right edge of the box."""
    b = bbox
    return (near(img, colour, (b["x"] + b["width"] / 2) * scale, (b["y"] + b["height"]) * scale)
            and near(img, colour, (b["x"] + b["width"]) * scale, (b["y"] + b["height"] / 2) * scale))


def kind(d):
    return "other" if d["type"] == "other" else ("decoded" if d["decoded"] else "undecoded")


# ---------------------------------------------------------------------------------------------- the picture
def test_image_has_png_signature_headers_and_the_expected_size():
    r = post("output=image&page=1&dpi=110")
    pg = coords(rich_pdf())["pages"][0]
    assert r.status_code == 200 and r.mimetype == "image/png"
    assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Content-Type-Options"] == "nosniff"
    img = decode(r)
    assert abs(img.shape[1] - pg["width_pt"] * 110 / 72) <= 1.5 and abs(img.shape[0] - pg["height_pt"] * 110 / 72) <= 1.5
    assert r.headers["X-BD-Page"] == "1" and r.headers["X-BD-Page-Count"] == "1"
    assert r.headers["X-BD-Detections"] == str(len(pg["detections"]))
    assert {k for k in r.headers.keys() if k.startswith("X-BD-")} == {"X-BD-Page", "X-BD-Page-Count", "X-BD-Detections"}


def test_defaults_are_page_1_and_dpi_110():
    a, b = post("output=image"), post("output=image&page=1&dpi=110")
    assert decode(a).shape == decode(b).shape and a.get_body() == b.get_body()


@pytest.mark.parametrize("dpi", [40, 72, 144, 200])
def test_size_follows_the_requested_dpi(dpi):
    img = decode(post(f"output=image&dpi={dpi}"))
    assert abs(img.shape[1] - 522 * dpi / 72) <= 1.5 and abs(img.shape[0] - 1008 * dpi / 72) <= 1.5


def test_decimal_dpi_is_accepted():
    img = decode(post("output=image&dpi=99.5"))
    assert abs(img.shape[1] - 522 * 99.5 / 72) <= 1.5


def test_every_kind_of_detection_is_drawn_in_its_colour_at_its_box():
    pdf = rich_pdf()
    res = coords(pdf)
    dets = res["pages"][0]["detections"]
    assert {kind(d) for d in dets} == {"decoded", "undecoded", "other"}, [kind(d) for d in dets]
    img = decode(post("output=image&dpi=110"))
    s = 110 / 72
    colours = {"decoded": GREEN, "undecoded": ORANGE, "other": BLUE}
    for d in dets:
        assert edge_marks(img, colours[kind(d)], d["bbox_pt"], s), (kind(d), d["bbox_pt"])
    assert not np.all(img == MAGENTA, axis=2).any()            # no PII requested: no PII colour anywhere


def test_a_numbered_label_sits_at_the_top_left_of_each_box():
    img = decode(post("output=image&dpi=110"))
    s = 110 / 72
    d = next(x for x in coords(rich_pdf())["pages"][0]["detections"] if kind(x) == "decoded")
    x0, y0 = int(d["bbox_pt"]["x"] * s), int(d["bbox_pt"]["y"] * s)
    strip = img[max(0, y0 - 14): y0, x0: x0 + 24]
    assert np.all(strip == GREEN, axis=2).sum() > 40            # filled label plate above the box
    assert np.all(strip == (255, 255, 255), axis=2).any()       # the number itself


def test_drawn_boxes_do_not_cover_the_page_elsewhere():
    img = decode(post("output=image&dpi=110"))
    assert tuple(img[5, 5]) == (255, 255, 255) and tuple(img[-5, -5]) == (255, 255, 255)


@pytest.mark.parametrize("page_kw,at,label", [({"rotate": 90, "width": 300, "height": 400}, (60, 90), "rotated"),
                                              ({"rotate": 270, "width": 300, "height": 400}, (60, 90), "rotated270"),
                                              ({"crop": (50, 200, 320, 400)}, (100, 300), "cropped"),
                                              ({"rotate": 90, "crop": (20, 30, 240, 350), "width": 300, "height": 400}, (60, 90), "both")])
def test_rotated_and_cropped_pages_are_marked_where_the_barcode_is(page_kw, at, label):
    pg = Page(**page_kw)
    pg.image(barcode_matrix("QRCode", "ROT-1"), at[0], at[1], 90, 90)
    pdf = build_pdf([pg])
    res = coords(pdf)["pages"][0]
    det = [d for d in res["detections"] if d["decoded"]]
    assert len(det) == 1, label
    r = post("output=image&dpi=100", pdf)
    img = decode(r)
    s = 100 / 72
    assert abs(img.shape[1] - res["width_pt"] * s) <= 1.5 and abs(img.shape[0] - res["height_pt"] * s) <= 1.5, label
    assert edge_marks(img, GREEN, det[0]["bbox_pt"], s), label
    # independent of the overlay: the dark barcode pixels of the page itself lie in the marked box
    dark = np.all(img < 60, axis=2)
    ys, xs = np.nonzero(dark)
    b = det[0]["bbox_pt"]
    assert abs(xs.min() - b["x"] * s) <= 8 and abs(xs.max() - (b["x"] + b["width"]) * s) <= 8, label
    assert abs(ys.min() - b["y"] * s) <= 8 and abs(ys.max() - (b["y"] + b["height"]) * s) <= 8, label


def test_second_page_of_a_two_page_document():
    p2 = Page(300, 400)
    p2.image(barcode_matrix("QRCode", "PAGE-TWO"), 50, 60, 80, 80)
    pdf = build_pdf([qr_page(), p2])
    res = coords(pdf)
    r = post("output=image&page=2&dpi=100", pdf)
    img = decode(r)
    assert r.headers["X-BD-Page"] == "2" and r.headers["X-BD-Page-Count"] == "2" and r.headers["X-BD-Detections"] == "1"
    assert abs(img.shape[1] - 300 * 100 / 72) <= 1.5
    assert edge_marks(img, GREEN, res["pages"][1]["detections"][0]["bbox_pt"], 100 / 72)


def test_the_default_isolated_worker_path_also_works(monkeypatch):
    monkeypatch.delenv("BD_ISOLATE")
    r = post("output=image")
    assert r.status_code == 200 and decode(r).shape[1] > 700


# ---------------------------------------------------------------------------------------------- PII marks
def test_pii_matches_are_drawn_magenta_only_when_requested(pii_on):
    res = handler.handle_detect(rich_pdf(), "application/pdf", Config(isolate=False, enable_pii=True), query={"pii": ["email"]})[1]
    matches = res["pages"][0]["pii"]["matches"]
    assert len(matches) == 1
    img = decode(post("output=image&dpi=110&pii=email"))
    assert edge_marks(img, MAGENTA, matches[0]["bbox_pt"], 110 / 72)
    assert any(edge_marks(img, GREEN, d["bbox_pt"], 110 / 72) for d in res["pages"][0]["detections"] if kind(d) == "decoded")
    assert not np.all(decode(post("output=image&dpi=110")) == MAGENTA, axis=2).any()


def test_pii_requested_without_matches_draws_no_magenta(pii_on):
    img = decode(post("output=image&pii=iban"))
    assert not np.all(img == MAGENTA, axis=2).any()


def test_pii_all_and_pii_raw_work_with_image_and_the_raw_value_is_never_in_the_picture(pii_on):
    r = post("output=image&pii=all&pii_raw=true")
    assert r.status_code == 200 and r.mimetype == "image/png"
    assert EMAIL.encode() not in r.get_body() and b"jane" not in r.get_body() and QR_TEXT.encode() not in r.get_body()


def test_pii_request_with_the_switch_off_is_still_400_pii_not_enabled():
    r = post("output=image&pii=email")
    assert r.status_code == 400 and err(r)["code"] == "pii_not_enabled"


def test_the_picture_has_no_text_chunks_and_text_is_not_drawn():
    body = post("output=image").get_body()
    for chunk in (b"tEXt", b"iTXt", b"zTXt"):
        assert chunk not in body
    plain = post("output=image").get_body()
    assert plain == body                                      # deterministic: nothing request-specific in the bytes


def test_a_page_without_detections_is_still_returned():
    r = post("output=image", build_pdf([Page(200, 200)]))
    assert r.status_code == 200 and r.headers["X-BD-Detections"] == "0"
    assert tuple(decode(r)[3, 3]) == (255, 255, 255)


# ---------------------------------------------------------------------------------------------- SAS URL body
def _json_body():
    return json.dumps({"url": SAS}).encode()


def test_image_works_with_the_sas_url_body_via_the_injected_fetcher(monkeypatch):
    seen = []
    cfg = Config(isolate=False, enable_url_input=True)
    status, out = handler.handle_detect_image(_json_body(), "application/json", cfg, {"output": ["image"], "dpi": ["90"]},
                                              fetcher=lambda url, c: seen.append(url) or rich_pdf())
    assert status == 200 and seen == [SAS]
    assert out.png[:8] == b"\x89PNG\r\n\x1a\n" and out.page == 1 and out.page_count == 1 and out.detections >= 3
    assert SAS.encode() not in out.png and b"ZQIMGSIG" not in out.png


def test_function_route_with_a_sas_body_returns_an_image_and_logs_no_url(monkeypatch, caplog, capfd):
    from barcode_detector.adapters import fetch_url
    monkeypatch.setenv("BD_ENABLE_URL_INPUT", "1")
    monkeypatch.setattr(fetch_url, "fetch", lambda url, cfg: rich_pdf())
    caplog.set_level(logging.DEBUG)
    r = post("output=image&page=1&dpi=100", _json_body(), "application/json")
    assert r.status_code == 200 and r.mimetype == "image/png"
    out = capfd.readouterr()
    everything = caplog.text + out.out + out.err + "".join(f"{k}={v}" for k, v in r.headers.items())
    assert "ZQIMGSIG" not in everything and "zqimg" not in everything and "output=image" in caplog.text
    assert b"zqimg" not in r.get_body()


def test_invalid_dpi_with_a_sas_body_is_rejected_before_any_fetch():
    def boom(url, cfg):
        raise AssertionError("fetched before validating")
    cfg = Config(isolate=False, enable_url_input=True)
    status, body = handler.handle_detect_image(_json_body(), "application/json", cfg, {"output": ["image"], "dpi": ["5"]}, fetcher=boom)
    assert status == 400 and body["error"]["code"] == "invalid_dpi"
    assert "ZQIMGSIG" not in json.dumps(body)


# ---------------------------------------------------------------------------------------------- invalid values
@pytest.mark.parametrize("query,code", [
    ("output=bogus", "invalid_output"), ("output=", "invalid_output"), ("output=IMAGE", "invalid_output"),
    ("output=image&output=json", "invalid_output"), ("output=json&output=json", "invalid_output"),
    ("output=image&page=0", "invalid_page"), ("output=image&page=abc", "invalid_page"), ("output=image&page=1.5", "invalid_page"),
    ("output=image&page=-1", "invalid_page"), ("output=image&page=", "invalid_page"), ("output=image&page=1&page=1", "invalid_page"),
    ("output=image&page=%201", "invalid_page"), ("output=image&page=99999999999", "invalid_page"),
    ("output=image&page=2", "invalid_page"),                    # outside 1..page_count (known only after detection)
    ("output=image&dpi=39", "invalid_dpi"), ("output=image&dpi=201", "invalid_dpi"), ("output=image&dpi=abc", "invalid_dpi"),
    ("output=image&dpi=", "invalid_dpi"), ("output=image&dpi=nan", "invalid_dpi"), ("output=image&dpi=inf", "invalid_dpi"),
    ("output=image&dpi=1e2", "invalid_dpi"), ("output=image&dpi=-110", "invalid_dpi"), ("output=image&dpi=110&dpi=120", "invalid_dpi"),
    ("output=json&dpi=5", "invalid_dpi"), ("output=json&page=abc", "invalid_page"),
])
def test_invalid_values_give_the_fixed_400_codes(query, code):
    r = post(query)
    assert r.status_code == 400 and err(r)["code"] == code, (query, r.status_code, r.get_body())
    assert r.mimetype == "application/json" and r.headers["Cache-Control"] == "no-store"


def test_error_bodies_never_echo_the_input():
    for q in ("output=ZQCANARY1", "output=image&page=ZQCANARY2", "output=image&dpi=ZQCANARY3"):
        assert "ZQCANARY" not in post(q).get_body().decode()


def test_options_are_validated_before_any_pdf_work(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("PDF work happened before validation")
    monkeypatch.setattr(handler, "detect_isolated", boom)
    for q, code in (("output=bogus", "invalid_output"), ("output=image&page=x", "invalid_page"), ("output=image&dpi=1", "invalid_dpi")):
        r = post(q, b"not a pdf at all")
        assert r.status_code == 400 and err(r)["code"] == code


def test_a_bad_pdf_with_valid_image_options_keeps_the_existing_errors():
    r = post("output=image", b"not a pdf at all")
    assert r.status_code == 422 and err(r)["code"] == "invalid_pdf"
    r = post("output=image", b"")
    assert r.status_code == 400 and err(r)["code"] == "empty_body"


def test_page_not_available_is_422_when_the_page_was_not_processed_or_errored(monkeypatch):
    from barcode_detector.pipeline import assemble
    ok = {"page": 1, "status": "ok", "width_pt": 100, "height_pt": 100, "detections": [], "other_lines": "checked",
          "pii": {"status": "not_requested"}}
    bad = {"page": 2, "status": "error", "error_code": "page_failed", "detections": [], "other_lines": "not_available"}
    cfg = Config(isolate=False)
    monkeypatch.setattr(handler, "detect_isolated", lambda data, c, p=None: assemble(3, [ok, bad], c, 1.0, p))
    pdf = build_pdf([Page(100, 100), Page(100, 100), Page(100, 100)])
    for page in ("2", "3"):                                    # 2: errored, 3: not processed
        r = post(f"output=image&page={page}", pdf)
        assert r.status_code == 422 and err(r)["code"] == "page_not_available", page
        assert r.mimetype == "application/json"
    assert post("output=image&page=1", pdf).status_code == 200


def test_render_failure_is_500_with_a_constant_message(monkeypatch, caplog):
    from barcode_detector import overlay

    def boom(*a, **k):
        raise RuntimeError("CANARY-RENDER-TEXT " + SAS)
    monkeypatch.setattr(overlay, "render_overlay", boom)
    caplog.set_level(logging.DEBUG)
    r = post("output=image")
    assert r.status_code == 500 and err(r)["code"] == "render_failed"
    assert "CANARY" not in r.get_body().decode() + caplog.text and "ZQIMGSIG" not in caplog.text
    assert err(r)["message"] == "The page image could not be rendered."


def test_raster_cap_reduces_the_dpi_and_the_marks_follow_the_effective_dpi():
    from barcode_detector import overlay
    pdf = rich_pdf()
    res = handler.handle_detect(pdf, "application/pdf", Config(isolate=False), query={})[1]
    png = overlay.render_overlay(pdf, Config(isolate=False, max_raster_px=200_000), res, 1, 200)
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[0] * img.shape[1] <= 200_000 * 1.05
    s = img.shape[1] / 522
    d = next(x for x in res["pages"][0]["detections"] if kind(x) == "decoded")
    assert edge_marks(img, GREEN, d["bbox_pt"], s)


# ---------------------------------------------------------------------------------------------- logs and privacy
def test_privacy_canary_image_mode_leaks_no_values_or_urls(pii_on, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    pdf = rich_pdf()
    r = post("output=image&pii=all&pii_raw=true", pdf)
    post("output=image&page=9", pdf)                           # error paths too
    post("output=image", b"%PDF-1.4 " + QR_TEXT.encode())
    assert r.status_code == 200
    out = capfd.readouterr()
    logs = caplog.text + out.out + out.err
    headers = "".join(f"{k}={v}" for k, v in r.headers.items())
    for secret in (QR_TEXT, EMAIL, "jane.doe", "DAMAGED-128"):
        assert secret not in logs and secret not in headers and secret.encode() not in r.get_body(), secret
    assert "output=image" in logs


def test_json_default_is_byte_identical_to_the_serialised_result(monkeypatch):
    canned = {"schema_version": "1.1", "page_count": 1, "complete": True, "render_dpi": 300, "elapsed_s": 0.5,
              "pii": {"requested_types": [], "raw_values": False, "ruleset_version": "r1"},
              "pages": [{"page": 1, "status": "ok", "detections": [], "other_lines": "checked", "pii": {"status": "not_requested"}}]}
    monkeypatch.setattr(handler, "detect_isolated", lambda data, cfg, pii=None: canned)
    expected = handler.to_json(canned).encode()
    for q in ("", "output=json", "output=json&page=1&dpi=110"):
        r = post(q, build_pdf([Page(100, 100)]))
        assert r.status_code == 200 and r.get_body() == expected, q
        assert r.mimetype == "application/json" and r.headers["Cache-Control"] == "no-store"
        assert "X-BD-Page" not in r.headers


def test_handle_detect_signature_and_return_are_unchanged():
    status, body = handler.handle_detect(rich_pdf(), "application/pdf", Config(isolate=False))
    assert status == 200 and isinstance(body, dict) and body["schema_version"] == "1.1"
    status, body = handler.handle_detect(rich_pdf(), "application/pdf", Config(isolate=False), query={"output": ["bogus"]})
    assert status == 400 and body["error"]["code"] == "invalid_output"


def test_json_log_line_names_the_output_mode(caplog):
    caplog.set_level(logging.INFO)
    post("")
    assert "output=json" in caplog.text and "input=body" in caplog.text


def test_unrelated_query_parameters_are_ignored_for_image_output():
    assert post("code=ZQKEY&foo=bar&output=image").status_code == 200
    assert "ZQKEY" not in quote(post("code=ZQKEY&output=image").get_body().decode("latin-1"))


# ====================================================================================================================
# images=true: page pictures embedded in the JSON response (change-endpoints-and-render.md section 3b)
# ====================================================================================================================
import base64  # noqa: E402
import time  # noqa: E402


def jpost(query, body=None, ctype="application/pdf"):
    r = post(query, body, ctype)
    return r, (json.loads(r.get_body()) if r.mimetype == "application/json" else None)


def png_of(page):
    raw = base64.b64decode(page["image"]["data_b64"], validate=True)
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    return cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)


def strip_images(res):
    return {**res, "pages": [{k: v for k, v in p.items() if k != "image"} for p in res["pages"]]}


def test_parse_output_images_defaults_and_dpi_rule():
    from barcode_detector.output import parse_output
    assert parse_output(None).images is False and parse_output({}).dpi == 110.0
    assert parse_output({"images": ["false"]}).images is False and parse_output({"images": ["false"]}).dpi == 110.0
    o = parse_output({"images": ["true"]})
    assert o.images is True and o.dpi == 100.0 and o.output == "json"
    assert parse_output({"images": ["true"], "dpi": ["150"]}).dpi == 150.0
    assert parse_output({"images": ["false"], "output": ["image"]}).image is True


@pytest.mark.parametrize("query", [
    "images=yes", "images=TRUE", "images=True", "images=1", "images=0", "images=", "images=true&images=true",
    "images=false&images=true", "images=true&output=image", "images=true&output=image&page=1", "images=%20true",
    "images=truetruetruetruetrue",
])
def test_invalid_images_values_give_400_invalid_images(query):
    r = post(query)
    assert r.status_code == 400 and err(r)["code"] == "invalid_images", (query, r.status_code)
    assert r.mimetype == "application/json" and "ZQ" not in r.get_body().decode()


def test_invalid_images_message_never_echoes_input():
    assert "ZQCANARY" not in post("images=ZQCANARY").get_body().decode()
    assert err(post("images=ZQCANARY"))["code"] == "invalid_images"


def test_images_with_a_bad_dpi_is_invalid_dpi_and_images_false_with_output_image_still_works():
    assert err(post("images=true&dpi=5"))["code"] == "invalid_dpi"
    assert err(post("images=true&dpi=201"))["code"] == "invalid_dpi"
    r = post("images=false&output=image")
    assert r.status_code == 200 and r.mimetype == "image/png"


def test_images_options_are_validated_before_any_pdf_work(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("PDF work happened before validation")
    monkeypatch.setattr(handler, "detect_isolated", boom)
    for q in ("images=maybe", "images=true&output=image", "images=true&dpi=1"):
        assert post(q, b"not a pdf").status_code == 400


def test_images_true_adds_a_decodable_png_to_each_ok_page_with_the_documented_fields():
    p2 = Page(300, 400)
    p2.image(barcode_matrix("QRCode", "PAGE-TWO"), 50, 60, 80, 80)
    pdf = build_pdf([qr_page(), p2])
    r, res = jpost("images=true", pdf)
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store" and res["schema_version"] == "1.1"
    assert [p["status"] for p in res["pages"]] == ["ok", "ok"]
    for p in res["pages"]:
        im = p["image"]
        assert list(im) == ["mime", "dpi", "width_px", "height_px", "data_b64"] and im["mime"] == "image/png"
        pic = png_of(p)
        assert (pic.shape[1], pic.shape[0]) == (im["width_px"], im["height_px"])
        assert abs(im["width_px"] - p["width_pt"] * im["dpi"] / 72) <= 1.5
        assert abs(im["height_px"] - p["height_pt"] * im["dpi"] / 72) <= 1.5
    assert res["pages"][0]["image"]["dpi"] == 100 and res["pages"][1]["image"]["dpi"] == 100


def test_images_true_with_a_requested_dpi_uses_it():
    _, res = jpost("images=true&dpi=150")
    im = res["pages"][0]["image"]
    assert im["dpi"] == 150 and abs(im["width_px"] - 522 * 150 / 72) <= 1.5


def test_pages_that_are_not_ok_get_no_image(monkeypatch):
    from barcode_detector.pipeline import assemble
    ok = {"page": 1, "status": "ok", "width_pt": 100, "height_pt": 100, "detections": [], "other_lines": "checked",
          "pii": {"status": "not_requested"}}
    bad = {"page": 2, "status": "error", "error_code": "page_failed", "detections": [], "other_lines": "not_available"}
    monkeypatch.setattr(handler, "detect_isolated", lambda data, c, p=None: assemble(3, [ok, bad], c, 1.0, p))
    r, res = jpost("images=true", build_pdf([Page(100, 100)] * 3))
    assert r.status_code == 200
    assert "image" in res["pages"][0] and all("image" not in p for p in res["pages"][1:])


def test_default_and_images_false_responses_are_byte_identical_and_images_true_only_adds_the_field(monkeypatch):
    canned = {"schema_version": "1.1", "page_count": 1, "complete": True, "render_dpi": 300, "elapsed_s": 0.5,
              "pii": {"requested_types": [], "raw_values": False, "ruleset_version": "r1"},
              "pages": [{"page": 1, "status": "ok", "width_pt": 100, "height_pt": 100, "detections": [],
                         "other_lines": "checked", "pii": {"status": "not_requested"}}]}
    monkeypatch.setattr(handler, "detect_isolated", lambda data, cfg, pii=None: canned)
    expected = handler.to_json(canned).encode()
    pdf = build_pdf([Page(100, 100)])
    for q in ("", "images=false", "output=json&images=false"):
        assert post(q, pdf).get_body() == expected, q
    res = json.loads(post("images=true", pdf).get_body())
    assert "image" in res["pages"][0] and strip_images(res) == canned
    assert "image" not in canned["pages"][0]                    # the detection result itself is never mutated


def test_images_true_changes_nothing_else_in_the_response():
    pdf = rich_pdf()
    base_res = json.loads(post("", pdf).get_body())
    with_img = strip_images(json.loads(post("images=true", pdf).get_body()))
    for d in (base_res, with_img):
        d.pop("elapsed_s")
        for p in d["pages"]:
            p.pop("elapsed_s")                                    # timings differ between runs, nothing else may
    assert base_res == with_img


def test_the_picture_is_plain_while_output_image_has_the_marks():
    pdf = rich_pdf()
    res = json.loads(post("images=true&dpi=110", pdf).get_body())
    pic = png_of(res["pages"][0])
    s = res["pages"][0]["image"]["width_px"] / res["pages"][0]["width_pt"]
    dets = res["pages"][0]["detections"]
    assert {kind(d) for d in dets} == {"decoded", "undecoded", "other"}
    marked = decode(post("output=image&dpi=110", pdf))
    assert marked.shape == pic.shape
    colours = {"decoded": GREEN, "undecoded": ORANGE, "other": BLUE}
    for d in dets:
        assert edge_marks(marked, colours[kind(d)], d["bbox_pt"], s)
        assert not edge_marks(pic, colours[kind(d)], d["bbox_pt"], s), kind(d)       # plain render: no marks
    for c in (GREEN, ORANGE, BLUE, MAGENTA):
        assert not np.all(pic == c, axis=2).any()
    assert tuple(pic[5, 5]) == (255, 255, 255)


def test_images_works_with_pii_and_the_picture_has_no_magenta(pii_on):
    r, res = jpost("images=true&pii=email")
    assert r.status_code == 200 and len(res["pages"][0]["pii"]["matches"]) == 1
    assert not np.all(png_of(res["pages"][0]) == MAGENTA, axis=2).any()
    r2, res2 = jpost("images=true&pii=all&pii_raw=true")
    assert r2.status_code == 200 and "image" in res2["pages"][0]


def test_images_works_with_the_sas_url_body_via_the_injected_fetcher():
    seen = []
    cfg = Config(isolate=False, enable_url_input=True)
    status, out = handler.handle_detect(_json_body(), "application/json", cfg, {"images": ["true"], "dpi": ["90"]},
                                        fetcher=lambda url, c: seen.append(url) or rich_pdf())
    assert status == 200 and seen == [SAS]
    im = out["pages"][0]["image"]
    assert im["dpi"] == 90 and png_of(out["pages"][0]).shape[1] == im["width_px"]
    assert "ZQIMGSIG" not in json.dumps({k: v for k, v in out.items() if k != "pages"}) and "zqimg" not in json.dumps(strip_images(out))


def test_function_route_with_a_sas_body_and_images_true(monkeypatch):
    from barcode_detector.adapters import fetch_url
    monkeypatch.setenv("BD_ENABLE_URL_INPUT", "1")
    monkeypatch.setattr(fetch_url, "fetch", lambda url, cfg: rich_pdf())
    r, res = jpost("images=true", _json_body(), "application/json")
    assert r.status_code == 200 and "image" in res["pages"][0]
    assert "zqimg" not in r.get_body().decode() and "ZQIMGSIG" not in r.get_body().decode()


def test_images_with_a_sas_body_and_bad_option_is_rejected_before_any_fetch():
    def boom(url, cfg):
        raise AssertionError("fetched before validating")
    cfg = Config(isolate=False, enable_url_input=True)
    status, body = handler.handle_detect(_json_body(), "application/json", cfg, {"images": ["yes"]}, fetcher=boom)
    assert status == 400 and body["error"]["code"] == "invalid_images"


def test_a_render_failure_on_one_page_omits_only_that_image(monkeypatch, caplog):
    from barcode_detector import overlay
    real = overlay.render_plain

    def flaky(data, cfg, page_no, dpi):
        if page_no == 2:
            raise RuntimeError("CANARY-PLAIN-RENDER " + SAS)
        return real(data, cfg, page_no, dpi)
    monkeypatch.setattr(overlay, "render_plain", flaky)
    caplog.set_level(logging.DEBUG)
    r, res = jpost("images=true", build_pdf([Page(200, 200), Page(200, 200), Page(200, 200)]))
    assert r.status_code == 200 and [("image" in p) for p in res["pages"]] == [True, False, True]
    assert "CANARY" not in r.get_body().decode() + caplog.text and "ZQIMGSIG" not in caplog.text


def test_total_render_failure_still_returns_the_coordinates(monkeypatch):
    from barcode_detector import overlay

    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(overlay, "render_plain", boom)
    r, res = jpost("images=true")
    assert r.status_code == 200 and "image" not in res["pages"][0] and res["pages"][0]["detections"]


def test_images_are_rendered_in_this_process_one_page_at_a_time(monkeypatch):
    from barcode_detector import overlay
    calls = []
    real = overlay.render_plain
    monkeypatch.setattr(overlay, "render_plain", lambda d, c, n, dpi: calls.append(n) or real(d, c, n, dpi))
    jpost("images=true", build_pdf([Page(100, 100)] * 3))
    assert calls == [1, 2, 3]


def test_the_raster_cap_applies_to_embedded_pictures_and_reports_the_effective_dpi():
    from barcode_detector import overlay
    pdf = rich_pdf()
    cfg = Config(isolate=False, max_raster_px=200_000)
    out = overlay.render_plain(pdf, cfg, 1, 200)
    png, w, h, dpi = out
    assert w * h <= 200_000 * 1.05 and dpi < 200 and abs(w - 522 * dpi / 72) <= 1.5
    status, res = handler.handle_detect(pdf, "application/pdf", cfg, {"images": ["true"], "dpi": ["200"]})
    im = res["pages"][0]["image"]
    assert status == 200 and im["width_px"] * im["height_px"] <= 200_000 * 1.05 and im["dpi"] < 200
    assert abs(im["width_px"] - 522 * im["dpi"] / 72) <= 1.5


def test_twenty_pages_stay_reasonable():
    pages = []
    for i in range(20):
        pg = Page()
        pg.text(72, 100, 12, "Synthetic page %d with some plain text" % i)
        pages.append(pg)
    t0 = time.monotonic()
    r, res = jpost("images=true", build_pdf(pages))
    assert r.status_code == 200 and len(res["pages"]) == 20 and all("image" in p for p in res["pages"])
    assert len(r.get_body()) < 4_000_000 and time.monotonic() - t0 < 60


def test_privacy_canary_images_mode(pii_on, caplog, capfd, monkeypatch):
    from barcode_detector.adapters import fetch_url
    monkeypatch.setenv("BD_ENABLE_URL_INPUT", "1")
    monkeypatch.setattr(fetch_url, "fetch", lambda url, cfg: rich_pdf())
    caplog.set_level(logging.DEBUG)
    r1, res1 = jpost("images=true&pii=all")
    r2, res2 = jpost("images=true&pii=all&pii_raw=true")
    r3, res3 = jpost("images=true", _json_body(), "application/json")
    jpost("images=true&output=image")
    assert r1.status_code == r2.status_code == r3.status_code == 200
    out = capfd.readouterr()
    logs = caplog.text + out.out + out.err
    for res in (res1, res2, res3):
        assert res["pages"][0]["image"]["data_b64"][:80] not in logs
    for secret in (QR_TEXT, EMAIL, "jane.doe", "DAMAGED-128", "ZQIMGSIG", "zqimg", "data_b64"):
        assert secret not in logs, secret
    non_image = json.dumps(strip_images(res1))
    assert EMAIL not in non_image and "ZQIMGSIG" not in non_image and "zqimg" not in non_image
    assert "ZQIMGSIG" not in json.dumps(strip_images(res3)) and "images=true" in logs
    for res in (res1, res2, res3):                                # a picture carries no text chunks
        raw = base64.b64decode(res["pages"][0]["image"]["data_b64"])
        assert all(c not in raw for c in (b"tEXt", b"iTXt", b"zTXt")) and EMAIL.encode() not in raw
