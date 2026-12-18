"""Admin things: own cards, distance, rotation, Settings and New camera (as the Windows version and the Pi set them up)."""
from __future__ import annotations

import pytest

from conftest import CORNERS


def a_card(admin, tid: str = "club_card", name: str = "Club card") -> dict:
    """A copy of the first standard card, under another id and name."""
    card = dict(admin.get("/api/cards").json["standard"][0])
    for key in ("replaced", "ring_line", "x_rule"):
        card.pop(key, None)
    return {**card, "id": tid, "name": name}


def test_own_cards(admin, app):
    cards = admin.get("/api/cards").json
    assert cards["own"] == [] and len(cards["standard"]) >= 10

    r = admin.post("/api/cards", json=a_card(admin))
    assert r.status_code == 200, r.text
    tid = r.json["id"]
    assert r.json["notes"]                        # the same as a standard card: the page warns
    own = admin.get("/api/cards").json["own"]
    assert [c["id"] for c in own] == [tid]

    changed = {**a_card(admin, tid), "name": "Club card 2"}
    assert admin.put(f"/api/cards/{tid}", json=changed).status_code == 200
    assert admin.get("/api/cards").json["own"][0]["name"] == "Club card 2"

    exported = admin.get("/cards/export")
    assert exported.status_code == 200 and tid.encode() in exported.data

    assert admin.post("/api/lanes/1/target", json={"target": tid}).status_code == 200    # usable on a lane
    assert admin.get("/api/lanes/1").json["target"] == tid

    assert admin.delete(f"/api/cards/{tid}").status_code == 409             # still in use on lane 1
    admin.post("/api/lanes/1/target", json={"target": "auto"})
    admin.post("/api/lanes/1/target", json={"target": "issf_10m_air_pistol"})
    assert admin.delete(f"/api/cards/{tid}").status_code == 200
    assert admin.get("/api/cards").json["own"] == []


def test_own_card_must_be_valid(admin):
    r = admin.post("/api/cards", json={"id": "bad", "name": "", "card": [10, 10], "rings": {}})
    assert r.status_code == 400


def test_camera_focus_distance(app, admin):
    """The lenses are focused for 3 m, unless config.yaml says otherwise."""
    r = app.extensions["dvscam"].range
    assert r.focus_m == 3.0
    assert r.camera_distance(1, {"frame_scale": 2.5})["m"] == 3.0
    assert "(3.0 m)" in admin.get("/lane/1/camera").text


def test_distance_and_rotation(admin):
    assert admin.post("/api/lanes/1/distance", json={"distance_m": 100}).status_code == 200
    assert admin.get("/api/lanes/1").json["distance_m"] == 100
    assert admin.post("/api/lanes/1/distance", json={"distance_m": -3}).status_code == 400

    admin.post("/api/lanes/1/preview")
    admin.post("/api/lanes/1/corners", json={"corners": CORNERS})
    r = admin.post("/api/lanes/1/rotate", json={"rotate": "180"})
    assert r.status_code == 200, r.text
    lane = admin.get("/api/lanes/1").json
    assert lane["rotate"] == "180" and not lane["corners"]          # another rotation clears the corners
    assert admin.post("/api/lanes/1/rotate", json={"rotate": "sideways"}).status_code == 400


def test_target_choice(anon):
    r = anon.post("/api/lanes/1/target", json={"target": "issf_10m_air_pistol"})
    assert r.status_code == 200 and (r.json["width_mm"], r.json["height_mm"]) == (170, 170)
    lane = anon.get("/api/lanes/1").json
    assert lane["target"] == "issf_10m_air_pistol" and lane["target_auto"] is False
    r = anon.post("/api/lanes/1/target", json={"target": None, "width_mm": 300, "height_mm": 200})
    assert r.status_code == 200 and anon.get("/api/lanes/1").json["target"] is None
    assert anon.post("/api/lanes/1/target", json={"target": "no_such_card"}).status_code == 400
    assert anon.post("/api/lanes/1/target", json={"target": "auto"}).json["auto"] is True


# ---- Windows version: windows/launcher.py sets these ------------------------------------------------
@pytest.fixture
def windows(app):
    restarts = []
    app.config.update(IS_THIS_PC=lambda address: True, STOP_PROGRAM=lambda: None,
                      RESTART_PROGRAM=lambda: restarts.append(1),
                      PC_ADDRESS=lambda: "192.168.1.57",
                      PC_WIFI=lambda: {"ssid": "Home", "band": "2.4", "password": "secret-pw"})
    return restarts


def test_settings_windows(admin, windows, config_file):
    assert admin.get("/settings").status_code == 200
    info = admin.get("/api/settings").json
    assert info["title"] == "Test range" and "secret-pw" not in str(info)


class FakeFlasher:
    def __init__(self):
        self.started = None

    def state(self):
        return {"step": "idle", "log": []}

    def ports(self):
        return [{"port": "COM7", "name": "USB-Enhanced-SERIAL CH343", "board": True, "native": False}]

    def start(self, *args):
        self.started = args


def test_new_camera_windows(admin, app, windows):
    fake = FakeFlasher()
    app.config["FLASHER"] = fake
    info = admin.get("/api/flash").json
    assert info["pi"] is False and info["address"] == "192.168.1.57"
    assert info["wifi"] == {"ssid": "Home", "band": "2.4", "has_password": True}       # never the password itself
    assert [l["id"] for l in info["lanes"]] == [2]                                     # only lanes with a real camera
    r = admin.post("/api/flash", json={"port": "COM7", "lane": 2, "ssid": "Home", "password": "", "pc_password": True,
                                       "static_ip": False})
    assert r.status_code == 200, r.text
    assert fake.started[:4] == ("COM7", 2, "Home", "secret-pw")
    r = admin.post("/api/flash", json={"port": "COM7", "lane": 2, "ssid": "Other", "pc_password": True})
    assert r.status_code == 409
    assert admin.post("/api/flash", json={"port": "COM7", "lane": 1, "ssid": "Home"}).status_code == 400


def test_restart_camera(anon, admin, monkeypatch):
    import requests
    assert anon.post("/api/lanes/2/restart").status_code == 401                 # behind the PIN
    assert admin.post("/api/lanes/1/restart").status_code == 400                # lane 1 is a folder of photos

    class Answer:
        def __init__(self, code, data=None):
            self.status_code, self.data = code, data or {}

        def json(self):
            return self.data

    asked = []

    def fake_get(url, params=None, timeout=None):
        asked.append((url, params))
        return answer
    monkeypatch.setattr(requests, "get", fake_get)

    answer = Answer(200, {"ok": True})
    assert admin.post("/api/lanes/2/restart").status_code == 200
    assert asked[-1][0].endswith("/restart")
    answer = Answer(404, {"error": "use /status, /capture or /ota"})               # firmware 0.4.0
    r = admin.post("/api/lanes/2/restart")
    assert r.status_code == 502 and "0.5.0" in r.json["error"]
    answer = Answer(403, {"error": "wrong token"})
    r = admin.post("/api/lanes/2/restart")
    assert r.status_code == 502 and "wrong token" in r.json["error"]
