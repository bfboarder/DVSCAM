"""Cameras that got another address: look for them on the network and keep their new address.

A router hands out addresses (the Windows version with a travel router); after a restart of the router a camera
may have another one. By hand: New camera -> Find cameras. By itself (Windows version only): when a camera lane
is offline, right away, then less and less often while the same lanes stay offline (a lane may have no camera).
"""
from __future__ import annotations

import logging
import threading
import time

from . import flasher
from .host import Host
from .range import Range

log = logging.getLogger("dvscam")
AUTO_FIND_FIRST = 30          # s: look for an offline camera again after this, then twice as long
AUTO_FIND_MAX = 600           # s: at most this long between two searches while the same lanes stay offline


class CameraFinder:
    def __init__(self, rng: Range, host: Host):
        self.rng = rng
        self.host = host
        self.finding = threading.Lock()           # one search at a time, by hand or by itself
        self._lock = threading.Lock()             # several pages ask at the same time
        self._next = 0.0
        self._wait = AUTO_FIND_FIRST
        self._offline: set[int] = set()

    def own_address(self) -> str | None:
        return self.host.own_address([lane.camera.url for lane in self.rng.camera_lanes()])

    def find_and_use(self, own: str) -> list[dict]:
        """Look for the cameras on the network of `own` and use their addresses."""
        with self.finding:
            found = flasher.find_cameras(own)
            lanes = {lane.id: lane for lane in self.rng.camera_lanes()}
            for c in found:
                c["double"] = sum(o["lane"] == c["lane"] for o in found) > 1
                lane = lanes.get(c["lane"])
                c["used"] = bool(lane) and not c["double"]
                if c["used"] and lane.camera.url != c["url"]:
                    log.info("Lane %d: camera found at %s (was %s)", c["lane"], c["url"], lane.camera.url)
                    self.rng.use_address(c["lane"], c["url"])
            return found

    def offline(self, lanes: set[int], every_lane: bool = False) -> None:
        """These camera lanes are offline: look for the cameras in the background when it is time.
        every_lane: `lanes` holds every lane that is offline now (start page), not just the one asked about."""
        if not self.host.looks_for_cameras:
            return
        with self._lock:
            now = time.monotonic()
            if lanes - self._offline:                 # another lane went offline: look soon
                self._wait, self._next = AUTO_FIND_FIRST, min(self._next, now)
            self._offline = lanes if every_lane else self._offline | lanes
            if not lanes or self.finding.locked() or now < self._next:
                return
            own = self.own_address()
            self._next = now + self._wait
            self._wait = min(self._wait * 2, AUTO_FIND_MAX)
        if own:
            threading.Thread(target=self._run, args=(own,), name="find-cameras", daemon=True).start()

    def _run(self, own: str) -> None:
        try:
            self.find_and_use(own)
        except Exception:
            log.exception("Looking for cameras")
