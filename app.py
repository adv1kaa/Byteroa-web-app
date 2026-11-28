"""Byteora interface. Run with:  streamlit run app.py"""
import hashlib
import os
from pathlib import Path

import streamlit as st

from byteora import analysis, capture, health, image_processing, ocr, speech, ui
from byteora.allergens import ALLERGENS

# The environment variable lets the tests write somewhere else.
DEBUG_FOLDER = Path(os.environ.get("BYTEORA_DEBUG_FOLDER", Path(__file__).parent / "debug"))

# "Hosted" means running on a web server, not on the user's own Windows laptop.
# A server cannot reach the FoodReader camera, speak aloud on the visitor's
# device, or keep visitors' photos. Set BYTEORA_HOSTED to 1 or 0 to override.
HOSTED = os.environ.get("BYTEORA_HOSTED", "0" if os.name == "nt" else "1") == "1"

st.set_page_config(page_title="Byteora", page_icon="🥗", layout="wide")
state = st.session_state
state.setdefault("scanning", False)
state.setdefault("image_bytes", None)
state.setdefault("capture_error", None)
state.setdefault("rotation", 0)


def clear_results():
    """Forget the previous product, so old results are never shown for a new one."""
    speech.stop()
    for key in ("image_bytes", "ocr_key", "ocr", "analysed_text", "label_text"):
        state[key] = None
    state.capture_error = None


def new_image(data):
    clear_results()
    state.image_bytes = data
    state.rotation = 0


def start_scan():
    clear_results()
    state.scanning = True


def toggle_camera():
    """Online version: the Scan button opens or closes this device's camera."""
    state.camera_open = not state.get("camera_open", False)
    if state.camera_open:
        clear_results()


def reanalyse():
    state.analysed_text = state.label_text


def save_for_troubleshooting(data, result):
    """Keep only the latest photo and its text, on this laptop, to help fix misreads."""
    if HOSTED:
        return  # never store other people's photos on a web server
    try:
        DEBUG_FOLDER.mkdir(exist_ok=True)
        suffix = "png" if data.startswith(b"\x89PNG") else "jpg"
        for old in DEBUG_FOLDER.glob("last_photo.*"):
            old.unlink()
        (DEBUG_FOLDER / f"last_photo.{suffix}").write_bytes(data)
        summary = (f"score: {result['confidence']}\nblurry: {result['blurry']}\n"
                   f"error: {result['error']}\n\n{result['text']}")
        (DEBUG_FOLDER / "last_text.txt").write_text(summary, encoding="utf-8")
    except OSError:
        pass  # troubleshooting files must never stop a scan


def read_photo(image, rotation):
    """Run image processing and OCR. Returns a dictionary of results."""
    result = {"text": "", "confidence": None, "error": None,
              "blurry": image_processing.is_blurry(image)}
    upright = image_processing.rotate_quarter(image, rotation)
    try:
        if rotation == 0:  # automatic, unless the user chose a rotation
            upright = image_processing.rotate_quarter(upright, ocr.detect_orientation(upright))
    except ocr.OcrError as error:
        result["error"] = str(error)
    result["processed"] = image_processing.enhance(upright)
    if result["error"] is None:
        try:
            found = ocr.extract_text(result["processed"], image_processing.to_gray(upright),
                                     image_processing.flatten_light(upright))
            rows = ocr.extract_rows(image_processing.table_image(upright))
            result["text"] = analysis.add_table_rows(found.text, rows)
            result["confidence"] = found.confidence
        except ocr.OcrError as error:
            result["error"] = str(error)
    return result


def photo_panel(image, result):
    st.selectbox(
        "Rotate photo", [0, 90, 180, 270], key="rotation",
        format_func=lambda d: "Automatic" if d == 0 else f"{d}° clockwise",
    )
    left, right = st.columns(2)
    left.image(image, channels="BGR", caption="Captured photo", width="stretch")
    right.image(result["processed"], caption="Improved for reading", width="stretch")
    if result["confidence"] is not None and result["text"].strip():
        st.caption(f"Reading score: {result['confidence']:.0f} out of 100 "
                   f"(below {analysis.LOW_CONFIDENCE} counts as hard to read).")


def text_editor():
    if state.get("label_text") is None:
        state.label_text = ""
    st.text_area("Compare this with the pack and correct any mistakes.",
                 key="label_text", height=260)
    st.button("🔁 Re-analyse", on_click=reanalyse)


# ------------------------------------------------------------ header and input
st.html(ui.STYLES + ui.header())

