"""The computer itself: shut down or stop, the check of the Windows PC, Settings, and New camera (flash a
camera board over USB, find cameras on the network). What works where is in host.py."""
from __future__ import annotations

import logging
import subprocess
import threading

from flask import Blueprint, abort, jsonify, render_template, request, session

from .. import flasher, settings
from ..web import admin_api, admin_page, body, lane_name, rng, site

log = logging.getLogger("dvscam")
bp = Blueprint("system", __name__)


@bp.post("/api/system/shutdown")
@admin_api
def api_shutdown():
    """Switch the Pi off (button on the start page). Needs the sudoers rule from deploy/."""
    if not site().host.can_shut_down:
        abort(501, "Shutting down only works on the Raspberry Pi")
    allowed = subprocess.run(["sudo", "-n", "-l", "/usr/bin/systemctl", "poweroff"], capture_output=True).returncode == 0
    if not allowed:
        abort(403, "The server may not switch the Pi off: install deploy/dvscam-shutdown.sudoers (see README)")
    log.warning("Shutdown requested from %s", request.remote_addr)
    # two seconds later, so this answer still reaches the browser
    subprocess.Popen(["sh", "-c", "sleep 2; sudo -n /usr/bin/systemctl poweroff"], start_new_session=True)
    return jsonify({"ok": True})


@bp.post("/api/system/stop")
@admin_api
def api_stop():
    """Stop the program (button on the start page, Windows version)."""
    if not site().host.can_stop(request.remote_addr):
        abort(403, "Stopping only works on the PC that runs DVS CAM")
    log.info("Stopped from the start page")
    site().host.stop()
    return jsonify({"ok": True})


@bp.get("/api/pc/check")
def api_pc_check():
    """Windows version: is this PC ready for a session? Shown on the start page, on the PC itself."""
    host = site().host
    power = host.pc_power()
    if power is None or not host.is_this_pc(request.remote_addr):
        return jsonify({"checks": []})
    checks = []
    battery = power.get("battery")
    if power.get("mains") is False and battery is not None:
        checks.append({"level": "bad" if battery < 30 else "note",
                       "text": f"This laptop runs on its battery ({battery}%). Plug it in if you can; "
                               "a session of 2 hours is fine on a full battery."})
    lid = power.get("lid") or {}
    now = lid.get("ac" if power.get("mains") is not False else "dc")
    if now and now != "nothing":
        checks.append({"level": "bad",
                       "text": f"Closing the lid makes this laptop {now}, and then every lane stops. Keep the lid open, "
                               "or in Windows: search for \"lid\" (Change what closing the lid does) and choose Do nothing."})
    shooters = str(rng().wifi.get("ssid") or "")
    on = host.pc_wifi_name()
    if shooters and on and on != shooters:
        checks.append({"level": "bad",
                       "text": f"This PC is on the wifi {on}, but the cameras and shooters use {shooters} (Settings)."})
    return jsonify({"checks": checks})


# ---- Settings: name, logo, lanes, PIN, wifi in a form instead of config.yaml -----------------------------
# The server reads config.yaml only when it starts, so saving restarts it.
def need_settings() -> None:
    if not site().host.can_settings(request.remote_addr):
        abort(403, "This only works on the PC that runs DVS CAM")


@bp.get("/settings")
@admin_page
def settings_page():
    need_settings()
    return render_template("settings.html", welcome="welcome" in request.args, saved="saved" in request.args,
                           pi=site().host.pi_service)


@bp.get("/api/settings")
@admin_api
def api_settings():
    need_settings()
    r = rng()
    try:
        values = settings.read(r.config_file)
    except settings.SettingsError as e:
        return jsonify({"error": str(e)}), 409
    return jsonify({**values, "logo": r.logo_path.is_file(), "started": r.started,
                    "camera_net": settings.CAMERA_NET, "max_lanes": settings.MAX_LANES,
                    "fixed_port": site().host.pi_service})


@bp.post("/api/settings")
@admin_api
def api_save_settings():
    """Form with the settings (and maybe a logo): change config.yaml, then restart DVS CAM."""
    need_settings()
    r, host = rng(), site().host
    form = request.form.to_dict()
    if host.pi_service:                               # the port is in the systemd service, not in config.yaml
        form.pop("port", None)
    try:
        changed = settings.write(r.config_file, form)
        picture = request.files.get("logo")
        if picture and picture.filename:
            settings.save_logo(picture.read(), r.logo_path)
        elif form.get("no_logo") and r.logo_path.is_file():
            r.logo_path.unlink()
    except settings.SettingsError as e:
        return jsonify({"error": str(e)}), 400
    if changed["pin"] is not None:                    # stay logged in with the new PIN
        session.permanent = True
        session["admin"] = changed["pin"]
    log.info("Settings changed on the Settings page; restarting")
    threading.Timer(1, host.restart).start()          # one second: the answer still reaches the browser
    return jsonify({"ok": True, "port": changed["port"], "started": r.started})


# ---- a new camera: put the firmware on it over USB ---------------------------------------------------
def need_flash() -> None:
    host = site().host
    if host.can_flash(request.remote_addr):
        return
    if host.pi_service:
        abort(403, "First put esptool and the firmware on the Pi: see docs/guide.md, New camera")
    abort(403, "This only works on the PC that runs DVS CAM")


@bp.get("/camera/new")
@admin_page
def new_camera_page():
    need_flash()
    return render_template("new_camera.html", pi=site().host.flashes_on_pi)


@bp.get("/api/flash")
@admin_api
def api_flash_info():
    """What the page needs; with ?job only how far the flashing is."""
    need_flash()
    host = site().host
    job = host.flasher.state()
    if "job" in request.args:
        return jsonify({"job": job})
    wifi_now = host.camera_wifi()
    return jsonify({"job": job, "ports": host.flasher.ports(), "address": site().finder.own_address(),
                    "pi": host.flashes_on_pi,
                    "wifi": {"ssid": wifi_now.get("ssid"), "band": wifi_now.get("band"),
                             "has_password": wifi_now.get("password") is not None},     # never the password itself
                    "lanes": [{"id": lane.id, "name": lane_name(lane), "url": lane.camera.url} for lane in rng().camera_lanes()]})


@bp.post("/api/flash")
@admin_api
def api_flash():
    need_flash()
    host, data = site().host, body()
    lane = next((lane for lane in rng().camera_lanes() if lane.id == data.get("lane")), None)
    if lane is None:
        abort(400, "Choose a lane")
    ssid, password = str(data.get("ssid") or ""), str(data.get("password") or "")
    if data.get("pc_password"):                       # the password Windows keeps, or the one in config.yaml
        now = host.camera_wifi()
        if now.get("ssid") != ssid or now.get("password") is None:
            if not host.flashes_on_pi:
                abort(409, "This PC is no longer on that wifi network: type the password")
            abort(409, "Type the password of the wifi network")
        password = now["password"]
    try:
        host.flasher.start(str(data.get("port") or ""), lane.id, ssid, password, lane.camera.ota_token,
                           bool(data.get("static_ip")), rng().use_address)
    except flasher.FlashError as e:
        return jsonify({"error": str(e)}), 400
    return jsonify({"ok": True})


@bp.post("/api/cameras/find")
@admin_api
def api_find_cameras():
    """Look for cameras on the camera network and use their addresses (a router can give out new ones)."""
    need_flash()
    finder = site().finder
    own = finder.own_address()
    if not own:
        if not site().host.flashes_on_pi:
            abort(409, "This PC is not on a network")
        abort(409, "The Pi is not on the network of the cameras. Is its access point on?")
    return jsonify({"found": finder.find_and_use(own)})
