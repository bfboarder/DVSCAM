"""Match mode (#52): the range officer's page /match (behind the PIN), the results for everybody
(/match/results, live, and as a PDF) and their API."""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, Response, abort, current_app, jsonify, render_template, request

from .. import report_pdf
from ..web import admin_api, admin_page, body, lane_name, lang, rng, site, tr

bp = Blueprint("match", __name__)


def translator():
    """tr() for the threads that take the photos: they have no request of their own."""
    languages, code = site().languages, lang()
    return lambda text, **values: languages.tr(code, text, **values)


def lane_names() -> dict:
    return {lane_id: lane_name(lane) for lane_id, lane in rng().lanes.items()}


@bp.get("/match")
@admin_page
def match_page():
    lanes = [{"id": lane.id, "name": lane_name(lane),
              "shooter": (rng().lane_shooter(rng().storage.lane(lane.id)) or {}).get("name"),
              "ready": bool(rng().storage.get_corners(lane.id))} for lane in rng().lanes.values()]
    return render_template("match.html", lanes=lanes, has_pin=bool(rng().admin_pin))


@bp.get("/match/results")
def results_page():
    """The results, live (for a screen at the range and for everybody's phone); ?id= an older match."""
    return render_template("match_results.html", match_id=request.args.get("id", type=int),
                           pdf=report_pdf.available(), matches=rng().storage.matches())


@bp.get("/match/help")
def help_page():
    """Guide for the range officer who runs a match, in English and Dutch (printable)."""
    own = Path(current_app.root_path) / current_app.template_folder / "match_help" / f"{lang()}.html"
    return render_template("match_help.html", page=f"match_help/{lang()}.html" if own.is_file() else "match_help/en.html")


@bp.get("/match/watch")
def watch_page():
    """Watch the match: every match lane with its newest photo, its shooter and its score (no PIN)."""
    return render_template("match_watch.html")


@bp.get("/match/results.pdf")
def results_pdf():
    if not report_pdf.available():
        abort(404, "No PDF on this computer: tap Print")
    status = site().matches.status(request.args.get("id", type=int))
    if not status:
        abort(404, "No match yet")
    pdf = report_pdf.make_match(rng(), status, tr, lane_names(), status["name"] or tr("Match"))
    name = "dvscam-match-%s.pdf" % status["started"][:10]
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


def named(status: dict | None):
    """The answer for the pages: every result row and review with the name of its lane."""
    if status:
        names = lane_names()
        for row in status["results"] + status["reviews"]:
            row["lane"] = names.get(row["lane_id"]) or tr("Lane {n}", n=row["lane_id"])
    return jsonify(status)


@bp.get("/api/match")
def api_match():
    """The running match (else the newest), with its results; ?id= an older one. null: no match yet."""
    return named(site().matches.status(request.args.get("id", type=int)))


@bp.post("/api/match")
@admin_api
def api_match_start():
    data = body()
    try:
        lanes = [int(x) for x in data.get("lanes") or []]
    except (TypeError, ValueError):
        abort(400, "Choose at least one lane")
    name = str(data.get("name") or "").strip()[:60] or None
    return named(site().matches.start(name, lanes, translator(), *counts(data)))


def counts(data: dict) -> tuple[int | None, int | None]:
    """The optional number of series and of shots per series; empty or 0 = not set."""
    out = []
    for key in ("planned_series", "shots"):
        value = data.get(key)
        try:
            value = int(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            abort(400, "Number of series and shots: whole numbers")
        if value is not None and not 0 <= value <= 100:
            abort(400, "Number of series and shots: whole numbers")
        out.append(value or None)
    return out[0], out[1]


@bp.post("/api/match/settings")
@admin_api
def api_match_settings():
    return named(site().matches.settings(*counts(body())))


@bp.post("/api/match/series/start")
@admin_api
def api_series_start():
    return named(site().matches.start_series())


@bp.post("/api/match/series/stop")
@admin_api
def api_series_stop():
    return named(site().matches.stop_series(translator()))


@bp.post("/api/match/cards")
@admin_api
def api_new_cards():
    return named(site().matches.new_cards(translator()))


@bp.post("/api/lanes/<int:lane_id>/series/<int:series_id>/review")
def api_ask_review(lane_id: int, series_id: int):
    """The shooter asks the range officer to look at a series of the match again (no PIN: it is his lane)."""
    data = body()
    marks = data.get("marks")
    return jsonify(site().matches.ask_review(lane_id, series_id, str(data.get("reason") or ""),
                                             marks if isinstance(marks, list) else None))


@bp.post("/api/match/review/<int:series_id>")
@admin_api
def api_decide_review(series_id: int):
    return named(site().matches.decide_review(series_id, str(body().get("decision") or "")))


@bp.post("/api/match/end")
@admin_api
def api_match_end():
    return named(site().matches.end())
