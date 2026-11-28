"""Read text from a picture, offline, using Tesseract."""
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import pytesseract

LANGUAGE = "eng"
BUNDLED = Path(__file__).resolve().parent.parent / "tesseract" / "tesseract.exe"
OCR_TIMEOUT_SECONDS = 40

NOT_INSTALLED = (
    "Tesseract is not installed (or could not be found). Follow 'Install "
    "Tesseract' in README.md while you have internet, then restart the app. "
    "You can still type the label text below."
)


class OcrError(Exception):
    """A problem with a message that is ready to show to the user."""


@dataclass
class OcrResult:
    text: str
    confidence: float  # 0 to 100, average over the words found
    word_count: int


def find_tesseract():
    """Look for the copy shipped with this project, then the usual places."""
    local = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        os.environ.get("TESSERACT_CMD"),
        str(BUNDLED) if os.name == "nt" else None,  # the bundled copy is for Windows
        shutil.which("tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        str(Path(local) / "Programs" / "Tesseract-OCR" / "tesseract.exe") if local else None,
    ]
    return next((path for path in candidates if path and Path(path).is_file()), None)


def require_tesseract():
    path = find_tesseract()
    if not path:
        raise OcrError(NOT_INSTALLED)
    pytesseract.pytesseract.tesseract_cmd = path


def detect_orientation(image):
    """Degrees (clockwise) needed to turn the text upright. 0 if unsure."""
    require_tesseract()
    try:
        info = pytesseract.image_to_osd(
            image, output_type=pytesseract.Output.DICT, timeout=OCR_TIMEOUT_SECONDS
        )
    except (RuntimeError, pytesseract.TesseractError):
        return 0  # too little text to judge, or osd data is missing
    if info.get("orientation_conf", 0) < 2.0:
        return 0
    return int(info.get("rotate", 0))


def _run(image, page_mode):
    try:
        data = pytesseract.image_to_data(
            image, lang=LANGUAGE, config=f"--oem 3 --psm {page_mode}",
            output_type=pytesseract.Output.DICT, timeout=OCR_TIMEOUT_SECONDS,
        )
    except pytesseract.TesseractError as error:
        raise OcrError(
            "Tesseract could not read the picture. Check that the English language "
            f"data was installed. Details: {error.message}"
        ) from error
    except RuntimeError as error:
        raise OcrError("Reading the text took too long. Try a closer, simpler photo.") from error

    lines, confidences, weights = {}, [], []
    for index, word in enumerate(data["text"]):
        confidence = float(data["conf"][index])
        if confidence < 0 or not word.strip():
            continue
        key = (data["block_num"][index], data["par_num"][index], data["line_num"][index])
        lines.setdefault(key, []).append(word.strip())
        confidences.append(confidence)
        # Longer words count more, so specks and logos do not spoil the score.
        weights.append(sum(char.isalnum() for char in word) or 0.5)

    # Keep line breaks, with a blank line between blocks of text.
    output, previous_block = [], None
    for key, words in lines.items():
        if previous_block is not None and key[0] != previous_block:
            output.append("")
        output.append(" ".join(words))
        previous_block = key[0]
    average = (sum(c * w for c, w in zip(confidences, weights)) / sum(weights)
               if confidences else 0.0)
    return OcrResult("\n".join(output), average, len(confidences))


def _quality(result):
    # Favour results with many words that Tesseract is confident about.
    return result.word_count * (result.confidence / 100) ** 2


def extract_rows(table_picture):
    """Read line by line, so a nutrient name stays beside its amount."""
    require_tesseract()
    return _run(table_picture, 6).text


def extract_text(processed, fallback=None, evened=None):
    """Try the cleaned pictures and keep the best reading."""
    require_tesseract()
    best = _run(processed, 3)  # 3 = find the page layout automatically

    def attempt(image, mode):
        nonlocal best
        if image is not None:
            result = _run(image, mode)
            if _quality(result) > _quality(best):
                best = result

    attempt(evened, 3)  # shadows removed; helps many real photos
    if best.confidence < 75 or best.word_count < 15:
        attempt(processed, 6)  # 6 = treat as one block of text
        attempt(evened, 6)
        attempt(fallback, 3)  # sometimes the plain photo is better
    return best
