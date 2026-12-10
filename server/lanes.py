"""A lane: its camera, and what the server keeps about it while it runs.

What must survive a restart (corners, card, calibre, distance, series) is in the database (storage.py);
a Lane holds the camera and the things that only matter now: the lock (one photo at a time), the size
of the camera's frame, when the camera last answered, the scale of the card in the last live image.
"""
from __future__ import annotations

import re
import threading
import time

from .cameras import make_camera, rotation

SEEN_RECENTLY = 90            # s: a lane busy taking a photo counts as online only if its camera answered this recently


class CameraOffline(Exception):
    """The camera does not answer."""


class Lane:
    def __init__(self, lane_id: int, name: str, camera):
        self.id = lane_id
        self.name = name                      # from config.yaml; display_name() is what a page shows
        self.camera = camera
        self.lock = threading.Lock()          # one photo per lane at a time
        self.frame: tuple[int, int] | None = None     # (width, height) of the camera's whole frame
        self.seen: float | None = None        # time.monotonic() when the camera last answered
        self.live_scale: tuple[float, float] | None = None    # (px/mm of the card, time) of the last live image (Focus)
        self.config_url = camera.url if self.has_address else None    # the address in config.yaml

    @classmethod
    def from_config(cls, lane_cfg: dict, default_rotate: str, stored: dict) -> "Lane":
        """lane_cfg: this lane in config.yaml. stored: the lane in the database (storage.lane), whose
        rotation (Camera test) and camera address (New camera, Find cameras) go before config.yaml."""
        lane_id = int(lane_cfg["id"])
        lane = cls(lane_id, lane_cfg.get("name", f"Lane {lane_id}"), make_camera(lane_cfg.get("camera", {}), default_rotate))
        if stored.get("rotate"):
            lane.camera.rotate = rotation(stored["rotate"])
        found = stored.get("camera_url")
        if lane.has_address and found and found["config"] == lane.config_url:
            lane.camera.url = found["url"]
        return lane

    @property
    def has_address(self) -> bool:
        """A real camera on the network (not a folder with photos)."""
        return hasattr(self.camera, "url")

    @property
    def busy(self) -> bool:
        """A photo is being taken."""
        return self.lock.locked()

    def display_name(self, tr) -> str:
        """'Lane 3' (also when config.yaml says so) in the page's language; a name of its own (e.g. 'Demo')
        stays as it is. tr: the translation function of the page."""
        m = re.fullmatch(r"\s*Lane\s+(\d+)\s*", self.name)
        return tr("Lane {n}", n=m.group(1)) if m else self.name

    # ---- the camera ---------------------------------------------------------------------------
    def capture(self, region=None, exposure=None, peek: bool = False, scale: int = 1):
        """A photo; peek: for setting up, a folder camera does not go to its next photo."""
        with self.lock:
            if peek and hasattr(self.camera, "peek"):
                result = self.camera.peek(region, exposure, scale)
            else:
                result = self.camera.capture(region, exposure, scale)
            self.seen = time.monotonic()
            return result

    def frame_size(self) -> tuple[int, int]:
        """(width, height) of the whole frame; asks the camera the first time."""
        if self.frame is None:
            status = self.camera.status()
            if not status.get("online"):
                raise CameraOffline()
            self.frame = (int(status["width"]), int(status["height"]))
        return self.frame

    def is_online(self, timeout: float = 3) -> bool:
        """For the colours on the start page. While a photo is taken the camera is busy, not gone,
        if it answered not long ago."""
        if self.busy:
            return self.seen is not None and time.monotonic() - self.seen < SEEN_RECENTLY
        online = bool(self.camera.status(timeout=timeout).get("online"))
        if online:
            self.seen = time.monotonic()
        return online

    def set_rotate(self, rotate: str) -> bool:
        """Turn the photos; True when that changed something."""
        with self.lock:                       # not halfway a photo
            if rotate == self.camera.rotate:
                return False
            self.camera.rotate = rotate
            self.frame = None                 # width and height may be swapped
            return True

    def use_address(self, url: str) -> None:
        """The camera is at another address now (New camera, Find cameras)."""
        with self.lock:
            self.camera.url = url
            self.frame = None
