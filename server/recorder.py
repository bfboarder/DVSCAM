"""Cards and series of a lane: Set up card, New card, Series done and Edit holes.

Takes the photos, recognises the card, finds the new holes, scores them and draws the marked photo.
Uses the Range for the lanes, the database and the card types. Errors the shooter can do something about
are HTTP errors (abort), with an English text that the error handler translates.
"""
from __future__ import annotations

import dataclasses
import logging
import math
import time
from pathlib import Path
from typing import Callable

import cv2
import numpy as np
from werkzeug.exceptions import abort

from . import recognise, targets, vision
from .lanes import Lane
from .range import Range

log = logging.getLogger("dvscam")
# New card: has the card moved? Small shifts are followed; a big change needs 'Set up card'.
FOLLOW_MIN, FOLLOW_MAX = 0.02, 0.15      # corner shift as a part of the card's diagonal
# what series_results() writes into the meta of a series (worked out again after Edit holes)
RESULT_KEYS = ("distance_m", "group_mm", "group_mrad", "group_moa", "offset_mm", "score", "x_count", "outside")

Translate = Callable[..., str]


class Recorder:
    def __init__(self, rng: Range):
        self.rng = rng
        self.storage = rng.storage

    # ---- Set up card ------------------------------------------------------------------------------
    def preview(self, lane: Lane) -> dict:
        """Whole-frame photo (every 2nd pixel) to tap the corners on, with a guess of the corners."""
        info = self.storage.lane(lane.id)
        result = lane.capture(None, info["exposure"], peek=True, scale=2)
        path = self.storage.path("lane%d" % lane.id, "preview.jpg")
        cv2.imwrite(str(path), result.image, [cv2.IMWRITE_JPEG_QUALITY, 92])
        h, w = result.image.shape
        lane.frame = (w * result.scale, h * result.scale)
        card = self.rng.lane_card(info)
        try:
            found = vision.auto_corners(result.image, card.width_mm, card.height_mm, self.rng.lane_bulls(info, card))
        except Exception:                        # never let the guess break the manual way
            log.exception("automatic corners")
            found = None
        # the page shows the small image; corners are multiplied by `scale` before saving
        return {"image": self.rng.rel(path), "width": w, "height": h, "scale": result.scale, "auto": found}

    def set_corners(self, lane_id: int, corners: list) -> dict:
        """The four corners of the card in the whole frame. Recognises the card type (when that is on),
        measures the bulls, and warns when the card set on the lane does not fit what hangs there."""
        rng = self.rng
        self.storage.set_corners(lane_id, corners)
        recognised = (self.recognise_at_setup(lane_id, corners)
                      if rng.target_auto(self.storage.lane(lane_id)) and rng.card_types else None)
        card = rng.lane_card(self.storage.lane(lane_id))
        rng.save_frame_scale(lane_id, corners, card.width_mm, card.height_mm)
        px = vision.suggest_px_per_mm(corners, card.width_mm, card.height_mm)
        self.storage.set_px_per_mm(lane_id, px)
        found = rng.measure_from_preview(lane_id)
        wrong = None if recognised else self.wrong_card(lane_id, rng.preview(lane_id), corners)
        return {"ok": True, "px_per_mm": px, "bulls": found, "recognised": recognised, "wrong_card": wrong}

    def choose_card(self, lane_id: int, tid: str | None, width: float, height: float, framed: bool) -> dict:
        """The shooter chose a card type (tid) or a free size (tid None). framed: the corners already are the
        edges of this card (the warning for a wrong card), so no new set-up is needed."""
        rng = self.rng
        if not framed:
            self.storage.set_target_auto(lane_id, False)
        before = rng.lane_card(self.storage.lane(lane_id))
        rng.set_card_type(lane_id, tid, width, height)
        info = self.storage.lane(lane_id)
        px = info["px_per_mm"]
        if info["corners"]:
            px = vision.suggest_px_per_mm(info["corners"], width, height)
            self.storage.set_px_per_mm(lane_id, px)
        if framed:
            rng.save_frame_scale(lane_id, info["corners"], width, height)
        found = rng.measure_from_preview(lane_id)     # other card: measure the bull(s) again
        resized = abs(before.width_mm - width) > 1 or abs(before.height_mm - height) > 1
        return {"target": tid, "auto": rng.target_auto(info), "width_mm": width, "height_mm": height, "px_per_mm": px,
                "bulls": found, "size_changed": resized and not framed}

    def wrong_card(self, lane_id: int, small, corners) -> dict | None:
        """Does another card hang there than the type set on the lane? small: the whole frame at half size.
        Only a warning: the shooter decides. Returns the set type and the types that fit better, or None."""
        chosen = self.rng.lane_target(self.storage.lane(lane_id))
        if small is None or chosen is None:
            return None
        try:
            better = recognise.better_types(small, [[x / 2, y / 2] for x, y in corners], chosen,
                                            self.rng.recognisable_types())
        except Exception:                        # never let this check stop a new card
            log.exception("checking the chosen card")
            return None
        if not better:
            return None
        log.info("Lane %s: %s is set, but this looks like %s", lane_id, chosen.id, ", ".join(t.id for t in better))
        return {"chosen": {"id": chosen.id, "name": chosen.name},
                "better": [{"id": t.id, "name": t.name} for t in better]}

    def recognise_at_setup(self, lane_id: int, corners) -> dict | None:
        """'Set up card' with 'Recognise automatically': the tapped corners are the card's edges, so the
        card type can be found without the scale of the last set-up (which is wrong when another card type
        was set then). Another type is taken over with its size. Returns the type (name in English), or None
        when not sure."""
        preview = self.rng.preview(lane_id)
        if preview is None:
            return None
        info = self.storage.lane(lane_id)
        stored = info.get("frame_scale")
        try:
            best, _ = recognise.recognise_framed(preview, [[x / 2, y / 2] for x, y in corners],
                                                 self.rng.recognisable_types(), stored / 2 if stored else None)
        except Exception:
            log.exception("recognising the card at set-up")
            return None
        if best is None:
            return None
        t = best.target
        if t.id != info.get("target_id"):
            self.rng.set_card_type(lane_id, t.id, *t.card)
            log.info("Lane %s: card recognised at set-up as %s (%.2f)", lane_id, t.id, best.score)
        return {"target": t.id, "name": t.name}

    # ---- New card: which card hangs there, and where? -------------------------------------------------
    def recognise_card(self, lane_id: int, image, corners, card: vision.CardSpec) -> dict:
        """New card with 'Recognise automatically': which card type hangs there? Another type than before
        is taken over with its size and corners. Returns a note for the series meta."""
        storage = self.storage
        small = image[::2, ::2]
        half = [[x / 2, y / 2] for x, y in corners]
        stored = storage.lane(lane_id).get("frame_scale")
        scale = (stored if stored else math.sqrt(cv2.contourArea(np.float32(corners)) / (card.width_mm * card.height_mm))) / 2
        try:
            best, matches = recognise.recognise(small, scale, self.rng.recognisable_types(), near=half)
        except Exception:
            log.exception("recognising the card")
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
            log.exception("corners of the recognised card")
            found = None
        self.rng.set_card_type(lane_id, t.id, w, h)
        if not found or found["score"] < 0.4:
            # the type is clear, the card itself not: take the type and size, so 'Set up card' looks for this card
            storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(corners, w, h))
            log.info("Lane %s: card recognised as %s, but its corners were not found", lane_id, t.id)
            return {"target": t.id, "name": t.name, "need_setup": True}
        new = [[x * 2, y * 2] for x, y in found["corners"]]
        storage.set_corners(lane_id, new)
        storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(new, w, h))
        self.rng.save_frame_scale(lane_id, new, w, h)
        log.info("Lane %s: card recognised as %s (%.2f), corners found (%.2f)", lane_id, t.id, best.score, found["score"])
        return {"target": t.id, "name": t.name, "switched": True}

    def recheck_corners(self, lane_id: int, image, corners, card: vision.CardSpec):
        """Look for the card on a whole-frame photo. Returns (corners to use, note or None)."""
        try:
            found = vision.auto_corners(image[::2, ::2], card.width_mm, card.height_mm,
                                        self.rng.lane_bulls(self.storage.lane(lane_id), card))
        except Exception:
            log.exception("checking the card corners")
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
        self.storage.set_corners(lane_id, new)
        self.storage.set_px_per_mm(lane_id, vision.suggest_px_per_mm(new, card.width_mm, card.height_mm))
        log.info("Lane %s: card moved %.0f px, corners followed", lane_id, shift)
        return new, "followed"

    # ---- New card and Series done ----------------------------------------------------------------------
    def new_card(self, lane: Lane, shooter, tr: Translate, extra: dict | None = None) -> dict:
        """New (clean) card: take the reference photo, series 0."""
        if not self.storage.get_corners(lane.id):
            abort(409, "Set up the card first: tap 'Set up card' and then the 4 corners.")
        if hasattr(lane.camera, "restart"):  # test folder: start again at the first photo
            lane.camera.restart()
        if not shooter:         # the name of who shoots on this lane today (lane page), for a later report
            shooter = (self.rng.lane_shooter(self.storage.lane(lane.id)) or {}).get("name")
        card_id = self.storage.new_card(lane.id, shooter)
        result = self.capture_series(lane, card_id, 0, None, tr, extra)
        self.rng.remove_old_cards()
        return result

    def series_done(self, lane: Lane, tr: Translate, extra: dict | None = None) -> dict:
        """Series done: take a photo and mark the holes that are new since the previous photo."""
        card_id = self.storage.current_card(lane.id)
        if card_id is None:
            abort(409, "Start a new card first")
        if not self.storage.get_corners(lane.id):
            abort(409, "Set up the card first: tap 'Set up card' and then the 4 corners.")
        previous = self.storage.last_series(card_id)
        used = (previous.get("meta") or {}).get("corners")
        if used and used != self.storage.get_corners(lane.id):
            abort(409, "The card was set up again: start a new card first.")
        return self.capture_series(lane, card_id, previous["number"] + 1, previous, tr, extra)

    def capture_series(self, lane: Lane, card_id: int, number: int, previous: dict | None, tr: Translate,
                       extra: dict | None = None) -> dict:
        """extra: more for the meta of this series (the match it belongs to)."""
        rng, storage, data_dir = self.rng, self.storage, self.rng.data_dir
        lane_id = lane.id
        info = storage.lane(lane_id)
        corners = info["corners"]
        card = rng.lane_card(info)
        hole_mm = float(info["hole_mm"] or rng.default_hole_mm)
        folder = ("lane%d" % lane_id, "card%d" % card_id)
        meta: dict = {"hole_mm": hole_mm, "calibre": info.get("calibre")}   # calibre used for this series
        target = rng.lane_target(info)
        if target:
            meta["target"] = target.id
        if not (extra or {}).get("match"):       # in a match the position is agreed beforehand, not chosen per lane
            if info.get("position"):
                meta["position"] = info["position"]
            if info.get("supported"):
                meta["supported"] = True
        shooter = rng.lane_shooter(info)
        if shooter:
            meta["shooter"] = shooter       # who shot this series, also when the shooter changes on a card
        meta.update(extra or {})
        t_start = time.monotonic()

        region = vision.card_region(corners, lane.frame_size()) if corners else None
        if number == 0 and corners:
            # clean card: the whole frame, to check where the card hangs now; then cut out the card
            result = lane.capture(None, info["exposure"])
            h, w = result.image.shape
            lane.frame = (w, h)
            rec = self.recognise_card(lane_id, result.image, corners, card) if rng.target_auto(info) and rng.card_types else {}
            if rec:
                meta["recognised"] = rec
            if rec.get("switched"):
                corners = storage.lane(lane_id)["corners"]       # the new card, its corners just found
            else:
                corners, note = self.recheck_corners(lane_id, result.image, corners, card)
                if note:
                    meta["card_check"] = note
            info = storage.lane(lane_id)
            card = rng.lane_card(info)
            target = rng.lane_target(info)
            meta.pop("target", None)
            if target:
                meta["target"] = target.id
            # chosen by hand, or not recognised: does the card set on the lane fit what hangs there?
            if not rec.get("target") and meta.get("card_check") != "moved":
                wrong = self.wrong_card(lane_id, result.image[::2, ::2], corners)
                if wrong:
                    meta["wrong_card"] = wrong
            x, y, bw, bh = (int(v) for v in vision.card_region(corners, (w, h)))
            result.image = np.ascontiguousarray(result.image[y:y + bh, x:x + bw])
            result.origin = (x, y)
        else:
            result = lane.capture(region, info["exposure"])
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
            rect_rel = rng.rel(rect_path)

            # optional second, longer exposure for the black bull(s): only the bull area is sent
            dark = None
            if number == 0:                    # clean card: measure its bull(s), for this card and its series
                found = rng.measure_bulls(lane_id, result.image, corners, card, result.origin)
                info = storage.lane(lane_id)
                if target and len(found) != target.visuals:
                    meta["bull_check"] = {"found": len(found), "expected": target.visuals}
            card_bulls = rng.lane_bulls(info, card)
            mask = vision.bull_mask(card, card_bulls)
            if info["dark_exposure"] and card_bulls:
                dark = np.zeros_like(rect)
                for bull in card_bulls:
                    box = vision.bull_region(corners, card, bull, lane.frame_size())
                    part = lane.capture(box, info["dark_exposure"])
                    meta["dark_seconds"] = round(meta.get("dark_seconds", 0) + part.seconds, 2)
                    warped = vision.rectify(part.image, corners, card, part.origin)
                    dark = np.where(mask > 0, warped, dark)
                dark_path = storage.path(*folder, "s%02d_dark.png" % number)
                cv2.imwrite(str(dark_path), dark)
                dark_rel = rng.rel(dark_path)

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
                    white, _ = vision.find_new_holes(before, rect, card, hole_mm, rng.threshold,
                                                     cv2.bitwise_not(mask), debug=dbg_w)
                    black, _ = vision.find_new_holes(before_dark, dark, card, hole_mm, rng.threshold, mask, debug=dbg_b)
                    meta["detect"] = {"white": dbg_w, "bull": dbg_b}
                    holes = sorted(white + black, key=lambda h: (h.y_mm, h.x_mm))
                else:
                    dbg = {}
                    holes, _ = vision.find_new_holes(before, rect, card, hole_mm, rng.threshold, debug=dbg)
                    meta["detect"] = dbg
                for s in storage.series_for_card(card_id):
                    old_holes += [vision.Hole(**h) for h in s["holes"]]

            meta.update(self.series_results(holes, info.get("distance_m"), card_bulls, target, hole_mm))
            annotated_path = storage.path(*folder, "s%02d_marked.jpg" % number)
            self.render_series(annotated_path, card, rect, dark, mask, holes, old_holes, "group_mm" in meta, tr)
            annotated_rel = rng.rel(annotated_path)

        meta["total_seconds"] = round(time.monotonic() - t_start, 2)
        storage.add_series(card_id, number, rng.rel(raw_path), rect_rel, dark_rel, annotated_rel,
                           [h.to_dict() for h in holes], meta)
        log.info("Lane %s, card %s, series %s: %d new holes (%.1f s)",
                 lane_id, card_id, number, len(holes), meta["total_seconds"])
        return {"card_id": card_id, "number": number, "raw": rng.rel(raw_path), "annotated": annotated_rel,
                "holes": [h.to_dict() for h in holes], "calibrated": corners is not None, "meta": meta}

    def series_results(self, holes: list, distance: float | None, card_bulls: list,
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
                res = targets.score_hole(h.x_mm, h.y_mm, calibre_mm or self.rng.default_hole_mm, card_bulls, target)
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

    # ---- the marked photo, and Edit holes ---------------------------------------------------------------
    @staticmethod
    def display_image(rect, dark, mask):
        """The bull area from the long exposure, the rest from the normal one."""
        return np.where(mask > 0, dark, rect) if dark is not None else rect

    def render_series(self, path: Path, card, rect, dark, mask, holes: list, old_holes: list, line: bool,
                      tr: Translate) -> None:
        group = vision.group_size(holes) if line else None
        # a word on the photo (an 'outside insert' label) in the shooter's language; scores stay numbers
        holes = [dataclasses.replace(h, label=tr(h.label)) if h.label and h.score is None else h for h in holes]
        annotated = vision.annotate(self.display_image(rect, dark, mask), holes, old_holes, card, group)
        path.write_bytes(vision.encode_jpeg(annotated))

    def load_series_images(self, info: dict, card, series: dict):
        """Straightened image, bull image (or None) and bull mask of a stored series."""
        data_dir = self.rng.data_dir
        rect = cv2.imread(str(data_dir / series["rect_path"]), cv2.IMREAD_GRAYSCALE)
        if rect is None:
            abort(404, "The photo of this series is gone")
        w, h = card.size_px
        if rect.shape[:2] != (h, w):
            abort(409, "The card size or corners changed after this series: it can no longer be edited")
        dark = cv2.imread(str(data_dir / series["dark_path"]), cv2.IMREAD_GRAYSCALE) if series.get("dark_path") else None
        mask = vision.bull_mask(card, self.rng.lane_bulls(info, card))
        if dark is not None and dark.shape != rect.shape:
            dark = None
        return rect, dark, mask

    def card_series(self, lane_id: int, series_id: int) -> tuple[dict, list]:
        """A series of this lane's current card, with all series of that card."""
        card_id = self.storage.current_card(lane_id)
        all_series = self.storage.series_for_card(card_id) if card_id else []
        found = next((s for s in all_series if s["id"] == series_id), None)
        if found is None:
            abort(404, "Only series of the current card can be edited")
        if found["number"] == 0 or not found.get("rect_path"):
            abort(409, "This photo has no holes to edit")
        return found, all_series

    def clean_photo(self, lane_id: int, series_id: int, with_old: bool) -> bytes:
        """JPEG of a series without its own marks (holes of earlier series in grey, unless with_old is False)."""
        series, all_series = self.card_series(lane_id, series_id)
        info = self.storage.lane(lane_id)
        card = self.rng.lane_card(info)
        rect, dark, mask = self.load_series_images(info, card, series)
        old = [vision.Hole(**h) for s in all_series if s["number"] < series["number"] for h in s["holes"]] if with_old else []
        return vision.encode_jpeg(vision.annotate(self.display_image(rect, dark, mask), [], old, card))

    def set_remark(self, lane_id: int, series_id: int, remark: str) -> dict:
        """A short note with a series (wind, light, a flyer, 2 clicks up); empty removes it."""
        series, _ = self.card_series(lane_id, series_id)
        meta = dict(series["meta"] or {})
        remark = " ".join(remark.split())[:200]
        if remark:
            meta["remark"] = remark
        else:
            meta.pop("remark", None)
        self.storage.set_series_meta(series_id, meta)
        return {**series, "meta": meta}

    def edit_holes(self, lane_id: int, series_id: int, given: list, tr: Translate) -> dict:
        """Edit the holes of a series: remove false ones, add missed ones. The group, the scope clicks and
        the marked photo are worked out again, also for the later series of this card (they show these holes grey)."""
        rng = self.rng
        series, all_series = self.card_series(lane_id, series_id)
        info = self.storage.lane(lane_id)
        card = rng.lane_card(info)
        r_default = float(series["meta"].get("hole_mm") or info["hole_mm"] or rng.default_hole_mm) / 2
        try:
            new_holes = []
            for h in given:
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

        bulls_now = rng.lane_bulls(info, card)
        old: list = []
        result = None
        for s in all_series:
            holes = new_holes if s["id"] == series_id else [vision.Hole(**h) for h in s["holes"]]
            if s["number"] >= series["number"] and s.get("rect_path"):
                rect, dark, mask = self.load_series_images(info, card, s)
                meta = {k: v for k, v in s["meta"].items() if k not in RESULT_KEYS}
                distance = s["meta"].get("distance_m") or info.get("distance_m")
                meta.update(self.series_results(holes, distance, bulls_now, rng.card_types.get(s["meta"].get("target") or ""),
                                                s["meta"].get("hole_mm") or info["hole_mm"]))
                if s["id"] == series_id:
                    meta["edited"] = True
                self.render_series(rng.data_dir / s["annotated_path"], card, rect, dark, mask, holes, old,
                                   "group_mm" in meta, tr)
                self.storage.update_series_holes(s["id"], [h.to_dict() for h in holes], meta)
                if s["id"] == series_id:
                    result = {**s, "holes": [h.to_dict() for h in holes], "meta": meta}
            old += holes
        log.info("Lane %s, series %s edited: %d holes", lane_id, series["number"], len(new_holes))
        return result
