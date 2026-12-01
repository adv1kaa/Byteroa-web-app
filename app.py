"""Byteora interface. Run with:  streamlit run app.py"""
import hashlib
import os
from pathlib import Path

import streamlit as st

from byteora import analysis, capture, health, ocr, reading, receipt, speech, ui
from byteora import image_processing
from byteora.allergens import ALLERGENS

# The environment variable lets the tests write somewhere else.
DEBUG_FOLDER = Path(os.environ.get("BYTEORA_DEBUG_FOLDER", Path(__file__).parent / "debug"))

# "Hosted" means running on a web server, not on the user's own Windows laptop.
# A server cannot reach the FoodReader camera, speak aloud on the visitor's
# device, or keep visitors' photos. Set BYTEORA_HOSTED to 1 or 0 to override.
HOSTED = os.environ.get("BYTEORA_HOSTED", "0" if os.name == "nt" else "1") == "1"

st.set_page_config(page_title="Byteora", page_icon="🧾", layout="wide")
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
    """Read the label. Returns a dictionary of results."""
    result = {"text": "", "confidence": None, "error": None, "blurry": False}
    try:
        text, score, blurry = reading.read_label(
            image_processing.rotate_quarter(image, rotation))
        result.update(text=text, confidence=score, blurry=blurry)
    except ocr.OcrError as error:
        result["error"] = str(error)
    return result


# ------------------------------------------------------------ controls (left)
st.html(receipt.STYLES)
side, main = st.columns([2, 3], gap="large")
snapshot = None

with side:
    st.html(receipt.header())
    if HOSTED:
        st.button("Scan label", type="primary", on_click=toggle_camera, width="stretch")
        if state.get("camera_open"):
            snapshot = st.camera_input("Hold the label flat, close and well lit")
            st.caption("Press Scan label again to close the camera.")
        else:
            st.caption("Takes a photo with this device's camera.")
    else:
        st.button("Scan label", type="primary", on_click=start_scan,
                  disabled=state.scanning, width="stretch")
        st.caption("Takes a new photo with the FoodReader camera.")
    upload = st.file_uploader("Upload a photo", type=["jpg", "jpeg", "png"],
                              disabled=state.scanning)
    watched = st.pills("Allergens to watch for", list(ALLERGENS), selection_mode="multi",
                       key="watched", disabled=state.scanning)
    is_drink = st.toggle("This product is a drink", key="drink", disabled=state.scanning)

if state.scanning:
    try:
        with main, st.spinner("Taking a photo... hold the label still (up to 10 seconds)."):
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

# ------------------------------------------------------------- results (right)
with main:
    if state.capture_error:
        st.error(state.capture_error)
    if not state.image_bytes:
        st.html(receipt.empty(HOSTED))
        st.stop()

    image = capture.load_image(state.image_bytes)
    key = (hashlib.sha256(state.image_bytes).hexdigest(), state.rotation)
    if state.get("ocr_key") != key:
        with st.spinner("Reading the label..."):
            state.ocr = read_photo(image, state.rotation)
        state.ocr_key = key
        save_for_troubleshooting(state.image_bytes, state.ocr)
        state.label_text = state.analysed_text = state.ocr["text"]
    result = state.ocr
    text = state.analysed_text or ""
    corrected = text != result["text"]  # the reading score no longer applies
    blurry = result["blurry"] and not corrected
    report = analysis.analyse(
        text, watched or [],
        confidence=None if corrected else result["confidence"], blurry=blurry,
    )
    verdict = health.assess(report, is_drink)

    if result["error"]:
        st.error(result["error"])
    else:
        message = receipt.warning_text(report, verdict, text, blurry)
        if message:
            st.html(receipt.warning(message))
    st.html(receipt.receipt(report, verdict, is_drink))

    spoken = " ".join(analysis.explain(report, is_drink) + [health.spoken(verdict)])
    if HOSTED:  # the visitor's own browser does the speaking
        st.html(ui.browser_speech(spoken), unsafe_allow_javascript=True)
    else:
        read_column, stop_column = st.columns(2)
        if read_column.button("🔊 Read aloud", width="stretch"):
            try:
                speech.speak(spoken)
            except speech.SpeechError as error:
                st.error(str(error))
        if stop_column.button("⏹ Stop", width="stretch"):
            speech.stop()

    listed, edit, photo = st.tabs(["Ingredients", "Text", "Photo"])
    with listed:
        st.html(receipt.ingredient_boxes(report.ingredients))
    with edit:
        if state.get("label_text") is None:
            state.label_text = ""
        st.text_area("Fix any spelling mistakes, then press Update results.",
                     key="label_text", height=260)
        st.button("Update results", on_click=reanalyse)
        if state.label_text != text:
            st.caption("You changed the text. Press Update results to apply it.")
    with photo:
        st.selectbox(
            "Rotate photo", [0, 90, 180, 270], key="rotation",
            format_func=lambda d: "Automatic" if d == 0 else f"{d}° clockwise",
        )
        st.image(image, channels="BGR", width="stretch")
    st.caption(analysis.REMINDER)
