"""The Lane class on its own, without the web server."""
from __future__ import annotations

import time

import pytest

from conftest import EXAMPLES
from server.lanes import SEEN_RECENTLY, CameraOffline, Lane

FOLDER = {"id": 1, "camera": {"folder": str(EXAMPLES)}}
NOWHERE = {"id": 2, "name": "Demo", "camera": {"url": "http://127.0.0.1:9", "timeout": 2}}


def test_from_config():
    lane = Lane.from_config(FOLDER, "left", {})
    assert (lane.id, lane.name, lane.camera.rotate, lane.has_address) == (1, "Lane 1", "left", False)
    assert lane.config_url is None


def test_stored_settings_go_before_config():
    stored = {"rotate": "180", "camera_url": {"config": "http://127.0.0.1:9", "url": "http://192.168.1.80"}}
    lane = Lane.from_config(NOWHERE, "none", stored)
    assert lane.camera.rotate == "180"
    assert lane.camera.url == "http://192.168.1.80" and lane.config_url == "http://127.0.0.1:9"
    # an address found for another address in config.yaml is not used
    lane = Lane.from_config(NOWHERE, "none", {"camera_url": {"config": "http://10.0.0.5", "url": "http://192.168.1.80"}})
    assert lane.camera.url == "http://127.0.0.1:9"


def test_display_name():
    dutch = lambda text, **v: text.replace("Lane", "Baan").format(**v)    # noqa: E731
    assert Lane.from_config(FOLDER, "none", {}).display_name(dutch) == "Baan 1"
    assert Lane.from_config(NOWHERE, "none", {}).display_name(dutch) == "Demo"


def test_capture_and_frame():
    lane = Lane.from_config(FOLDER, "none", {})
    assert lane.seen is None
    first = lane.capture(peek=True)
    assert lane.capture(peek=True).image.shape == first.image.shape      # peek: stays at the same photo
    assert lane.seen is not None and not lane.busy
    h, w = first.image.shape
    assert lane.frame_size() == (w, h)


def test_offline():
    lane = Lane.from_config(NOWHERE, "none", {})
    assert lane.is_online() is False
    with pytest.raises(CameraOffline):
        lane.frame_size()


def test_busy_counts_as_online_only_when_seen_recently():
    lane = Lane.from_config(NOWHERE, "none", {})
    with lane.lock:
        assert lane.busy and lane.is_online() is False           # never answered: a busy lane is not green
        lane.seen = time.monotonic()
        assert lane.is_online() is True
        lane.seen = time.monotonic() - SEEN_RECENTLY - 1
        assert lane.is_online() is False


def test_rotate_and_address():
    lane = Lane.from_config(FOLDER, "none", {})
    lane.frame = (2560, 1920)
    assert lane.set_rotate("left") is True and lane.frame is None
    assert lane.set_rotate("left") is False
    other = Lane.from_config(NOWHERE, "none", {})
    other.frame = (2560, 1920)
    other.use_address("http://192.168.0.105")
    assert other.camera.url == "http://192.168.0.105" and other.frame is None
