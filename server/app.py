"""DVSCAM web server: one page per lane, runs on the Raspberry Pi, on a Windows PC, or on your PC while developing.

create_app() puts the parts together:
- Range (range.py): config.yaml, the database, the lanes and the card types
- Recorder (recorder.py): Set up card, New card, Series done, Edit holes
- Host (host.py): what the computer can do (Windows version, Raspberry Pi service)
- CameraFinder (finder.py): cameras that got another address
- the pages and the API in server/routes/, which reach these parts through web.site()
"""
from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, jsonify, redirect, request, session, url_for

from . import i18n
from .config import ROOT
from .finder import CameraFinder
from .host import Host
from .icon import make_icon  # noqa: F401  (windows/launcher.py uses it from here)
from .lanes import CameraOffline
from .match import Matches
from .range import Range
from .recorder import Recorder
from .routes import BLUEPRINTS
from .web import Site, lang, lane_name, rng, tr

log = logging.getLogger("dvscam")


def create_app(config_path: str | None = None) -> Flask:
    rng_ = Range(Path(config_path) if config_path else ROOT / "config.yaml")
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024   # firmware uploads (~1 MB)
    host = Host(app, rng_.wifi)
    recorder = Recorder(rng_)
    app.extensions["dvscam"] = Site(range=rng_, recorder=recorder, host=host, finder=CameraFinder(rng_, host),
                                    languages=i18n.Languages(), matches=Matches(rng_, recorder))

    key_file = Path(rng_.data_dir) / "secret.key"       # signs the login cookie; kept, so a restart keeps you logged in
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    app.secret_key = key_file.read_text().strip()
    app.permanent_session_lifetime = timedelta(hours=12)

    for bp in BLUEPRINTS:
        app.register_blueprint(bp)

    @app.before_request
    def admin_lock():
        """Pages and API marked with @admin_page / @admin_api (web.py) need the PIN. 'Set up card' is open:
        a shooter who hangs a new card may need it."""
        pin = rng().admin_pin
        view = app.view_functions.get(request.endpoint)
        kind = getattr(view, "admin", None)
        if kind is None or not pin or session.get("admin") == pin:
            return None
        if kind == "page":
            return redirect(url_for("pages.admin_login", next=request.full_path.rstrip("?")))
        return jsonify({"error": tr("Admin PIN needed: open Camera test and enter the PIN")}), 401

    @app.context_processor
    def page_helpers():
        """For the templates: texts in the page's language, the club's name and logo, and asset('style.css') ->
        /static/style.css?v=<change time>, so a changed file is never taken from the browser cache."""
        def asset(name: str) -> str:
            try:
                version = int((Path(app.static_folder) / name).stat().st_mtime)
            except OSError:
                version = 0
            return url_for("static", filename=name, v=version)
        languages = app.extensions["dvscam"].languages
        return {"_": tr, "english": lambda text, **values: i18n.fill(text, values), "lane_name": lane_name,
                "lang": lang(), "languages": languages.names, "i18n_js": languages.table(lang()),
                "asset": asset, "brand": rng().brand, "title": rng().title}

    @app.errorhandler(CameraOffline)
    def camera_offline(err):
        return jsonify({"error": tr("Camera not reachable")}), 503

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
