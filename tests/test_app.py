"""Runs the Streamlit screen without a browser."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from byteora import capture, ocr
from tools.make_sample_label import LABEL, make_label
from test_byteora import jpeg

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def separate_debug_folder(monkeypatch, tmp_path):
    """Tests must not overwrite the user's saved troubleshooting photo."""
    monkeypatch.setenv("BYTEORA_DEBUG_FOLDER", str(tmp_path / "debug"))
    monkeypatch.setenv("BYTEORA_HOSTED", "0")  # the laptop version, unless a test says


def test_hosted_version(monkeypatch):
    monkeypatch.setenv("BYTEORA_HOSTED", "1")
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert "Scan label" in app.button[0].label
    assert any("Take or upload" in info.value for info in app.info)
    assert not app.get("camera_input")  # closed until the button is pressed
    app.button[0].click().run()
    assert not app.exception and app.get("camera_input")
    app.button[0].click().run()
    assert not app.get("camera_input")


def run_scan(monkeypatch, fetch, text=LABEL):
    monkeypatch.setattr(capture, "fetch_photo", fetch)
    monkeypatch.setattr(ocr, "detect_orientation", lambda image: 0)
    monkeypatch.setattr(ocr, "extract_rows", lambda image: "")
    monkeypatch.setattr(ocr, "extract_text",
                        lambda *images: ocr.OcrResult(text, 92.0, 50))
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.button_group[0].set_value(["Milk"]).run()
    app.button[0].click().run()
    assert not app.exception
    return app


def page_html(app):
    return " ".join(element.proto.body for element in app.get("html"))


def test_scan_correct_and_reanalyse(monkeypatch):
    app = run_scan(monkeypatch, lambda: jpeg(make_label()))
    assert not app.button[0].disabled
    assert app.text_area[0].value == LABEL
    assert ">Found</span>" in page_html(app) and "whey" in page_html(app)
    assert "Less healthy" in page_html(app)

    app.text_area[0].input("Ingredients: rice, water.").run()
    assert any("Press Re-analyse" in i.value for i in app.info)
    next(b for b in app.button if "Re-analyse" in b.label).click().run()
    assert not app.exception
    assert ">Found</span>" not in page_html(app)
    assert "No match read" in page_html(app)


def test_ingredients_only_photo(monkeypatch):
    app = run_scan(monkeypatch, lambda: jpeg(make_label()),
                   text="Ingredients: flour, sugar, salt.\nContains: wheat.")
    page = page_html(app)
    # Sugar and salt come from the ingredients; no fat source is listed.
    assert page.count(">Listed</div>") == 2 and "Amount not in photo" in page
    assert "Not rated" in page and "Expiry / best before" in page


def test_label_text_cannot_inject_html(monkeypatch):
    app = run_scan(monkeypatch, lambda: jpeg(make_label()),
                   text="Ingredients: <script>x</script>, milk.")
    assert "<script>" not in page_html(app)


def test_failed_scan_removes_old_results(monkeypatch):
    app = run_scan(monkeypatch, lambda: jpeg(make_label()))

    def broken():
        raise capture.CaptureError(capture.NOT_CONNECTED)

    monkeypatch.setattr(capture, "fetch_photo", broken)
    app.button[0].click().run()
    assert not app.exception
    assert app.error[0].value == capture.NOT_CONNECTED
    assert not app.text_area and not app.button[0].disabled


def test_no_text(monkeypatch):
    app = run_scan(monkeypatch, lambda: jpeg(make_label()), text="")
    assert any("No text found" in e.value for e in app.error)


def test_tesseract_missing(monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    monkeypatch.setattr(capture, "fetch_photo", lambda: jpeg(make_label()))
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.button[0].click().run()
    assert not app.exception
    assert any("Tesseract is not installed" in e.value for e in app.error)
    assert app.text_area[0].value == ""
