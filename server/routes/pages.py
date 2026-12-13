"""The pages: start page, lane, watch, help, poster, Camera test and Focus; login, language, logo and app icon."""
from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

from flask import (Blueprint, Response, abort, current_app, redirect, render_template, request, send_file,
                   send_from_directory, session, url_for)

from .. import qr, report, report_pdf
from ..icon import make_icon
from ..web import admin_page, get_lane, lane_name, lang, rng, site, tr

bp = Blueprint("pages", __name__)
_icons: dict[tuple[str, int], bytes] = {}


def safe_next(default: str = "/") -> str:
    """Where to go back to: only a page of this site."""
    nxt = request.values.get("next") or default
    return default if not nxt.startswith("/") or nxt.startswith("//") else nxt


def invitation() -> dict:
    """The QR codes; with 'site: auto' the address of the site is the one this browser uses."""
    invite = rng().invite
    if invite["site"] != "auto":
        return invite
    here = request.host_url.rstrip("/")
    return {**invite, "site": here, "site_svg": qr.svg(here)}


@bp.get("/")
def index():
    # the wifi QR code on the start page needs no PIN: whoever sees this page is on the wifi already
    return render_template("index.html", lanes=rng().lanes.values(), invite=invitation(),
                           has_match=bool(rng().storage.matches()))


@bp.get("/help")
def help_page():
    """Guide for shooters, in English and Dutch (switch at the top)."""
    own = Path(current_app.root_path) / current_app.template_folder / "help" / f"{lang()}.html"
    page = f"help/{lang()}.html" if own.is_file() else "help/en.html"
    return render_template("help.html", page=page, host=request.host, keep_days=rng().keep_days)


@bp.get("/poster")
@admin_page                                   # the poster shows the wifi password
def poster_page():
    """Printable poster: join the DVSCAM wifi, then open the site. Hang it at the lanes."""
    return render_template("poster.html", **invitation())


@bp.get("/lane/<int:lane_id>")
def lane_page(lane_id: int):
    lane = get_lane(lane_id)
    offered = rng().offered_types()
    now = rng().lane_target(rng().storage.lane(lane_id))     # also when it is no longer offered
    if now:
        offered.setdefault(now.id, now)
    return render_template("lane.html", lane=lane, targets=list(offered.values()))


@bp.get("/lane/<int:lane_id>/watch")
def watch_page(lane_id: int):
    """Read only: for others who want to follow a lane on their own phone or a screen."""
    return render_template("watch.html", lane=get_lane(lane_id))


def _report() -> tuple[dict, int | None, dict]:
    """The day report asked for (?day=&lane=&shooter=) and the names of its lanes."""
    lane = request.args.get("lane", type=int)
    data = report.build(rng(), request.args.get("day"), lane, request.args.get("shooter") or None)
    lanes = rng().lanes
    names = {i: lane_name(lanes[i]) if i in lanes else tr("Lane {n}", n=i) for i in sorted(set(data["lanes"]) | ({lane} if lane else set()))}
    return data, lane, names


@bp.get("/report")
def report_page():
    """Day report: the series of one day with their photos, for one lane or one shooter. Open, like the
    lane and watch pages: a shooter fetches his own report on his phone."""
    data, lane, names = _report()
    return render_template("report.html", r=data, lane=lane, shooter=request.args.get("shooter") or "",
                           lane_names=names, pdf=report_pdf.available(),
                           card_lines=lambda card: report.card_lines(card, tr),
                           series_lines=lambda s, common: report.series_lines(s, tr, common))


@bp.get("/report.pdf")
def report_pdf_file():
    """The same report as a PDF, to save, share or print."""
    if not report_pdf.available():
        return redirect(url_for("pages.report_page", **request.args))
    data, lane, names = _report()
    shooter = request.args.get("shooter") or ""
    pdf = report_pdf.make(rng(), data, tr, names, " · ".join(p for p in (names.get(lane) if lane else None, shooter) if p))
    name = "-".join(p for p in ("dvscam", data["day"], f"lane{lane}" if lane else None,
                                re.sub(r"[^A-Za-z0-9]+", "_", shooter).strip("_") or None) if p)
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{name}.pdf"', "Cache-Control": "no-store"})


