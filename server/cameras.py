"""Camera sources. Each lane has one camera that returns a greyscale image (numpy array).

region:   (x, y, w, h) in camera pixels, or None for the whole frame
exposure: {"ae": -2} for automatic exposure, or {"exp": 300, "gain": 0} for fixed exposure
rotate:   "left" (90 degrees counter-clockwise), "right" (90 degrees clockwise), "180" or "none",
          for a camera that is mounted turned. The photo is turned right after decoding, so
          everything else (corners, regions, frame size) works in the turned image.
"""
from __future__ import annotations

import socket
import time
from pathlib import Path
from urllib.parse import urlsplit

import cv2
import numpy as np
import requests


ROTATIONS = {
    "none": None,
    "left": cv2.ROTATE_90_COUNTERCLOCKWISE,
    "right": cv2.ROTATE_90_CLOCKWISE,
    "180": cv2.ROTATE_180,
}


def rotation(value) -> str:
    """Check the 'rotate' setting from config.yaml."""
    key = str(value if value is not None else "none").strip().lower()
    if key in ("0", ""):
        key = "none"
    if key not in ROTATIONS:
        raise ValueError(f"rotate: use left, right, 180 or none (not {value!r})")
    return key


def turn(image: np.ndarray, rotate: str) -> np.ndarray:
    code = ROTATIONS[rotate]
    return image if code is None else cv2.rotate(image, code)


def turned_size(width: int, height: int, rotate: str) -> tuple[int, int]:
    return (height, width) if rotate in ("left", "right") else (width, height)


class CaptureResult:
    def __init__(self, image: np.ndarray, origin: tuple[int, int], seconds: float, nbytes: int, scale: int = 1):
        self.image = image          # greyscale, uint8
        self.origin = origin        # (x, y) of the top-left pixel in the full camera frame
        self.scale = scale          # 2 = every 2nd pixel (image is half size)
        self.seconds = seconds      # total time incl. transfer
        self.nbytes = nbytes


class HttpCamera:
    """An ESP32 camera running the esp32_arduino firmware."""

    def __init__(self, url: str, timeout: float = 60.0, ota_token: str = "", rotate: str = "none"):
        self.url = url.rstrip("/")
        self.timeout = timeout
        self.ota_token = ota_token
        self.rotate = rotation(rotate)

    def capture(self, region=None, exposure: dict | None = None, scale: int = 1) -> CaptureResult:
        params = {"s": scale} if scale > 1 else {}
        if region:
            x, y, w, h = (int(v) for v in region)
            params.update(x=x, y=y, w=w, h=h)
        for key in ("ae", "exp", "gain"):
            if exposure and exposure.get(key) is not None:
                params[key] = int(exposure[key])
        start = time.monotonic()
        r = requests.get(f"{self.url}/capture", params=params, timeout=self.timeout)
        if r.status_code != 200:
            try:
                message = r.json().get("error")
            except ValueError:
                message = None
            raise IOError(f"Camera: {message or 'error ' + str(r.status_code)}")
        data = r.content
        if r.headers.get("Content-Type", "").startswith("image/jpeg"):
            return self._from_jpeg(data, params, scale, time.monotonic() - start)
        w, h = int(r.headers["X-Width"]), int(r.headers["X-Height"])
        if len(data) != w * h:
            raise IOError(f"Incomplete photo received ({len(data)} of {w * h} bytes)")
        image = np.frombuffer(data, np.uint8).reshape(h, w)
        origin = (params.get("x", 0), params.get("y", 0))
        return CaptureResult(image, origin, time.monotonic() - start, len(data),
                             int(r.headers.get("X-Scale", 1)))

    def _from_jpeg(self, data: bytes, params: dict, scale: int, seconds: float) -> CaptureResult:
        """The Arduino firmware sends the whole frame as JPEG: decode it, turn it and crop here."""
        full = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if full is None:
            raise IOError("Broken JPEG received")
        full = turn(full, self.rotate)
        fh, fw = full.shape
        x = max(0, min(int(params.get("x", 0)), fw - 1))
        y = max(0, min(int(params.get("y", 0)), fh - 1))
        w = int(params.get("w", fw))
        h = int(params.get("h", fh))
        image = full[y:y + h, x:x + w][::scale, ::scale]
        return CaptureResult(np.ascontiguousarray(image), (x, y), seconds, len(data), scale)

    def status(self, timeout: float = 10) -> dict:
        start = time.monotonic()
        try:
            # the ESP serves one request at a time: during a photo (and the restart
            # of the camera after it) it can take several seconds to answer
            r = requests.get(f"{self.url}/status", timeout=timeout)
            r.raise_for_status()
            data = r.json()
            if "width" in data and "height" in data:
                data["width"], data["height"] = turned_size(int(data["width"]), int(data["height"]), self.rotate)
            data["rotate"] = self.rotate
            data["online"] = True
            data["ping_ms"] = round((time.monotonic() - start) * 1000)
            return data
        except (requests.RequestException, ValueError):
            return {"online": False}

    def local_address(self) -> str:
        """Our own IP address as the camera sees it (the network card that leads to the camera)."""
        host = urlsplit(self.url).hostname
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host, 80))          # UDP: no packet is sent, it only picks the route
            return s.getsockname()[0]

    def update_firmware(self, firmware_url: str) -> dict:
        """Let the camera download and install new firmware; it restarts afterwards."""
        params = {"url": firmware_url}
        if self.ota_token:
            params["token"] = self.ota_token
        # downloading ~1 MB and writing it to flash takes 10-30 s
        try:
            r = requests.get(f"{self.url}/ota", params=params, timeout=120)
        except requests.RequestException:
            raise IOError("Camera not reachable") from None
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code != 200:
            raise IOError(f"Camera: {data.get('error') or 'error ' + str(r.status_code)}")
        return data

    def reboot(self) -> None:
        """Restart the camera board (firmware 0.5.0 and later), e.g. to join the strongest access point again."""
        params = {"token": self.ota_token} if self.ota_token else {}
        try:
            r = requests.get(f"{self.url}/restart", params=params, timeout=15)
        except requests.RequestException:
            raise IOError("Camera not reachable") from None
        if r.status_code == 404:
            raise IOError("This camera cannot restart over wifi yet: update its firmware to 0.5.0 or later")
        if r.status_code != 200:
            try:
                error = r.json().get("error")
            except ValueError:
                error = None
            raise IOError(f"Camera: {error or 'error ' + str(r.status_code)}")