snapshot = None
with st.container(border=True):
    scan_column, upload_column = st.columns(2, vertical_alignment="center", gap="large")
    with scan_column:
        if HOSTED:
            st.button("📷 Scan label", type="primary", on_click=toggle_camera, width="stretch")
            if state.get("camera_open"):
                snapshot = st.camera_input("Hold the label flat, close and well lit")
                st.caption("Press Scan label again to close the camera.")
            else:
                st.caption("Takes a photo with this device's camera.")
        else:
            st.button("📷 Scan label", type="primary", on_click=start_scan,
                      disabled=state.scanning, width="stretch")
            st.caption("Takes a new photo with the FoodReader camera.")
    with upload_column:
        upload = st.file_uploader("Upload a photo" if HOSTED else "Or upload a photo",
                                  type=["jpg", "jpeg", "png"], disabled=state.scanning)
    watched = st.pills("Allergens to watch for", list(ALLERGENS), selection_mode="multi",
                       key="watched", disabled=state.scanning)
    is_drink = st.toggle("This product is a drink", key="drink", disabled=state.scanning)

if state.scanning:
    try:
        with st.spinner("Taking a photo... please hold the label still (up to 10 seconds)."):
            new_image(capture.fetch_photo())
    except capture.CaptureError as error:
        state.capture_error = str(error)
    finally:
        state.scanning = False
    st.rerun()

# Handle each new file once, so an old one does not replace a later photo.
for source, picture in (("upload", upload), ("snapshot", snapshot)):
    if picture is None or picture.file_id == state.get(f"{source}_id"):
        continue
    state[f"{source}_id"] = picture.file_id
    data = picture.getvalue()
    try:
        capture.load_image(data)
        new_image(data)
    except capture.CaptureError as error:
        clear_results()
        state.capture_error = str(error)
    if source == "snapshot":
        state.camera_open = False  # close the camera and show the results
        st.rerun()

if state.capture_error:
    st.error(state.capture_error)
if not state.image_bytes:
    st.info("Take or upload a photo of a food label to begin." if HOSTED
            else "Scan a label or upload a photo to begin.")
    st.stop()

# ------------------------------------------------------------- read the photo
image = capture.load_image(state.image_bytes)
key = (hashlib.sha256(state.image_bytes).hexdigest(), state.rotation)
if state.get("ocr_key") != key:
    with st.spinner("Improving the picture and reading the text..."):
        state.ocr = read_photo(image, state.rotation)
    state.ocr_key = key
    save_for_troubleshooting(state.image_bytes, state.ocr)
    state.label_text = state.analysed_text = state.ocr["text"]
result = state.ocr
score = result["confidence"]

if result["blurry"] and (score is None or score < analysis.CLEAR_CONFIDENCE):
    st.warning("Blurry photo: please rescan. Hold the label still, flat and well lit.")
if result["error"]:
    st.error(result["error"])
elif not result["text"].strip():
    st.error("No text found. Move the label closer, add light, avoid glare, and rescan.")

text = state.analysed_text or ""
if not text.strip():
    st.info("There is no text to analyse. Please rescan, or type the text and press Re-analyse.")
    text_editor()
    with st.expander("Photo"):
        photo_panel(image, result)
    st.warning(analysis.REMINDER)
    st.stop()

# -------------------------------------------------------------------- results
corrected = text != result["text"]  # the OCR score no longer applies
report = analysis.analyse(
    text, watched,
    confidence=None if corrected else score,
    blurry=result["blurry"] and not corrected,
)
explanation = analysis.explain(report, is_drink)
verdict = health.assess(report, is_drink)

if report.problems:
    st.error("Please rescan the label. " + " ".join(report.problems)
             + " The results below may be incomplete.")
if state.label_text != text:
    st.info("You changed the text. Press Re-analyse to update the results.")

verdict_column, allergen_column = st.columns([3, 2])
verdict_column.html(ui.verdict_card(verdict))
allergen_column.html(ui.allergen_card(report))
st.html(ui.nutrient_tiles(report, is_drink))
st.html(ui.info_tiles(report))

spoken_text = " ".join(explanation + [health.spoken(verdict)])
if HOSTED:  # the visitor's own browser does the speaking
    st.html(ui.browser_speech(spoken_text), unsafe_allow_javascript=True)
else:
    read_column, stop_column, _ = st.columns([1, 1, 2])
    if read_column.button("🔊 Read aloud", width="stretch"):
        try:
            speech.speak(spoken_text)
        except speech.SpeechError as error:
            st.error(str(error))
    if stop_column.button("⏹ Stop", width="stretch"):
        speech.stop()

# ------------------------------------------------------- details, kept in tabs
ingredients_tab, words_tab, label_tab, edit_tab, photo_tab = st.tabs(
    ["Ingredients", "In simple words", "Highlighted label", "Correct text", "Photo"]
)
with ingredients_tab:
    st.html(ui.ingredients_panel(report))
with words_tab:
    st.html(ui.bullet_list(explanation))
with label_tab:
    st.html(ui.highlighted(text, report.matches))
    st.caption("Yellow: listed or 'may contain'. Blue: possible misread or 'free from' claim.")
with edit_tab:
    text_editor()
with photo_tab:
    photo_panel(image, result)

st.caption(analysis.REMINDER)
