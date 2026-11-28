"""A pretend ESP32-CAM on this laptop, for testing without hardware.

    python tools/fake_camera.py                  serves samples/label.jpg
    python tools/fake_camera.py --delay 15       too slow: tests the timeout
    python tools/fake_camera.py --image samples/not_an_image.jpg
"""
import argparse
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def send_slowly(stream, data):
    """Send in small pieces. Large instant local transfers can stall on Windows."""
    for start in range(0, len(data), 4096):
        stream.write(data[start:start + 4096])
        time.sleep(0.003)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="samples/label.jpg")
    parser.add_argument("--delay", type=float, default=0, help="seconds before replying")
    parser.add_argument("--port", type=int, default=8080)
    options = parser.parse_args()
    image = Path(options.image)
    if not image.is_file():
        parser.error(f"{image} not found. Run: python tools/make_sample_label.py")

    class Camera(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/photo":
                self.send_error(404)
                return
            time.sleep(options.delay)
            data = image.read_bytes()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                send_slowly(self.wfile, data)
            except ConnectionError:
                pass  # the app gave up waiting

    print(f"Fake camera on http://127.0.0.1:{options.port}/photo  (Ctrl+C to stop)")
    try:
        ThreadingHTTPServer(("127.0.0.1", options.port), Camera).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
