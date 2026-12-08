"""Recognise the card type on a photo: at New card (recognise) and at Set up card (recognise_framed).

The camera does not move, so the lane's last 'Set up card' tells how many pixels one mm is where
the card hangs. With that:
  1. dark round shapes are found and measured in mm (the black bull, seen as an ellipse);
  2. the card types whose black has about that size and that many bulls are candidates;
  3. for one bull, the ring lines on the paper around it are compared with each candidate's rings:
     their distance to the centre divided by the radius of the black does not depend on the scale.
Woerden (black 195, rings 4-1 around it) and its loose insert (black 195, no rings around it) differ
only in step 3, and so do the 25 m precision card and its insert. An insert on its mother card looks like
the mother card, and scores the same.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .targets import Target


@dataclass
class Bull:
    cx: float
    cy: float
    a: float            # half axes of the ellipse in px (a along `angle`)
    b: float
    angle: float        # degrees
    diameter_mm: float


def _dark_ellipses(gray: np.ndarray) -> list[tuple]:
    """Dark, solid, roundish blobs: (cx, cy, ea, eb, angle, rank)."""
    sh, sw = gray.shape
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    otsu, _ = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    levels = [otsu * f for f in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)]
    light = blur[blur > otsu]
    if light.size > 0.05 * blur.size:                  # grey bull in front of a dark background
        otsu2, _ = cv2.threshold(light.reshape(1, -1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        levels += [otsu2 * 0.9, otsu2]
    found = []
    for level in levels:
        mask = (blur < level).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        for cnt in cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
            area = cv2.contourArea(cnt)
            if area < 150 or area > 0.4 * sh * sw or len(cnt) < 20:
                continue
            (cx, cy), (ea, eb), ang = cv2.fitEllipse(cnt)
            if min(ea, eb) / max(ea, eb) < 0.75:         # seen at an angle, a bull is still nearly round
                continue
            fill = area / (math.pi * ea * eb / 4)
            if not 0.85 < fill < 1.15:
                continue
            filled = np.zeros_like(mask)
            cv2.drawContours(filled, [cnt], -1, 255, -1)
            if cv2.mean(mask, filled)[0] < 0.85 * 255:
                continue
            rank = (1 - 4 * abs(1 - fill)) * (min(ea, eb) / max(ea, eb))
            found.append((cx, cy, ea, eb, ang, rank))
    # one per shape: the best of the overlapping candidates
    found.sort(key=lambda f: -f[5])
    keep: list[tuple] = []
    for f in found:
        if all(math.hypot(f[0] - k[0], f[1] - k[1]) > max(f[2], f[3], k[2], k[3]) / 2 for k in keep):
            keep.append(f)
    return keep


def _profile(gray: np.ndarray, cx, cy, a, b, angle, u: np.ndarray) -> np.ndarray:
    """Median brightness on ellipses of `u` times the bull's ellipse (NaN where outside the image)."""
    t = np.linspace(0, 2 * np.pi, 240, endpoint=False)
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    ex, ey = a * np.cos(t), b * np.sin(t)
    xs = cx + np.outer(u, ex * ca - ey * sa)
    ys = cy + np.outer(u, ex * sa + ey * ca)
    h, w = gray.shape
    inside = (xs >= 0) & (xs < w - 1) & (ys >= 0) & (ys < h - 1)
    vals = cv2.remap(gray.astype(np.float32), xs.astype(np.float32), ys.astype(np.float32), cv2.INTER_LINEAR)
    vals[~inside] = np.nan
    out = np.full(len(u), np.nan)
    enough = inside.mean(axis=1) > 0.5
    out[enough] = np.nanmedian(np.where(inside, vals, np.nan)[enough], axis=1)
    return out


def _edge_factor(gray: np.ndarray, e: tuple) -> float:
    """The threshold outline of a soft or grey bull is too small: the factor to its real (lightest-step) edge."""
    cx, cy, ea, eb, ang, _ = e
    u = np.arange(0.7, 1.35, 0.005)
    p = _profile(gray, cx, cy, ea / 2, eb / 2, ang, u)
    if np.isnan(p).any():
        return 1.0
    n = 10                                             # bands of 0.05 of the radius
    best, at = 0.0, 1.0
    for i in range(n, len(u) - n):
        if 0.8 <= u[i] <= 1.25:
            c = p[i:i + n].mean() - p[i - n:i].mean()
            if c > best:
                best, at = c, float(u[i])
    return at if best >= 15 else 1.0


def find_bulls(gray: np.ndarray, px_per_mm: float) -> list[Bull]:
    """Black bulls on the photo, measured in mm with the lane's scale."""
    bulls = []
    white = float(np.percentile(gray, 98))             # about the paper
    for e in _dark_ellipses(gray):
        f = _edge_factor(gray, e)
        cx, cy, ea, eb, ang, _ = e
        # a bull is printed on paper: light just around it (an insert card has only ~4% of white around)
        inner, around = _profile(gray, cx, cy, ea / 2 * f, eb / 2 * f, ang, np.array([0.5, 1.06]))
        if np.isnan(around) or around - inner < 40 or around < 0.55 * white:
            continue
        bulls.append(Bull(cx, cy, ea / 2 * f, eb / 2 * f, ang, math.sqrt(ea * eb) * f / px_per_mm))
    return bulls


