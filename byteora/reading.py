"""Read a label photo, trying harder if the first reading finds nothing useful."""
import cv2

from . import analysis, health, image_processing as ip, ocr

LARGEST_SIDE = 2000  # the reader shrinks anything bigger


def _useful(result):
    """Is there enough here (ingredients or amounts) to give a health verdict?"""
    return health.assess(analysis.analyse(result.text, [])).rating is not None


def _quality(result):
    # An upright, useful reading beats one with more words but no information.
    return (_useful(result), result.word_count * (result.confidence / 100) ** 2)


def _second_tries(image):
    """Other ways of preparing the picture, most likely to help first."""
    for turn in (90, 270, 180):  # sideways or upside-down photos
        yield ip.rotate_quarter(image, turn)
    scale = min(2.0, LARGEST_SIDE / max(image.shape[:2]))
    if scale > 1.2:  # small pictures: enlarge them
        yield cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    yield cv2.cvtColor(ip.flatten_light(image), cv2.COLOR_GRAY2BGR)  # remove shadows
    yield cv2.cvtColor(ip.enhance(image), cv2.COLOR_GRAY2BGR)  # clean and straighten


def read_label(image):
    """Return (text, reading score from 0 to 100, whether the photo is blurry)."""
    blurry = ip.is_blurry(image)
    best = ocr.read(image)
    for picture in _second_tries(image):
        if _useful(best) and best.confidence >= analysis.LOW_CONFIDENCE:
            break  # good enough
        result = ocr.read(picture)
        if _quality(result) > _quality(best):
            best = result
    return best.text, best.confidence, blurry
