"""Read text from a picture, offline, using RapidOCR (its models come with it)."""
import threading
from dataclasses import dataclass

import numpy as np

NOT_AVAILABLE = (
    "The text reader could not start. Install the packages in requirements.txt "
    "(see README.md), then restart the app. You can still type the label text."
)
_engine = None
_lock = threading.Lock()  # one picture at a time, even with several visitors


class OcrError(Exception):
    """A problem with a message that is ready to show to the user."""


@dataclass
class OcrResult:
    text: str
    confidence: float  # 0 to 100, longer pieces of text count more
    word_count: int


def _run_engine(image):
    """Return a list of (four corner points, words, score) found in the picture."""
    global _engine
    with _lock:
        try:
            if _engine is None:
                from rapidocr import RapidOCR

                # use_cls would silently flip upside-down lines but leave them in
                # the wrong order. Without it, such pictures score low and are turned.
                _engine = RapidOCR(params={"Global.log_level": "error",
                                           "Global.use_cls": False})
            output = _engine(image)
        except Exception as error:  # missing package, model or memory
            raise OcrError(NOT_AVAILABLE) from error
    if output is None or getattr(output, "txts", None) is None:
        return []
    return [(np.asarray(points, float), words.strip(), float(score))
            for points, words, score in zip(output.boxes, output.txts, output.scores)
            if words.strip()]


def _size(points):
    """(width, height) of a box given as top-left, top-right, bottom-right, bottom-left."""
    width = np.linalg.norm(points[1] - points[0])
    height = np.linalg.norm(points[3] - points[0])
    return width, height


def _is_vertical(box):
    width, height = _size(box[0])
    return height > 1.5 * width and len(box[1]) > 2


def arrange(boxes):
    """Join the pieces of text into lines, top to bottom and left to right.

    Pieces side by side become one line, so a nutrient stays beside its amount.
    """
    flat = [box for box in boxes if not _is_vertical(box)]
    if not flat:
        return ""
    # Measure the tilt of the text and level it before sorting into lines.
    slopes = [np.arctan2(*(box[0][1] - box[0][0])[::-1])
              for box in flat if _size(box[0])[0] > 2 * _size(box[0])[1]]
    angle = float(np.median(slopes)) if slopes else 0.0
    turn = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    pieces = []
    for points, words, _ in flat:
        x, y = turn @ points.mean(axis=0)
        pieces.append((y, x, _size(points)[1], words))

    lines = []
    for piece in sorted(pieces):
        if lines:
            level = np.mean([other[0] for other in lines[-1]])
            if abs(piece[0] - level) < 0.55 * min(piece[2], lines[-1][-1][2]):
                lines[-1].append(piece)
                continue
        lines.append([piece])
    return "\n".join(" ".join(p[3] for p in sorted(line, key=lambda p: p[1])) for line in lines)


def read(image):
    """Read a colour or grayscale picture."""
    boxes = _run_engine(image)
    # Text running up or down the page is left out, unless it is most of the text.
    letters = sum(len(box[1]) for box in boxes)
    sideways = sum(len(box[1]) for box in boxes if _is_vertical(box))
    if letters and sideways > letters / 2:
        return OcrResult("", 0.0, 0)  # the picture needs turning
    used = [box for box in boxes if not _is_vertical(box)]
    if not used:
        return OcrResult("", 0.0, 0)
    weights = [max(1, sum(c.isalnum() for c in words)) for _, words, _ in used]
    confidence = 100 * sum(score * w for (_, _, score), w in zip(used, weights)) / sum(weights)
    text = arrange(used)
    return OcrResult(text, confidence, len(text.split()))
