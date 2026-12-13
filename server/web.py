"""What every route needs: the parts of the server, the language of the request, and the admin PIN.

create_app() (app.py) puts a Site in app.extensions["dvscam"]; the routes reach it with site().
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from flask import abort, current_app, g, request, session

from . import i18n
from .finder import CameraFinder
from .host import Host
from .lanes import Lane
from .match import Matches
from .range import Range
from .recorder import Recorder


class Every:
    """An answer worked out at most every `seconds`, however many phones ask (all cameras at once)."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.lock = threading.Lock()
        self.time = float("-inf")
        self.value = None

    def get(self, make: Callable):
        with self.lock:
            if time.monotonic() - self.time > self.seconds:
                self.value = make()
                self.time = time.monotonic()
            return self.value


@dataclass
class Site:
    range: Range
    recorder: Recorder
    host: Host
    finder: CameraFinder
    languages: i18n.Languages
    matches: Matches
    online: Every = field(default_factory=lambda: Every(4))       # start page: which cameras answer
    signal: Every = field(default_factory=lambda: Every(1.5))     # Signal page


def site() -> Site:
    return current_app.extensions["dvscam"]


def rng() -> Range:
    return site().range


def body() -> dict:
    """The JSON the page sent ({} when none)."""
    return request.get_json(silent=True) or {}


def get_lane(lane_id: int) -> Lane:
    lanes = rng().lanes
    if lane_id not in lanes:
        abort(404, "Unknown lane")
    return lanes[lane_id]


# ---- language of the pages for shooters (i18n.py; English is in the code itself) ---------------
def lang() -> str:
    if "lang" not in g:
        g.lang = site().languages.pick(request.cookies.get("lang"), request.accept_languages)
    return g.lang


def tr(text: str, **values) -> str:
    """Text in the language of this request (English when there is no translation)."""
    return site().languages.tr(lang(), text, **values)


def lane_name(lane: Lane) -> str:
    return lane.display_name(tr)


# ---- admin PIN: keeps shooters out of Camera test, Focus, firmware and Shut down ------------
# Not real security (plain http on a closed wifi network), just a lock against curious fingers.
# Without admin_pin in config.yaml everything stays open. app.py checks it before every request.
def admin_page(view):
    """A page behind the PIN: without it, the login page."""
    view.admin = "page"
    return view


def admin_api(view):
    """An API call behind the PIN: without it, error 401."""
    view.admin = "api"
    return view


def is_admin() -> bool:
    """Logged in with the PIN (or no PIN set)."""
    pin = rng().admin_pin
    return not pin or session.get("admin") == pin
