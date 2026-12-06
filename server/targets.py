"""Card types (ring targets) from targets.json: ring sizes for the score.

The list is read once at start. A card type that does not pass the checks is left out, with a
message in the log, so one typo does not stop the server.
"""
from __future__ import annotations

import json
import logging
import math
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
