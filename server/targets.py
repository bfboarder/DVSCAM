"""Card types (ring targets): ring sizes for the score.

The standard cards come from targets.json, which is part of the software. A club's own cards are made
on the /cards page and kept in data/my_targets.json (OwnTargets), so an update does not touch them.
A card type that does not pass the checks is left out, with a message in the log, so one typo does not
stop the server.
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

DEFAULT_FILE = Path(__file__).with_name("targets.json")


@dataclass(frozen=True)
class Target:
    id: str
    name: str
    rings: tuple[tuple[int, float], ...]   # (ring value, outer diameter mm), highest ring first
    black_diameter: float
    card: tuple[float, float]               # width, height in mm
    visuals: int = 1
    inner_ten: float | None = None
    x_rule: str = "touch"                   # touch: the hole touches the inner ten; inside: completely inside
    max_score: int | None = None
    outside_label: str | None = None
    distance_m: float | None = None
    priority: int | None = None
    ring_line: float | None = None          # thickness of the printed ring lines in mm (thickest)
    recognise: bool = True                  # take part in 'Recognise automatically'
    replaces: str | None = None             # an own card used instead of this standard card

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "card": list(self.card), "visuals": self.visuals,
                "black_diameter": self.black_diameter, "distance_m": self.distance_m,
                "rings": {str(v): d for v, d in self.rings}, "inner_ten": self.inner_ten,
                "max_score": self.max_score, "outside_label": self.outside_label}


def _target(raw: dict) -> Target:
    """One card type from the JSON; ValueError with the reason when something does not add up."""
    tid = raw.get("id")
    if not tid or not isinstance(tid, str):
        raise ValueError("no id")
    rings = sorted(((int(v), float(d)) for v, d in (raw.get("rings") or {}).items()), reverse=True)
    if not rings:
        raise ValueError("no rings")
    diameters = [d for _, d in rings]
    if any(d <= 0 for d in diameters) or any(b <= a for a, b in zip(diameters, diameters[1:])):
        raise ValueError("ring diameters must grow from the highest ring outwards")
    black = float(raw.get("black_diameter") or 0)
    if black <= 0 or black > diameters[-1] * 1.5:
        raise ValueError("black_diameter missing or does not fit the rings")
    card = raw.get("card") or []
    if len(card) != 2 or min(card) <= 0:
        raise ValueError("card must be [width, height] in mm")
    width, height = float(card[0]), float(card[1])
    visuals = int(raw.get("visuals") or 1)
    if visuals < 1:
        raise ValueError("visuals must be 1 or more")
    if visuals == 1 and diameters[-1] > math.hypot(width, height):
        raise ValueError("the rings are bigger than the card")
    inner = raw.get("inner_ten")
    x_rule = raw.get("x_rule") or "touch"
    if x_rule not in ("touch", "inside"):
        raise ValueError("x_rule must be touch or inside")
    return Target(
        id=tid, name=str(raw.get("name") or tid), rings=tuple(rings), black_diameter=black,
        card=(width, height), visuals=visuals,
        inner_ten=float(inner) if inner else None, x_rule=x_rule,
        max_score=int(raw["max_score"]) if raw.get("max_score") is not None else None,
        outside_label=raw.get("outside_label") or None,
        distance_m=float(raw["distance_m"]) if raw.get("distance_m") else None,
        priority=int(raw["priority"]) if raw.get("priority") is not None else None,
        ring_line=float(max(raw["ring_line"])) if raw.get("ring_line") else None,
        recognise=raw.get("recognise") is not False, replaces=raw.get("replaces") or None,
    )


def load(path: Path | str = DEFAULT_FILE) -> dict[str, Target]:
    """All good card types by id: priority 1 first, then 2, then the rest; within that, the order of the file."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.error("Card types not loaded from %s: %s", path, e)
        return {}
    found: list[Target] = []
    for raw in data.get("targets") or []:
        try:
            t = _target(raw)
        except (TypeError, ValueError) as e:
            log.error("Card type %r left out: %s", raw.get("id") if isinstance(raw, dict) else raw, e)
            continue
        if any(t.id == f.id for f in found):
            log.error("Card type %r appears twice: the second one is left out", t.id)
            continue
        found.append(t)
    found.sort(key=lambda t: t.priority if t.priority is not None else 99)
    return {t.id: t for t in found}


