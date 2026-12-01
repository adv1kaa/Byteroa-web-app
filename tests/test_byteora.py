"""Automatic checks. Run: python -m pytest"""
import io
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from byteora import analysis, capture, health, image_processing, ocr, reading
from tools.fake_camera import send_slowly
from tools.make_sample_label import LABEL, make_label

ALL = ["Milk", "Peanut", "Tree nuts", "Wheat / gluten", "Soy", "Egg", "Fish",
       "Shellfish", "Sesame"]


def jpeg(picture):
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG")
    return buffer.getvalue()


def found(text, allergen):
    return {(m.word.lower(), m.kind) for m in analysis.find_allergens(text, [allergen])}


@pytest.fixture
def camera():
    """A small local server whose reply each test can choose."""
    reply = {"status": 200, "body": jpeg(make_label()), "delay": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            time.sleep(reply["delay"])
            try:
                self.send_response(reply["status"])
                self.end_headers()
                send_slowly(self.wfile, reply["body"])
            except ConnectionError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    reply["url"] = f"http://127.0.0.1:{server.server_port}/photo"
    yield reply
    server.shutdown()
    server.server_close()


# ---------------------------------------------------------------- capture
def test_fetch_photo(camera):
    assert capture.fetch_photo(camera["url"]) == camera["body"]


@pytest.mark.parametrize("change, message", [
    ({"delay": 1.5}, "within 0.5 seconds"),
    ({"status": 500}, "code 500"),
    ({"body": b"hello"}, "Invalid image"),
    ({"body": b""}, "Invalid image"),
])
def test_camera_problems(camera, change, message):
    camera.update(change)
    with pytest.raises(capture.CaptureError, match=message):
        capture.fetch_photo(camera["url"], timeout=0.5)


def test_not_connected():
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        port = unused.getsockname()[1]
    with pytest.raises(capture.CaptureError, match="not connected"):
        capture.fetch_photo(f"http://127.0.0.1:{port}/photo", timeout=3)


def test_cut_off_jpeg_is_rejected():
    data = jpeg(make_label())
    with pytest.raises(capture.CaptureError):
        capture.load_image(data[: len(data) // 2])


def test_scans_cannot_overlap(camera):
    camera["delay"] = 0.8
    first = threading.Thread(target=capture.fetch_photo, args=(camera["url"],))
    first.start()
    time.sleep(0.2)
    with pytest.raises(capture.CaptureError, match="already running"):
        capture.fetch_photo(camera["url"])
    first.join()
    assert capture.fetch_photo(camera["url"])  # the lock was released


# -------------------------------------------------------- image processing
def test_blur_and_tilt():
    sharp = np.array(make_label())[:, :, ::-1].copy()
    blurry = np.array(Image.fromarray(sharp).resize((120, 100)).resize((1200, 1000)))
    assert not image_processing.is_blurry(sharp)
    assert image_processing.is_blurry(blurry)
    tilted = np.array(make_label().rotate(6, expand=True, fillcolor="white").convert("L"))
    assert image_processing.estimate_skew(tilted) == pytest.approx(-6, abs=1)
    assert image_processing.enhance(sharp).ndim == 2


# ---------------------------------------------------------------- analysis
def test_sample_label():
    report = analysis.analyse(LABEL, ALL)
    assert report.ingredients[0] == "Wheat flour"
    assert report.ingredients[-1] == "raising agent"
    assert not report.problems
    values = {name: n.value for name, n in report.nutrients.items()}
    assert values == {"Sugar": "28.4 g", "Salt": "0.9 g", "Sodium": "Not found",
                      "Fat": "21.0 g", "Saturated fat": "10.5 g"}
    assert report.basis == "per 100 g"
    assert report.expiry == "Best before: 12/08/2027"
    kinds = {(m.allergen, m.kind) for m in report.matches}
    assert {("Milk", "listed"), ("Soy", "listed"), ("Peanut", "may contain"),
            ("Sesame", "may contain"), ("Wheat / gluten", "listed")} == kinds
    assert analysis.rate(report.nutrients["Sugar"], False) == "High"
    assert analysis.rate(report.nutrients["Salt"], False) == "Medium"


@pytest.mark.parametrize("text, allergen", [
    ("sodium caseinate", "Milk"), ("whey solids", "Milk"), ("ground-nut oil", "Peanut"),
    ("Cashews", "Tree nuts"), ("semolina", "Wheat / gluten"), ("anchovies", "Fish"),
    ("prawns", "Shellfish"), ("tahini", "Sesame"), ("albumen", "Egg"),
])
def test_other_names(text, allergen):
    assert found(text, allergen)


@pytest.mark.parametrize("text, allergen", [
    ("coconut milk, cocoa butter", "Milk"), ("nutmeg, coconut", "Tree nuts"),
    ("ground nuts", "Tree nuts"), ("eggplant", "Egg"), ("maltodextrin", "Wheat / gluten"),
    ("meat", "Wheat / gluten"),
])
def test_look_alikes(text, allergen):
    assert not found(text, allergen)


def test_match_kinds():
    assert ("mi1k", "possible") in found("skimmed mi1k powder", "Milk")
    assert ("peanuf", "possible") in found("peanuf oil", "Peanut")
    assert ("gluten", "free-from claim") in found("Gluten-free oats.", "Wheat / gluten")
    assert ("milk", "free-from claim") in found("Free from: milk", "Milk")
    assert ("milk", "listed") in found("Gluten free. Contains milk.", "Milk")


@pytest.mark.parametrize("text", [
    "Sugars 129", "Saturated fat 3 g", "Includes 10g added sugars",
    "Sugar, salt, palm fat", "Fat 3 g\nFat 8 g", "Salt 250 g",
])
def test_unclear_numbers_are_not_guessed(text):
    values = [analysis.find_nutrient(text, n).value for n in ("Sugar", "Salt", "Fat")]
    assert values == ["Not found"] * 3


def test_number_formats():
    assert analysis.find_nutrient("Sodium (mg) 400", "Sodium").grams == 0.4
    assert analysis.find_nutrient("Total Fat 8g 10%", "Fat").grams == 8
    assert analysis.find_nutrient("Salt <0,1 g", "Salt").value == "less than 0,1 g"
    assert analysis.find_nutrient("Fat 5 g, of which sugars 2 g", "Sugar").grams == 2


def test_sources_in_ingredients():
    items = ["flour", "sugar", "soybean oil", "butter", "honey powder", "sea salt"]
    assert analysis.find_sources(items) == {
        "Sugar": (["sugar", "honey"], 2), "Fat": (["soybean oil", "butter"], 3),
        "Saturated fat": (["butter"], 4), "Salt": (["sea salt"], 6),
    }
    look_alikes = ["butternut squash", "unsalted nuts", "cream of tartar",
                   "sugar snap peas", "boiled rice"]
    assert analysis.find_sources(look_alikes) == {}


def test_table_formats():
    assert analysis.find_nutrient("Total Fat g 20.1", "Fat").grams == 20.1
    assert analysis.find_nutrient("of which sugars 25.4 gm", "Sugar").value == "25.4 g"
    assert analysis.find_nutrient("Sodium | mg | 320", "Sodium").grams == 0.32
    assert analysis.find_nutrient("Total Fat 20.19", "Fat").value == "Not found"


def test_impossible_fat_amounts_are_rejected():
    report = analysis.analyse("Fat 7 g\nSaturates 96 g", [])
    assert report.nutrients["Fat"].grams is None
    assert report.nutrients["Saturated fat"].grams is None


@pytest.mark.parametrize("grid", [False, True])
def test_reads_nutrition_table(grid):
    """Names and amounts in separate columns, with and without borders."""
    picture = Image.new("RGB", (1200, 500), "white")
    pen = ImageDraw.Draw(picture)
    font = ImageFont.truetype("arial.ttf", 34) if os.name == "nt" else ImageFont.load_default(34)
    table = [("Nutrient", "Per 100 g"), ("Energy (kcal)", "450"), ("Total Sugars (g)", "25.4"),
             ("Total Fat (g)", "20.1"), ("Saturated Fat (g)", "9.6"), ("Sodium (mg)", "320")]
    for number, (name, value) in enumerate(table):
        y = 60 + 70 * number
        pen.text((60, y), name, fill="black", font=font)
        pen.text((650, y), value, fill="black", font=font)
        if grid:
            pen.line([(40, y - 15), (900, y - 15)], fill="black", width=3)
    if grid:
        for x in (40, 620, 900):
            pen.line([(x, 45), (x, 465)], fill="black", width=3)
    image = np.array(picture)[:, :, ::-1].copy()
    report = analysis.analyse(reading.read_label(image)[0], [])
    values = {name: n.value for name, n in report.nutrients.items()}
    assert values == {"Sugar": "25.4 g", "Salt": "Not found", "Sodium": "320 mg",
                      "Fat": "20.1 g", "Saturated fat": "9.6 g"}
    assert report.basis == "per 100 g"


def test_basis_must_be_clear():
    assert analysis.find_basis("Per serving   Per 100 g") == "Not found"
    assert analysis.find_basis("Per 100ml  Per serving") == "per 100 ml"


@pytest.mark.parametrize("text, expected", [
    ("EXP: 03/2027", "EXP: 03/2027"),
    ("Use by 5 Jan 2027", "Use by 5 Jan 2027"),
    ("Best before 6 months from manufacture", "Best before 6 months from manufacture"),
    ("MFD 01/02/2026", "Not found"),
    ("Exported 01/02/2026", "Not found"),
])
def test_expiry(text, expected):
    assert analysis.find_expiry(text) == expected


def test_list_without_ingredients_heading():
    text = ("FLAVOURED BISCUITS\nWheat Flour, Vegetable Oil, Sugar, Salt,\n"
            "Malt Extract (From Barley), Baking\nPowder, Emulsifier (Soy Lecithin).\n"
            "CONTAINS SOY AND GLUTEN\nMAY CONTAIN TRACES OF EGG.")
    report = analysis.analyse(text, ["Soy"])
    assert report.ingredients[0] == "Wheat Flour" and len(report.ingredients) == 7
    assert report.ingredients[-1] == "Emulsifier (Soy Lecithin)"
    assert not report.problems and not report.heading_seen
    result = health.assess(report)
    assert result.rating == health.MODERATE and result.limited
    assert any("check the start" in reason for reason in result.reasons)


@pytest.mark.parametrize("text", [
    "Enjoy with tea, coffee, juice, or on its own, any time.",
    "Great taste, made with real milk, baked daily.",
    "Energy 450 kcal, Fat 5 g, Salt 1 g",
])
def test_ordinary_text_is_not_an_ingredients_list(text):
    assert analysis.find_ingredients(text) == ([], False)


@pytest.mark.parametrize("heading", ["INGREDlENTS", "lNGREDIENTS", "NGREDIENTS:", "Ingredlents"])
def test_misread_heading(heading):
    assert analysis.find_ingredients(f"{heading} rice, salt.") == (["rice", "salt"], True)


def test_second_try_is_used_only_when_needed(monkeypatch):
    image = np.full((300, 300, 3), 255, np.uint8)
    good = ocr.OcrResult("Ingredients: rice, salt.", 99.0, 3)
    replies = [ocr.OcrResult("zzz", 30.0, 1), good]
    monkeypatch.setattr(ocr, "read", lambda picture: replies.pop(0) if replies else good)
    assert reading.read_label(image)[:2] == (good.text, 99.0)
    calls = []
    monkeypatch.setattr(ocr, "read", lambda picture: calls.append(1) or good)
    reading.read_label(image)
    assert len(calls) == 1  # a good first reading is not repeated


def test_each_ingredient_gets_its_own_box():
    messy = ["Corn meal", "Red chilli flavour [Sug ar, Flavouring substance (Garlic, "
             "Fennel), Acidity regulator (E330), Wheat flour (wh Permitted food colour "
             "(E160c), Flavour enhancers (E627, E631-from plant)] and Salt"]
    assert analysis.separate_ingredients(messy) == [
        "Corn meal", "Red chilli flavour", "Sug ar", "Flavouring substance", "Garlic",
        "Fennel", "Acidity regulator (E330)", "Wheat flour", "wh Permitted food colour (E160c)",
        "Flavour enhancers (E627, E631-from plant)", "Salt",
    ]


def test_ingredients_end_and_incomplete():
    report = analysis.analyse("INGREDIENTS: Oats (60%, whole), contains 2% or less of "
                              "salt. Contains: oats.", [])
    assert report.ingredients == ["Oats (60%, whole)", "contains 2% or less of salt"]
    for table in ("Per 100 g\nFat 21 g", "Fat 21 g", "Energy 500 kJ"):
        report = analysis.analyse(f"Ingredients: rice, salt.\n{table}", [])
        assert report.ingredients == ["rice", "salt"] and not report.problems
    for text in ("Ingredients: rice, sugar, veget",
                 "Ingredients: rice, sugar,\nBest before: 01/2027",
                 "Ingredients: rice, oil (palm\nStorage: keep dry"):
        cut = analysis.analyse(text, [])
        assert any("cut off" in p for p in cut.problems), text
    # No full stop, but another heading follows, so the list did finish.
    ended = analysis.analyse("Ingredients: rice, salt\nAllergy advice: none listed", [])
    assert not ended.problems


def test_clear_reading_overrides_blur_check():
    assert not analysis.analyse(LABEL, [], confidence=98, blurry=True).problems
    assert analysis.analyse(LABEL, [], confidence=93, blurry=True).problems


def test_never_says_safe():
    for text in ("", "Ingredients: water.", LABEL):
        lines = analysis.explain(analysis.analyse(text, ALL))
        assert lines[-1] == analysis.REMINDER
        words = " ".join(lines[:-1]).lower()  # the reminder says "cannot tell ... safe"
        assert "safe" not in words and "allergen-free" not in words
    unclear = analysis.explain(analysis.analyse("zzz", ALL, confidence=20))
    assert unclear[0].startswith("Please rescan")


# ------------------------------------------------------------------ health
def verdict(sugar="2 g", fat="1 g", saturates="0.5 g", salt="0.1 g",
            ingredients="rice, water.", basis="Per 100 g", drink=False):
    text = (f"Ingredients: {ingredients}\n\n{basis}\nFat {fat}\n"
            f"Saturates {saturates}\nSugars {sugar}\nSalt {salt}")
    return health.assess(analysis.analyse(text, []), drink)


def test_health_ratings():
    assert verdict().rating == health.HEALTHIER
    assert verdict(sugar="10 g").rating == health.MODERATE
    assert verdict(fat="9 g", saturates="8 g").rating == health.LESS_HEALTHY
    assert verdict(ingredients="sugar, rice.").rating == health.LESS_HEALTHY
    assert verdict(ingredients="rice, sugar.").rating == health.MODERATE
    assert verdict(ingredients="rice, hydrogenated oil.").rating == health.LESS_HEALTHY
    assert verdict(ingredients="rice, non-hydrogenated oil.").rating == health.HEALTHIER
    assert verdict(sugar="12 g").rating == health.MODERATE
    assert verdict(sugar="12 g", drink=True).rating == health.LESS_HEALTHY


def test_no_good_verdict_without_clear_information():
    for gap in (verdict(basis="Per serving"), verdict(salt=""),
                verdict(ingredients="rice, oil (olive")):
        assert gap.rating == health.MODERATE and gap.limited
    assert verdict(sugar="40 g", salt="").rating == health.LESS_HEALTHY
    assert verdict(sugar="40 g", basis="Per serving").rating == health.LESS_HEALTHY
    assert not verdict().limited


def test_verdict_from_ingredients_only():
    def judge(text):
        return health.assess(analysis.analyse(text, [])).rating

    assert judge("Ingredients: whole grain oats.") == health.HEALTHIER
    assert judge("Ingredients: chickpeas, water.") == health.HEALTHIER
    for not_simple in ("rice, salt.", "potatoes, sunflower oil.", "dates, honey."):
        assert judge(f"Ingredients: {not_simple}") == health.MODERATE, not_simple
    assert judge("chickpeas, water") is None  # no heading and too short to trust
    assert judge("Ingredients: maida, palm oil, salt.") == health.MODERATE
    assert judge("Ingredients: flour, sugar, flavour enhancer (E621), "
                 "maltodextrin.") == health.LESS_HEALTHY
    assert judge("Ingredients: pork, salt, sodium nitrite.") == health.LESS_HEALTHY
    assert judge("Ingredients: flour, thiamin mononitrate.") == health.HEALTHIER
    assert judge("Ingredients: rice, hydrogenated fat.") == health.LESS_HEALTHY
    # Nothing readable: no verdict is made up.
    assert judge("") is None and judge("zzz qqq") is None


def test_health_ignores_allergies():
    plain = analysis.analyse(LABEL, [])
    with_allergens = analysis.analyse(LABEL, ALL)
    assert health.assess(plain) == health.assess(with_allergens)
    assert health.assess(plain).rating == health.LESS_HEALTHY


def test_browser_speech_cannot_break_out_of_the_script():
    from byteora import ui

    markup = ui.browser_speech("</script><img src=x onerror=alert(1)>")
    assert markup.count("</script>") == 1 and "<img" not in markup


# --------------------------------------------------------------------- OCR
def box(x, y, words, width=200, height=30):
    corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
    return np.array(corners, float), words, 0.99


def test_pieces_are_arranged_into_lines():
    pieces = [box(600, 102, "25.4 g"), box(10, 200, "Total Fat"), box(10, 100, "Sugars"),
              box(5, 40, "ingredients", width=30, height=200)]  # sideways word
    assert ocr.arrange(pieces) == "Sugars 25.4 g\nTotal Fat"


def test_reader_unavailable(monkeypatch):
    def broken(image):
        raise RuntimeError("no model")

    monkeypatch.setattr(ocr, "_engine", broken)
    with pytest.raises(ocr.OcrError, match="could not start"):
        ocr.read(np.full((200, 200, 3), 255, np.uint8))


def test_reads_sample_label():
    image = np.array(make_label())[:, :, ::-1].copy()
    for turn in (0, 90, 180, 270):
        text, score, _ = reading.read_label(image_processing.rotate_quarter(image, turn))
        report = analysis.analyse(text, ALL, score)
        assert report.ingredients[0] == "Wheat flour", turn
        assert report.nutrients["Sugar"].value == "28.4 g", turn
