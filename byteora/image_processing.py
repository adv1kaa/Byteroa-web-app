"""Clean up a label photo with OpenCV so that text is easier to read."""
import cv2
import numpy as np

# Below this sharpness score the photo is treated as blurry.
# Raise it if blurry photos get through, lower it if sharp photos are rejected.
BLUR_THRESHOLD = 60.0

_ROTATIONS = {
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def rotate_quarter(image, degrees):
    """Rotate clockwise by 0, 90, 180 or 270 degrees."""
    degrees %= 360
    return cv2.rotate(image, _ROTATIONS[degrees]) if degrees in _ROTATIONS else image


def to_gray(image):
    return image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def resize_for_ocr(gray):
    """Tesseract works best when the picture is neither tiny nor huge."""
    longest = max(gray.shape)
    if longest < 1600:
        scale = 1600 / longest
    elif longest > 3000:
        scale = 3000 / longest
    else:
        return gray
    method = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
    return cv2.resize(gray, None, fx=scale, fy=scale, interpolation=method)


def sharpness(image):
    """Higher means sharper (variance of the Laplacian at a fixed width)."""
    gray = to_gray(image)
    scale = 1000 / gray.shape[1]
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def is_blurry(image):
    return sharpness(image) < BLUR_THRESHOLD


def _rotate(image, angle, flags=cv2.INTER_CUBIC):
    """Rotate by any angle (anticlockwise), growing the canvas so nothing is cut off."""
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    cos, sin = abs(matrix[0, 0]), abs(matrix[0, 1])
    new_width = int(height * sin + width * cos)
    new_height = int(height * cos + width * sin)
    matrix[0, 2] += (new_width - width) / 2
    matrix[1, 2] += (new_height - height) / 2
    return cv2.warpAffine(
        image, matrix, (new_width, new_height), flags=flags,
        borderMode=cv2.BORDER_REPLICATE,
    )


def estimate_skew(gray, limit=15.0, step=0.5):
    """Find the small tilt that makes the lines of text most horizontal."""
    scale = min(1.0, 800 / max(gray.shape))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    # White "ink" on black; works for dark-on-light and light-on-dark labels.
    mode = cv2.THRESH_BINARY_INV if np.median(small) > 127 else cv2.THRESH_BINARY
    ink = cv2.adaptiveThreshold(
        small, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, mode, 31,
        15 if mode == cv2.THRESH_BINARY_INV else -15,
    )
    if cv2.countNonZero(ink) < 50:
        return 0.0

    def score(angle):
        height, width = ink.shape
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
        turned = cv2.warpAffine(ink, matrix, (width, height), flags=cv2.INTER_NEAREST)
        rows = turned.sum(axis=1, dtype=np.float64)
        return float(np.sum(np.diff(rows) ** 2))

    angles = np.arange(-limit, limit + step, step)
    best = max(angles, key=score)
    # Only correct when the evidence is clear and not at the edge of the search.
    if abs(best) >= limit or score(best) < score(0.0) * 1.05:
        return 0.0
    return float(best)


def flatten_light(image):
    """Even out shadows and uneven lighting, giving dark text on a white page."""
    gray = resize_for_ocr(to_gray(image))
    if np.median(gray) < 110:
        gray = cv2.bitwise_not(gray)  # light text on a dark label
    # Estimate the paper brightness (text removed) and divide it out.
    small = cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    paper = cv2.medianBlur(cv2.dilate(small, np.ones((7, 7), np.uint8)), 21)
    paper = cv2.resize(paper, (gray.shape[1], gray.shape[0]))
    return cv2.divide(gray, paper, scale=255)


def table_image(image):
    """Straighten the page and erase table borders, which confuse text reading."""
    page = flatten_light(image)
    angle = estimate_skew(page)
    if abs(angle) >= 0.5:
        page = _rotate(page, angle)
    ink = cv2.threshold(page, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    length = max(60, page.shape[1] // 20)  # much longer than any letter stroke
    mask = np.zeros_like(ink)
    for shape in ((length, 1), (1, length)):  # horizontal, then vertical lines
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, shape)
        mask |= cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel)
    page[cv2.dilate(mask, np.ones((3, 3), np.uint8)) > 0] = 255
    return page


def enhance(image):
    """Grayscale -> resize -> straighten -> denoise -> contrast -> sharpen."""
    gray = resize_for_ocr(to_gray(image))
    angle = estimate_skew(gray)
    if abs(angle) >= 0.5:
        gray = _rotate(gray, angle)
    gray = cv2.fastNlMeansDenoising(gray, None, h=7)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    soft = cv2.GaussianBlur(gray, (0, 0), sigmaX=1.5)
    return cv2.addWeighted(gray, 1.5, soft, -0.5, 0)  # unsharp mask