def score_hole(x_mm: float, y_mm: float, calibre_mm: float, bulls: list, target: Target) -> dict:
    """Score of one hole: the highest ring the edge of the hole touches.

    bulls: [[x_mm, y_mm, r_mm], ...] as measured on this card; the hole counts on the nearest one.
    The measured bull against the official black diameter corrects the scale (within 10%), so small
    errors in the card corners do not change the score.
    Returns {"score": int | None, "x": bool, "bull": index, "label": str}.
    """
    if not bulls:
        return {"score": None, "x": False, "bull": None, "label": ""}
    i, (bx, by, br) = min(enumerate(bulls), key=lambda b: math.hypot(b[1][0] - x_mm, b[1][1] - y_mm))
    factor = (target.black_diameter / 2) / br if br > 0 else 1.0
    factor = min(1.1, max(0.9, factor))
    centre = math.hypot(x_mm - bx, y_mm - by) * factor
    edge = centre - calibre_mm / 2 - 1e-6               # nearest point of the hole to the centre (on the line counts)
    score = 0
    for value, diameter in target.rings:
        if edge <= diameter / 2:
            score = value
            break
    if target.max_score is not None:
        score = min(score, target.max_score)
    x = False
    if target.inner_ten and score == target.rings[0][0]:
        reach = centre + calibre_mm / 2 - 1e-6 if target.x_rule == "inside" else edge
        x = reach <= target.inner_ten / 2
    if score == 0 and target.outside_label:
        return {"score": None, "x": False, "bull": i, "label": target.outside_label}
    return {"score": score, "x": x, "bull": i, "label": f"{score}x" if x else str(score)}


# ---- own cards (the /cards page) ---------------------------------------------------------------------
OUTSIDE = "outside insert"
MAX_OWN = 200
FILE_FORMAT = "dvscam-cards"


def problem(text: str, **values) -> tuple[str, dict]:
    """A message for the person who fills in the form; the page translates it (tools/check_i18n.py finds these)."""
    return text, values


class Invalid(ValueError):
    """A card that cannot be used. errors: form field -> problem(...)."""

    def __init__(self, errors: dict[str, tuple[str, dict]]):
        super().__init__("; ".join(f"{k}: {text.format(**values)}" for k, (text, values) in errors.items()))
        self.errors = errors


def _number(value) -> float | None:
    """A finite number, or None. A comma is fine as decimal sign."""
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _tidy(number: float) -> float | int:
    number = round(number, 2)
    return int(number) if number == int(number) else number


