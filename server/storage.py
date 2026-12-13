"""SQLite storage for lanes, cards and series. Images are stored as files in the data folder."""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS lanes (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    corners TEXT,             -- JSON: [[x,y] x4] in full camera frame pixels, TL TR BR BL
    exposure TEXT,            -- JSON: {"ae": -2} or {"exp": 300, "gain": 0}
    dark_exposure TEXT,       -- JSON or NULL: second, longer exposure for the black bull(s)
    card TEXT,                -- JSON: {"width_mm": 450, "height_mm": 420}
    hole_mm REAL,             -- calibre: diameter of a hole in mm
    px_per_mm REAL,           -- resolution of the straightened image (worked out from the corners)
    bulls TEXT,               -- JSON or NULL: [[x_mm, y_mm, r_mm], ...] measured on the clean card
    calibre TEXT,             -- name of the calibre the shooter chose (e.g. '.22 LR'), NULL = own size
    distance_m REAL           -- distance from the firing line to the card, for MOA/mrad; NULL = not set
);
CREATE TABLE IF NOT EXISTS cards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lane_id INTEGER NOT NULL REFERENCES lanes(id),
    started TEXT NOT NULL,
    shooter TEXT
);
CREATE TABLE IF NOT EXISTS series (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id INTEGER NOT NULL REFERENCES cards(id),
    number INTEGER NOT NULL,  -- 0 = reference photo of the clean card
    created TEXT NOT NULL,
    raw_path TEXT NOT NULL,
    rect_path TEXT,
    dark_path TEXT,
    annotated_path TEXT,
    holes TEXT NOT NULL DEFAULT '[]',  -- JSON list of holes that are new in this series
    meta TEXT                          -- JSON: timings, sizes, crop origin
);
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    started TEXT NOT NULL,
    ended TEXT,               -- NULL while the match runs
    lanes TEXT NOT NULL,      -- JSON: the lane ids that take part
    series INTEGER NOT NULL DEFAULT 0,   -- number of the last series that was started
    state TEXT NOT NULL,      -- 'between' (waiting for the next series), 'shooting', 'ended'
    missed TEXT,              -- JSON: {"lane": [series numbers without a photo]}
    planned_series INTEGER,   -- optional: how many series the match has
    shots INTEGER             -- optional: shots per series (a series with another number of holes gets a mark)
);
"""

MIGRATIONS = [
    ("lanes", "exposure", "TEXT"),
    ("lanes", "dark_exposure", "TEXT"),
    ("lanes", "card", "TEXT"),
    ("lanes", "hole_mm", "REAL"),
    ("lanes", "px_per_mm", "REAL"),
    ("lanes", "bulls", "TEXT"),
    ("lanes", "calibre", "TEXT"),
    ("lanes", "distance_m", "REAL"),
    ("lanes", "target_id", "TEXT"),
    ("lanes", "target_auto", "INTEGER"),
    ("lanes", "frame_scale", "REAL"),
    ("lanes", "rotate", "TEXT"),
    ("lanes", "camera_url", "TEXT"),
    ("lanes", "lens_scale", "REAL"),
    ("lanes", "shooter", "TEXT"),
    ("lanes", "position", "TEXT"),
    ("lanes", "supported", "INTEGER"),
    ("matches", "planned_series", "INTEGER"),
    ("matches", "shots", "INTEGER"),
    ("series", "dark_path", "TEXT"),
    ("series", "meta", "TEXT"),
]


class Storage:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        # One connection shared by all request threads: every use of it (reads too) goes through this lock,
        # or two lanes tapping Series done at the same moment get 'bad parameter or other API misuse'.
        self._lock = threading.RLock()
        db_path = self.data_dir / "dvscam.db"
        old_path = self.data_dir / "doelcamera.db"   # name before the project was renamed to DVSCAM
        if old_path.exists() and not db_path.exists():
            old_path.rename(db_path)
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        # WAL with synchronous=NORMAL: a commit no longer waits until the SD card has written everything
        # (that wait took up to 9 s on a Pi, with the lock held, so other lanes and the watch pages waited too).
        # After a power cut the database stays sound; at worst the last series is missing.
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        for table, column, kind in MIGRATIONS:  # databases from an older version
            cols = {r["name"] for r in self._db.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self._db.commit()

    # ---- lanes -------------------------------------------------------------
    def ensure_lane(self, lane_id: int, name: str, exposure: dict | None, dark_exposure: dict | None,
                    card: dict, hole_mm: float, px_per_mm: float) -> None:
        """Create the lane with defaults from config.yaml; settings changed on the page are kept."""
        with self._lock:
            self._db.execute(
                "INSERT INTO lanes (id, name, exposure, dark_exposure, card, hole_mm, px_per_mm) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET name = excluded.name",
                (lane_id, name, json.dumps(exposure), json.dumps(dark_exposure), json.dumps(card),
                 hole_mm, px_per_mm),
            )
            # lanes from an older database: fill in the new settings
            self._db.execute("UPDATE lanes SET card = ? WHERE id = ? AND card IS NULL", (json.dumps(card), lane_id))
            self._db.execute("UPDATE lanes SET hole_mm = ? WHERE id = ? AND hole_mm IS NULL", (hole_mm, lane_id))
            self._db.execute("UPDATE lanes SET px_per_mm = ? WHERE id = ? AND px_per_mm IS NULL", (px_per_mm, lane_id))
            self._db.commit()

    def lane(self, lane_id: int) -> dict:
        row = self._one("SELECT * FROM lanes WHERE id = ?", (lane_id,))
        d = dict(row)
        for key in ("corners", "exposure", "dark_exposure", "card", "bulls", "camera_url", "shooter"):
            d[key] = json.loads(d[key]) if d[key] else None
        return d

    def get_corners(self, lane_id: int) -> list | None:
        return self.lane(lane_id)["corners"]

    def set_corners(self, lane_id: int, corners: list) -> None:
        self._update(lane_id, corners=corners)

    def set_exposure(self, lane_id: int, exposure: dict, dark_exposure: dict | None) -> None:
        self._update(lane_id, exposure=exposure, dark_exposure=dark_exposure)

    def set_card_size(self, lane_id: int, card: dict) -> None:
        with self._lock:
            self._db.execute("UPDATE lanes SET card = ? WHERE id = ?", (json.dumps(card), lane_id))
            self._db.commit()

    def set_target(self, lane_id: int, target_id: str | None) -> None:
        """Card type (from targets.json) on this lane; None = a card of a free size, without a score."""
        with self._lock:
            self._db.execute("UPDATE lanes SET target_id = ? WHERE id = ?", (target_id, lane_id))
            self._db.commit()

    def set_frame_scale(self, lane_id: int, px_per_mm: float) -> None:
        """Pixels per mm where the card hangs, in the camera frame: from corners that belong to the card size.
        The camera does not move, so it also holds for the next card (card recognition)."""
        with self._lock:
            self._db.execute("UPDATE lanes SET frame_scale = ? WHERE id = ?", (px_per_mm, lane_id))
            self._db.commit()

    def set_target_auto(self, lane_id: int, auto: bool) -> None:
        """Recognise the card type at every New card (default) or keep the type the shooter chose."""
        with self._lock:
            self._db.execute("UPDATE lanes SET target_auto = ? WHERE id = ?", (1 if auto else 0, lane_id))
            self._db.commit()

    def set_calibre(self, lane_id: int, hole_mm: float, name: str | None) -> None:
        with self._lock:
            self._db.execute("UPDATE lanes SET hole_mm = ?, calibre = ? WHERE id = ?", (hole_mm, name, lane_id))
            self._db.commit()

    def set_shooter(self, lane_id: int, shooter: dict | None) -> None:
        """Who shoots on this lane (name, firearm, optic, ammunition, member), with the day it was set; None = nobody."""
        self._update(lane_id, shooter=shooter)

    def set_position(self, lane_id: int, position: str | None, supported: bool) -> None:
        """Shooting position on this lane (prone, sitting, ...) and whether the firearm rests on something
        (rest, bipod, sandbag); kept until changed, stored with every series."""
        with self._lock:
            self._db.execute("UPDATE lanes SET position = ?, supported = ? WHERE id = ?",
                             (position, 1 if supported else 0, lane_id))
            self._db.commit()

    def set_lens_scale(self, lane_id: int, scale: float | None) -> None:
        """frame_scale x the camera distance measured with a laser (m): turns a scale into a distance."""
        with self._lock:
            self._db.execute("UPDATE lanes SET lens_scale = ? WHERE id = ?", (scale, lane_id))
            self._db.commit()

    def set_distance(self, lane_id: int, distance_m: float | None) -> None:
        with self._lock:
            self._db.execute("UPDATE lanes SET distance_m = ? WHERE id = ?", (distance_m, lane_id))
            self._db.commit()

    def set_rotate(self, lane_id: int, rotate: str) -> None:
        """How the photos are turned (instead of 'rotate' in config.yaml). The corners and bulls belong to
        the old position, so they are cleared: 'Set up card' is needed again."""
        with self._lock:
            self._db.execute("UPDATE lanes SET rotate = ?, corners = NULL, bulls = NULL WHERE id = ?", (rotate, lane_id))
            self._db.commit()

    def set_camera_url(self, lane_id: int, url: str, config_url: str) -> None:
        """Address of the camera, found or given when it was flashed. config_url: the address in config.yaml at
        that moment; when somebody changes that later, config.yaml goes first again."""
        self._update(lane_id, camera_url={"url": url, "config": config_url})

    def set_bulls(self, lane_id: int, bulls: list | None) -> None:
        with self._lock:
            self._db.execute("UPDATE lanes SET bulls = ? WHERE id = ?",
                             (json.dumps(bulls) if bulls else None, lane_id))
            self._db.commit()

    def set_px_per_mm(self, lane_id: int, px_per_mm: float) -> None:
        with self._lock:
            self._db.execute("UPDATE lanes SET px_per_mm = ? WHERE id = ?", (px_per_mm, lane_id))
            self._db.commit()

    def _update(self, lane_id: int, **values) -> None:
        with self._lock:
            for key, value in values.items():
                self._db.execute(f"UPDATE lanes SET {key} = ? WHERE id = ?", (json.dumps(value), lane_id))
            self._db.commit()

    # ---- cards and series --------------------------------------------------
    def new_card(self, lane_id: int, shooter: str | None = None) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO cards (lane_id, started, shooter) VALUES (?, ?, ?)",
                (lane_id, _now(), shooter),
            )
            self._db.commit()
            return cur.lastrowid

    def current_card(self, lane_id: int) -> int | None:
        row = self._one(
            "SELECT id FROM cards WHERE lane_id = ? ORDER BY id DESC LIMIT 1", (lane_id,)
        )
        return row["id"] if row else None

    def add_series(self, card_id: int, number: int, raw_path: str, rect_path: str | None,
                   dark_path: str | None, annotated_path: str | None, holes: list[dict], meta: dict) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO series (card_id, number, created, raw_path, rect_path, dark_path, "
                "annotated_path, holes, meta) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (card_id, number, _now(), raw_path, rect_path, dark_path, annotated_path,
                 json.dumps(holes), json.dumps(meta)),
            )
            self._db.commit()
            return cur.lastrowid

    def set_series_meta(self, series_id: int, meta: dict) -> None:
        with self._lock:
            self._db.execute("UPDATE series SET meta = ? WHERE id = ?", (json.dumps(meta), series_id))
            self._db.commit()

    # ---- matches (#52) --------------------------------------------------------------------------------
    def new_match(self, name: str | None, lanes: list[int], planned_series: int | None = None,
                  shots: int | None = None) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO matches (name, started, lanes, series, state, missed, planned_series, "
                                   "shots) VALUES (?, ?, ?, 0, 'between', '{}', ?, ?)",
                                   (name, _now(), json.dumps(lanes), planned_series, shots))
            self._db.commit()
            return cur.lastrowid

    def match(self, match_id: int | None = None) -> dict | None:
        """One match, or (without an id) the newest one."""
        row = (self._one("SELECT * FROM matches WHERE id = ?", (match_id,)) if match_id
               else self._one("SELECT * FROM matches ORDER BY id DESC LIMIT 1"))
        if not row:
            return None
        d = dict(row)
        d["lanes"] = json.loads(d["lanes"])
        d["missed"] = json.loads(d["missed"] or "{}")
        return d

    def matches(self) -> list[dict]:
        return [dict(r) for r in self._all("SELECT id, name, started, ended FROM matches ORDER BY id DESC")]

    def update_match(self, match_id: int, **values) -> None:
        with self._lock:
            for key, value in values.items():
                if key in ("lanes", "missed"):
                    value = json.dumps(value)
                self._db.execute(f"UPDATE matches SET {key} = ? WHERE id = ?", (value, match_id))
            self._db.commit()

    def match_series(self, match_id: int) -> list[dict]:
        """The series of a match (meta.match.id), with their lane; the clean cards too (number 0)."""
        rows = self._all(
            "SELECT s.*, c.lane_id, c.started AS card_started, c.shooter AS card_shooter "
            "FROM series s JOIN cards c ON c.id = s.card_id "
            "WHERE json_extract(s.meta, '$.match.id') = ? ORDER BY c.lane_id, s.id", (match_id,))
        return [_series_dict(r) for r in rows]

    # ---- day report -------------------------------------------------------------------------------
    def report_days(self) -> list[str]:
        """The days (YYYY-MM-DD) with at least one series, newest first."""
        rows = self._all("SELECT DISTINCT substr(created, 1, 10) AS day FROM series WHERE number > 0 ORDER BY day DESC")
        return [r["day"] for r in rows]

    def series_on(self, day: str) -> list[dict]:
        """All series (not the clean cards) shot on this day, per lane, card and number; with the lane and
        the name stored with the card."""
        rows = self._all(
            "SELECT s.*, c.lane_id, c.started AS card_started, c.shooter AS card_shooter "
            "FROM series s JOIN cards c ON c.id = s.card_id "
            "WHERE s.number > 0 AND substr(s.created, 1, 10) = ? ORDER BY c.lane_id, c.id, s.number", (day,))
        return [_series_dict(r) for r in rows]

    def update_series_holes(self, series_id: int, holes: list[dict], meta: dict) -> None:
        with self._lock:
            self._db.execute("UPDATE series SET holes = ?, meta = ? WHERE id = ?",
                             (json.dumps(holes), json.dumps(meta), series_id))
            self._db.commit()

    def series_for_card(self, card_id: int) -> list[dict]:
        rows = self._all(
            "SELECT * FROM series WHERE card_id = ? ORDER BY number", (card_id,)
        )
        return [_series_dict(r) for r in rows]

    def last_series(self, card_id: int) -> dict | None:
        row = self._one(
            "SELECT * FROM series WHERE card_id = ? ORDER BY number DESC LIMIT 1", (card_id,)
        )
        return _series_dict(row) if row else None

    def old_cards(self, before: datetime) -> list[dict]:
        """Cards started before `before`, except the current (newest) card of each lane."""
        rows = self._all(
            "SELECT id, lane_id FROM cards WHERE started < ? "
            "AND id NOT IN (SELECT MAX(id) FROM cards GROUP BY lane_id)", (before.isoformat(timespec="seconds"),)
        )
        return [dict(r) for r in rows]

    def remove_old_cards(self, keep_days: int) -> int:
        """Delete the cards older than `keep_days` (0 = keep everything); returns how many."""
        if keep_days <= 0:
            return 0
        cards = self.old_cards(datetime.now() - timedelta(days=keep_days))
        for card in cards:
            self.delete_card(card["id"], card["lane_id"])
        return len(cards)

    def delete_card(self, card_id: int, lane_id: int) -> None:
        """Remove a card: its series, its row and its folder of photos."""
        with self._lock:
            self._db.execute("DELETE FROM series WHERE card_id = ?", (card_id,))
            self._db.execute("DELETE FROM cards WHERE id = ?", (card_id,))
            self._db.commit()
        shutil.rmtree(self.data_dir / ("lane%d" % lane_id) / ("card%d" % card_id), ignore_errors=True)

    def _one(self, sql: str, params=()) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(sql, params).fetchone()

    def _all(self, sql: str, params=()) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, params).fetchall()

    def path(self, *parts: str) -> Path:
        p = self.data_dir.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p


def _series_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["holes"] = json.loads(d["holes"])
    d["meta"] = json.loads(d["meta"]) if d.get("meta") else {}
    return d


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
