"""Match mode (#52): a friendly match on some of the lanes, run by the range officer from /match (behind the PIN).

The range officer chooses the lanes; the other lanes keep working as usual. Start match takes a clean card on
every match lane. Start series tells the shooters to shoot; Stop series takes the photo on all match lanes at
once, like Series done. Meanwhile the shooters cannot tap Series done or New card on a match lane. Every photo
of the match has {"match": {"id", "series"}} in its meta; the results add up the score per lane and per shooter.
A camera that does not answer at Stop: bad luck, that lane has no photo for that series (it is for fun).
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Callable

from werkzeug.exceptions import HTTPException, abort

from . import report
from .range import Range
from .recorder import Recorder

log = logging.getLogger("dvscam")
Translate = Callable[..., str]


class Matches:
    def __init__(self, rng: Range, recorder: Recorder):
        self.rng = rng
        self.recorder = recorder
        self.storage = rng.storage
        self._lock = threading.Lock()        # one action at a time (two range officers tapping)
        self.working: str | None = None      # 'cards' or 'photos' while the cameras are busy

    # ---- what is going on -------------------------------------------------------------------------
    def current(self) -> dict | None:
        """The match that runs now, or None."""
        m = self.storage.match()
        return m if m and m["state"] != "ended" else None

    def lane_match(self, lane_id: int) -> dict | None:
        """The running match this lane takes part in, or None (then the lane works as usual)."""
        m = self.current()
        return m if m and lane_id in m["lanes"] else None

    def status(self, match_id: int | None = None) -> dict | None:
        """For the pages: the match (the running one, else the newest) with its results."""
        m = self.storage.match(match_id) if match_id else self.storage.match()
        if not m:
            return None
        return {"id": m["id"], "name": m["name"], "started": m["started"], "ended": m["ended"],
                "state": m["state"], "series": m["series"], "lanes": m["lanes"],
                "planned_series": m.get("planned_series"), "shots": m.get("shots"),
                "working": self.working if m["state"] != "ended" else None,
                "results": self.results(m), "reviews": self.reviews(m)}

    # ---- the range officer's buttons ----------------------------------------------------------------
    def start(self, name: str | None, lanes: list[int], tr: Translate, planned_series: int | None = None,
              shots: int | None = None) -> dict:
        """A new match on these lanes: a clean card (reference photo) on every one of them.
        planned_series, shots: optional, only shown (the range officer decides when the match ends)."""
        with self._lock:
            if self.current():
                abort(409, "A match is running already: end it first")
            if not self.rng.admin_pin:      # without a PIN everybody may edit holes, also their own score
                abort(409, "A match needs a PIN, or every shooter can edit their own holes: set one first (Admin → Settings)")
            lanes = sorted({int(x) for x in lanes if int(x) in self.rng.lanes})
            if not lanes:
                abort(409, "Choose at least one lane")
            if any(not self.storage.get_corners(x) for x in lanes):
                abort(409, "Set up the card first on every match lane")
            match_id = self.storage.new_match(name, lanes, planned_series, shots)
            log.info("Match %s started on lanes %s", match_id, lanes)
            self._new_cards(self.storage.match(match_id), tr)
            return self.status(match_id)

    def start_series(self) -> dict:
        with self._lock:
            m = self._running()
            if m["state"] == "shooting":
                abort(409, "This series is running already: tap Stop series")
            self.storage.update_match(m["id"], series=m["series"] + 1, state="shooting")
            log.info("Match %s: series %s started", m["id"], m["series"] + 1)
            return self.status(m["id"])

    def stop_series(self, tr: Translate) -> dict:
        """Stop: every match lane takes its photo at the same time, like Series done."""
        with self._lock:
            m = self._running()
            if m["state"] != "shooting":
                abort(409, "No series is running: tap Start series first")
            number = m["series"]
            self.working = "photos"
            try:
                failed = self._on_all_lanes(m, lambda lane: self.recorder.series_done(
                    lane, tr, {"match": {"id": m["id"], "series": number}}))
            finally:
                self.working = None
            missed = dict(m["missed"])
            for lane_id in failed:
                missed.setdefault(str(lane_id), []).append(number)
            self.storage.update_match(m["id"], state="between", missed=missed)
            log.info("Match %s: series %s stopped, no photo on %s", m["id"], number, failed or "no lane")
            return {**self.status(m["id"]), "failed": failed}

    def new_cards(self, tr: Translate) -> dict:
        """Between two series: a clean card on every match lane (the old ones are full)."""
        with self._lock:
            m = self._running()
            if m["state"] == "shooting":
                abort(409, "Stop the series first")
            failed = self._new_cards(m, tr)
            return {**self.status(m["id"]), "failed": failed}

    def settings(self, planned_series: int | None, shots: int | None) -> dict:
        """Change the number of series or of shots per series while the match runs."""
        with self._lock:
            m = self._running()
            self.storage.update_match(m["id"], planned_series=planned_series, shots=shots)
            return self.status(m["id"])

    def end(self) -> dict:
        """End the match. During a series: that series is dropped (no photos were taken for it)."""
        with self._lock:
            m = self._running()
            series = m["series"] - 1 if m["state"] == "shooting" else m["series"]
            self.storage.update_match(m["id"], state="ended", series=series,
                                      ended=datetime.now().isoformat(timespec="seconds"))
            log.info("Match %s ended", m["id"])
            return self.status(m["id"])

    # ---- review: a shooter disputes a series of the match, the range officer decides ------------------
    REVIEW = ("open", "accepted", "rejected")

    def ask_review(self, lane_id: int, series_id: int, reason: str, marks: list | None = None) -> dict:
        """The shooter thinks this series is not right (a hole missed, one too many, a higher score).
        marks: where on the card, [{x_mm, y_mm}] (tapped on the photo)."""
        m = self.lane_match(lane_id)
        series = self._match_series(lane_id, series_id, m)
        points = []
        try:
            for p in (marks or [])[:20]:
                points.append({"x_mm": round(float(p["x_mm"]), 1), "y_mm": round(float(p["y_mm"]), 1)})
        except (KeyError, TypeError, ValueError):
            abort(400, "Send the marks as a list of {x_mm, y_mm}")
        reason = " ".join(reason.split())[:200]
        if not reason and not points:
            abort(400, "Tap on the photo where it is wrong, or write what is wrong")
        meta = dict(series["meta"])
        meta["review"] = {"reason": reason, "marks": points, "state": "open",
                          "asked": datetime.now().isoformat(timespec="seconds")}
        self.storage.set_series_meta(series_id, meta)
        log.info("Match %s, lane %s: review asked for series %s", m["id"], lane_id, meta["match"]["series"])
        return {**series, "meta": meta}

    def decide_review(self, series_id: int, decision: str) -> dict:
        """The range officer: 'accepted' (after editing the holes if needed) or 'rejected'."""
        if decision not in ("accepted", "rejected"):
            abort(400, "Unknown decision")
        m = self._running()
        series = next((s for s in self.storage.match_series(m["id"]) if s["id"] == series_id), None)
        if not series or not series["meta"].get("review"):
            abort(404, "No review asked for this series")
        meta = dict(series["meta"])
        meta["review"] = {**meta["review"], "state": decision, "decided": datetime.now().isoformat(timespec="seconds")}
        self.storage.set_series_meta(series_id, meta)
        log.info("Match %s, lane %s: review of series %s %s", m["id"], series["lane_id"],
                 meta["match"]["series"], decision)
        return self.status(m["id"])

    def _match_series(self, lane_id: int, series_id: int, m: dict | None) -> dict:
        if not m:
            abort(409, "This lane is not in a running match")
        series = next((s for s in self.storage.match_series(m["id"])
                       if s["id"] == series_id and s["lane_id"] == lane_id), None)
        if not series or not series["meta"]["match"].get("series"):
            abort(404, "This series is not part of the match")
        return series

    def reviews(self, m: dict) -> list[dict]:
        """Every review asked in this match: open ones first, then by time."""
        out = []
        for s in self.storage.match_series(m["id"]):
            r = s["meta"].get("review")
            if r:
                out.append({"series_id": s["id"], "lane_id": s["lane_id"], "series": s["meta"]["match"]["series"],
                            "shooter": report.shooter_of(s).get("name"), **r})
        return sorted(out, key=lambda r: (r["state"] != "open", r["asked"]))

    # ---- results ----------------------------------------------------------------------------------
    def results(self, m: dict) -> list[dict]:
        """Per match lane: the shooter, per series the score (or the holes, on a card without a score) and the
        total; ranked on the total score, then the number of Xs. Lanes without a score come last, unranked."""
        rows = {lane_id: {"lane_id": lane_id, "shooter": None, "series": {}, "score": None, "x_count": 0,
                          "holes": 0, "photo": None} for lane_id in m["lanes"]}
        for s in self.storage.match_series(m["id"]):
            number = (s["meta"].get("match") or {}).get("series")
            row = rows.get(s["lane_id"])
            if row is None:
                continue
            row["photo"] = s["annotated_path"] or s["raw_path"]     # the newest photo of this lane (watch page)
            if not number:
                continue                                  # the clean cards
            name = report.shooter_of(s).get("name")
            if name:
                row["shooter"] = name
            score = s["meta"].get("score")
            x_count = s["meta"].get("x_count") or 0
            row["series"][number] = {"id": s["id"], "score": score, "x_count": x_count, "holes": len(s["holes"]),
                                     "review": (s["meta"].get("review") or {}).get("state"),
                                     # another number of holes than the shots agreed: worth a look
                                     "count_off": bool(m.get("shots")) and len(s["holes"]) != m["shots"]}
            if score is not None:
                row["score"] = (row["score"] or 0) + score
            row["x_count"] += x_count
            row["holes"] += len(s["holes"])
        for lane_id, numbers in m["missed"].items():
            for number in numbers:
                if int(lane_id) in rows:
                    rows[int(lane_id)]["series"].setdefault(number, {"missed": True})
        for row in rows.values():
            if not row["shooter"]:
                row["shooter"] = (self.rng.lane_shooter(self.storage.lane(row["lane_id"])) or {}).get("name")
            row["series"] = {str(k): v for k, v in sorted(row["series"].items())}
        ranked = sorted(rows.values(), key=lambda r: (r["score"] is None, -(r["score"] or 0), -r["x_count"], r["lane_id"]))
        rank, last = 0, None
        for i, row in enumerate(ranked):
            if row["score"] is None:
                row["rank"] = None
                continue
            if (row["score"], row["x_count"]) != last:
                rank, last = i + 1, (row["score"], row["x_count"])
            row["rank"] = rank
        return ranked

    # ---- helpers ----------------------------------------------------------------------------------
    def _running(self) -> dict:
        m = self.current()
        if not m:
            abort(409, "No match is running")
        return m

    def _new_cards(self, m: dict, tr: Translate) -> list[int]:
        self.working = "cards"
        try:
            return self._on_all_lanes(m, lambda lane: self.recorder.new_card(
                lane, None, tr, {"match": {"id": m["id"], "series": 0}}))
        finally:
            self.working = None

    def _on_all_lanes(self, m: dict, action: Callable) -> list[int]:
        """Do `action(lane)` on every match lane at the same time; returns the lanes where it failed."""
        failed: list[int] = []

        def run(lane_id: int) -> None:
            try:
                action(self.rng.lanes[lane_id])
            except HTTPException as e:
                log.warning("Match %s, lane %s: %s", m["id"], lane_id, e.description)
                failed.append(lane_id)
            except Exception:
                log.exception("Match %s, lane %s", m["id"], lane_id)
                failed.append(lane_id)

        threads = [threading.Thread(target=run, args=(lane_id,), daemon=True)
                   for lane_id in m["lanes"] if lane_id in self.rng.lanes]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return sorted(failed)