class FolderCamera:
    """Development stand-in: returns the images in a folder one by one (sorted by name).

    Put e.g. 01_clean.jpg, 02_series1.jpg, 03_series2.jpg in the folder to simulate an evening.
    A new card starts again at the first image; after the last image it keeps returning the last one.
    Exposure settings are ignored.
    """

    EXTENSIONS = {".jpg", ".jpeg", ".png"}

    def __init__(self, folder: str, rotate: str = "none"):
        self.rotate = rotation(rotate)
        self.folder = Path(folder)
        self._files = sorted(p for p in self.folder.iterdir() if p.suffix.lower() in self.EXTENSIONS)
        if not self._files:
            raise FileNotFoundError(f"No images found in {self.folder}")
        self._index = 0

    def _read(self, index: int, region, scale: int = 1) -> CaptureResult:
        image = turn(cv2.imread(str(self._files[index]), cv2.IMREAD_GRAYSCALE), self.rotate)
        x = y = 0
        if region:
            x, y, w, h = (int(v) for v in region)
            image = image[y:y + h, x:x + w]
        image = np.ascontiguousarray(image[::scale, ::scale])
        return CaptureResult(image, (x, y), 0.0, image.size, scale)

    def capture(self, region=None, exposure=None, scale: int = 1) -> CaptureResult:
        result = self._read(self._index, region, scale)
        self._index = min(self._index + 1, len(self._files) - 1)
        return result

    def peek(self, region=None, exposure=None, scale: int = 1) -> CaptureResult:
        """Photo for setting up: does not advance."""
        return self._read(self._index, region, scale)

    def restart(self) -> None:
        self._index = 0

    def status(self, timeout: float | None = None) -> dict:
        h, w = turn(cv2.imread(str(self._files[0]), cv2.IMREAD_GRAYSCALE), self.rotate).shape
        return {"online": True, "source": "folder", "folder": str(self.folder), "width": w, "height": h,
                "rotate": self.rotate}


def make_camera(config: dict, default_rotate: str = "none"):
    rotate = config.get("rotate", default_rotate)
    if "url" in config:
        return HttpCamera(config["url"], timeout=config.get("timeout", 60), ota_token=str(config.get("ota_token", "")),
                          rotate=rotate)
    if "folder" in config:
        return FolderCamera(config["folder"], rotate=rotate)
    raise ValueError("Camera needs 'url' or 'folder' in config.yaml")
