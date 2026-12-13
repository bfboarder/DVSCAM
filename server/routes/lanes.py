"""The API of the lane page, for shooters: the lane, Set up card, the card type, calibre, New card, Series done
and Edit holes. Also which cameras are online (start page) and the free space."""
from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from flask import Blueprint, abort, current_app, jsonify, request

from ..lanes import Lane
from ..web import body, get_lane, is_admin, lane_name, rng, site, tr

bp = Blueprint("lanes", __name__)


@bp.get("/api/lanes")
def api_lanes():
    storage = rng().storage
    running = site().matches.current()            # match lanes get a badge on the start page
    lanes = []
    for lane in rng().lanes.values():
        info = storage.lane(lane.id)
        in_match = bool(running) and lane.id in running["lanes"]
        lanes.append({"id": lane.id, "name": lane_name(lane), "calibrated": info["corners"] is not None,
                      "shooter": (rng().lane_shooter(info) or {}).get("name"),
                      "match": running["state"] if in_match else None})
    return jsonify(lanes)


@bp.get("/api/online")
def api_online():
    """Which cameras answer, for the colours on the start page. Checked at most every 4 s,
    all lanes at the same time, so several phones on the start page do not add load."""
    def check() -> dict:
        lanes = list(rng().lanes.values())
        with ThreadPoolExecutor(max_workers=max(1, len(lanes))) as pool:
            results = list(pool.map(Lane.is_online, lanes))
        site().finder.offline({lane.id for lane, ok in zip(lanes, results) if not ok and lane.has_address}, every_lane=True)
        return {str(lane.id): ok for lane, ok in zip(lanes, results)}
    return jsonify(site().online.get(check))


@bp.get("/api/system/disk")
def api_disk():
    """Free space where the photos are stored (start page)."""
    usage = shutil.disk_usage(rng().data_dir)
    return jsonify({"free_gb": round(usage.free / 1e9, 1), "total_gb": round(usage.total / 1e9, 1),
                    "keep_days": rng().keep_days})


def match_lock(lane_id: int, admin_may: bool = False) -> None:
    """A lane in a running match: the range officer takes the photos (match page), not the shooter.
    admin_may: the range officer (PIN) may still do this (set up the card, edit disputed holes)."""
    if site().matches.lane_match(lane_id) and not (admin_may and is_admin()):
        abort(409, "This lane is in a match: the range officer takes the photos")


def lane_match(lane_id: int) -> dict | None:
    m = site().matches.lane_match(lane_id)
    return ({"id": m["id"], "name": m["name"], "state": m["state"], "series": m["series"],
             "planned_series": m.get("planned_series"), "shots": m.get("shots")} if m else None)


@bp.get("/api/lanes/<int:lane_id>")
def api_lane(lane_id: int):
    r = rng()
    lane = get_lane(lane_id)
    info = r.storage.lane(lane_id)
    card_id = r.storage.current_card(lane_id)
    target = r.lane_target(info)
    return jsonify({
        "id": lane_id,
        "name": lane_name(lane),
        "corners": info["corners"],
        "exposure": info["exposure"],
        "dark_exposure": info["dark_exposure"],
        "bulls": r.lane_bulls(info, r.lane_card(info)),
        "card": {**(info["card"] or {}), "px_per_mm": info["px_per_mm"]},
        "hole_mm": info["hole_mm"],
        "calibre": info.get("calibre"),
        "shooter": r.lane_shooter(info),
        "position": info.get("position"),
        "supported": bool(info.get("supported")),
        "distance_m": info.get("distance_m"),
        "camera_distance": r.camera_distance(lane_id, info),
        "rotate": lane.camera.rotate,
        "target": info.get("target_id") if target else None,
        "target_name": tr(target.name) if target else None,
        "target_auto": r.target_auto(info),
        "card_id": card_id,
        "busy": lane.busy,      # a photo is being taken (shown on the watch page)
        "match": lane_match(lane_id),   # this lane is in a running match: no Series done / New card
        "admin": is_admin(),            # logged in with the PIN: may edit the holes during a match
        "series": r.storage.series_for_card(card_id) if card_id else [],
    })


@bp.get("/api/lanes/<int:lane_id>/camera")
def api_camera_status(lane_id: int):
    lane = get_lane(lane_id)
    state = lane.camera.status()
    if not state.get("online") and lane.has_address:
        site().finder.offline({lane_id})
    return jsonify(state)


# ---- Set up card: open, a shooter who hangs a new card may need it --------------------------------------
@bp.post("/api/lanes/<int:lane_id>/preview")
def api_preview(lane_id: int):
    """Whole-frame photo to tap the corners on."""
    return jsonify(site().recorder.preview(get_lane(lane_id)))


@bp.post("/api/lanes/<int:lane_id>/corners")
def api_set_corners(lane_id: int):
    get_lane(lane_id)
    match_lock(lane_id, admin_may=True)
    corners = body().get("corners")
    if not (isinstance(corners, list) and len(corners) == 4):
        abort(400, "Send 4 corners: top left, top right, bottom right, bottom left")
    result = site().recorder.set_corners(lane_id, [[float(x), float(y)] for x, y in corners])
    if result["recognised"]:
        result["recognised"]["name"] = tr(result["recognised"]["name"])
    return jsonify(result)