def normalise(raw) -> dict:
    """Check a card from the form or from a file. Returns only the known fields; raises Invalid with a
    message per field."""
    if not isinstance(raw, dict):
        raise Invalid({"name": problem("This is not a card")})
    errors: dict[str, tuple[str, dict]] = {}
    out: dict = {}

    def optional(key: str, low: float, high: float) -> float | None:
        value = raw.get(key)
        if value is None or value == "":
            return None
        number = _number(value)
        if number is None or not low <= number <= high:
            errors[key] = problem("Must be a number from {low} to {high}", low=_tidy(low), high=_tidy(high))
            return None
        return number

    name = " ".join("".join(c for c in str(raw.get("name") or "") if c.isprintable()).split())
    if not name:
        errors["name"] = problem("Fill in a name")
    elif len(name) > 60:
        errors["name"] = problem("At most {n} characters", n=60)
    out["name"] = name

    card = raw.get("card")
    size = [_number(v) for v in card] if isinstance(card, (list, tuple)) and len(card) == 2 else [None, None]
    if None in size or not all(50 <= v <= 1500 for v in size):
        errors["card"] = problem("Card size must be between 50 and 1500 mm")
        size = None
    else:
        out["card"] = [_tidy(v) for v in size]

    visuals = _number(raw.get("visuals", 1) if raw.get("visuals") not in (None, "") else 1)
    if visuals is None or visuals != int(visuals) or not 1 <= visuals <= 20:
        errors["visuals"] = problem("Must be a whole number from {low} to {high}", low=1, high=20)
        visuals = 1
    out["visuals"] = visuals = int(visuals)

    rings: dict[int, float] = {}
    given = raw.get("rings")
    for key, value in (given.items() if isinstance(given, dict) else ()):
        if value is None or value == "":
            continue
        ring, diameter = _number(key), _number(value)
        if ring is None or ring != int(ring) or not 1 <= ring <= 10:
            errors["rings"] = problem("Rings go from 1 to 10")
        elif diameter is None or not 0.1 <= diameter <= 2000:
            errors["rings"] = problem("Ring {n}: fill in a diameter in mm", n=int(ring))
        else:
            rings[int(ring)] = round(diameter, 2)
    order = sorted(rings.items(), reverse=True)
    if "rings" not in errors:
        if not order:
            errors["rings"] = problem("Fill in at least one ring")
        for (a, da), (b, db) in zip(order, order[1:]):
            if db <= da:
                errors["rings"] = problem("Ring {b} must be wider than ring {a}", a=a, b=b)
                break
    out["rings"] = {str(v): _tidy(d) for v, d in order}

    black = _number(raw.get("black_diameter"))
    if black is None or not 5 <= black <= 1500:
        errors["black_diameter"] = problem("Must be a number from {low} to {high}", low=5, high=1500)
        black = None
    else:
        out["black_diameter"] = _tidy(black)

    if black and size and black > min(size):
        errors["black_diameter"] = problem("The black is wider than the card")
    if black and order and "rings" not in errors and "black_diameter" not in errors and black > order[-1][1] * 1.5:
        errors["black_diameter"] = problem("The black is much wider than the outer ring: fill in diameters, not distances from the centre")
    if size and order and "rings" not in errors and order[-1][1] > (math.hypot(*size) if visuals == 1 else min(size)):
        errors["rings"] = problem("Ring {n} is bigger than the card", n=order[-1][0])

    inner = optional("inner_ten", 0.1, 1500)
    if inner is not None and order and inner > order[0][1]:
        errors["inner_ten"] = problem("The inner ten is wider than ring {n}", n=order[0][0])
    top = optional("max_score", 1, 10)
    if top is not None and top != int(top):
        errors["max_score"] = problem("Must be a whole number from {low} to {high}", low=1, high=10)
    distance = optional("distance_m", 1, 1500)
    line = raw.get("ring_line")
    if isinstance(line, (list, tuple)):                 # as in targets.json: [thinnest, thickest]
        numbers = [n for n in map(_number, line) if n is not None]
        raw = {**raw, "ring_line": max(numbers) if numbers else None}
    line = optional("ring_line", 0.05, 5)
    if errors:
        raise Invalid(errors)
    if inner is not None:
        out["inner_ten"] = _tidy(inner)
        if raw.get("x_rule") == "inside":
            out["x_rule"] = "inside"
    if top is not None:
        out["max_score"] = int(top)
    if distance is not None:
        out["distance_m"] = _tidy(distance)
    if line is not None:
        out["ring_line"] = [_tidy(line)]
    if raw.get("outside_label"):
        out["outside_label"] = OUTSIDE
    out["recognise"] = raw.get("recognise") is not False
    if isinstance(raw.get("replaces"), str) and raw["replaces"]:
        out["replaces"] = raw["replaces"]
    _target({"id": "check", **out})                      # the same checks as for the standard cards
    return out


def lookalike(card: Target, others) -> Target | None:
    """Another card the recognition cannot tell apart from this one: about the same black, the same number
    of bulls and the same rings around the black."""
    def around(t: Target) -> list[float]:
        return [d / t.black_diameter for _, d in t.rings if d > t.black_diameter * 1.03 and d <= min(t.card)]

    for t in others:
        if t.id == card.id or t.visuals != card.visuals or abs(t.black_diameter / card.black_diameter - 1) > 0.15:
            continue
        a, b = around(t), around(card)
        if card.visuals > 1 or (len(a) == len(b) and all(abs(x - y) <= 0.03 for x, y in zip(a, b))):
            return t
    return None


