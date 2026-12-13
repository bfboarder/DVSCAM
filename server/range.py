"""The shooting range: config.yaml, the database, the lanes and the card types, as one object.

Everything here works without a web page; the routes (server/routes/) use it, and so could a test or a tool.
"""
from __future__ import annotations

import logging
import math
import time
from datetime import date
from pathlib import Path

import cv2
import numpy as np

from . import qr, targets, vision
from .config import ROOT, load_config
from .lanes import Lane
from .storage import Storage

log = logging.getLogger("dvscam")
LENS_SCALE = 7.5             # px/mm on the card x camera distance in m: 3.0 px/mm at 2.5 m (12 mm lens, OV5640, 2560 px)


class Range:
    def __init__(self, config_file: Path):
        self.config_file = Path(config_file)
        self.config = config = load_config(self.config_file)
        self.started = time.time()                 # the Settings page sees a restart by this
        self.default_card: vision.CardSpec = config["card_spec"]
        self.config_bulls = config.get("card", {}).get("bulls") or []
        self.default_hole_mm = float(config.get("hole_mm", 4.5))
        self.threshold = int(config.get("diff_threshold", 28))
        self.data_dir: Path = config["data_dir"]
        self.storage = Storage(self.data_dir)
        self.keep_days = int(config.get("keep_days", 30))
        self.focus_m = float(config.get("camera_focus_m", 2.5))       # the distance the lenses are focused for
        self.firmware_dir = Path(self.data_dir) / "firmware"
        self.wifi: dict = config.get("wifi") or {}
        self.title: str = config.get("title", "DVS CAM")
        self.admin_pin = str(config.get("admin_pin") or "").strip()
        self.invite = self._invitation()          # made once: the wifi settings do not change while the server runs
        # name and logo of the club in the header of every page. The logo is a local file (not in git):
        # 'logo:' in config.yaml, or branding/logo.png if it exists
        logo = Path(config.get("logo") or "branding/logo.png")
        self.logo_path = logo if logo.is_absolute() else ROOT / logo

        self.standard_types = targets.load()      # ring targets for the score (server/targets.json)
        self.own_cards = targets.OwnTargets(Path(self.data_dir) / "my_targets.json", self.standard_types)   # made on /cards
        self.card_types: dict[str, targets.Target] = {}
        self.cards_changed()
        log.info("%d card types loaded, %d of them own cards", len(self.card_types), len(self.own_cards.cards))
        self.remove_old_cards()

        self.lanes: dict[int, Lane] = {}
        d = self.default_card
        for lane_cfg in config.get("lanes", []):
            lane_id = int(lane_cfg["id"])
            self.storage.ensure_lane(lane_id, lane_cfg.get("name", f"Lane {lane_id}"), lane_cfg.get("exposure", {"ae": -2}),
                                     lane_cfg.get("dark_exposure"), {"width_mm": d.width_mm, "height_mm": d.height_mm},
                                     self.default_hole_mm, d.px_per_mm)
            self.lanes[lane_id] = Lane.from_config(lane_cfg, config.get("rotate", "none"), self.storage.lane(lane_id))

    @property
    def brand(self) -> dict:
        return {"title": self.title, "subtitle": self.config.get("subtitle", ""), "logo": self.logo_path.is_file()}

    def _invitation(self) -> dict:
        """The QR codes on the start page and the poster: join the wifi, then open the site.
        With 'site: auto' the site's QR code is made per request (the address the browser uses)."""
        wifi = self.wifi
        ssid, password = str(wifi.get("ssid") or ""), str(wifi.get("password") or "")
        text = None
        if ssid:                     # the standard wifi QR text: phones join with one tap
            def esc(value: str) -> str:
                """Backslash before the characters that have a meaning in the wifi QR text."""
                return "".join("\\" + c if c in '\\;,:"' else c for c in value)
            kind = "WPA" if password else "nopass"
            text = f"WIFI:T:{kind};S:{esc(ssid)};" + (f"P:{esc(password)};" if password else "") + ";"
        invite = {"site": str(wifi.get("site") or "http://192.168.0.1"), "ssid": wifi.get("ssid"),
                  "password": wifi.get("password") if wifi.get("show_password", True) else None,
                  "wifi_svg": qr.svg(text) if text else None}
        if invite["site"] != "auto":
            invite["site_svg"] = qr.svg(invite["site"])
        return invite

    def remove_old_cards(self) -> None:
        """Delete the photos of cards older than keep_days, so the SD card does not fill up."""
        try:
            removed = self.storage.remove_old_cards(self.keep_days)
            if removed:
                log.info("Removed %d card(s) older than %d days", removed, self.keep_days)
        except Exception:
            log.exception("Removing old cards")

    def rel(self, path: Path) -> str:
        """A path in the data folder, as the pages use it (/files/...)."""
        return path.relative_to(self.data_dir).as_posix()

    def camera_lanes(self) -> list[Lane]:
        """The lanes with a real camera on the network."""
        return [lane for lane in self.lanes.values() if lane.has_address]

    def use_address(self, lane_id: int, url: str) -> bool:
        """Keep the camera's new address. True when the camera answers there."""
        lane = self.lanes[lane_id]
        lane.use_address(url)
        self.storage.set_camera_url(lane_id, url, lane.config_url)
        return bool(lane.camera.status(timeout=8).get("online"))

    # ---- card types ---------------------------------------------------------------------------
    def cards_changed(self) -> None:
        """After a change on /cards: a new dict, so a request that is running keeps the old one."""
        self.card_types = {**self.standard_types, **self.own_cards.types()}

    def offered_types(self) -> dict[str, targets.Target]:
        """The cards a shooter can choose: own cards first, without standard cards an own card replaces."""
        replaced = {t.replaces for t in self.card_types.values() if t.replaces}
        offered = {tid: t for tid, t in self.card_types.items() if tid not in replaced}
        return dict(sorted(offered.items(), key=lambda item: item[0] in self.standard_types))

    def recognisable_types(self) -> dict[str, targets.Target]:
        return {tid: t for tid, t in self.offered_types().items() if t.recognise}

    def lanes_with(self, tid: str) -> list[int]:
        """The lanes that have this card type set."""
        return [i for i in self.lanes if self.storage.lane(i).get("target_id") == tid]

    # ---- the card on a lane (info: storage.lane(id)) ---------------------------------------------
    def lane_card(self, info: dict) -> vision.CardSpec:
        c = info.get("card") or {}
        d = self.default_card
        return vision.CardSpec(width_mm=float(c.get("width_mm", d.width_mm)), height_mm=float(c.get("height_mm", d.height_mm)),
                               px_per_mm=float(info.get("px_per_mm") or d.px_per_mm))

    def lane_target(self, info: dict) -> targets.Target | None:
        """The card type chosen on this lane, or None (a card of a free size: no score)."""
        return self.card_types.get(info.get("target_id") or "")

    # shooting positions a shooter can choose on the lane page (the words and pictures are in the page);
    # 'supported' (rest, bipod, sandbag) is a separate tick that goes with any of them
    POSITIONS = ("prone", "sitting", "kneeling", "standing")

    # fields of the shooter on a lane (lane page): name, firearm, optic, ammunition, club or member number
    SHOOTER_FIELDS = ("name", "firearm", "optic", "ammo", "member")

    @staticmethod
    def lane_shooter(info: dict) -> dict | None:
        """Who shoots on this lane today, or None. Details from an earlier day no longer count: the next
        shooter must not get the name of yesterday's."""
        s = info.get("shooter")
        if not s or s.get("day") != date.today().isoformat():
            return None
        return {k: s[k] for k in Range.SHOOTER_FIELDS if s.get(k)}

    @staticmethod
    def target_auto(info: dict) -> bool:
        """Recognise the card at New card: on unless the shooter chose a card (or a free size) by hand."""
        return info.get("target_auto") is None or bool(info["target_auto"])

    def lane_bulls(self, info: dict, card: vision.CardSpec) -> list:
        """Bulls of this lane's card: measured on the clean card (every 'New card'). Not measured yet:
        the bulls from config.yaml, but only on the default card size they were written for."""
        if info.get("bulls"):
            return info["bulls"]
        d = self.default_card
        same = abs(card.width_mm - d.width_mm) < 1 and abs(card.height_mm - d.height_mm) < 1
        return self.config_bulls if same else []

    def save_frame_scale(self, lane_id: int, corners, width_mm: float, height_mm: float) -> None:
        self.storage.set_frame_scale(lane_id, math.sqrt(cv2.contourArea(np.float32(corners)) / (width_mm * height_mm)))

    def measure_bulls(self, lane_id: int, image, corners, card: vision.CardSpec, origin=(0, 0)) -> list:
        """Straighten `image` and measure the bulls on it; store them for the lane."""
        t = self.lane_target(self.storage.lane(lane_id))
        try:
            rect = vision.rectify(image, corners, card, origin)
            found = vision.find_bulls(rect, card, (t.black_diameter, t.visuals) if t else None)
        except Exception:
            log.exception("measuring bulls")
            found = []
        self.storage.set_bulls(lane_id, found or None)
        return found

    def preview(self, lane_id: int):
        """The photo the corners were tapped on (every 2nd pixel), or None."""
        return cv2.imread(str(self.storage.path("lane%d" % lane_id, "preview.jpg")), cv2.IMREAD_GRAYSCALE)

    def measure_from_preview(self, lane_id: int) -> list | None:
        """Measure the bull(s) on the photo the corners were tapped on, for a quick answer;
        every 'New card' measures them again on the full photo."""
        info = self.storage.lane(lane_id)
        preview = self.preview(lane_id)
        if preview is None or not info["corners"]:
            self.storage.set_bulls(lane_id, None)
            return None
        card = self.lane_card(info)
        half = [[x / 2, y / 2] for x, y in info["corners"]]
        return self.measure_bulls(lane_id, preview, half, vision.CardSpec(card.width_mm, card.height_mm, card.px_per_mm / 2))

    def set_card_type(self, lane_id: int, tid: str | None, width: float, height: float) -> None:
        """Another card on the lane: type and size; the corners stay."""
        self.storage.set_target(lane_id, tid)
        self.storage.set_card_size(lane_id, {"width_mm": width, "height_mm": height})

    def card_resized(self, lane_id: int, card: tuple[float, float]) -> None:
        """A card type of this lane got another size (/cards): the corners stay (they are the card's edges),
        the scale and the bulls follow."""
        self.storage.set_card_size(lane_id, {"width_mm": card[0], "height_mm": card[1]})
        corners = self.storage.lane(lane_id)["corners"]
        if corners:
            self.storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(corners, *card))
            self.save_frame_scale(lane_id, corners, *card)
        self.measure_from_preview(lane_id)

    # ---- how far the camera is from the card: the lens is only sharp at one distance --------------------
    # The camera does not move, so the scale of the card in the photo (frame_scale, from Set up card) gives the
    # distance: px/mm x m is the same for every camera with this lens. A distance measured with a laser
    # calibrates it for that lane; lanes without their own use the calibrations of the other lanes.
    def camera_distance(self, lane_id: int, info: dict, frame_scale: float | None = None) -> dict | None:
        """frame_scale: px/mm of the card in the full frame; default the one of the last Set up card."""
        frame_scale = frame_scale or info.get("frame_scale")
        if not frame_scale:
            return None
        own = info.get("lens_scale")
        if own:
            scale, how = own, "this lane"
        else:
            others = sorted(s for s in (self.storage.lane(i).get("lens_scale") for i in self.lanes if i != lane_id) if s)
            scale, how = (others[len(others) // 2], "other lanes") if others else (LENS_SCALE, None)
        return {"m": round(scale / frame_scale, 2), "focus_m": self.focus_m, "calibrated": how}

    def live_scale(self, info: dict, full: np.ndarray) -> float | None:
        """px/mm of the card in a whole frame, found again in every image of the Focus page (a quarter of the
        pixels is enough, ~0.03 s). None when the card is not found."""
        card = self.lane_card(info)
        try:
            found = vision.auto_corners(np.ascontiguousarray(full[::4, ::4]), card.width_mm, card.height_mm,
                                        self.lane_bulls(info, card))
        except Exception:
            log.exception("Finding the card for the camera distance")
            return None
        if not found:
            return None
        area = cv2.contourArea(np.float32(found["corners"])) * 16
        return math.sqrt(area / (card.width_mm * card.height_mm)) if area > 0 else None
