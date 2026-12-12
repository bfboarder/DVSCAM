"""Camera test, Focus and Signal (behind the PIN): distances, rotation, exposure, test photos, the live view,
firmware updates over wifi, and the signal of every camera."""
from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_from_directory

from .. import vision
from ..cameras import rotation
from ..lanes import Lane
from ..web import admin_api, admin_page, body, get_lane, lane_name, rng, site

log = logging.getLogger("dvscam")
bp = Blueprint("camera", __name__)


def clean_exposure(value) -> dict | None:
    """Accept {"ae": n} or {"exp": n, "gain": n}; anything else -> None."""
    if not isinstance(value, dict):
        return None
    if value.get("exp") not in (None, ""):
        return {"exp": max(0, min(1200, int(value["exp"]))), "gain": max(0, min(30, int(value.get("gain") or 0)))}
    if value.get("ae") not in (None, ""):
        return {"ae": max(-2, min(2, int(value["ae"])))}
    return None


# ---- distances, rotation, exposure ----------------------------------------------------------------------
@bp.post("/api/lanes/<int:lane_id>/camera-distance")
@admin_api
def api_camera_distance(lane_id: int):
    """The camera distance measured with a laser (lens to the middle of the card), or null to forget it.
    Uses the scale of the last image on the Focus page when it is recent, else the one of Set up card."""
    lane = get_lane(lane_id)
    storage = rng().storage
    info = storage.lane(lane_id)
    live = lane.live_scale
    now_scale = live[0] if live and time.monotonic() - live[1] < 30 else info.get("frame_scale")
    value = body().get("measured_m")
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
    return jsonify({"camera_distance": rng().camera_distance(lane_id, storage.lane(lane_id), now_scale)})


@bp.post("/api/lanes/<int:lane_id>/distance")
@admin_api
def api_distance(lane_id: int):
    """Distance from the firing line to the card (Camera test page), to give group sizes in MOA and mrad.
    Empty = not set: only the size in mm is shown."""
    get_lane(lane_id)
    value = body().get("distance_m")
    if value in (None, ""):
        distance = None
    else:
        try:
            distance = float(value)
        except (TypeError, ValueError):
            abort(400, "Fill in the distance in metres")
        if not (1 <= distance <= 1500):
            abort(400, "Distance must be between 1 and 1500 m")
    rng().storage.set_distance(lane_id, distance)
    return jsonify({"distance_m": distance})


@bp.post("/api/lanes/<int:lane_id>/rotate")
@admin_api
def api_rotate(lane_id: int):
    """How the camera sits in its housing (Camera test page): none, left, right or 180. Goes before
    'rotate' in config.yaml. Another position clears the corners: the card must be set up again."""
    lane = get_lane(lane_id)
    value = body().get("rotate")
    try:
        if value is None:
            raise ValueError
        rotate = rotation(value)
    except ValueError:
        abort(400, "Choose none, left, right or 180")
    changed = lane.set_rotate(rotate)
    if changed:
        rng().storage.set_rotate(lane_id, rotate)
    return jsonify({"rotate": rotate, "changed": changed})


@bp.post("/api/lanes/<int:lane_id>/exposure")
@admin_api
def api_set_exposure(lane_id: int):
    get_lane(lane_id)
    data = body()
    exposure = clean_exposure(data.get("exposure")) or {"ae": -2}
    dark = clean_exposure(data.get("dark_exposure"))
    rng().storage.set_exposure(lane_id, exposure, dark)
    return jsonify({"exposure": exposure, "dark_exposure": dark})