class OwnTargets:
    """The club's own cards, in one JSON file that only this program needs to touch."""

    def __init__(self, path: Path | str, standard: dict[str, Target]):
        self.path = Path(path)
        self.standard = standard
        self.lock = threading.Lock()
        self.cards: dict[str, dict] = {}                # id -> checked card
        self.left_out: list = []                        # cards in the file that do not pass: kept, not used
        self.messages: list[str] = []                   # what was wrong, for the page
        self.unreadable = False
        self._read()

    def _read(self) -> None:
        if not self.path.exists():
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            items = data["targets"]
            if not isinstance(items, list):
                raise ValueError("no list of cards")
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.error("Own cards not loaded from %s: %s", self.path, e)
            self.unreadable = True
            self.messages.append(f"{self.path.name}: {e}")
            return
        for raw in items:
            tid = raw.get("id") if isinstance(raw, dict) else None
            try:
                if not isinstance(tid, str) or not re.fullmatch(r"[a-z0-9_]{1,80}", tid):
                    raise ValueError("id must be small letters, digits and _")
                if tid in self.standard or tid in self.cards:
                    raise ValueError("this id is already used")
                self.cards[tid] = {"id": tid, **normalise(raw)}
            except ValueError as e:
                log.error("Own card %r left out: %s", tid, e)
                self.left_out.append(raw)
                self.messages.append(f"{tid}: {e}")

    def _write(self, cards: dict[str, dict]) -> None:
        """Write first to a new file, so a power cut never leaves half a file."""
        if self.unreadable:                             # do not write over a file someone may want to repair
            self.path.replace(self.path.with_name(f"{self.path.stem}.broken-{int(time.time())}.json"))
            self.unreadable = False
        text = json.dumps({"format": FILE_FORMAT, "unit": "mm", "targets": [*cards.values(), *self.left_out]},
                          ensure_ascii=False, indent=2)
        new = self.path.with_suffix(".tmp")
        with open(new, "w", encoding="utf-8") as f:
            f.write(text + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, self.path)
        self.cards = cards

    def types(self) -> dict[str, Target]:
        return {tid: _target(raw) for tid, raw in self.cards.items()}

    def _new_id(self, name: str, taken) -> str:
        plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
        base = "own_" + (re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:40] or "card")
        # an id that a left-out card has stays free for it
        used = {*self.standard, *taken, *(r.get("id") for r in self.left_out if isinstance(r, dict) and isinstance(r.get("id"), str))}
        tid, n = base, 2
        while tid in used:
            tid, n = f"{base}_{n}", n + 1
        return tid

    def _check(self, raw, tid: str | None, cards: dict[str, dict]) -> dict:
        card = normalise(raw)
        if card.get("replaces") and card["replaces"] not in self.standard:
            del card["replaces"]
        names = {c["name"].casefold() for i, c in cards.items() if i != tid} | {t.name.casefold() for t in self.standard.values()}
        if card["name"].casefold() in names:
            raise Invalid({"name": problem("There is already a card with this name")})
        return card

    def save(self, raw, tid: str | None = None) -> str:
        """Add a card, or change card `tid`. Returns its id."""
        with self.lock:
            if tid is not None and tid not in self.cards:
                raise KeyError(tid)
            if tid is None and len(self.cards) >= MAX_OWN:
                raise Invalid({"name": problem("At most {n} own cards", n=MAX_OWN)})
            card = self._check(raw, tid, self.cards)
            tid = tid or self._new_id(card["name"], self.cards)
            self._write({**self.cards, tid: {"id": tid, **card}})
            return tid

    def delete(self, tid: str) -> None:
        with self.lock:
            self._write({i: c for i, c in self.cards.items() if i != tid})

    def add_from_file(self, data) -> dict:
        """Cards from a file of another club: always added, never written over a card that is here.
        Returns {"added": [names], "same": [names], "wrong": [(name, problem)]}."""
        items = data.get("targets") if isinstance(data, dict) and "targets" in data else data
        items = [items] if isinstance(items, dict) and items.get("rings") else items
        if not isinstance(items, list) or not items:
            raise Invalid({"file": problem("There are no cards in this file")})
        result: dict = {"added": [], "same": [], "wrong": []}
        content = lambda c: {k: v for k, v in c.items() if k not in ("id", "replaces", "recognise")}
        sizes = lambda t: (t.rings, t.black_diameter, t.card, t.visuals)
        known = [sizes(t) for t in self.standard.values()]
        with self.lock:
            cards = dict(self.cards)
            for i, raw in enumerate(items[:MAX_OWN]):
                label = str(raw.get("name") or i + 1)[:60] if isinstance(raw, dict) else str(i + 1)
                try:
                    card = normalise(raw)
                    card.pop("replaces", None)          # that is for this club to decide
                    if any(content(card) == content(c) for c in cards.values()) or sizes(_target({"id": "check", **card})) in known:
                        result["same"].append(card["name"])
                        continue
                    if len(cards) >= MAX_OWN:
                        raise Invalid({"name": problem("At most {n} own cards", n=MAX_OWN)})
                    base, n = card["name"], 2
                    while True:
                        try:
                            card = self._check(card, None, cards)
                            break
                        except Invalid as e:
                            if n > MAX_OWN or set(e.errors) != {"name"}:
                                raise
                            card["name"] = f"{base[:54]} ({n})"
                            n += 1
                except Invalid as e:
                    result["wrong"].append((label, next(iter(e.errors.values()))))
                    continue
                tid = self._new_id(card["name"], cards)
                cards[tid] = {"id": tid, **card}
                result["added"].append(card["name"])
            if result["added"]:
                self._write(cards)
        return result