@bp.post("/api/lanes/<int:lane_id>/target")
def api_target(lane_id: int):
    """The card on this lane (lane page, for the shooter): a card type from the list, with a score,
    or {"target": null, "width_mm", "height_mm"} for a card of a free size. Takes effect from the next
    'New card'; another size also needs 'Set up card'.
    "framed": true comes from the warning for a wrong card: the corners already are the edges of this card,
    so no new set-up is needed, and 'Recognise automatically' stays as it was."""
    get_lane(lane_id)
    match_lock(lane_id, admin_may=True)
    r, data = rng(), body()
    tid = data.get("target") or None
    if tid == "auto":
        r.storage.set_target_auto(lane_id, True)
        info = r.storage.lane(lane_id)
        return jsonify({"target": info.get("target_id") if r.lane_target(info) else None, "auto": True,
                        **r.lane_card(info).__dict__, "size_changed": False})
    framed = bool(tid and data.get("framed") and r.storage.get_corners(lane_id))
    if tid and tid not in r.card_types:
        abort(400, "Unknown card type")
    if tid:
        width, height = r.card_types[tid].card
    else:
        try:
            width = float(data["width_mm"])
            height = float(data["height_mm"])
        except (KeyError, TypeError, ValueError):
            abort(400, "Fill in the width and height (numbers in mm)")
        if not (50 <= width <= 1500 and 50 <= height <= 1500):
            abort(400, "Card size must be between 50 and 1500 mm")
    return jsonify(site().recorder.choose_card(lane_id, tid, width, height, framed))


@bp.post("/api/lanes/<int:lane_id>/calibre")
def api_calibre(lane_id: int):
    """Calibre (hole diameter) for this lane, set by the shooter. Takes effect from the next series,
    also in the middle of a card: some shooters use several calibres on one card."""
    get_lane(lane_id)
    data = body()
    try:
        hole = float(data["hole_mm"])
    except (KeyError, TypeError, ValueError):
        abort(400, "Choose a calibre")
    if not (2 <= hole <= 15):
        abort(400, "Calibre must be between 2 and 15 mm")
    name = str(data.get("name") or "").strip()[:40] or None    # None = own size in mm
    rng().storage.set_calibre(lane_id, hole, name)
    return jsonify({"hole_mm": hole, "name": name})


@bp.post("/api/lanes/<int:lane_id>/shooter")
def api_shooter(lane_id: int):
    """Who shoots on this lane (lane page): name, firearm, optic, ammunition, club or member number.
    Kept for today; stored with every series from the next one. All fields empty: nobody."""
    get_lane(lane_id)
    data = body()
    shooter = {k: str(data.get(k) or "").strip()[:60] for k in rng().SHOOTER_FIELDS}
    shooter = {k: v for k, v in shooter.items() if v}
    if shooter and not shooter.get("name"):
        abort(400, "Fill in a name")
    rng().storage.set_shooter(lane_id, {**shooter, "day": date.today().isoformat()} if shooter else None)
    return jsonify({"shooter": shooter or None})


@bp.post("/api/lanes/<int:lane_id>/position")
def api_position(lane_id: int):
    """Shooting position on this lane, and supported or not; applies from the next series. Empty: not given."""
    get_lane(lane_id)
    data = body()
    position = data.get("position") or None
    if position and position not in rng().POSITIONS:
        abort(400, "Unknown position")
    supported = bool(data.get("supported"))
    rng().storage.set_position(lane_id, position, supported)
    return jsonify({"position": position, "supported": supported})


# ---- New card, Series done, Edit holes -------------------------------------------------------------
@bp.post("/api/lanes/<int:lane_id>/card")
def api_new_card(lane_id: int):
    """New (clean) card: take the reference photo, series 0."""
    match_lock(lane_id)
    return jsonify(site().recorder.new_card(get_lane(lane_id), body().get("shooter"), tr))


@bp.post("/api/lanes/<int:lane_id>/series")
def api_new_series(lane_id: int):
    """Series done: take a photo and mark the holes that are new since the previous photo."""
    match_lock(lane_id)
    return jsonify(site().recorder.series_done(get_lane(lane_id), tr))


@bp.get("/api/lanes/<int:lane_id>/series/<int:series_id>/clean.jpg")
def api_series_clean(lane_id: int, series_id: int):
    """Photo of a series without its own marks (holes of earlier series in grey): for editing the holes.
    With ?old=0 without any marks at all: to see the holes themselves."""
    get_lane(lane_id)
    jpeg = site().recorder.clean_photo(lane_id, series_id, request.args.get("old") != "0")
    return current_app.response_class(jpeg, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


@bp.post("/api/lanes/<int:lane_id>/series/<int:series_id>/remark")
def api_series_remark(lane_id: int, series_id: int):
    """A note with a series, also later while leafing through the series of this card."""
    get_lane(lane_id)
    return jsonify(site().recorder.set_remark(lane_id, series_id, str(body().get("remark") or "")))


@bp.post("/api/lanes/<int:lane_id>/series/<int:series_id>/holes")
def api_series_holes(lane_id: int, series_id: int):
    """Edit the holes of a series: remove false ones, add missed ones. In a match only the range officer."""
    get_lane(lane_id)
    match_lock(lane_id, admin_may=True)
    given = body().get("holes")
    if not isinstance(given, list):
        abort(400, "Send the holes as a list of {x_mm, y_mm}")
    return jsonify(site().recorder.edit_holes(lane_id, series_id, given, tr))
