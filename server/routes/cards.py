"""Own cards (/cards, behind the PIN): add, change, delete, and share them as a file."""
from __future__ import annotations

import json
import logging

from flask import Blueprint, Response, abort, jsonify, render_template, request

from .. import targets
from ..web import admin_api, admin_page, lane_name, rng, tr

log = logging.getLogger("dvscam")
bp = Blueprint("cards", __name__)


def say(problem: tuple[str, dict]) -> str:
    return tr(problem[0], **problem[1])


def refuse(e: targets.Invalid):
    return jsonify({"error": tr("Check the fields in red"), "fields": {k: say(p) for k, p in e.errors.items()}}), 400


def card_names(lane_ids: list[int]) -> str:
    return ", ".join(lane_name(rng().lanes[i]) for i in lane_ids)


def saved(tid: str, note: str = ""):
    card = rng().card_types[tid]
    notes = [note] if note else []
    if card.recognise:
        other = targets.lookalike(card, rng().recognisable_types().values())
        if other:
            notes.append(tr("This card looks almost the same as \"{name}\" to the camera, so neither may be recognised by itself. Use it instead of that card, or switch off the recognition of this one.",
                            name=tr(other.name)))
    return jsonify({"id": tid, "notes": notes})


@bp.get("/cards")
@admin_page
def cards_page():
    return render_template("cards.html")


@bp.get("/api/cards")
@admin_api
def api_cards():
    """All cards for the /cards page: {"own": [...], "standard": [...], "messages": [...]}."""
    r = rng()
    replaced = {t.replaces: t.id for t in r.card_types.values() if t.replaces}
    standard = [{**t.to_dict(), "name": tr(t.name), "x_rule": t.x_rule, "ring_line": t.ring_line,
                 "replaced": t.id in replaced} for t in r.standard_types.values()]
    own = [{**c, "ring_line": max(c["ring_line"]) if c.get("ring_line") else None,
            "lanes": card_names(r.lanes_with(tid))} for tid, c in r.own_cards.cards.items()]
    return jsonify({"own": own, "standard": standard, "messages": r.own_cards.messages})


@bp.post("/api/cards")
@admin_api
def api_add_card():
    r = rng()
    try:
        tid = r.own_cards.save(request.get_json(silent=True))
    except targets.Invalid as e:
        return refuse(e)
    r.cards_changed()
    log.info("Own card added: %s", tid)
    return saved(tid)


@bp.put("/api/cards/<tid>")
@admin_api
def api_change_card(tid: str):
    r = rng()
    before = r.card_types.get(tid)
    try:
        r.own_cards.save(request.get_json(silent=True), tid)
    except targets.Invalid as e:
        return refuse(e)
    except KeyError:
        abort(404, "Unknown card type")
    r.cards_changed()
    log.info("Own card changed: %s", tid)
    # lanes with this card: the corners stay (they are the card's edges), the size and the bulls follow
    now, used = r.card_types[tid], r.lanes_with(tid)
    if now.card == before.card and now.black_diameter == before.black_diameter and now.visuals == before.visuals:
        used = []
    for lane_id in used:
        r.card_resized(lane_id, now.card)
    return saved(tid, tr("This card is in use on {lanes}: tap New card there before the next series.", lanes=card_names(used)) if used else "")


@bp.delete("/api/cards/<tid>")
@admin_api
def api_delete_card(tid: str):
    r = rng()
    if tid not in r.own_cards.cards:
        abort(404, "Unknown card type")
    used = r.lanes_with(tid)
    if used:
        return jsonify({"error": tr("This card is in use on {lanes}: choose another card there first.", lanes=card_names(used))}), 409
    r.own_cards.delete(tid)
    r.cards_changed()
    log.info("Own card deleted: %s", tid)
    return jsonify({"ok": True})


@bp.get("/cards/export")
@admin_page
def api_export_cards():
    """Own cards as a file to share: all of them, or one with ?id=."""
    own = rng().own_cards.cards
    tid = request.args.get("id")
    if tid and tid not in own:
        abort(404, "Unknown card type")
    chosen = [own[tid]] if tid else list(own.values())
    chosen = [{k: v for k, v in c.items() if k != "replaces"} for c in chosen]
    text = json.dumps({"format": targets.FILE_FORMAT, "unit": "mm", "targets": chosen}, ensure_ascii=False, indent=2)
    name = f"dvscam-{tid.removeprefix('own_').replace('_', '-')}.json" if tid else "dvscam-cards.json"
    return Response(text + "\n", mimetype="application/json", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.post("/api/cards/import")
@admin_api
def api_import_cards():
    """A file made with the download button (here or at another club). Cards are added, never replaced."""
    raw = request.get_data()
    if len(raw) > 1024 * 1024:
        abort(400, "This file is too big for a list of cards")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        abort(400, "This is not a file with cards")
    r = rng()
    try:
        result = r.own_cards.add_from_file(data)
    except targets.Invalid as e:
        return jsonify({"error": say(next(iter(e.errors.values())))}), 400
    r.cards_changed()
    log.info("Own cards from a file: %d added", len(result["added"]))
    return jsonify({**result, "wrong": [{"name": n, "error": say(p)} for n, p in result["wrong"]]})
