"""Runs the Streamlit screen without a browser."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from byteora import capture, ocr, reading, speech
from tools.make_sample_label import LABEL, make_label
from test_byteora import jpeg

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def test_settings(monkeypatch, tmp_path):
    """Tests must not overwrite the saved troubleshooting photo or make sound."""
    monkeypatch.setenv("BYTEORA_DEBUG_FOLDER", str(tmp_path / "debug"))
    monkeypatch.setenv("BYTEORA_HOSTED", "0")  # the laptop version, unless a test says
    monkeypatch.setattr(speech, "speak", lambda text: None)


def button(app, words):
    return next(b for b in app.button if words in b.label)


def page(app):
    return " ".join(element.proto.body for element in app.get("html"))


def warnings(app):
    return [part.split("</div>")[0] for part in page(app).split('<div class="r-warn">')[1:]]


def run_scan(monkeypatch, text=LABEL, fetch=None):
    monkeypatch.setattr(capture, "fetch_photo", fetch or (lambda: jpeg(make_label())))
    monkeypatch.setattr(reading, "read_label", lambda image: (text, 99.0, False))
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.button_group[0].set_value(["Milk"]).run()
    button(app, "Scan label").click().run()
    assert not app.exception
    return app


def test_scan_correct_and_update(monkeypatch):
    app = run_scan(monkeypatch)
    assert not button(app, "Scan label").disabled
    assert [tab.label for tab in app.tabs] == ["Ingredients", "Text", "Photo"]
    assert app.text_area[0].value == LABEL
    assert "Less healthy" in page(app) and "FOUND" in page(app) and "whey" in page(app)
    assert "May contain peanuts" in page(app) and 'class="r-box"' in page(app)
    assert not warnings(app)

    app.text_area[0].input("Ingredients: rice, water.").run()
    assert any("Press Update results" in c.value for c in app.caption)
    button(app, "Update results").click().run()
    assert not app.exception
    assert "NO MATCH READ" in page(app)


def test_read_aloud(monkeypatch):
    said = []
    app = run_scan(monkeypatch)
    monkeypatch.setattr(speech, "speak", said.append)
    button(app, "Read aloud").click().run()
    assert said and "check the physical label" in said[0].lower()


@pytest.mark.parametrize("text, message", [
    ("Ingredients: rice, sugar, veget", "The ingredients may be cut off."),
    ("zzz qqq", "Please rescan the label. The ingredients may be cut off or unreadable."),
    ("", "No text found. Please rescan the label."),
])
def test_warnings(monkeypatch, text, message):
    assert warnings(run_scan(monkeypatch, text=text)) == [message]


def test_label_text_cannot_inject_html(monkeypatch):
    app = run_scan(monkeypatch, text="Ingredients: <script>x</script>, milk.")
    assert "<script>" not in page(app)


def test_failed_scan_removes_old_results(monkeypatch):
    app = run_scan(monkeypatch)

    def broken():
        raise capture.CaptureError(capture.NOT_CONNECTED)

    monkeypatch.setattr(capture, "fetch_photo", broken)
    button(app, "Scan label").click().run()
    assert not app.exception
    assert app.error[0].value == capture.NOT_CONNECTED
    assert not app.text_area and "Less healthy" not in page(app)
    assert not button(app, "Scan label").disabled


def test_reader_unavailable(monkeypatch):
    def broken(image):
        raise ocr.OcrError(ocr.NOT_AVAILABLE)

    monkeypatch.setattr(ocr, "_run_engine", broken)
    monkeypatch.setattr(capture, "fetch_photo", lambda: jpeg(make_label()))
    app = AppTest.from_file(APP, default_timeout=60).run()
    button(app, "Scan label").click().run()
    assert not app.exception
    assert any("could not start" in e.value for e in app.error)
    assert app.text_area[0].value == ""  # text can still be typed in


def test_hosted_version(monkeypatch):
    monkeypatch.setenv("BYTEORA_HOSTED", "1")
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert "TAKE OR UPLOAD A PHOTO" in page(app)
    assert not app.get("camera_input")  # closed until the button is pressed
    button(app, "Scan label").click().run()
    assert not app.exception and app.get("camera_input")
    button(app, "Scan label").click().run()
    assert not app.get("camera_input")