# ---- test photos and the live view ---------------------------------------------------------------------
@bp.post("/api/lanes/<int:lane_id>/testshot")
@admin_api
def api_testshot(lane_id: int):
    """Photo for the camera test page. Stored as test.jpg, not as a series.

    Body: {"region": "full" | "card", "exposure": {...} (optional, else the lane's setting)}
    """
    lane = get_lane(lane_id)
    data = body()
    r = rng()
    info = r.storage.lane(lane_id)
    exposure = clean_exposure(data.get("exposure")) or info["exposure"]
    region, scale = None, 2        # whole frame: every 2nd pixel (3 MB would be too slow)
    if data.get("region") == "card" and info["corners"]:
        region, scale = vision.card_region(info["corners"], lane.frame_size()), 1
    result = lane.capture(region, exposure, peek=True, scale=scale)
    path = r.storage.path("lane%d" % lane_id, "test.jpg")
    cv2.imwrite(str(path), result.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
    h, w = result.image.shape
    return jsonify({
        "image": r.rel(path),
        "width": w, "height": h, "origin": result.origin,
        "seconds": round(result.seconds, 2),
        "kbytes": result.nbytes // 1024,
        "scale": result.scale,
        "exposure": exposure,
        "mean": round(float(result.image.mean()), 1),
        "clipped_pct": round(float((result.image >= 250).mean() * 100), 1),
    })


@bp.get("/api/lanes/<int:lane_id>/focus")
@admin_api
def api_focus(lane_id: int):
    """One frame for focusing: a piece of the image at full resolution plus a sharpness score.

    Query: x, y = centre of the piece in full-frame pixels (default: middle of the frame),
           size = width of the piece in pixels (default 640, height 3/4 of it).
    Returns the piece as JPEG; the numbers are in the X-* headers. X-Distance: how far the camera is from
    the card (JSON, from the whole frame of the same photo), or "null" when the card is not found.
    """
    lane = get_lane(lane_id)
    r = rng()
    info = r.storage.lane(lane_id)
    fw, fh = lane.frame_size()
    size = max(160, min(int(request.args.get("size", 640)), fw))
    w, h = size, size * 3 // 4
    cx = int(request.args.get("x", fw // 2))
    cy = int(request.args.get("y", fh // 2))
    x = max(0, min(cx - w // 2, fw - w))
    y = max(0, min(cy - h // 2, fh - h))
    result = lane.capture(None, info["exposure"], peek=True, scale=1)     # the camera sends it all anyway
    full = result.image
    img = np.ascontiguousarray(full[y:y + h, x:x + w])
    scale_now = r.live_scale(info, full)
    if scale_now:
        lane.live_scale = (scale_now, time.monotonic())
    score = vision.sharpness(img)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    resp = current_app.response_class(buf.tobytes(), mimetype="image/jpeg")
    resp.headers.update({
        "Cache-Control": "no-store",
        "X-Sharpness": f"{score:.1f}",
        "X-Seconds": f"{result.seconds:.2f}",
        "X-Mean": f"{float(img.mean()):.0f}",
        "X-Clipped": f"{float((img >= 250).mean() * 100):.1f}",
        "X-Region": f"{x},{y},{img.shape[1]},{img.shape[0]}",
        "X-Frame": f"{fw},{fh}",
        "X-Distance": json.dumps(r.camera_distance(lane_id, info, scale_now) if scale_now else None),
    })
    return resp


# ---- firmware updates over wifi ----------------------------------------------------------------------
def firmware_info() -> dict | None:
    try:
        return json.loads((rng().firmware_dir / "firmware.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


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


@bp.get("/firmware.bin")
def firmware_file():
    """The cameras download their update from here."""
    return send_from_directory(rng().firmware_dir, "firmware.bin", mimetype="application/octet-stream")


@bp.get("/api/firmware")
def api_firmware():
    return jsonify(firmware_info() or {})


@bp.post("/api/firmware")
@admin_api
def api_upload_firmware():
    """Upload a firmware.bin built with `pio run -e ota` (form field 'file')."""
    upload = request.files.get("file")
    if upload is None:
        abort(400, "Choose a firmware.bin file")
    data = upload.read()
    info = parse_firmware(data)
    folder = rng().firmware_dir
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "firmware.bin.tmp"
    tmp.write_bytes(data)
    tmp.replace(folder / "firmware.bin")
    info.update(size_kb=len(data) // 1024, uploaded=time.strftime("%Y-%m-%d %H:%M"),
                filename=upload.filename or "firmware.bin")
    (folder / "firmware.json").write_text(json.dumps(info), encoding="utf-8")
    log.info("Firmware %s uploaded (%d kB)", info["version"], info["size_kb"])
    return jsonify(info)


@bp.post("/api/lanes/<int:lane_id>/firmware")
@admin_api
def api_update_firmware(lane_id: int):
    """Tell this lane's camera to fetch /firmware.bin from this server and install it."""
    lane = get_lane(lane_id)
    camera = lane.camera
    if not hasattr(camera, "update_firmware"):
        abort(400, "This lane has no real camera")
    info = firmware_info()
    if not info or not (rng().firmware_dir / "firmware.bin").exists():
        abort(409, "Upload a firmware file first")
    port = request.environ.get("SERVER_PORT", "80")
    host = camera.local_address() + ("" if port == "80" else f":{port}")
    url = f"http://{host}/firmware.bin"
    with lane.lock:                       # no photo during the update
        result = camera.update_firmware(url)
    lane.frame = None
    log.info("Lane %s: firmware %s installed from %s", lane_id, info["version"], url)
    return jsonify({**result, "version": info["version"]})


@bp.post("/api/lanes/<int:lane_id>/restart")
@admin_api
def api_restart_camera(lane_id: int):
    """Restart this lane's camera board, e.g. so it joins the strongest access point (the Pi or a repeater)."""
    lane = get_lane(lane_id)
    camera = lane.camera
    if not hasattr(camera, "reboot"):
        abort(400, "This lane has no real camera")
    with lane.lock:                       # not in the middle of a photo
        try:
            camera.reboot()
        except IOError as err:
            abort(502, str(err))
    lane.frame = None
    log.info("Lane %s: camera restarted from the website", lane_id)
    return jsonify({"ok": True})


# ---- signal of every camera, for placing the cameras and the router (page /signal) ----------------
@bp.get("/signal")
@admin_page
def signal_page():
    return render_template("signal.html")


@bp.get("/api/signal")
@admin_api
def api_signal():
    """Signal strength of every camera, at most every 1.5 s however many phones ask."""
    def check(lane: Lane) -> dict:                  # in another thread: no lane_name (language of the request)
        row = {"id": lane.id, "url": lane.camera.url}
        if lane.busy:                               # taking a photo: do not disturb it
            return {**row, "busy": True}
        state = lane.camera.status(timeout=3)
        return {**row, "online": bool(state.get("online")), "rssi": state.get("rssi"), "ping_ms": state.get("ping_ms")}

    def check_all() -> list[dict]:
        cams = rng().camera_lanes()
        with ThreadPoolExecutor(max_workers=max(1, len(cams))) as pool:
            rows = list(pool.map(check, cams))
        site().finder.offline({row["id"] for row in rows if not row.get("online") and not row.get("busy")})
        return rows

    lanes = rng().lanes
    return jsonify({"lanes": [{**row, "name": lane_name(lanes[row["id"]])} for row in site().signal.get(check_all)]})
