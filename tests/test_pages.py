"""Every page opens; the admin pages and API need the PIN; languages; old addresses; what /files/ gives."""
from __future__ import annotations

import pytest

SHOOTER_PAGES = ["/", "/help", "/lane/1", "/lane/1/watch", "/lane/2", "/lang/nl", "/lane/1/watch/qr.svg",
                 "/manifest.webmanifest", "/icon-192.png", "/api/lanes", "/api/lanes/1", "/api/system/disk"]
ADMIN_PAGES = ["/admin", "/lane/1/camera", "/lane/1/focus", "/poster", "/cards", "/signal", "/cards/export"]
ADMIN_API_GET = ["/api/cards", "/api/signal"]


@pytest.mark.parametrize("path", SHOOTER_PAGES)
def test_shooter_pages_open(anon, path):
    r = anon.get(path)
    assert r.status_code in (200, 302), f"{path}: {r.status_code}"


@pytest.mark.parametrize("path", ADMIN_PAGES)
def test_admin_pages_need_the_pin(anon, admin, path):
    r = anon.get(path)
    assert r.status_code == 302 and "/admin" in r.headers["Location"], f"{path}: {r.status_code}"
    assert admin.get(path).status_code == 200, path


def test_admin_api_needs_the_pin(anon, admin):
    for path in ADMIN_API_GET:
        assert anon.get(path).status_code == 401, path
        assert admin.get(path).status_code == 200, path
    assert anon.get("/api/firmware").status_code == 200          # only what was uploaded; uploading needs the PIN
    assert anon.post("/api/firmware").status_code == 401
    assert anon.post("/api/lanes/1/testshot").status_code == 401
    assert anon.post("/api/lanes/1/distance", json={"distance_m": 100}).status_code == 401


def test_wrong_pin(anon):
    r = anon.post("/admin/login", data={"pin": "0000"})
    assert r.status_code == 200
    assert anon.get("/lane/1/camera").status_code == 302


def test_logout(admin):
    admin.get("/admin/logout")
    assert admin.get("/lane/1/camera").status_code == 302


def test_unknown_lane(anon):
    assert anon.get("/lane/7").status_code == 404
    assert anon.get("/api/lanes/7").status_code == 404


def test_old_dutch_addresses(anon):
    r = anon.get("/baan/1")
    assert r.status_code in (301, 302, 308) and r.headers["Location"].endswith("/lane/1")
    r = anon.get("/baan/1/camera")
    assert r.status_code in (301, 302, 308) and r.headers["Location"].endswith("/lane/1/camera")


def test_language(anon):
    assert "Series done" in anon.get("/lane/1").text
    assert "Serie klaar" in anon.get("/lane/1", headers={"Accept-Language": "nl"}).text     # the phone's language
    anon.get("/lang/en")
    assert "Series done" in anon.get("/lane/1", headers={"Accept-Language": "nl"}).text     # the choice goes first
    anon.get("/lang/nl")
    assert "Serie klaar" in anon.get("/lane/1").text


def test_files_gives_only_photos(anon):
    for path in ["/files/secret.key", "/files/dvscam.db", "/files/../config.yaml"]:
        assert anon.get(path).status_code in (403, 404), path


def test_start_page_lists_the_lanes(anon):
    page = anon.get("/").text
    assert "/lane/1" in page and "/lane/2" in page
    assert "TESTNET" in page                     # wifi QR code for joining


def test_online(anon):
    # lane 1 (example photos) is online, lane 2 (nothing at that address) is not
    assert anon.get("/api/online").json == {"1": True, "2": False}


def test_windows_only_things_are_hidden(admin):
    """Without windows/launcher.py: no Stop, no New camera, no Settings (not under systemd)."""
    assert admin.get("/camera/new").status_code == 403
    assert admin.get("/settings").status_code == 403
    assert admin.post("/api/system/stop").status_code == 403


def test_admin_page(anon, admin, app, monkeypatch):
    """The start page has only an Admin button; Shut down is on the admin page, behind the PIN, so one click works."""
    monkeypatch.setattr(type(app.extensions["dvscam"].host), "can_shut_down", property(lambda self: True))
    start = anon.get("/").get_data(as_text=True)
    assert 'href="/admin"' in start and "btn-shutdown" not in start
    r = anon.get("/admin")
    assert r.status_code == 302 and "/admin/login" in r.headers["Location"]
    page = admin.get("/admin").get_data(as_text=True)
    assert 'id="btn-shutdown"' in page and "Log out" in page and "/lane/1/camera" in page
    r = anon.post("/admin/login", data={"pin": "1234"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin")