def ring_dips(gray: np.ndarray, bull: Bull, u_max: float = 2.7) -> tuple[list[float], float]:
    """Thin dark lines on the paper around a bull, as multiples of the black's radius.

    Seen at an angle, the rings are not exactly concentric with the bull in the photo, so the lines are
    looked for per sector (12 around the bull) and a line counts when several sectors see it.
    Returns (positions, largest u that could be measured in most sectors)."""
    u = np.arange(1.0, u_max, 0.004)
    t_all = np.linspace(0, 2 * np.pi, 360, endpoint=False)
    ca, sa = math.cos(math.radians(bull.angle)), math.sin(math.radians(bull.angle))
    h, w = gray.shape
    img = cv2.GaussianBlur(gray, (3, 3), 0).astype(np.float32)
    found, reaches, sectors = [], [], 0
    for k in range(12):
        t = t_all[k * 30:(k + 1) * 30]
        ex, ey = bull.a * np.cos(t), bull.b * np.sin(t)
        xs = bull.cx + np.outer(u, ex * ca - ey * sa)
        ys = bull.cy + np.outer(u, ex * sa + ey * ca)
        inside = ((xs >= 0) & (xs < w - 1) & (ys >= 0) & (ys < h - 1)).all(axis=1)
        if inside.sum() < 30:
            continue
        sectors += 1
        vals = cv2.remap(img, xs.astype(np.float32), ys.astype(np.float32), cv2.INTER_LINEAR)
        p = np.median(vals, axis=1)
        n = int(inside.argmin()) if not inside.all() else len(u)
        reaches.append(float(u[n - 1]))
        p = p[:n]
        paper = np.percentile(p, 75)
        win = 8                                         # 0.032 of the radius each side
        for i in range(win, n - win):
            if u[i] < 1.03 or p[i] > min(p[i - win:i + win + 1]) + 1e-6:
                continue
            side = (p[i - win:i - win // 2].mean() + p[i + win // 2 + 1:i + win + 1].mean()) / 2
            # a line: darker than both sides, on light paper (not the dark background beyond the card)
            if side - p[i] >= 8 and side > 0.6 * paper:
                found.append(float(u[i]))
    if not sectors:
        return [], 1.0
    found.sort()
    dips, group = [], []
    for x in found + [99.0]:
        if group and x - group[-1] > 0.025:
            if len(group) >= max(3, 0.3 * sectors):
                dips.append(round(float(np.median(group)), 3))
            group = []
        group.append(x)
    return dips, float(np.median(reaches))


def _ring_score(target: Target, dips: list[float], reach: float, px_per_mm: float) -> float:
    """How well the lines around the bull fit this card type: 0..1. Ring lines thinner than ~0.8 px
    are often not seen, so they are not expected; but when most of them are seen, they count."""
    black = target.black_diameter
    rings = [d / black for _, d in target.rings if d > black * 1.03 and d / black <= reach - 0.02]
    near = lambda x, xs: any(abs(x - y) <= 0.03 for y in xs)
    stray = [d for d in dips if not near(d, rings)]
    visible = (target.ring_line or 0.3) * px_per_mm >= 0.8
    # rings wider than the card are only in its corners (an insert card): seeing them is fine, missing them too
    whole = [e for e in rings if e * black <= min(target.card)]
    seen = sum(near(e, dips) for e in whole)
    expect = whole if visible or (seen >= 3 and seen >= 0.6 * len(whole)) else []
    # several ring lines further out than this card reaches: a bigger card (the mother card of an insert)
    beyond = [d for d in stray if d * black > math.hypot(*target.card)]
    if not expect:                                      # no rings around the black (or out of view)
        return max(0.0, 1.0 - 0.3 * len([d for d in stray if d < 1.6]) - (0.3 * len(beyond) if len(beyond) > 1 else 0))
    hit = sum(near(e, dips) for e in expect) / len(expect)
    return max(0.0, hit - 0.15 * len(stray))


@dataclass
class Match:
    target: Target
    score: float
    bulls: list[Bull]


def _score_type(gray: np.ndarray, t: Target, bulls: list[Bull], px_per_mm: float) -> Match | None:
    """How well the bulls (measured with px_per_mm) fit card type t, or None when they do not."""
    # several bulls: their number says a lot, so the size may be off more (a camera moved a little)
    tolerance = 0.25 if t.visuals > 1 else 0.15
    same = [b for b in bulls if abs(b.diameter_mm / t.black_diameter - 1) <= tolerance]
    if not same:
        return None
    if t.visuals > 1:
        if not t.visuals - 1 <= len(same) <= t.visuals:
            return None
        sizes = [b.diameter_mm for b in same]
        if max(sizes) / min(sizes) > 1.2:
            return None                             # not equal bulls
        size = abs(float(np.mean(sizes)) / t.black_diameter - 1)
        fit = 1 - max(0.0, size - 0.05) / 0.25
        return Match(t, fit * (1.0 if len(same) == t.visuals else 0.8), same)
    # one bull: the biggest of the right size, then its rings
    b = max(same, key=lambda b: b.diameter_mm)
    if any(abs(o.diameter_mm / b.diameter_mm - 1) < 0.15 for o in bulls if o is not b):
        return None                                 # several equal bulls: a card with more visuals
    size = abs(b.diameter_mm / t.black_diameter - 1)
    dips, reach = ring_dips(gray, b)
    return Match(t, 0.3 * (1 - size / 0.15) + 0.7 * _ring_score(t, dips, reach, px_per_mm), [b])


def _decide(matches: list[Match]) -> tuple[Match | None, list[Match]]:
    """The best match, or None when it is not clearly the best (or not good enough)."""
    matches.sort(key=lambda m: -m.score)
    if not matches or matches[0].score < 0.6:
        return None, matches
    if len(matches) > 1 and matches[0].score - matches[1].score < 0.15:
        return None, matches
    return matches[0], matches


def recognise(gray: np.ndarray, px_per_mm: float, types: dict[str, Target],
              near=None) -> tuple[Match | None, list[Match]]:
    """Best card type for this photo, or None when not sure. Also returns all candidates, best first.
    near: the corners of the card set up last on this lane: cards hang at the same place, so only bulls
    inside that area (made 1.6 times as big, for a bigger card) count."""
    bulls = find_bulls(gray, px_per_mm)
    if near is not None:
        quad = np.float32(near)
        centre = quad.mean(axis=0)
        area = (centre + (quad - centre) * 1.6).reshape(-1, 1, 2)
        bulls = [b for b in bulls if cv2.pointPolygonTest(area, (float(b.cx), float(b.cy)), False) >= 0]
    matches = [m for m in (_score_type(gray, t, bulls, px_per_mm) for t in types.values()) if m]
    return _decide(matches)


def recognise_framed(gray: np.ndarray, corners, types: dict[str, Target],
                     stored_px_per_mm: float | None = None) -> tuple[Match | None, list[Match]]:
    """Card type at 'Set up card': the corners are the card's edges, so each type gives its own scale
    ("if this is that card, one mm is so many pixels"), and its bull and rings must fit with that scale.
    Unlike recognise() this does not need the scale of an earlier set-up, which is wrong when the card
    type set on the lane was not the card that hung there.
    Some cards are nearly the same drawing at another size (10 m air pistol and 25 m precision pistol,
    the Woerden insert and 25 m rapid fire). stored_px_per_mm, the scale of the last set-up, tells those
    apart: it may be off by the card set on the lane, but not by a factor 2.5 like they are."""
    quad = np.float32(corners)
    area = float(cv2.contourArea(quad))
    if area <= 0:
        return None, []
    side = lambda i, j: float(np.hypot(*(quad[i] - quad[j])))
    aspect = (side(0, 1) + side(3, 2)) / (side(0, 3) + side(1, 2))
    outline = quad.reshape(-1, 1, 2)
    raw = [b for b in find_bulls(gray, 1.0)                       # diameter_mm is in px here
           if cv2.pointPolygonTest(outline, (float(b.cx), float(b.cy)), False) >= 0]
    matches = []
    for t in types.values():
        w, h = t.card
        if abs(aspect / (w / h) - 1) > 0.2:                       # another shape (the camera looks at an angle)
            continue
        px = math.sqrt(area / (w * h))
        bulls = [Bull(b.cx, b.cy, b.a, b.b, b.angle, b.diameter_mm / px) for b in raw]
        m = _score_type(gray, t, bulls, px)
        if m and stored_px_per_mm:
            off = abs(math.log(px / stored_px_per_mm))
            m.score -= 0.5 * max(0.0, off - math.log(1.4))       # more than 1.4 times off: less likely
        if m:
            matches.append(m)
    return _decide(matches)


def better_types(gray: np.ndarray, corners, chosen: Target, types: dict[str, Target]) -> list[Target]:
    """Is another card chosen than the one that hangs there? The types that clearly fit better than the chosen
    one, best first (several when they look alike); empty when the chosen one is fine or nothing fits well.
    The stored scale is not used: it was made with the size of the chosen card."""
    _, matches = recognise_framed(gray, corners, {**types, chosen.id: chosen})
    top = [m for m in matches if m.score >= 0.6 and matches[0].score - m.score < 0.15]
    if any(m.target.id == chosen.id for m in top):
        return []
    return [m.target for m in top]
