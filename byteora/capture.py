"""Get a photo from the ESP32-CAM, and check that image bytes are usable."""
import io
import os
import threading
import time

import numpy as np
import requests
from PIL import Image, ImageOps

# The environment variable is only for testing with tools/fake_camera.py
CAMERA_URL = os.environ.get("BYTEORA_CAMERA_URL", "http://192.168.4.1/photo")
TIMEOUT_SECONDS = 10
MAX_BYTES = 15 * 1024 * 1024

# One lock for the whole app, so two browser tabs cannot scan at once.
_scan_lock = threading.Lock()

NOT_CONNECTED = (
    "The camera is not connected. Check that the ESP32-CAM is powered on and "
    "that this laptop is joined to the Wi-Fi network 'FoodReader', then scan again."
)
TIMED_OUT = (
    "The camera did not send the photo within {seconds} seconds. Move closer to "
    "the camera, or unplug it, plug it back in, and scan again."
)


class CaptureError(Exception):
    """A problem with a message that is ready to show to the user."""


def load_image(data):
    """Turn image file bytes into an OpenCV (BGR) array, or raise CaptureError."""
    if not data:
        raise CaptureError("Invalid image: the file is empty. Please try again.")
    try:
        with Image.open(io.BytesIO(data)) as picture:
            picture.load()  # fails on cut-off or damaged files
            picture = ImageOps.exif_transpose(picture)  # fix phone-photo rotation
            rgb = np.array(picture.convert("RGB"))
    except Exception as error:
        raise CaptureError(
            "Invalid image: this is not a complete JPEG or PNG picture. "
            "Please scan again or choose another file."
        ) from error
    if min(rgb.shape[:2]) < 100:
        raise CaptureError("Invalid image: the picture is too small to read.")
    return rgb[:, :, ::-1].copy()  # RGB -> BGR


def fetch_photo(url=CAMERA_URL, timeout=TIMEOUT_SECONDS):
    """Ask the camera for a new photo and return the JPEG bytes."""
    if not _scan_lock.acquire(blocking=False):
        raise CaptureError("A scan is already running. Please wait for it to finish.")
    try:
        data = _download(url, timeout)
    finally:
        _scan_lock.release()
    load_image(data)  # reject broken pictures straight away
    return data


def _download(url, timeout):
    deadline = time.monotonic() + timeout
    timed_out = TIMED_OUT.format(seconds=timeout)
    connected = False
    session = requests.Session()
    session.trust_env = False  # never send local camera traffic through a proxy
    try:
        with session.get(url, timeout=timeout, stream=True) as response:
            connected = True
            if response.status_code != 200:
                raise CaptureError(
                    f"The camera answered with an error (code {response.status_code}). "
                    "Restart the camera and scan again."
                )
            data = bytearray()
            for chunk in response.iter_content(chunk_size=2048):
                data.extend(chunk)
                if time.monotonic() > deadline:
                    raise CaptureError(timed_out)
                if len(data) > MAX_BYTES:
                    raise CaptureError("Invalid image: the camera sent too much data.")
            return bytes(data)
    except requests.exceptions.ConnectTimeout as error:
        raise CaptureError(NOT_CONNECTED) from error
    except requests.exceptions.ReadTimeout as error:
        raise CaptureError(timed_out) from error
    except requests.exceptions.RequestException as error:
        if not connected:
            raise CaptureError(NOT_CONNECTED) from error
        if time.monotonic() >= deadline - 0.5:
            raise CaptureError(timed_out) from error
        raise CaptureError(
            "The connection dropped while the photo was arriving. Please scan again."
        ) from error
    finally:
        session.close()