@bp.get("/lane/<int:lane_id>/watch/qr.svg")
def watch_qr(lane_id: int):
    """QR code of the watch page, with the address this phone uses for the Pi (DVSCAM wifi or home)."""
    get_lane(lane_id)
    url = request.host_url.rstrip("/") + url_for("pages.watch_page", lane_id=lane_id)
    return Response(qr.svg(url), mimetype="image/svg+xml", headers={"Cache-Control": "no-cache"})


@bp.get("/lane/<int:lane_id>/camera")
@admin_page
def camera_page(lane_id: int):
    return render_template("camera.html", lane=get_lane(lane_id))


@bp.get("/lane/<int:lane_id>/focus")
@admin_page
def focus_page(lane_id: int):
    return render_template("focus.html", lane=get_lane(lane_id))


# old Dutch URLs (bookmarks): /baan/N, /baan/N/camera, /baan/N/scherpstellen
@bp.get("/baan/<int:lane_id>")
@bp.get("/baan/<int:lane_id>/<page>")
def old_lane_urls(lane_id: int, page: str = ""):
    target = {"": "pages.lane_page", "camera": "pages.camera_page", "scherpstellen": "pages.focus_page"}.get(page)
    if target is None:
        abort(404)
    return redirect(url_for(target, lane_id=lane_id), 301)


@bp.get("/files/<path:filename>")
def files(filename: str):
    """Only the photos of the lanes: the data folder also has the database and the login key."""
    if not re.fullmatch(r"lane\d+/(?:card\d+/)?\w+\.(?:jpg|png)", filename):
        abort(404)
    return send_from_directory(rng().data_dir, filename)


# ---- admin: one page behind the PIN with everything for the range officer -----------------------
@bp.get("/admin")
@admin_page
def admin_home():
    host, address = site().host, request.remote_addr
    return render_template("admin.html", lanes=rng().lanes.values(), logged_in=bool(rng().admin_pin),
                           can_shutdown=host.can_shut_down, can_stop=host.can_stop(address),
                           can_flash=host.can_flash(address), can_settings=host.can_settings(address))


@bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    nxt = safe_next("/admin")
    error = None
    if request.method == "POST":
        pin = rng().admin_pin
        if secrets.compare_digest(request.form.get("pin", "").strip(), pin):
            session.permanent = True
            session["admin"] = pin
            return redirect(nxt)
        time.sleep(1)                                   # slows down guessing
        error = "Wrong PIN"
    return render_template("admin_login.html", next=nxt, error=error)


@bp.get("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect(url_for("pages.index"))


@bp.get("/lang/<code>")
def set_language(code: str):
    """The language switch at the top of the pages: remembered on this phone for a year."""
    resp = redirect(safe_next())
    if code in site().languages.names:
        resp.set_cookie("lang", code, max_age=365 * 24 * 3600, samesite="Lax")
    return resp


# ---- the club's logo, and "Add to home screen" on a phone: app name and square icons ----------------
@bp.get("/logo")
def logo():
    path = rng().logo_path
    if not path.is_file():
        abort(404)
    return send_file(path, max_age=3600)


@bp.get("/manifest.webmanifest")
def manifest():
    brand = rng().brand
    name = f"{brand['title']} – {brand['subtitle']}" if brand["subtitle"] else brand["title"]
    data = {
        "name": name, "short_name": brand["title"], "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#18232e", "theme_color": "#18232e",
        "icons": [{"src": url_for("pages.app_icon", size=s), "sizes": f"{s}x{s}", "type": "image/png"} for s in (192, 512)],
    }
    return current_app.response_class(json.dumps(data), mimetype="application/manifest+json")


@bp.get("/icon-<int:size>.png")
def app_icon(size: int):
    if size not in (180, 192, 512):
        abort(404)
    path = rng().logo_path
    key = (str(path), size)
    if key not in _icons:
        _icons[key] = make_icon(size, path if path.is_file() else None)
    return current_app.response_class(_icons[key], mimetype="image/png", headers={"Cache-Control": "max-age=3600"})
