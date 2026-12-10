"""DVSCAM web server: one page per lane, runs on the Raspberry Pi (or your PC while developing)."""
from __future__ import annotations

import dataclasses
import json
import logging
import math
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import cv2
import numpy as np
from flask import (Flask, Response, abort, jsonify, redirect, render_template, request, send_file,
                   g, send_from_directory, session, url_for)

from . import flasher, i18n, qr, recognise, settings, targets, vision
from .cameras import make_camera, rotation
from .config import ROOT, load_config
from .storage import Storage

log = logging.getLogger("dvscam")
LENS_SCALE = 7.5             # px/mm on the card x camera distance in m: 3.0 px/mm at 2.5 m (12 mm lens, OV5640, 2560 px)
AUTO_FIND_FIRST = 30          # s: Windows version, look for an offline camera again after this, then twice as long
AUTO_FIND_MAX = 600           # s: at most this long between two searches while the same lanes stay offline
SEEN_RECENTLY = 90            # s: a lane busy taking a photo counts as online only if its camera answered this recently


def create_app(config_path: str | None = None) -> Flask:
    config_file = Path(config_path) if config_path else ROOT / "config.yaml"
    config = load_config(config_file)
    started = time.time()                 # the Settings page sees a restart by this
    default_card = config["card_spec"]
    bulls = config.get("card", {}).get("bulls") or []
    default_hole_mm = float(config.get("hole_mm", 4.5))
    threshold = int(config.get("diff_threshold", 28))
    data_dir = config["data_dir"]
    storage = Storage(data_dir)
    keep_days = int(config.get("keep_days", 30))
    standard_types = targets.load()      # ring targets for the score (server/targets.json)
    own_cards = targets.OwnTargets(Path(data_dir) / "my_targets.json", standard_types)     # made on /cards
    card_types = {**standard_types, **own_cards.types()}        # a new dict after every change on /cards
    log.info("%d card types loaded, %d of them own cards", len(card_types), len(own_cards.cards))

    def remove_old_cards() -> None:
        """Delete the photos of cards older than keep_days, so the SD card does not fill up."""
        try:
            removed = storage.remove_old_cards(keep_days)
            if removed:
                log.info("Removed %d card(s) older than %d days", removed, keep_days)
        except Exception:
            log.exception("Removing old cards")

    remove_old_cards()

    lanes: dict[int, dict] = {}
    for lane_cfg in config.get("lanes", []):
        lane_id = int(lane_cfg["id"])
        name = lane_cfg.get("name", f"Lane {lane_id}")
        storage.ensure_lane(lane_id, name, lane_cfg.get("exposure", {"ae": -2}), lane_cfg.get("dark_exposure"),
                            {"width_mm": default_card.width_mm, "height_mm": default_card.height_mm},
                            default_hole_mm, default_card.px_per_mm)
        lanes[lane_id] = {
            "id": lane_id,
            "name": name,
            "camera": make_camera(lane_cfg.get("camera", {}), config.get("rotate", "none")),
            "lock": threading.Lock(),  # one capture per lane at a time
            "frame": None,             # (width, height) of the full camera frame
        }
        chosen = storage.lane(lane_id).get("rotate")      # set on the Camera test page: goes before config.yaml
        if chosen:
            lanes[lane_id]["camera"].rotate = rotation(chosen)
        found = storage.lane(lane_id).get("camera_url")   # from the page for a new camera
        camera = lanes[lane_id]["camera"]
        if hasattr(camera, "url"):
            lanes[lane_id]["config_url"] = camera.url
            if found and found["config"] == camera.url:
                camera.url = found["url"]

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024   # firmware uploads (~1 MB)
    firmware_dir = Path(data_dir) / "firmware"

    # ---- admin PIN: keeps shooters out of Camera test, Focus, firmware and Shut down ------------
    # Not real security (plain http on a closed wifi network), just a lock against curious fingers.
    # Without admin_pin in config.yaml everything stays open.
    admin_pin = str(config.get("admin_pin") or "").strip()
    key_file = Path(data_dir) / "secret.key"          # signs the login cookie; kept, so a restart keeps you logged in
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    app.secret_key = key_file.read_text().strip()
    app.permanent_session_lifetime = timedelta(hours=12)
    ADMIN_PAGES = {"camera_page", "focus_page", "poster_page", "cards_page", "api_export_cards", "new_camera_page",
                   "settings_page", "signal_page"}   # the poster shows the wifi password
    # 'Set up card' (api_preview, api_set_corners) is open: a shooter who hangs a new card may need it
    ADMIN_API = {"api_shutdown", "api_stop", "api_flash_info", "api_flash", "api_find_cameras", "api_distance", "api_camera_distance", "api_rotate", "api_set_exposure",
                 "api_upload_firmware", "api_update_firmware", "api_testshot", "api_focus",
                 "api_cards", "api_add_card", "api_change_card", "api_delete_card", "api_import_cards", "api_settings", "api_save_settings", "api_signal"}

    def is_admin() -> bool:
        return not admin_pin or session.get("admin") == admin_pin

    @app.before_request
    def admin_lock():
        if is_admin():
            return None
        if request.endpoint in ADMIN_PAGES:
            return redirect(url_for("admin_login", next=request.full_path.rstrip("?")))
        if request.endpoint in ADMIN_API:
            return jsonify({"error": tr("Admin PIN needed: open Camera test and enter the PIN")}), 401
        return None

    @app.route("/admin", methods=["GET", "POST"])
    def admin_login():
        nxt = request.values.get("next") or "/"
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"                                       # only back to a page of this site
        error = None
        if request.method == "POST":
            if secrets.compare_digest(request.form.get("pin", "").strip(), admin_pin):
                session.permanent = True
                session["admin"] = admin_pin
                return redirect(nxt)
            time.sleep(1)                                   # slows down guessing
            error = "Wrong PIN"
        return render_template("admin_login.html", title=title, next=nxt, error=error)

    @app.get("/admin/logout")
    def admin_logout():
        session.pop("admin", None)
        return redirect(url_for("index"))

    # ---- language of the pages for shooters (i18n.py; English is in the code itself) ---------------
    languages = i18n.Languages()

    def lang() -> str:
        if "lang" not in g:
            g.lang = languages.pick(request.cookies.get("lang"), request.accept_languages)
        return g.lang

    def tr(text: str, **values) -> str:
        """Text in the language of this request (English when there is no translation)."""
        return languages.tr(lang(), text, **values)

    @app.get("/lang/<code>")
    def set_language(code: str):
        """The language switch at the top of the pages: remembered on this phone for a year."""
        nxt = request.args.get("next") or "/"
        if not nxt.startswith("/") or nxt.startswith("//"):
            nxt = "/"
        resp = redirect(nxt)
        if code in languages.names:
            resp.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax")
        return resp

    def lane_name(lane: dict) -> str:
        """The lane's name: 'Lane 3' (also when config.yaml says so) in the page's language; a name
        of its own (e.g. 'Demo') stays as it is."""
        m = re.fullmatch(r"\s*Lane\s+(\d+)\s*", lane["name"])
        return tr("Lane {n}", n=m.group(1)) if m else lane["name"]

    @app.context_processor
    def language_helper():
        return {"_": tr, "english": lambda text, **values: i18n.fill(text, values), "lane_name": lane_name, "lang": lang(), "languages": languages.names, "i18n_js": languages.table(lang())}

    @app.context_processor
    def asset_helper():
        """asset('style.css') -> /static/style.css?v=<change time>: a changed file is never taken from the browser cache."""
        def asset(name: str) -> str:
            try:
                version = int((Path(app.static_folder) / name).stat().st_mtime)
            except OSError:
                version = 0
            return url_for("static", filename=name, v=version)
        return {"asset": asset, "brand": brand}
    title = config.get("title", "DVS CAM")

    # name and logo of the club in the header of every page. The logo is a local file (not in git):
    # 'logo:' in config.yaml, or branding/logo.png if it exists
    logo_path = Path(config.get("logo") or "branding/logo.png")
    if not logo_path.is_absolute():
        logo_path = ROOT / logo_path
    brand = {"title": title, "subtitle": config.get("subtitle", ""), "logo": logo_path.is_file()}

    @app.get("/logo")
    def logo():
        if not logo_path.is_file():
            abort(404)
        return send_file(logo_path, max_age=3600)

    # "Add to home screen" on a phone: app name and square icons (made from the logo)
    @app.get("/manifest.webmanifest")
    def manifest():
        name = f"{title} – {brand['subtitle']}" if brand["subtitle"] else title
        data = {
            "name": name, "short_name": title, "start_url": "/", "scope": "/", "display": "standalone",
            "background_color": "#18232e", "theme_color": "#18232e",
            "icons": [{"src": url_for("app_icon", size=s), "sizes": f"{s}x{s}", "type": "image/png"}
                      for s in (192, 512)],
        }
        return app.response_class(json.dumps(data), mimetype="application/manifest+json")

    icons: dict[int, bytes] = {}

    @app.get("/icon-<int:size>.png")
    def app_icon(size: int):
        if size not in (180, 192, 512):
            abort(404)
        if size not in icons:
            icons[size] = make_icon(size, logo_path if logo_path.is_file() else None)
        return app.response_class(icons[size], mimetype="image/png", headers={"Cache-Control": "max-age=3600"})

    def get_lane(lane_id: int) -> dict:
        if lane_id not in lanes:
            abort(404, "Unknown lane")
        return lanes[lane_id]

    def rel(path) -> str:
        return path.relative_to(data_dir).as_posix()

    def frame_size(lane: dict) -> tuple[int, int]:
        if lane["frame"] is None:
            status = lane["camera"].status()
            if not status.get("online"):
                abort(503, "Camera not reachable")
            lane["frame"] = (int(status["width"]), int(status["height"]))
        return lane["frame"]

    def lane_card(info: dict) -> vision.CardSpec:
        c = info.get("card") or {}
        return vision.CardSpec(
            width_mm=float(c.get("width_mm", default_card.width_mm)),
            height_mm=float(c.get("height_mm", default_card.height_mm)),
            px_per_mm=float(info.get("px_per_mm") or default_card.px_per_mm),
        )

    def lane_target(info: dict) -> targets.Target | None:
        """The card type chosen on this lane, or None (a card of a free size: no score)."""
        return card_types.get(info.get("target_id") or "")

    def offered_types() -> dict[str, targets.Target]:
        """The cards a shooter can choose: own cards first, without standard cards an own card replaces."""
        replaced = {t.replaces for t in card_types.values() if t.replaces}
        offered = {tid: t for tid, t in card_types.items() if tid not in replaced}
        return dict(sorted(offered.items(), key=lambda item: item[0] in standard_types))

    def recognisable_types() -> dict[str, targets.Target]:
        return {tid: t for tid, t in offered_types().items() if t.recognise}

    def save_frame_scale(lane_id: int, corners, width_mm: float, height_mm: float) -> None:
        storage.set_frame_scale(lane_id, math.sqrt(cv2.contourArea(np.float32(corners)) / (width_mm * height_mm)))

    def target_auto(info: dict) -> bool:
        """Recognise the card at New card: on unless the shooter chose a card (or a free size) by hand."""
        return info.get("target_auto") is None or bool(info["target_auto"])

    def bull_expect(info: dict):
        t = lane_target(info)
        return (t.black_diameter, t.visuals) if t else None

    def lane_bulls(info: dict, card: vision.CardSpec) -> list:
        """Bulls of this lane's card: measured on the clean card (every 'New card'). Not measured yet:
        the bulls from config.yaml, but only on the default card size they were written for."""
        if info.get("bulls"):
            return info["bulls"]
        same = (abs(card.width_mm - default_card.width_mm) < 1 and abs(card.height_mm - default_card.height_mm) < 1)
        return bulls if same else []

    def measure_bulls(lane_id: int, image, corners, card: vision.CardSpec, origin=(0, 0)) -> list:
        """Straighten `image` and measure the bulls on it; store them for the lane."""
        try:
            rect = vision.rectify(image, corners, card, origin)
            found = vision.find_bulls(rect, card, bull_expect(storage.lane(lane_id)))
        except Exception:
            app.logger.exception("measuring bulls")
            found = []
        storage.set_bulls(lane_id, found or None)
        return found

    def measure_from_preview(lane_id: int) -> list | None:
        """Measure the bull(s) on the photo the corners were tapped on (every 2nd pixel) for a quick answer;
        every 'New card' measures them again on the full photo."""
        info = storage.lane(lane_id)
        preview = cv2.imread(str(storage.path("lane%d" % lane_id, "preview.jpg")), cv2.IMREAD_GRAYSCALE)
        if preview is None or not info["corners"]:
            storage.set_bulls(lane_id, None)
            return None
        card = lane_card(info)
        half = [[x / 2, y / 2] for x, y in info["corners"]]
        return measure_bulls(lane_id, preview, half, vision.CardSpec(card.width_mm, card.height_mm, card.px_per_mm / 2))

    def capture(lane: dict, region=None, exposure=None, peek=False, scale=1):
        camera = lane["camera"]
        with lane["lock"]:
            if peek and hasattr(camera, "peek"):
                result = camera.peek(region, exposure, scale)
            else:
                result = camera.capture(region, exposure, scale)
            lane["seen"] = time.monotonic()
            return result

    # ---- pages ---------------------------------------------------------------
    @app.get("/")
    def index():
        # the wifi QR code on the start page needs no PIN: whoever sees this page is on the wifi already
        return render_template("index.html", lanes=lanes.values(), title=title, invite=invitation(),
                               can_shutdown=sys.platform.startswith("linux"), can_stop=can_stop(), can_flash=can_flash(),
                               can_settings=can_settings())

    # ---- poster for the range: a QR code to join the wifi and one to open the site ----------
    wifi = config.get("wifi") or {}

    def wifi_qr_text() -> str | None:
        """The standard wifi QR text (phones join with one tap), or None without wifi in config.yaml."""
        ssid, password = str(wifi.get("ssid") or ""), str(wifi.get("password") or "")
        if not ssid:
            return None

        def esc(value: str) -> str:
            """Backslash before the characters that have a meaning in the wifi QR text."""
            return "".join("\\" + c if c in '\\;,:"' else c for c in value)

        kind = "WPA" if password else "nopass"
        return f"WIFI:T:{kind};S:{esc(ssid)};" + (f"P:{esc(password)};" if password else "") + ";"

    # made once: the wifi settings do not change while the server runs
    _wifi_text = wifi_qr_text()
    invite = {
        "site": str(wifi.get("site") or "http://192.168.0.1"),
        "ssid": wifi.get("ssid"),
        "password": wifi.get("password") if wifi.get("show_password", True) else None,
        "wifi_svg": qr.svg(_wifi_text) if _wifi_text else None,
    }
    if invite["site"] != "auto":
        invite["site_svg"] = qr.svg(invite["site"])

    def invitation() -> dict:
        """The QR codes; with 'site: auto' the address of the site is the one this browser uses."""
        if invite["site"] != "auto":
            return invite
        site = request.host_url.rstrip("/")
        return {**invite, "site": site, "site_svg": qr.svg(site)}

    @app.get("/poster")
    def poster_page():
        """Printable poster (admin): join the DVSCAM wifi, then open the site. Hang it at the lanes."""
        return render_template("poster.html", title=title, **invitation())

    @app.get("/help")
    def help_page():
        """Guide for shooters, in English and Dutch (switch at the top)."""
        page = f"help/{lang()}.html" if (Path(app.root_path) / app.template_folder / "help" / f"{lang()}.html").is_file() else "help/en.html"
        return render_template("help.html", page=page, title=title, host=request.host, keep_days=keep_days)

    @app.get("/lane/<int:lane_id>")
    def lane_page(lane_id: int):
        lane = get_lane(lane_id)
        offered = offered_types()
        now = lane_target(storage.lane(lane_id))            # also when it is no longer offered
        if now:
            offered.setdefault(now.id, now)
        return render_template("lane.html", lane=lane, title=title, targets=list(offered.values()))

    @app.get("/lane/<int:lane_id>/watch")
    def watch_page(lane_id: int):
        """Read only: for others who want to follow a lane on their own phone or a screen."""
        return render_template("watch.html", lane=get_lane(lane_id), title=title)

    @app.get("/lane/<int:lane_id>/watch/qr.svg")
    def watch_qr(lane_id: int):
        """QR code of the watch page, with the address this phone uses for the Pi (DVSCAM wifi or home)."""
        get_lane(lane_id)
        url = request.host_url.rstrip("/") + url_for("watch_page", lane_id=lane_id)
        return Response(qr.svg(url), mimetype="image/svg+xml", headers={"Cache-Control": "no-cache"})

    @app.get("/lane/<int:lane_id>/camera")
    def camera_page(lane_id: int):
        return render_template("camera.html", lane=get_lane(lane_id), title=title)

    @app.get("/lane/<int:lane_id>/focus")
    def focus_page(lane_id: int):
        return render_template("focus.html", lane=get_lane(lane_id), title=title)

    # old Dutch URLs (bookmarks): /baan/N, /baan/N/camera, /baan/N/scherpstellen
    @app.get("/baan/<int:lane_id>")
    @app.get("/baan/<int:lane_id>/<page>")
    def old_lane_urls(lane_id: int, page: str = ""):
        target = {"": "lane_page", "camera": "camera_page", "scherpstellen": "focus_page"}.get(page)
        if target is None:
            abort(404)
        return redirect(url_for(target, lane_id=lane_id), 301)

    @app.get("/files/<path:filename>")
    def files(filename: str):
        """Only the photos of the lanes: the data folder also has the database and the login key."""
        if not re.fullmatch(r"lane\d+/(?:card\d+/)?\w+\.(?:jpg|png)", filename):
            abort(404)
        return send_from_directory(data_dir, filename)

    # ---- API: lane info and settings -----------------------------------------
    @app.get("/api/lanes")
    def api_lanes():
        return jsonify([
            {"id": l["id"], "name": lane_name(l), "calibrated": storage.get_corners(l["id"]) is not None}
            for l in lanes.values()
        ])

    online_cache = {"time": 0.0, "lanes": {}}
    online_lock = threading.Lock()

    @app.get("/api/online")
    def api_online():
        """Which cameras answer, for the colours on the start page. Checked at most every 4 s,
        all lanes at the same time, so several phones on the start page do not add load."""
        def check(lane: dict) -> bool:
            if lane["lock"].locked():           # taking a photo: busy, not gone, if it answered not long ago
                return time.monotonic() - lane.get("seen", -1e9) < SEEN_RECENTLY
            online = bool(lane["camera"].status(timeout=3).get("online"))
            if online:
                lane["seen"] = time.monotonic()
            return online

        with online_lock:
            if time.monotonic() - online_cache["time"] > 4:
                with ThreadPoolExecutor(max_workers=max(1, len(lanes))) as pool:
                    results = list(pool.map(check, lanes.values()))
                online_cache["lanes"] = {str(l["id"]): ok for l, ok in zip(lanes.values(), results)}
                online_cache["time"] = time.monotonic()
                maybe_find({l["id"] for l, ok in zip(lanes.values(), results) if not ok and hasattr(l["camera"], "url")},
                           every_lane=True)
            return jsonify(online_cache["lanes"])

    # ---- Windows version: is this PC ready for a session? Shown on the start page, on the PC itself -----------
    # windows/launcher.py sets PC_POWER (pc_power.state) and PC_WIFI.
    @app.get("/api/pc/check")
    def api_pc_check():
        if "PC_POWER" not in app.config or not app.config["IS_THIS_PC"](request.remote_addr):
            return jsonify({"checks": []})
        checks = []
        power = app.config["PC_POWER"]()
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
        shooters = str(wifi.get("ssid") or "")
        on = (app.config["PC_WIFI"]() or {}).get("ssid") if "PC_WIFI" in app.config else None
        if shooters and on and on != shooters:
            checks.append({"level": "bad",
                           "text": f"This PC is on the wifi {on}, but the cameras and shooters use {shooters} (Settings)."})
        return jsonify({"checks": checks})

    # ---- signal of every camera, for placing the cameras and the router (page /signal) ----------------
    signal_cache = {"time": 0.0, "lanes": []}
    signal_lock = threading.Lock()

    @app.get("/signal")
    def signal_page():
        return render_template("signal.html", title=title)

    @app.get("/api/signal")
    def api_signal():
        """Signal strength of every camera, at most every 1.5 s however many phones ask."""
        def check(lane: dict) -> dict:                  # in another thread: no lane_name (language of the request)
            row = {"id": lane["id"], "url": lane["camera"].url}
            if lane["lock"].locked():                   # taking a photo: do not disturb it
                return {**row, "busy": True}
            state = lane["camera"].status(timeout=3)
            return {**row, "online": bool(state.get("online")), "rssi": state.get("rssi"), "ping_ms": state.get("ping_ms")}

        with signal_lock:
            if time.monotonic() - signal_cache["time"] > 1.5:
                cams = camera_lanes()
                with ThreadPoolExecutor(max_workers=max(1, len(cams))) as pool:
                    signal_cache["lanes"] = list(pool.map(check, cams))
                signal_cache["time"] = time.monotonic()
                maybe_find({r["id"] for r in signal_cache["lanes"] if not r.get("online") and not r.get("busy")})
            return jsonify({"lanes": [{**r, "name": lane_name(lanes[r["id"]])} for r in signal_cache["lanes"]]})

    @app.get("/api/system/disk")
    def api_disk():
        """Free space where the photos are stored (start page)."""
        usage = shutil.disk_usage(data_dir)
        return jsonify({"free_gb": round(usage.free / 1e9, 1), "total_gb": round(usage.total / 1e9, 1),
                        "keep_days": keep_days})

    @app.post("/api/system/shutdown")
    def api_shutdown():
        """Switch the Pi off (button on the start page). Needs the sudoers rule from deploy/."""
        if not sys.platform.startswith("linux"):
            abort(501, "Shutting down only works on the Raspberry Pi")
        allowed = subprocess.run(["sudo", "-n", "-l", "/usr/bin/systemctl", "poweroff"],
                                 capture_output=True).returncode == 0
        if not allowed:
            abort(403, "The server may not switch the Pi off: install deploy/dvscam-shutdown.sudoers (see README)")
        log.warning("Shutdown requested from %s", request.remote_addr)
        # two seconds later, so this answer still reaches the browser
        subprocess.Popen(["sh", "-c", "sleep 2; sudo -n /usr/bin/systemctl poweroff"], start_new_session=True)
        return jsonify({"ok": True})

    # the Windows version (windows/launcher.py) sets STOP_PROGRAM, and IS_THIS_PC to check an address
    def can_stop() -> bool:
        """Only on the PC itself: a phone must not stop the server for everyone."""
        return "STOP_PROGRAM" in app.config and app.config["IS_THIS_PC"](request.remote_addr)

    @app.post("/api/system/stop")
    def api_stop():
        """Stop the program (button on the start page, Windows version)."""
        if not can_stop():
            abort(403, "Stopping only works on the PC that runs DVS CAM")
        log.info("Stopped from the start page")
        app.config["STOP_PROGRAM"]()
        return jsonify({"ok": True})

    # ---- a new camera: put the firmware on it over USB ---------------------------------------------------
    # Windows: windows/launcher.py sets FLASHER, PC_WIFI and PC_ADDRESS. Only on the PC itself: the USB cable is there,
    # and the wifi password Windows knows must not go over the network.
    # Raspberry Pi: the board goes into the Pi's USB. esptool and the firmware are in flasher/ next to server/
    # (deploy/install_flasher.sh); the wifi is the access point from config.yaml. From any phone, behind the PIN.
    pi_tools: dict = {}

    def get_flasher():
        if "FLASHER" in app.config:
            return app.config["FLASHER"]
        if not on_pi_service():
            return None
        if "flasher" not in pi_tools:
            pi_tools["flasher"] = pi_flasher()
        return pi_tools["flasher"]

    def pi_flasher():
        lib, firmware = ROOT / "flasher" / "python", ROOT / "flasher" / "firmware"
        if lib.is_dir() and str(lib) not in sys.path:
            sys.path.append(str(lib))                 # after the packages from apt
        try:
            import esp_idf_nvs_partition_gen  # noqa: F401
            import esptool  # noqa: F401
            import serial  # noqa: F401
        except ImportError:
            log.info("New camera: no esptool (deploy/install_flasher.sh)")
            return None
        tool = flasher.Flasher(firmware)
        if not tool.available():
            log.info("New camera: no firmware in %s (deploy/install_flasher.sh)", firmware)
            return None
        return tool

    def flash_wifi() -> dict:
        """The wifi the cameras use: the PC's own (Windows), or the Pi's access point (wifi: in config.yaml)."""
        if "PC_WIFI" in app.config:
            return app.config["PC_WIFI"]() or {}
        return {"ssid": wifi.get("ssid"), "password": str(wifi["password"]) if wifi.get("password") else None}

    def own_address() -> str | None:
        """This computer's address on the camera network."""
        if "PC_ADDRESS" in app.config:
            return app.config["PC_ADDRESS"]()
        import socket
        for lane in camera_lanes():                   # the Pi: the address it uses to reach a camera
            host = lane["camera"].url.split("//", 1)[-1].split("/")[0].split(":")[0]
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.connect((host, 80))             # sends nothing
                    mine = s.getsockname()[0]
            except OSError:
                continue
            if mine.rsplit(".", 1)[0] == host.rsplit(".", 1)[0]:
                return mine
        return None

    def can_flash() -> bool:
        if get_flasher() is None:
            return False
        return "FLASHER" not in app.config or app.config["IS_THIS_PC"](request.remote_addr)

    def need_flash() -> None:
        if can_flash():
            return
        if on_pi_service():
            abort(403, "First put esptool and the firmware on the Pi: see docs/guide.md, New camera")
        abort(403, "This only works on the PC that runs DVS CAM")

    def camera_lanes() -> list[dict]:
        return [l for l in lanes.values() if hasattr(l["camera"], "url")]

    def use_address(lane_id: int, url: str) -> bool:
        """Keep the camera's address. True when the camera answers there."""
        lane = lanes[lane_id]
        with lane["lock"]:
            lane["camera"].url = url
            lane["frame"] = None
            storage.set_camera_url(lane_id, url, lane["config_url"])
        return bool(lane["camera"].status(timeout=8).get("online"))

    @app.get("/camera/new")
    def new_camera_page():
        need_flash()
        return render_template("new_camera.html", title=title, pi="FLASHER" not in app.config)

    @app.get("/api/flash")
    def api_flash_info():
        """What the page needs; with ?job only how far the flashing is."""
        need_flash()
        job = get_flasher().state()
        if "job" in request.args:
            return jsonify({"job": job})
        wifi_now = flash_wifi()
        return jsonify({"job": job, "ports": get_flasher().ports(), "address": own_address(), "pi": "FLASHER" not in app.config,
                        "wifi": {"ssid": wifi_now.get("ssid"), "band": wifi_now.get("band"),
                                 "has_password": wifi_now.get("password") is not None},     # never the password itself
                        "lanes": [{"id": l["id"], "name": lane_name(l), "url": l["camera"].url} for l in camera_lanes()]})

    @app.post("/api/flash")
    def api_flash():
        need_flash()
        body = request.get_json(silent=True) or {}
        lane = next((l for l in camera_lanes() if l["id"] == body.get("lane")), None)
        if lane is None:
            abort(400, "Choose a lane")
        ssid, password = str(body.get("ssid") or ""), str(body.get("password") or "")
        if body.get("pc_password"):                       # the password Windows keeps, or the one in config.yaml
            now = flash_wifi()
            if now.get("ssid") != ssid or now.get("password") is None:
                if "FLASHER" in app.config:
                    abort(409, "This PC is no longer on that wifi network: type the password")
                abort(409, "Type the password of the wifi network")
            password = now["password"]
        try:
            get_flasher().start(str(body.get("port") or ""), lane["id"], ssid, password, lane["camera"].ota_token,
                                        bool(body.get("static_ip")), use_address)
        except flasher.FlashError as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"ok": True})

    def find_and_use(own: str) -> list[dict]:
        """Look for the cameras on the camera network and use their addresses (a router can give out new ones)."""
        with finding:
            found = flasher.find_cameras(own)
            for c in found:
                c["double"] = sum(o["lane"] == c["lane"] for o in found) > 1
                lane = next((l for l in camera_lanes() if l["id"] == c["lane"]), None)
                c["used"] = bool(lane) and not c["double"]
                if c["used"] and lane["camera"].url != c["url"]:
                    log.info("Lane %d: camera found at %s (was %s)", c["lane"], c["url"], lane["camera"].url)
                    use_address(c["lane"], c["url"])
            return found

    finding = threading.Lock()                # one search at a time, by hand or by itself
    auto_find = {"next": 0.0, "wait": AUTO_FIND_FIRST, "offline": set()}
    auto_lock = threading.Lock()

    def maybe_find(offline: set[int], every_lane: bool = False) -> None:
        """Windows version: a camera lane is offline -> look for the cameras in the background. Right after the
        start, then less and less often while the same lanes stay offline (a lane may have no camera at all).
        every_lane: offline holds every lane that is offline now (start page), not just the one asked about."""
        if "PC_ADDRESS" not in app.config:
            return
        with auto_lock:                           # several pages ask at the same time
            now = time.monotonic()
            if offline - auto_find["offline"]:        # another lane went offline: look soon
                auto_find.update(wait=AUTO_FIND_FIRST, next=min(auto_find["next"], now))
            auto_find["offline"] = offline if every_lane else auto_find["offline"] | offline
            if not offline or finding.locked():
                return
            if now < auto_find["next"]:
                return
            own = app.config["PC_ADDRESS"]()
            auto_find["next"] = now + auto_find["wait"]
            auto_find["wait"] = min(auto_find["wait"] * 2, AUTO_FIND_MAX)
            if own:
                def run() -> None:
                    try:
                        find_and_use(own)
                    except Exception:
                        log.exception("Looking for cameras")
                threading.Thread(target=run, name="find-cameras", daemon=True).start()

    @app.post("/api/cameras/find")
    def api_find_cameras():
        """Look for cameras on this PC's network and use their addresses (a router can give out new ones)."""
        need_flash()
        own = own_address()
        if not own:
            if "FLASHER" in app.config:
                abort(409, "This PC is not on a network")
            abort(409, "The Pi is not on the network of the cameras. Is its access point on?")
        return jsonify({"found": find_and_use(own)})

    # ---- Settings: name, logo, lanes, PIN, wifi in a form instead of config.yaml -----------------------------
    # The server reads config.yaml only when it starts, so saving restarts it.
    # Windows: windows/launcher.py sets RESTART_PROGRAM, and the page only works on the PC itself, like New camera
    # (the form can change the PIN and the wifi password).
    # Raspberry Pi: systemd runs the server (deploy/dvscam.service, Restart=on-failure); it starts it again when the
    # server stops with an error code. The Pi often has no screen, so the page works from any phone, behind the PIN.
    def on_pi_service() -> bool:
        return "RESTART_PROGRAM" not in app.config and sys.platform.startswith("linux") and bool(os.environ.get("INVOCATION_ID"))

    def can_settings() -> bool:
        if "RESTART_PROGRAM" in app.config:
            return app.config["IS_THIS_PC"](request.remote_addr)
        return on_pi_service()

    def restart_program() -> None:
        if "RESTART_PROGRAM" in app.config:
            app.config["RESTART_PROGRAM"]()
        else:
            log.info("Stopping, so that systemd starts the server again")
            os._exit(3)

    def need_settings() -> None:
        if not can_settings():
            abort(403, "This only works on the PC that runs DVS CAM")

    @app.get("/settings")
    def settings_page():
        need_settings()
        return render_template("settings.html", title=title, welcome="welcome" in request.args,
                               saved="saved" in request.args, pi=on_pi_service())

    @app.get("/api/settings")
    def api_settings():
        need_settings()
        try:
            values = settings.read(config_file)
        except settings.SettingsError as e:
            return jsonify({"error": str(e)}), 409
        return jsonify({**values, "logo": logo_path.is_file(), "started": started,
                        "camera_net": settings.CAMERA_NET, "max_lanes": settings.MAX_LANES,
                        "fixed_port": on_pi_service()})

    @app.post("/api/settings")
    def api_save_settings():
        """Form with the settings (and maybe a logo): change config.yaml, then restart DVS CAM."""
        need_settings()
        form = request.form.to_dict()
        if on_pi_service():                               # the port is in the systemd service, not in config.yaml
            form.pop("port", None)
        try:
            changed = settings.write(config_file, form)
            picture = request.files.get("logo")
            if picture and picture.filename:
                settings.save_logo(picture.read(), logo_path)
            elif form.get("no_logo") and logo_path.is_file():
                logo_path.unlink()
        except settings.SettingsError as e:
            return jsonify({"error": str(e)}), 400
        if changed["pin"] is not None:                    # stay logged in with the new PIN
            session.permanent = True
            session["admin"] = changed["pin"]
        log.info("Settings changed on the Settings page; restarting")
        threading.Timer(1, restart_program).start()      # one second: the answer still reaches the browser
        return jsonify({"ok": True, "port": changed["port"], "started": started})

    @app.get("/api/lanes/<int:lane_id>")
    def api_lane(lane_id: int):
        lane = get_lane(lane_id)
        info = storage.lane(lane_id)
        card_id = storage.current_card(lane_id)
        return jsonify({
            "id": lane_id,
            "name": lane_name(lane),
            "corners": info["corners"],
            "exposure": info["exposure"],
            "dark_exposure": info["dark_exposure"],
            "bulls": lane_bulls(info, lane_card(info)),
            "card": {**(info["card"] or {}), "px_per_mm": info["px_per_mm"]},
            "hole_mm": info["hole_mm"],
            "calibre": info.get("calibre"),
            "distance_m": info.get("distance_m"),
            "camera_distance": camera_distance(lane_id, info),
            "rotate": lane["camera"].rotate,
            "target": info.get("target_id") if lane_target(info) else None,
            "target_name": tr(lane_target(info).name) if lane_target(info) else None,
            "target_auto": target_auto(info),
            "card_id": card_id,
            "busy": lane["lock"].locked(),      # a photo is being taken (shown on the watch page)
            "series": storage.series_for_card(card_id) if card_id else [],
        })

    @app.get("/api/lanes/<int:lane_id>/camera")
    def api_camera_status(lane_id: int):
        lane = get_lane(lane_id)
        state = lane["camera"].status()
        if not state.get("online") and hasattr(lane["camera"], "url"):
            maybe_find({lane_id})
        return jsonify(state)

    @app.post("/api/lanes/<int:lane_id>/corners")
    def api_set_corners(lane_id: int):
        get_lane(lane_id)
        corners = (request.get_json(silent=True) or {}).get("corners")
        if not (isinstance(corners, list) and len(corners) == 4):
            abort(400, "Send 4 corners: top left, top right, bottom right, bottom left")
        corners = [[float(x), float(y)] for x, y in corners]
        storage.set_corners(lane_id, corners)
        recognised = recognise_at_setup(lane_id, corners) if target_auto(storage.lane(lane_id)) and card_types else None
        card = lane_card(storage.lane(lane_id))
        save_frame_scale(lane_id, corners, card.width_mm, card.height_mm)
        px = vision.suggest_px_per_mm(corners, card.width_mm, card.height_mm)
        storage.set_px_per_mm(lane_id, px)
        found = measure_from_preview(lane_id)
        wrong = None
        if not recognised:
            preview = cv2.imread(str(storage.path("lane%d" % lane_id, "preview.jpg")), cv2.IMREAD_GRAYSCALE)
            wrong = wrong_card(lane_id, preview, corners)
        return jsonify({"ok": True, "px_per_mm": px, "bulls": found, "recognised": recognised, "wrong_card": wrong})

    def wrong_card(lane_id: int, small, corners) -> dict | None:
        """Does another card hang there than the type set on the lane? small: the whole frame at half size.
        Only a warning: the shooter decides. Returns the set type and the types that fit better, or None."""
        chosen = lane_target(storage.lane(lane_id))
        if small is None or chosen is None:
            return None
        try:
            better = recognise.better_types(small, [[x / 2, y / 2] for x, y in corners], chosen, recognisable_types())
        except Exception:                        # never let this check stop a new card
            app.logger.exception("checking the chosen card")
            return None
        if not better:
            return None
        log.info("Lane %s: %s is set, but this looks like %s", lane_id, chosen.id, ", ".join(t.id for t in better))
        return {"chosen": {"id": chosen.id, "name": chosen.name},
                "better": [{"id": t.id, "name": t.name} for t in better]}

    def recognise_at_setup(lane_id: int, corners) -> dict | None:
        """'Set up card' with 'Recognise automatically': the tapped corners are the card's edges, so the
        card type can be found without the scale of the last set-up (which is wrong when another card type
        was set then). Another type is taken over with its size. Returns the type, or None when not sure."""
        preview = cv2.imread(str(storage.path("lane%d" % lane_id, "preview.jpg")), cv2.IMREAD_GRAYSCALE)
        if preview is None:
            return None
        info = storage.lane(lane_id)
        stored = info.get("frame_scale")
        try:
            best, _ = recognise.recognise_framed(preview, [[x / 2, y / 2] for x, y in corners], recognisable_types(),
                                                 stored / 2 if stored else None)
        except Exception:
            app.logger.exception("recognising the card at set-up")
            return None
        if best is None:
            return None
        t = best.target
        if t.id != info.get("target_id"):
            storage.set_target(lane_id, t.id)
            storage.set_card_size(lane_id, {"width_mm": t.card[0], "height_mm": t.card[1]})
            log.info("Lane %s: card recognised at set-up as %s (%.2f)", lane_id, t.id, best.score)
        return {"target": t.id, "name": tr(t.name)}

    @app.post("/api/lanes/<int:lane_id>/target")
    def api_target(lane_id: int):
        """The card on this lane (lane page, for the shooter): a card type from the list, with a score,
        or {"target": null, "width_mm", "height_mm"} for a card of a free size. Takes effect from the next
        'New card'; another size also needs 'Set up card'.
        "framed": true comes from the warning for a wrong card: the corners already are the edges of this card,
        so no new set-up is needed, and 'Recognise automatically' stays as it was."""
        get_lane(lane_id)
        body = request.get_json(silent=True) or {}
        tid = body.get("target") or None
        if tid == "auto":
            storage.set_target_auto(lane_id, True)
            info = storage.lane(lane_id)
            return jsonify({"target": info.get("target_id") if lane_target(info) else None, "auto": True,
                            **lane_card(info).__dict__, "size_changed": False})
        framed = bool(tid and body.get("framed") and storage.get_corners(lane_id))
        if tid and tid not in card_types:
            abort(400, "Unknown card type")
        if not framed:
            storage.set_target_auto(lane_id, False)
        if tid:
            width, height = card_types[tid].card
        else:
            try:
                width = float(body["width_mm"])
                height = float(body["height_mm"])
            except (KeyError, TypeError, ValueError):
                abort(400, "Fill in the width and height (numbers in mm)")
            if not (50 <= width <= 1500 and 50 <= height <= 1500):
                abort(400, "Card size must be between 50 and 1500 mm")
        before = lane_card(storage.lane(lane_id))
        storage.set_target(lane_id, tid)
        storage.set_card_size(lane_id, {"width_mm": width, "height_mm": height})
        info = storage.lane(lane_id)
        px = info["px_per_mm"]
        if info["corners"]:
            px = vision.suggest_px_per_mm(info["corners"], width, height)
            storage.set_px_per_mm(lane_id, px)
        if framed:
            save_frame_scale(lane_id, info["corners"], width, height)
        found = measure_from_preview(lane_id)     # other card: measure the bull(s) again
        resized = abs(before.width_mm - width) > 1 or abs(before.height_mm - height) > 1
        return jsonify({"target": tid, "auto": target_auto(info), "width_mm": width, "height_mm": height, "px_per_mm": px,
                        "bulls": found, "size_changed": resized and not framed})

    # ---- own cards (/cards, admin) ------------------------------------------------------------------
    @app.get("/cards")
    def cards_page():
        return render_template("cards.html", title=title)

    def say(p: tuple[str, dict]) -> str:
        return tr(p[0], **p[1])

    def refuse(e: targets.Invalid):
        return jsonify({"error": tr("Check the fields in red"), "fields": {k: say(p) for k, p in e.errors.items()}}), 400

    def cards_changed() -> None:
        nonlocal card_types
        card_types = {**standard_types, **own_cards.types()}

    def lanes_with(tid: str) -> list[int]:
        return [i for i in lanes if storage.lane(i).get("target_id") == tid]

    def card_names(ids: list[int]) -> str:
        return ", ".join(lane_name(lanes[i]) for i in ids)

    @app.get("/api/cards")
    def api_cards():
        """All cards for the /cards page: {"own": [...], "standard": [...], "messages": [...]}."""
        replaced = {t.replaces: t.id for t in card_types.values() if t.replaces}
        standard = [{**t.to_dict(), "name": tr(t.name), "x_rule": t.x_rule, "ring_line": t.ring_line,
                     "replaced": t.id in replaced} for t in standard_types.values()]
        own = [{**c, "ring_line": max(c["ring_line"]) if c.get("ring_line") else None,
                "lanes": card_names(lanes_with(tid))} for tid, c in own_cards.cards.items()]
        return jsonify({"own": own, "standard": standard, "messages": own_cards.messages})

    def saved(tid: str, note: str = ""):
        card = card_types[tid]
        notes = [note] if note else []
        if card.recognise:
            other = targets.lookalike(card, recognisable_types().values())
            if other:
                notes.append(tr("This card looks almost the same as \"{name}\" to the camera, so neither may be recognised by itself. Use it instead of that card, or switch off the recognition of this one.",
                                name=tr(other.name)))
        return jsonify({"id": tid, "notes": notes})

    @app.post("/api/cards")
    def api_add_card():
        try:
            tid = own_cards.save(request.get_json(silent=True))
        except targets.Invalid as e:
            return refuse(e)
        cards_changed()
        log.info("Own card added: %s", tid)
        return saved(tid)

    @app.put("/api/cards/<tid>")
    def api_change_card(tid: str):
        before = card_types.get(tid)
        try:
            own_cards.save(request.get_json(silent=True), tid)
        except targets.Invalid as e:
            return refuse(e)
        except KeyError:
            abort(404, "Unknown card type")
        cards_changed()
        log.info("Own card changed: %s", tid)
        # lanes with this card: the corners stay (they are the card's edges), the size and the bulls follow
        now, used = card_types[tid], lanes_with(tid)
        if now.card == before.card and now.black_diameter == before.black_diameter and now.visuals == before.visuals:
            used = []
        for lane_id in used:
            storage.set_card_size(lane_id, {"width_mm": now.card[0], "height_mm": now.card[1]})
            corners = storage.lane(lane_id)["corners"]
            if corners:
                storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(corners, *now.card))
                save_frame_scale(lane_id, corners, *now.card)
            measure_from_preview(lane_id)
        return saved(tid, tr("This card is in use on {lanes}: tap New card there before the next series.", lanes=card_names(used)) if used else "")

    @app.delete("/api/cards/<tid>")
    def api_delete_card(tid: str):
        if tid not in own_cards.cards:
            abort(404, "Unknown card type")
        used = lanes_with(tid)
        if used:
            return jsonify({"error": tr("This card is in use on {lanes}: choose another card there first.", lanes=card_names(used))}), 409
        own_cards.delete(tid)
        cards_changed()
        log.info("Own card deleted: %s", tid)
        return jsonify({"ok": True})

    @app.get("/cards/export")
    def api_export_cards():
        """Own cards as a file to share: all of them, or one with ?id=."""
        tid = request.args.get("id")
        if tid and tid not in own_cards.cards:
            abort(404, "Unknown card type")
        chosen = [own_cards.cards[tid]] if tid else list(own_cards.cards.values())
        chosen = [{k: v for k, v in c.items() if k != "replaces"} for c in chosen]
        text = json.dumps({"format": targets.FILE_FORMAT, "unit": "mm", "targets": chosen}, ensure_ascii=False, indent=2)
        name = f"dvscam-{tid.removeprefix('own_').replace('_', '-')}.json" if tid else "dvscam-cards.json"
        return Response(text + "\n", mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/cards/import")
    def api_import_cards():
        """A file made with the download button (here or at another club). Cards are added, never replaced."""
        raw = request.get_data()
        if len(raw) > 1024 * 1024:
            abort(400, "This file is too big for a list of cards")
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            abort(400, "This is not a file with cards")
        try:
            result = own_cards.add_from_file(data)
        except targets.Invalid as e:
            return jsonify({"error": say(next(iter(e.errors.values())))}), 400
        cards_changed()
        log.info("Own cards from a file: %d added", len(result["added"]))
        return jsonify({**result, "wrong": [{"name": n, "error": say(p)} for n, p in result["wrong"]]})

    @app.post("/api/lanes/<int:lane_id>/calibre")
    def api_calibre(lane_id: int):
        """Calibre (hole diameter) for this lane, set by the shooter. Takes effect from the next series,
        also in the middle of a card: some shooters use several calibres on one card."""
        get_lane(lane_id)
        body = request.get_json(silent=True) or {}
        try:
            hole = float(body["hole_mm"])
        except (KeyError, TypeError, ValueError):
            abort(400, "Choose a calibre")
        if not (2 <= hole <= 15):
            abort(400, "Calibre must be between 2 and 15 mm")
        name = str(body.get("name") or "").strip()[:40] or None    # None = own size in mm
        storage.set_calibre(lane_id, hole, name)
        return jsonify({"hole_mm": hole, "name": name})

    # ---- how far the camera is from the card: the lens is only sharp at one distance --------------------
    # The camera does not move, so the scale of the card in the photo (frame_scale, from Set up card) gives the
    # distance: px/mm x m is the same for every camera with this lens. A distance measured with a laser
    # calibrates it for that lane; lanes without their own use the calibrations of the other lanes.
    focus_m = float(config.get("camera_focus_m", 2.5))       # the distance the lenses are focused for

    def camera_distance(lane_id: int, info: dict, frame_scale: float | None = None) -> dict | None:
        """frame_scale: px/mm of the card in the full frame; default the one of the last Set up card."""
        frame_scale = frame_scale or info.get("frame_scale")
        if not frame_scale:
            return None
        own = info.get("lens_scale")
        if own:
            scale, how = own, "this lane"
        else:
            others = sorted(s for s in (storage.lane(i).get("lens_scale") for i in lanes if i != lane_id) if s)
            scale, how = (others[len(others) // 2], "other lanes") if others else (LENS_SCALE, None)
        return {"m": round(scale / frame_scale, 2), "focus_m": focus_m, "calibrated": how}

    def live_scale(lane: dict, info: dict, full: np.ndarray) -> float | None:
        """px/mm of the card in a whole frame, found again in every image of the Focus page (a quarter of the
        pixels is enough, ~0.03 s). None when the card is not found."""
        card = lane_card(info)
        try:
            found = vision.auto_corners(np.ascontiguousarray(full[::4, ::4]), card.width_mm, card.height_mm,
                                        lane_bulls(info, card))
        except Exception:
            log.exception("Finding the card for the camera distance")
            return None
        if not found:
            return None
        area = cv2.contourArea(np.float32(found["corners"])) * 16
        return math.sqrt(area / (card.width_mm * card.height_mm)) if area > 0 else None

    @app.post("/api/lanes/<int:lane_id>/camera-distance")
    def api_camera_distance(lane_id: int):
        """The camera distance measured with a laser (lens to the middle of the card), or null to forget it.
        Uses the scale of the last image on the Focus page when it is recent, else the one of Set up card."""
        lane = get_lane(lane_id)
        info = storage.lane(lane_id)
        live = lane.get("live_scale")
        now_scale = live[0] if live and time.monotonic() - live[1] < 30 else info.get("frame_scale")
        value = (request.get_json(silent=True) or {}).get("measured_m")
        if value in (None, ""):
            storage.set_lens_scale(lane_id, None)
        else:
            if not now_scale:
                abort(400, "Set up card first")
            try:
                measured = float(value)
            except (TypeError, ValueError):
                abort(400, "Fill in the distance in metres")
            if not 0.5 <= measured <= 10:
                abort(400, "The camera distance must be between 0.5 and 10 m")
            storage.set_lens_scale(lane_id, now_scale * measured)
        return jsonify({"camera_distance": camera_distance(lane_id, storage.lane(lane_id), now_scale)})

    @app.post("/api/lanes/<int:lane_id>/distance")
    def api_distance(lane_id: int):
        """Distance from the firing line to the card (Camera test page), to give group sizes in MOA and mrad.
        Empty = not set: only the size in mm is shown."""
        get_lane(lane_id)
        value = (request.get_json(silent=True) or {}).get("distance_m")
        if value in (None, ""):
            distance = None
        else:
            try:
                distance = float(value)
            except (TypeError, ValueError):
                abort(400, "Fill in the distance in metres")
            if not (1 <= distance <= 1500):
                abort(400, "Distance must be between 1 and 1500 m")
        storage.set_distance(lane_id, distance)
        return jsonify({"distance_m": distance})

    @app.post("/api/lanes/<int:lane_id>/rotate")
    def api_rotate(lane_id: int):
        """How the camera sits in its housing (Camera test page): none, left, right or 180. Goes before
        'rotate' in config.yaml. Another position clears the corners: the card must be set up again."""
        lane = get_lane(lane_id)
        value = (request.get_json(silent=True) or {}).get("rotate")
        try:
            if value is None:
                raise ValueError
            rotate = rotation(value)
        except ValueError:
            abort(400, "Choose none, left, right or 180")
        with lane["lock"]:                        # not halfway a photo
            changed = rotate != lane["camera"].rotate
            if changed:
                storage.set_rotate(lane_id, rotate)
                lane["camera"].rotate = rotate
                lane["frame"] = None              # width and height may be swapped
        return jsonify({"rotate": rotate, "changed": changed})

    @app.post("/api/lanes/<int:lane_id>/exposure")
    def api_set_exposure(lane_id: int):
        get_lane(lane_id)
        body = request.get_json(silent=True) or {}
        exposure = _clean_exposure(body.get("exposure")) or {"ae": -2}
        dark = _clean_exposure(body.get("dark_exposure"))
        storage.set_exposure(lane_id, exposure, dark)
        return jsonify({"exposure": exposure, "dark_exposure": dark})

    # ---- firmware updates over wifi ---------------------------------------------
    def firmware_info() -> dict | None:
        try:
            return json.loads((firmware_dir / "firmware.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    @app.get("/firmware.bin")
    def firmware_file():
        """The cameras download their update from here."""
        return send_from_directory(firmware_dir, "firmware.bin", mimetype="application/octet-stream")

    @app.get("/api/firmware")
    def api_firmware():
        return jsonify(firmware_info() or {})

    @app.post("/api/firmware")
    def api_upload_firmware():
        """Upload a firmware.bin built with `pio run -e ota` (form field 'file')."""
        upload = request.files.get("file")
        if upload is None:
            abort(400, "Choose a firmware.bin file")
        data = upload.read()
        info = parse_firmware(data)
        firmware_dir.mkdir(parents=True, exist_ok=True)
        tmp = firmware_dir / "firmware.bin.tmp"
        tmp.write_bytes(data)
        tmp.replace(firmware_dir / "firmware.bin")
        info.update(size_kb=len(data) // 1024, uploaded=time.strftime("%Y-%m-%d %H:%M"),
                    filename=upload.filename or "firmware.bin")
        (firmware_dir / "firmware.json").write_text(json.dumps(info), encoding="utf-8")
        log.info("Firmware %s uploaded (%d kB)", info["version"], info["size_kb"])
        return jsonify(info)

    @app.post("/api/lanes/<int:lane_id>/firmware")
    def api_update_firmware(lane_id: int):
        """Tell this lane's camera to fetch /firmware.bin from this server and install it."""
        lane = get_lane(lane_id)
        camera = lane["camera"]
        if not hasattr(camera, "update_firmware"):
            abort(400, "This lane has no real camera")
        info = firmware_info()
        if not info or not (firmware_dir / "firmware.bin").exists():
            abort(409, "Upload a firmware file first")
        port = request.environ.get("SERVER_PORT", "80")
        host = camera.local_address() + ("" if port == "80" else f":{port}")
        url = f"http://{host}/firmware.bin"
        with lane["lock"]:                       # no photo during the update
            result = camera.update_firmware(url)
        lane["frame"] = None
        log.info("Lane %s: firmware %s installed from %s", lane_id, info["version"], url)
        return jsonify({**result, "version": info["version"]})

    # ---- API: test photos ------------------------------------------------------
    @app.post("/api/lanes/<int:lane_id>/testshot")
    def api_testshot(lane_id: int):
        """Photo for the camera test page and for setting the corners. Stored as preview, not as series.

        Body: {"region": "full" | "card", "exposure": {...} (optional, else the lane's setting)}
        """
        lane = get_lane(lane_id)
        body = request.get_json(silent=True) or {}
        info = storage.lane(lane_id)
        exposure = _clean_exposure(body.get("exposure")) or info["exposure"]
        region, scale = None, 2        # whole frame: every 2nd pixel (3 MB would be too slow)
        if body.get("region") == "card" and info["corners"]:
            region, scale = vision.card_region(info["corners"], frame_size(lane)), 1
        result = capture(lane, region, exposure, peek=True, scale=scale)
        path = storage.path("lane%d" % lane_id, "test.jpg")
        cv2.imwrite(str(path), result.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        h, w = result.image.shape
        return jsonify({
            "image": rel(path),
            "width": w, "height": h, "origin": result.origin,
            "seconds": round(result.seconds, 2),
            "kbytes": result.nbytes // 1024,
            "scale": result.scale,
            "exposure": exposure,
            "mean": round(float(result.image.mean()), 1),
            "clipped_pct": round(float((result.image >= 250).mean() * 100), 1),
        })

    @app.get("/api/lanes/<int:lane_id>/focus")
    def api_focus(lane_id: int):
        """One frame for focusing: a piece of the image at full resolution plus a sharpness score.

        Query: x, y = centre of the piece in full-frame pixels (default: middle of the frame),
               size = width of the piece in pixels (default 640, height 3/4 of it).
        Returns the piece as JPEG; the numbers are in the X-* headers. X-Distance: how far the camera is from
        the card (JSON, from the whole frame of the same photo), or "null" when the card is not found.
        """
        lane = get_lane(lane_id)
        info = storage.lane(lane_id)
        fw, fh = frame_size(lane)
        size = max(160, min(int(request.args.get("size", 640)), fw))
        w, h = size, size * 3 // 4
        cx = int(request.args.get("x", fw // 2))
        cy = int(request.args.get("y", fh // 2))
        x = max(0, min(cx - w // 2, fw - w))
        y = max(0, min(cy - h // 2, fh - h))
        result = capture(lane, None, info["exposure"], peek=True, scale=1)     # the camera sends it all anyway
        full = result.image
        img = np.ascontiguousarray(full[y:y + h, x:x + w])
        scale_now = live_scale(lane, info, full)
        if scale_now:
            lane["live_scale"] = (scale_now, time.monotonic())
        score = vision.sharpness(img)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
        resp = app.response_class(buf.tobytes(), mimetype="image/jpeg")
        resp.headers.update({
            "Cache-Control": "no-store",
            "X-Sharpness": f"{score:.1f}",
            "X-Seconds": f"{result.seconds:.2f}",
            "X-Mean": f"{float(img.mean()):.0f}",
            "X-Clipped": f"{float((img >= 250).mean() * 100):.1f}",
            "X-Region": f"{x},{y},{img.shape[1]},{img.shape[0]}",
            "X-Frame": f"{fw},{fh}",
            "X-Distance": json.dumps(camera_distance(lane_id, info, scale_now) if scale_now else None),
        })
        return resp

    # kept for the lane page: full-frame photo to tap the corners on
    @app.post("/api/lanes/<int:lane_id>/preview")
    def api_preview(lane_id: int):
        lane = get_lane(lane_id)
        result = capture(lane, None, storage.lane(lane_id)["exposure"], peek=True, scale=2)
        path = storage.path("lane%d" % lane_id, "preview.jpg")
        cv2.imwrite(str(path), result.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        h, w = result.image.shape
        lane["frame"] = (w * result.scale, h * result.scale)
        card = lane_card(storage.lane(lane_id))
        try:
            found = vision.auto_corners(result.image, card.width_mm, card.height_mm, lane_bulls(storage.lane(lane_id), card))
        except Exception:                        # never let the guess break the manual way
            app.logger.exception("automatic corners")
            found = None
        # the page shows the small image; corners are multiplied by `scale` before saving
        return jsonify({"image": rel(path), "width": w, "height": h, "scale": result.scale,
                        "auto": found})

    # ---- API: cards and series -------------------------------------------------
    @app.post("/api/lanes/<int:lane_id>/card")
    def api_new_card(lane_id: int):
        """New (clean) card: take the reference photo, series 0."""
        lane = get_lane(lane_id)
        if not storage.get_corners(lane_id):
            abort(409, "Set up the card first: tap 'Set up card' and then the 4 corners.")
        shooter = (request.get_json(silent=True) or {}).get("shooter")
        if hasattr(lane["camera"], "restart"):  # test folder: start again at the first photo
            lane["camera"].restart()
        card_id = storage.new_card(lane_id, shooter)
        result = _capture_series(lane, card_id, number=0)
        remove_old_cards()
        return jsonify(result)

    @app.post("/api/lanes/<int:lane_id>/series")
    def api_new_series(lane_id: int):
        """Series done: take a photo and mark the holes that are new since the previous photo."""
        lane = get_lane(lane_id)
        card_id = storage.current_card(lane_id)
        if card_id is None:
            abort(409, "Start a new card first")
        if not storage.get_corners(lane_id):
            abort(409, "Set up the card first: tap 'Set up card' and then the 4 corners.")
        previous = storage.last_series(card_id)
        used = (previous.get("meta") or {}).get("corners")
        if used and used != storage.get_corners(lane_id):
            abort(409, "The card was set up again: start a new card first.")
        return jsonify(_capture_series(lane, card_id, number=previous["number"] + 1, previous=previous))

    # New card: has the card moved? Small shifts are followed; a big change needs 'Set up card'.
    FOLLOW_MIN, FOLLOW_MAX = 0.02, 0.15      # corner shift as a part of the card's diagonal

    def recognise_card(lane_id: int, image, corners, card: vision.CardSpec) -> dict:
        """New card with 'Recognise automatically': which card type hangs there? Another type than before
        is taken over with its size and corners. Returns a note for the series meta."""
        small = image[::2, ::2]
        half = [[x / 2, y / 2] for x, y in corners]
        stored = storage.lane(lane_id).get("frame_scale")
        scale = (stored if stored else math.sqrt(cv2.contourArea(np.float32(corners)) / (card.width_mm * card.height_mm))) / 2
        try:
            best, matches = recognise.recognise(small, scale, recognisable_types(), near=half)
        except Exception:
            app.logger.exception("recognising the card")
            return {"sure": False}
        info = storage.lane(lane_id)
        if best is None:
            # a tie, with the card set now among the best (the Woerden insert and the Woerden card look
            # alike around the bull): that is no reason to doubt it
            top = [m for m in matches if m.score >= 0.6 and matches[0].score - m.score < 0.15]
            if any(m.target.id == info.get("target_id") for m in top):
                return {"target": info["target_id"], "same": True, "tie": True}
            return {"sure": False}
        t = best.target
        if t.id == info.get("target_id"):
            return {"target": t.id, "same": True}
        w, h = t.card
        try:
            found = vision.auto_corners(small, w, h, [[w / 2, h / 2, t.black_diameter / 2]] if t.visuals == 1 else None)
        except Exception:
            app.logger.exception("corners of the recognised card")
            found = None
        if not found or found["score"] < 0.4:
            # the type is clear, the card itself not: take the type and size, so 'Set up card' looks for this card
            storage.set_target(lane_id, t.id)
            storage.set_card_size(lane_id, {"width_mm": w, "height_mm": h})
            storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(corners, w, h))
            log.info("Lane %s: card recognised as %s, but its corners were not found", lane_id, t.id)
            return {"target": t.id, "name": t.name, "need_setup": True}
        new = [[x * 2, y * 2] for x, y in found["corners"]]
        storage.set_target(lane_id, t.id)
        storage.set_card_size(lane_id, {"width_mm": w, "height_mm": h})
        storage.set_corners(lane_id, new)
        storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(new, w, h))
        save_frame_scale(lane_id, new, w, h)
        log.info("Lane %s: card recognised as %s (%.2f), corners found (%.2f)", lane_id, t.id, best.score, found["score"])
        return {"target": t.id, "name": t.name, "switched": True}

    def recheck_corners(lane_id: int, image, corners, card: vision.CardSpec):
        """Look for the card on a whole-frame photo. Returns (corners to use, note or None)."""
        try:
            found = vision.auto_corners(image[::2, ::2], card.width_mm, card.height_mm,
                                        lane_bulls(storage.lane(lane_id), card))
        except Exception:
            app.logger.exception("checking the card corners")
            return corners, None
        if not found:
            return corners, None                     # not found: no proof that it moved, keep the set-up
        new = [[x * 2, y * 2] for x, y in found["corners"]]
        old = np.float32(corners)
        diagonal = float(np.hypot(*(old[0] - old[2])))
        shift = max(float(np.hypot(*(np.float32(a) - np.float32(b)))) for a, b in zip(new, corners))
        if shift < FOLLOW_MIN * diagonal:
            return corners, None                     # same place: keep the (tapped) corners
        if shift > FOLLOW_MAX * diagonal:
            return corners, "moved"                  # much further: maybe another card or a wrong find
        storage.set_corners(lane_id, new)
        storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(new, card.width_mm, card.height_mm))
        log.info("Lane %s: card moved %.0f px, corners followed", lane_id, shift)
        return new, "followed"

    RESULT_KEYS = ("distance_m", "group_mm", "group_mrad", "group_moa", "offset_mm", "score", "x_count", "outside")

    def series_results(holes: list, distance: float | None, card_bulls: list,
                       target: targets.Target | None = None, calibre_mm: float | None = None) -> dict:
        """Group size (mm, and MOA/mrad with a distance), where the group sits compared with the bull,
        and with a card type the score of every hole (written into the holes) and of the series."""
        out: dict = {}
        if holes and distance:
            out["distance_m"] = distance                  # the distance of this series, for MOA/mrad
        for h in holes:
            h.score, h.x, h.label = None, False, ""
        if target and card_bulls and holes:
            total = xs = outside = 0
            for h in holes:
                res = targets.score_hole(h.x_mm, h.y_mm, calibre_mm or default_hole_mm, card_bulls, target)
                h.score, h.x, h.label = res["score"], res["x"], res["label"]
                if res["score"] is None:
                    outside += 1
                else:
                    total += res["score"]
                    xs += res["x"]
            out["score"] = total
            out["x_count"] = xs
            if outside:
                out["outside"] = outside
        # several bulls on the card: a group and clicks only when all holes are on the same bull
        if len(card_bulls) > 1 and holes:
            nearest = {min(range(len(card_bulls)), key=lambda i: math.hypot(card_bulls[i][0] - h.x_mm,
                                                                             card_bulls[i][1] - h.y_mm))
                       for h in holes}
            if len(nearest) > 1:
                return out
        group = vision.group_size(holes)
        if group:
            out["group_mm"] = round(group[0], 1)
            if distance:
                angle = group[0] / (distance * 1000)          # radians (small angle)
                out["group_mrad"] = round(angle * 1000, 2)
                out["group_moa"] = round(math.degrees(angle) * 60, 2)
        # where the group sits compared with the aiming point (the nearest bull): for scope clicks
        offset = vision.group_offset(holes, card_bulls)
        if offset:
            out["offset_mm"] = [round(offset[0], 1), round(offset[1], 1)]
        return out

    def display_image(rect, dark, mask):
        """The bull area from the long exposure, the rest from the normal one."""
        return np.where(mask > 0, dark, rect) if dark is not None else rect

    def render_series(path: Path, card, rect, dark, mask, holes: list, old_holes: list, line: bool = True) -> None:
        group = vision.group_size(holes) if line else None
        # a word on the photo (an 'outside insert' label) in the shooter's language; scores stay numbers
        holes = [dataclasses.replace(h, label=tr(h.label)) if h.label and h.score is None else h for h in holes]
        annotated = vision.annotate(display_image(rect, dark, mask), holes, old_holes, card, group)
        path.write_bytes(vision.encode_jpeg(annotated))

    def load_series_images(info: dict, card, series: dict):
        """Straightened image, bull image (or None) and bull mask of a stored series."""
        rect = cv2.imread(str(data_dir / series["rect_path"]), cv2.IMREAD_GRAYSCALE)
        if rect is None:
            abort(404, "The photo of this series is gone")
        w, h = card.size_px
        if rect.shape[:2] != (h, w):
            abort(409, "The card size or corners changed after this series: it can no longer be edited")
        dark = cv2.imread(str(data_dir / series["dark_path"]), cv2.IMREAD_GRAYSCALE) if series.get("dark_path") else None
        mask = vision.bull_mask(card, lane_bulls(info, card))
        if dark is not None and dark.shape != rect.shape:
            dark = None
        return rect, dark, mask

    def card_series(lane_id: int, series_id: int) -> tuple[dict, list]:
        """A series of this lane's current card, with all series of that card."""
        card_id = storage.current_card(lane_id)
        all_series = storage.series_for_card(card_id) if card_id else []
        found = next((s for s in all_series if s["id"] == series_id), None)
        if found is None:
            abort(404, "Only series of the current card can be edited")
        if found["number"] == 0 or not found.get("rect_path"):
            abort(409, "This photo has no holes to edit")
        return found, all_series

    @app.get("/api/lanes/<int:lane_id>/series/<int:series_id>/clean.jpg")
    def api_series_clean(lane_id: int, series_id: int):
        """Photo of a series without its own marks (holes of earlier series in grey): for editing the holes.
        With ?old=0 without any marks at all: to see the holes themselves."""
        get_lane(lane_id)
        series, all_series = card_series(lane_id, series_id)
        info = storage.lane(lane_id)
        card = lane_card(info)
        rect, dark, mask = load_series_images(info, card, series)
        old = [vision.Hole(**h) for s in all_series if s["number"] < series["number"] for h in s["holes"]]
        if request.args.get("old") == "0":
            old = []
        img = vision.annotate(display_image(rect, dark, mask), [], old, card)
        resp = app.response_class(vision.encode_jpeg(img), mimetype="image/jpeg")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/api/lanes/<int:lane_id>/series/<int:series_id>/holes")
    def api_series_holes(lane_id: int, series_id: int):
        """Edit the holes of a series: remove false ones, add missed ones. The group, the scope clicks and
        the marked photo are worked out again, also for the later series of this card (they show these holes grey)."""
        get_lane(lane_id)
        series, all_series = card_series(lane_id, series_id)
        info = storage.lane(lane_id)
        card = lane_card(info)
        r_default = float(series["meta"].get("hole_mm") or info["hole_mm"] or default_hole_mm) / 2
        try:
            new_holes = []
            for h in (request.get_json(silent=True) or {})["holes"]:
                x, y = float(h["x_mm"]), float(h["y_mm"])
                if not (0 <= x <= card.width_mm and 0 <= y <= card.height_mm):
                    abort(400, "A hole is outside the card")
                new_holes.append(vision.Hole(x_mm=round(x, 1), y_mm=round(y, 1),
                                             r_mm=round(float(h.get("r_mm") or r_default), 2),
                                             score=h.get("score"), manual=bool(h.get("manual"))))
        except (KeyError, TypeError, ValueError):
            abort(400, "Send the holes as a list of {x_mm, y_mm}")
        if len(new_holes) > 200:
            abort(400, "Too many holes")
        new_holes.sort(key=lambda h: (h.y_mm, h.x_mm))

        bulls_now = lane_bulls(info, card)
        old: list = []
        result = None
        for s in all_series:
            holes = new_holes if s["id"] == series_id else [vision.Hole(**h) for h in s["holes"]]
            if s["number"] >= series["number"] and s.get("rect_path"):
                rect, dark, mask = load_series_images(info, card, s)
                meta = {k: v for k, v in s["meta"].items() if k not in RESULT_KEYS}
                distance = s["meta"].get("distance_m") or info.get("distance_m")
                meta.update(series_results(holes, distance, bulls_now, card_types.get(s["meta"].get("target") or ""),
                                           s["meta"].get("hole_mm") or info["hole_mm"]))
                if s["id"] == series_id:
                    meta["edited"] = True
                render_series(data_dir / s["annotated_path"], card, rect, dark, mask, holes, old, "group_mm" in meta)
                storage.update_series_holes(s["id"], [h.to_dict() for h in holes], meta)
                if s["id"] == series_id:
                    result = {**s, "holes": [h.to_dict() for h in holes], "meta": meta}
            old += holes
        log.info("Lane %s, series %s edited: %d holes", lane_id, series["number"], len(new_holes))
        return jsonify(result)

    def _capture_series(lane: dict, card_id: int, number: int, previous: dict | None = None) -> dict:
        lane_id = lane["id"]
        info = storage.lane(lane_id)
        corners = info["corners"]
        card = lane_card(info)
        hole_mm = float(info["hole_mm"] or default_hole_mm)
        folder = ("lane%d" % lane_id, "card%d" % card_id)
        meta: dict = {"hole_mm": hole_mm, "calibre": info.get("calibre")}   # calibre used for this series
        target = lane_target(info)
        if target:
            meta["target"] = target.id
        t_start = time.monotonic()

        region = vision.card_region(corners, frame_size(lane)) if corners else None
        if number == 0 and corners:
            # clean card: the whole frame, to check where the card hangs now; then cut out the card
            result = capture(lane, None, info["exposure"])
            h, w = result.image.shape
            lane["frame"] = (w, h)
            rec = recognise_card(lane_id, result.image, corners, card) if target_auto(info) and card_types else {}
            if rec:
                meta["recognised"] = rec
            if rec.get("switched"):
                corners = storage.lane(lane_id)["corners"]       # the new card, its corners just found
            else:
                corners, note = recheck_corners(lane_id, result.image, corners, card)
                if note:
                    meta["card_check"] = note
            info = storage.lane(lane_id)
            card = lane_card(info)
            target = lane_target(info)
            meta.pop("target", None)
            if target:
                meta["target"] = target.id
            # chosen by hand, or not recognised: does the card set on the lane fit what hangs there?
            if not rec.get("target") and meta.get("card_check") != "moved":
                wrong = wrong_card(lane_id, result.image[::2, ::2], corners)
                if wrong:
                    meta["wrong_card"] = wrong
            x, y, bw, bh = (int(v) for v in vision.card_region(corners, (w, h)))
            result.image = np.ascontiguousarray(result.image[y:y + bh, x:x + bw])
            result.origin = (x, y)
        else:
            result = capture(lane, region, info["exposure"])
        meta["corners"] = corners
        meta.update(origin=result.origin, seconds=round(result.seconds, 2), kbytes=result.nbytes // 1024)
        raw_path = storage.path(*folder, "s%02d_raw.png" % number)
        cv2.imwrite(str(raw_path), result.image)

        rect_rel = dark_rel = annotated_rel = None
        holes: list[vision.Hole] = []
        if corners:
            rect = vision.rectify(result.image, corners, card, result.origin)
            rect_path = storage.path(*folder, "s%02d_rect.png" % number)
            cv2.imwrite(str(rect_path), rect)
            rect_rel = rel(rect_path)

            # optional second, longer exposure for the black bull(s): only the bull area is sent
            dark = None
            if number == 0:                    # clean card: measure its bull(s), for this card and its series
                found = measure_bulls(lane_id, result.image, corners, card, result.origin)
                info = storage.lane(lane_id)
                if target and len(found) != target.visuals:
                    meta["bull_check"] = {"found": len(found), "expected": target.visuals}
            card_bulls = lane_bulls(info, card)
            mask = vision.bull_mask(card, card_bulls)
            if info["dark_exposure"] and card_bulls:
                dark = np.zeros_like(rect)
                for bull in card_bulls:
                    box = vision.bull_region(corners, card, bull, frame_size(lane))
                    part = capture(lane, box, info["dark_exposure"])
                    meta["dark_seconds"] = round(meta.get("dark_seconds", 0) + part.seconds, 2)
                    warped = vision.rectify(part.image, corners, card, part.origin)
                    dark = np.where(mask > 0, warped, dark)
                dark_path = storage.path(*folder, "s%02d_dark.png" % number)
                cv2.imwrite(str(dark_path), dark)
                dark_rel = rel(dark_path)

            old_holes: list[vision.Hole] = []
            before = None
            if previous and previous.get("rect_path"):
                before = cv2.imread(str(data_dir / previous["rect_path"]), cv2.IMREAD_GRAYSCALE)
                if before is not None and before.shape != rect.shape:
                    before = None   # card size changed during this card: nothing to compare with
                    meta["note"] = "card size changed; start a new card"
            if before is not None:
                if dark is not None and previous.get("dark_path"):
                    before_dark = cv2.imread(str(data_dir / previous["dark_path"]), cv2.IMREAD_GRAYSCALE)
                    dbg_w, dbg_b = {}, {}
                    white, _ = vision.find_new_holes(before, rect, card, hole_mm, threshold,
                                                     cv2.bitwise_not(mask), debug=dbg_w)
                    black, _ = vision.find_new_holes(before_dark, dark, card, hole_mm, threshold, mask, debug=dbg_b)
                    meta["detect"] = {"white": dbg_w, "bull": dbg_b}
                    holes = sorted(white + black, key=lambda h: (h.y_mm, h.x_mm))
                else:
                    dbg = {}
                    holes, _ = vision.find_new_holes(before, rect, card, hole_mm, threshold, debug=dbg)
                    meta["detect"] = dbg
                for s in storage.series_for_card(card_id):
                    old_holes += [vision.Hole(**h) for h in s["holes"]]

            meta.update(series_results(holes, info.get("distance_m"), card_bulls, target, hole_mm))
            annotated_path = storage.path(*folder, "s%02d_marked.jpg" % number)
            render_series(annotated_path, card, rect, dark, mask, holes, old_holes, "group_mm" in meta)
            annotated_rel = rel(annotated_path)

        meta["total_seconds"] = round(time.monotonic() - t_start, 2)
        storage.add_series(card_id, number, rel(raw_path), rect_rel, dark_rel, annotated_rel,
                           [h.to_dict() for h in holes], meta)
        log.info("Lane %s, card %s, series %s: %d new holes (%.1f s)",
                 lane_id, card_id, number, len(holes), meta["total_seconds"])
        return {
            "card_id": card_id,
            "number": number,
            "raw": rel(raw_path),
            "annotated": annotated_rel,
            "holes": [h.to_dict() for h in holes],
            "calibrated": corners is not None,
            "meta": meta,
        }

    @app.errorhandler(Exception)
    def handle_error(err):
        code = getattr(err, "code", 500)
        if not isinstance(code, int):
            code = 500
        if code == 500:
            log.exception("Error")
        message = getattr(err, "description", None) or str(err)
        return jsonify({"error": tr(message)}), code

    return app


def make_icon(size: int, logo: Path | None) -> bytes:
    """Square app icon: the logo on the dark header colour, or a simple target without a logo."""
    bg = (0x2e, 0x23, 0x18)                                   # #18232e in BGR
    icon = np.zeros((size, size, 3), np.uint8)
    icon[:] = bg
    picture = cv2.imread(str(logo), cv2.IMREAD_UNCHANGED) if logo else None
    if picture is not None:
        if picture.ndim == 2:
            picture = cv2.cvtColor(picture, cv2.COLOR_GRAY2BGRA)
        elif picture.shape[2] == 3:
            picture = cv2.cvtColor(picture, cv2.COLOR_BGR2BGRA)
        h, w = picture.shape[:2]
        f = size * 0.78 / max(h, w)                           # margin, so round icon masks do not cut it
        picture = cv2.resize(picture, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)
        h, w = picture.shape[:2]
        y, x = (size - h) // 2, (size - w) // 2
        alpha = picture[:, :, 3:4].astype(np.float32) / 255
        area = icon[y:y + h, x:x + w].astype(np.float32)
        icon[y:y + h, x:x + w] = (picture[:, :, :3] * alpha + area * (1 - alpha)).astype(np.uint8)
    else:
        c = size // 2
        cv2.circle(icon, (c, c), int(size * 0.36), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(icon, (c, c), int(size * 0.22), (30, 30, 30), -1, cv2.LINE_AA)
        cv2.circle(icon, (c, c), int(size * 0.07), (60, 140, 240), -1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".png", icon)
    return buf.tobytes()


def parse_firmware(data: bytes) -> dict:
    """Check an uploaded firmware file and read its version from the text the firmware carries."""
    if len(data) < 100_000 or data[0] != 0xE9:
        abort(400, "This is not an ESP32 firmware file (use .pio/build/ota/firmware.bin)")
    m = re.search(rb"DVSCAM-FW ([0-9][0-9.]*) (ota|usb) ", data)
    if not m:
        abort(400, "This is not DVSCAM firmware, or it is older than version 0.4.0")
    version, kind = m.group(1).decode(), m.group(2).decode()
    if kind != "ota":
        abort(400, "This is the USB build; it would give every camera the lane number from config.h. "
                   "Build the update file with: pio run -e ota")
    return {"version": version, "kind": kind}


def _clean_exposure(value) -> dict | None:
    """Accept {"ae": n} or {"exp": n, "gain": n}; anything else -> None."""
    if not isinstance(value, dict):
        return None
    if value.get("exp") not in (None, ""):
        return {"exp": max(0, min(1200, int(value["exp"]))), "gain": max(0, min(30, int(value.get("gain") or 0)))}
    if value.get("ae") not in (None, ""):
        return {"ae": max(-2, min(2, int(value["ae"])))}
    return None
