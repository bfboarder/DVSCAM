"""Image processing: straighten the card and find new bullet holes.

All positions returned by this module are in millimetres on the card,
measured from the top-left corner of the card.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict

import cv2
import numpy as np


@dataclass
class CardSpec:
    width_mm: float = 450.0
    height_mm: float = 420.0
    px_per_mm: float = 2.0  # resolution of the straightened image

    @property
    def size_px(self) -> tuple[int, int]:
        return int(self.width_mm * self.px_per_mm), int(self.height_mm * self.px_per_mm)


@dataclass
class Hole:
    x_mm: float
    y_mm: float
    r_mm: float
    score: int | None = None
    manual: bool = False        # added by hand on the lane page (Edit holes)
    x: bool = False             # inner ten
    label: str = ""             # shown at the hole on the photo: the score ("9", "10x"), else the hole's number

    def to_dict(self) -> dict:
        return asdict(self)


def decode_jpeg(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Could not read the image")
    return img


def to_gray(img: np.ndarray) -> np.ndarray:
    return img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def _card_matrix(corners, card: CardSpec, origin=(0, 0)) -> np.ndarray:
    if len(corners) != 4:
        raise ValueError("Exactly 4 corners are needed")
    w, h = card.size_px
    src = np.float32(corners) - np.float32(origin)
    dst = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    return cv2.getPerspectiveTransform(src, dst)


def rectify(img: np.ndarray, corners: list[list[float]], card: CardSpec, origin=(0, 0)) -> np.ndarray:
    """Warp the card to a straight, top-down image.

    corners: four [x, y] points in the full camera frame, in the order
    top-left, top-right, bottom-right, bottom-left of the card.
    origin:  (x, y) of the top-left pixel of `img` in the full frame (when img is a crop).
    """
    w, h = card.size_px
    return cv2.warpPerspective(img, _card_matrix(corners, card, origin), (w, h), flags=cv2.INTER_CUBIC)


def _clamp_box(points: np.ndarray, frame_size, margin: int):
    fw, fh = frame_size
    x0 = max(0, int(points[:, 0].min()) - margin)
    y0 = max(0, int(points[:, 1].min()) - margin)
    x1 = min(fw, int(np.ceil(points[:, 0].max())) + margin)
    y1 = min(fh, int(np.ceil(points[:, 1].max())) + margin)
    return x0, y0, x1 - x0, y1 - y0


def suggest_px_per_mm(corners, width_mm: float, height_mm: float) -> float:
    """Resolution of the straightened image: about as sharp as the camera sees the card.

    Taken from the shortest edges (the far side of the card, seen at an angle), rounded to 0.5
    and kept between 1.5 and 5 px/mm.
    """
    c = np.float32(corners)
    edge = lambda i, j: float(np.hypot(*(c[i] - c[j])))
    across = min(edge(0, 1), edge(3, 2)) / width_mm
    down = min(edge(0, 3), edge(1, 2)) / height_mm
    value = round(min(across, down) * 2) / 2
    return float(min(5.0, max(1.5, value)))


def card_region(corners, frame_size, margin: int = 40):
    """Bounding box (x, y, w, h) around the card in the camera frame: only this part is sent."""
    return _clamp_box(np.float32(corners), frame_size, margin)


def bull_region(corners, card: CardSpec, bull_mm, frame_size, margin: int = 30):
    """Bounding box in the camera frame around one black bull (x_mm, y_mm, r_mm on the card)."""
    x, y, r = bull_mm
    k = card.px_per_mm
    square = np.float32([[[x - r, y - r]], [[x + r, y - r]], [[x + r, y + r]], [[x - r, y + r]]]) * k
    inverse = np.linalg.inv(_card_matrix(corners, card))
    points = cv2.perspectiveTransform(square, inverse).reshape(-1, 2)
    return _clamp_box(points, frame_size, margin)


def bull_mask(card: CardSpec, bulls, margin_mm: float = 1.5) -> np.ndarray:
    """255 inside the black bulls (plus a small margin for the edge), 0 elsewhere (straightened card)."""
    w, h = card.size_px
    mask = np.zeros((h, w), np.uint8)
    for x, y, r in bulls or []:
        cv2.circle(mask, (int(x * card.px_per_mm), int(y * card.px_per_mm)), int((r + margin_mm) * card.px_per_mm), 255, -1)
    return mask


def _align(reference: np.ndarray, moving: np.ndarray) -> np.ndarray:
    """Align `moving` to `reference`: small shift, rotation and scale (card hung slightly differently).

    Uses ECC (OpenCV) with an affine model on a reduced image; falls back to a shift-only
    phase correlation when ECC does not converge.
    """
    a = to_gray(reference)
    b = to_gray(moving)
    h, w = a.shape
    k = 0.5 if max(h, w) > 600 else 1.0
    a_s = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_AREA).astype(np.float32)
    b_s = cv2.resize(b, None, fx=k, fy=k, interpolation=cv2.INTER_AREA).astype(np.float32)
    a_s = cv2.GaussianBlur(a_s, (0, 0), 2)
    b_s = cv2.GaussianBlur(b_s, (0, 0), 2)
    warp = np.eye(2, 3, dtype=np.float32)
    try:
        criteria = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5)
        _, warp = cv2.findTransformECC(a_s, b_s, warp, cv2.MOTION_AFFINE, criteria, None, 5)
        warp[:, 2] /= k
        if np.abs(warp[:, 2]).max() > 60:  # implausible: something else moved
            raise cv2.error("te grote verschuiving")
        return cv2.warpAffine(moving, warp, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP,
                              borderMode=cv2.BORDER_REPLICATE)
    except cv2.error:
        window = cv2.createHanningWindow((w, h), cv2.CV_32F)
        (dx, dy), response = cv2.phaseCorrelate(np.float32(a), np.float32(b), window)
        if response < 0.1 or abs(dx) > 40 or abs(dy) > 40:
            return moving
        matrix = np.float32([[1, 0, -dx], [0, 1, -dy]])
        return cv2.warpAffine(moving, matrix, (w, h), borderMode=cv2.BORDER_REPLICATE)


def _match_brightness(reference: np.ndarray, moving: np.ndarray) -> np.ndarray:
    """Give `moving` the same overall brightness and contrast as `reference` (exposure differences)."""
    r = reference.astype(np.float32)
    m = moving.astype(np.float32)
    lo_r, hi_r = np.percentile(r, (5, 95))
    lo_m, hi_m = np.percentile(m, (5, 95))
    if hi_m - lo_m < 1:
        return moving
    out = (m - lo_m) * (hi_r - lo_r) / (hi_m - lo_m) + lo_r
    return np.clip(out, 0, 255).astype(np.uint8)


def _odd_hole(contour: np.ndarray, area: float, hole_px: float) -> bool:
    """Is a spot that is not round still a hole? A hole through a printed number or ring line leaves a
    horseshoe (the print was already light there); a bullet that hit sideways leaves a long hole.
    Both are about as wide as a hole, not much longer than a bullet, and mostly filled."""
    short, long = sorted(cv2.minAreaRect(contour)[1])
    hull = cv2.contourArea(cv2.convexHull(contour))
    return short >= 0.6 * hole_px and long <= 4.5 * hole_px and hull > 0 and area / hull >= 0.65


def find_new_holes(
    before: np.ndarray,
    after: np.ndarray,
    card: CardSpec,
    hole_mm: float = 4.5,
    threshold: int = 28,
    region_mask: np.ndarray | None = None,
    border_mm: float = 6.0,
    debug: dict | None = None,
) -> tuple[list[Hole], np.ndarray]:
    """Compare two straightened images and return the holes that are new in `after`.

    - a new hole makes a light area darker and a dark area (the black bull) lighter;
      changes in the other direction are ignored
    - the threshold adapts to the noise in the images (`threshold` is the minimum)
    - only roundish spots of about the hole size count
    region_mask: only look where the mask is non-zero (e.g. only inside or outside the bull).
    Returns the holes and the binary difference mask (useful for debugging).
    """
    g1 = to_gray(before)
    g2 = _match_brightness(g1, _align(g1, to_gray(after)))
    g1b = cv2.GaussianBlur(g1, (0, 0), 1.2).astype(np.int16)
    g2b = cv2.GaussianBlur(g2, (0, 0), 1.2).astype(np.int16)

    # light or dark surroundings, from the image before (heavily blurred)
    # where "dark" starts depends on the light: split the image itself into light and dark (Otsu)
    surroundings = cv2.GaussianBlur(g1, (0, 0), 12)
    split, _ = cv2.threshold(surroundings, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    dark_area = surroundings < split
    # On the light paper the difference is shift-tolerant: each pixel is compared with the
    # darkest pixel within about 1 mm in the image before. An existing hole or printed mark that
    # moved a few pixels (card bent or pulled slightly) then gives no difference; a new hole on
    # clean paper does. In the bull the comparison stays strict, otherwise holes on its thin
    # light ring lines would be lost.
    tol = max(1, int(round(1.0 * card.px_per_mm)))
    kernel_tol = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * tol + 1, 2 * tol + 1))
    g1_min = cv2.erode(g1b, kernel_tol)
    g1_max = cv2.dilate(g1b, kernel_tol)
    darker = np.clip(np.where(dark_area, g1b, g1_min) - g2b, 0, 255)    # new hole in a light area
    lighter = np.clip(g2b - np.where(dark_area, g1b, g1_max), 0, 255)   # new hole in the black bull
    diff = np.where(dark_area, lighter, darker).astype(np.uint8)

    # adaptive threshold: well above the noise level of this pair of photos
    noise = float(np.median(np.abs(g1b - g2b))) * 1.4826 + 0.5
    level = max(threshold, int(6 * noise))
    # In the black bull a hole only differs a little from the print (a dark background behind the
    # card: 9-20 grey levels on a real card), so there the threshold follows the noise, with a quarter
    # of the minimum as a floor. Single noisy pixels do not count: a spot must still be round and about
    # the size of a hole.
    level_bull = max(threshold // 4, int(4 * noise))
    # spots are found on the change in either direction, but a spot only counts when most of
    # it changed in the right direction (below). This keeps holes that cut a printed ring line
    # (partly lighter, partly darker) and drops spots that only changed the wrong way.
    # In the black bull a hole can look lighter (paper edge) OR darker (dark background behind the
    # card): there both directions count.
    absdiff = np.maximum(darker, lighter)
    # The low threshold only well inside the black: its edge to the paper moves a little between photos.
    rim = max(1, int(round(1.5 * card.px_per_mm)))
    core = cv2.erode(dark_area.astype(np.uint8),
                     cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rim + 1, 2 * rim + 1))) > 0
    # There only the middle of a hole passes that threshold, so a spot grows from those pixels to its
    # neighbours above half of it: then it gets about the size of the hole.
    seeds = core & (absdiff > level_bull)
    low = (core & (absdiff > max(level_bull // 2, int(4 * noise)))).astype(np.uint8)
    n, labels = cv2.connectedComponents(low)
    grown = np.isin(labels, np.unique(labels[seeds & (low > 0)])) & (labels > 0) if n > 1 else seeds
    rim_way = absdiff > level * 1.2                     # the edge of the black: the strict threshold
    right_way = np.where(core, grown, np.where(dark_area, rim_way, diff > level))
    either = np.where(core, grown, absdiff > level)
    mask = ((right_way | either) * 255).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)

    # ignore a border around the card (edges move, background changes)
    b = int(border_mm * card.px_per_mm)
    if b > 0:
        mask[:b, :] = 0
        mask[-b:, :] = 0
        mask[:, :b] = 0
        mask[:, -b:] = 0
    if region_mask is not None:
        mask = cv2.bitwise_and(mask, region_mask)

    r_px = hole_mm / 2 * card.px_per_mm
    expected = np.pi * r_px ** 2
    min_area = 0.25 * expected
    max_area = 5.0 * expected       # touching holes count as one spot; a bullet that hit sideways is long

    holes: list[Hole] = []
    rejected = 0
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in contours:
        area = cv2.contourArea(contour)
        (cx, cy), r = cv2.minEnclosingCircle(contour)
        # in the black only the middle of a hole shows the dark background: the spot is smaller there
        smallest = 0.2 * expected if core[min(int(cy), core.shape[0] - 1), min(int(cx), core.shape[1] - 1)] else min_area
        if not (smallest <= area <= max_area):
            rejected += 1
            continue
        perimeter = cv2.arcLength(contour, True)
        circularity = 4 * np.pi * area / (perimeter * perimeter) if perimeter else 0
        x, y, w, h = cv2.boundingRect(contour)
        aspect = max(w, h) / max(1, min(w, h))
        # Everything that went through the card counts, also when the spot is not round; only lines along
        # rings and edges must go. They are thin, or bent around a lot of unchanged paper.
        if (circularity < 0.45 or aspect > 2.5) and not _odd_hole(contour, area, 2 * r_px):
            rejected += 1
            continue
        spot = np.zeros(mask.shape, np.uint8)
        cv2.drawContours(spot, [contour], -1, 255, -1)
        inside = spot > 0
        if right_way[inside].mean() < 0.5:     # mostly changed the wrong way: not a new hole
            rejected += 1
            continue
        (cx, cy), r = cv2.minEnclosingCircle(contour)
        holes.append(Hole(
            x_mm=round(cx / card.px_per_mm, 1),
            y_mm=round(cy / card.px_per_mm, 1),
            r_mm=round(max(r / card.px_per_mm, hole_mm / 2), 1),
        ))
    if debug is not None:
        debug.update(noise=round(noise, 1), threshold=level, rejected=rejected)
    holes.sort(key=lambda h: (h.y_mm, h.x_mm))
    return holes, mask


def score_hole(hole: Hole, center_mm: tuple[float, float], ring_radii_mm: list[float]) -> int:
    """Score a hole on a ring target (phase 3).

    ring_radii_mm: outer radius of ring 10, 9, 8, ... in mm (from the card's spec).
    The edge of the hole counts ("inschieter"), so we use distance minus hole radius.
    """
    dx = hole.x_mm - center_mm[0]
    dy = hole.y_mm - center_mm[1]
    distance = max(0.0, float(np.hypot(dx, dy)) - hole.r_mm)
    for i, radius in enumerate(ring_radii_mm):
        if distance <= radius:
            return 10 - i
    return 0


def group_size(holes: list[Hole]) -> tuple[float, int, int] | None:
    """Group size of a series: the largest centre-to-centre distance between two holes (extreme spread).

    Returns (size_mm, i, j) with i and j the two outermost holes, or None for fewer than 2 holes.
    """
    best = None
    for i in range(len(holes)):
        for j in range(i + 1, len(holes)):
            d = math.hypot(holes[i].x_mm - holes[j].x_mm, holes[i].y_mm - holes[j].y_mm)
            if best is None or d > best[0]:
                best = (d, i, j)
    return best


def group_offset(holes: list[Hole], bulls: list | None) -> tuple[float, float] | None:
    """Centre of the group compared with the centre of the nearest bull (the aiming point), in mm.

    Returns (right, up): positive = the group is right of / above the bull. None without holes or bull.
    """
    if not holes or not bulls:
        return None
    cx = sum(h.x_mm for h in holes) / len(holes)
    cy = sum(h.y_mm for h in holes) / len(holes)
    bx, by, _ = min(bulls, key=lambda b: math.hypot(b[0] - cx, b[1] - cy))
    return cx - bx, by - cy        # y on the card runs down: above the bull = smaller y


def annotate(img: np.ndarray, new: list[Hole], old: list[Hole], card: CardSpec,
             group: tuple[float, int, int] | None = None) -> np.ndarray:
    """Draw old holes as see-through blue dots and new holes as orange rings on a colour copy of the straightened image.
    With `group`: a thin line between the two outermost new holes."""
    out = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img.copy()
    k = card.px_per_mm
    # sizes grow with the image: a phone shows the whole card ~350 px wide, so the marks
    # must still be readable after scaling down 3-4 times
    s = max(1.0, out.shape[1] / 800)
    orange, blue, dark = (40, 140, 255), (255, 130, 20), (20, 20, 20)
    # rings just around the hole (calibre + ~0.5 mm), thin, so the hole and its place in the rings stay visible;
    # the lines follow the card's resolution, not the image width
    line = max(1, int(round(0.3 * k)))                 # orange line, ~0.3 mm
    edge = line + 2                                    # with a dark edge: visible on white and black

    def ring_radius(h: Hole, width: int) -> int:
        return int(round(h.r_mm * k + max(1.5, 0.5 * k) + width / 2))

    if old:                                            # like a see-through patch over the hole
        dots = out.copy()
        for h in old:
            cv2.circle(dots, (int(h.x_mm * k), int(h.y_mm * k)), ring_radius(h, edge), blue, -1, cv2.LINE_AA)
        out = cv2.addWeighted(dots, 0.5, out, 0.5, 0)
        for h in old:
            cv2.circle(out, (int(h.x_mm * k), int(h.y_mm * k)), ring_radius(h, edge), blue, line, cv2.LINE_AA)
    font, size, thick = cv2.FONT_HERSHEY_SIMPLEX, 1.1 * s, max(2, int(2.2 * s))
    if group:
        a, b = new[group[1]], new[group[2]]
        p, q = np.float32([a.x_mm * k, a.y_mm * k]), np.float32([b.x_mm * k, b.y_mm * k])
        d = float(np.hypot(*(q - p)))
        if d > ring_radius(a, edge) + ring_radius(b, edge):
            u = (q - p) / d                            # from ring to ring: the line does not cover the holes
            p2 = tuple(int(v) for v in p + u * ring_radius(a, edge))
            q2 = tuple(int(v) for v in q - u * ring_radius(b, edge))
            cv2.line(out, p2, q2, dark, line + 2, cv2.LINE_AA)
            cv2.line(out, p2, q2, orange, line, cv2.LINE_AA)
    for i, h in enumerate(new, start=1):
        centre = (int(h.x_mm * k), int(h.y_mm * k))
        radius = ring_radius(h, edge)
        cv2.circle(out, centre, radius, dark, edge, cv2.LINE_AA)
        cv2.circle(out, centre, radius, orange, line, cv2.LINE_AA)
        at = (centre[0] + radius + int(2 * s), centre[1] - radius)
        text = h.label or str(i)
        cv2.putText(out, text, at, font, size, dark, thick + max(2, int(2 * s)), cv2.LINE_AA)
        cv2.putText(out, text, at, font, size, orange, thick, cv2.LINE_AA)
    return out


def encode_jpeg(img: np.ndarray, quality: int = 88) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError("JPEG encoding failed")
    return buf.tobytes()


def sharpness(img: np.ndarray) -> float:
    """Focus measure for the focusing page: higher = sharper.

    Mean squared gradient (Tenengrad) after a light blur, so sensor noise counts less,
    divided by the brightness, so a change in exposure barely moves the number.
    Only meaningful to compare frames of the same scene and region.
    """
    g = to_gray(img).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), 1.0)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    energy = gx * gx + gy * gy
    # the strongest 10% of the edges: blank paper should not dilute the score
    top = np.percentile(energy, 90)
    strong = energy[energy >= top]
    mean = max(float(g.mean()), 1.0)
    return float(np.sqrt(strong.mean()) / mean * 100.0) if strong.size else 0.0


# ---- automatic card detection ---------------------------------------------------

def _order_corners(pts: np.ndarray) -> np.ndarray:
    """Top-left, top-right, bottom-right, bottom-left."""
    pts = np.float32(pts).reshape(4, 2)
    c = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - c[1], pts[:, 0] - c[0])
    pts = pts[np.argsort(ang)]                      # clockwise in image coordinates, starting top-left-ish
    start = int(np.argmin(pts.sum(axis=1)))         # top-left has the smallest x + y
    return np.roll(pts, -start, axis=0)


def _quad_from_contour(cnt: np.ndarray) -> np.ndarray | None:
    hull = cv2.convexHull(cnt)
    peri = cv2.arcLength(hull, True)
    for f in (0.01, 0.02, 0.03, 0.05, 0.08):
        approx = cv2.approxPolyDP(hull, f * peri, True)
        if len(approx) == 4:
            return approx.reshape(4, 2).astype(np.float32)
        if len(approx) < 4:
            break
    return None


def _refine_edges(cnt: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """Fit a straight line through the middle part of each card edge and intersect them.

    Rounded, torn or curled corners then do not pull the corner inwards.
    """
    pts = cnt.reshape(-1, 2).astype(np.float32)
    lines = []
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        d = b - a
        length = float(np.hypot(*d))
        if length < 10:
            return quad
        n = np.float32([-d[1], d[0]]) / length
        t = ((pts - a) @ d) / (length * length)                   # position along the edge, 0..1
        dist = np.abs((pts - a) @ n)
        sel = pts[(t > 0.15) & (t < 0.85) & (dist < max(4.0, 0.03 * length))]
        if len(sel) < 10:
            return quad
        vx, vy, x0, y0 = cv2.fitLine(sel, cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.float32([x0, y0]), np.float32([vx, vy])))
    out = []
    for i in range(4):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]               # edge before and after corner i
        m = np.float32([[d1[0], -d2[0]], [d1[1], -d2[1]]])
        if abs(np.linalg.det(m)) < 1e-6:
            return quad
        s = np.linalg.solve(m, p2 - p1)[0]
        out.append(p1 + s * d1)
    out = np.float32(out)
    # sanity: the refined corners may not run off far from the rough ones
    if np.max(np.hypot(*(out - quad).T)) > 0.1 * np.sqrt(cv2.contourArea(quad)):
        return quad
    return out


def find_card_corners(img: np.ndarray, width_mm: float, height_mm: float) -> dict | None:
    """Find the light card on a darker background.

    Returns {"corners": [[x, y] x4] (TL, TR, BR, BL, in img pixels), "score": 0..1} or None.
    The card must be lighter than what is around it and show all four corners.
    """
    gray = to_gray(img)
    h, w = gray.shape
    k = 800.0 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(gray, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else gray.copy()
    small = cv2.GaussianBlur(small, (5, 5), 0)
    sh, sw = small.shape
    area_img = float(sh * sw)
    want = width_mm / height_mm

    otsu, _ = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    levels = sorted({int(otsu), int(otsu * 0.85), int(otsu * 1.15),
                     int(np.percentile(small, 60)), int(np.percentile(small, 75))})
    close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))

    def candidates():
        for level in levels:
            base = (small > level).astype(np.uint8) * 255
            base = cv2.morphologyEx(base, cv2.MORPH_CLOSE, close)    # fill printed rings and thin gaps
            # fill holes (black bull, shadows inside the card): everything inside an outer contour
            outer, _ = cv2.findContours(base, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            filled = np.zeros_like(base)
            cv2.drawContours(filled, outer, -1, 255, -1)
            # cut bridges to other light things (table, a stack of cards) with ever bigger openings
            for size in (0, 15, 31, 51):
                mask = filled if size == 0 else cv2.morphologyEx(
                    filled, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (size, size)))
                contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
                yield from contours

    best = None
    for cnt in candidates():
        if True:
            a = cv2.contourArea(cnt)
            if a < 0.02 * area_img:
                continue
            quad = _quad_from_contour(cnt)
            if quad is None:
                continue
            quad = _order_corners(quad)
            qa = cv2.contourArea(quad)
            if qa <= 0 or not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
                continue
            fill = min(a, qa) / max(a, qa)                        # how well 4 corners describe the blob
            e = lambda i, j: float(np.hypot(*(quad[i] - quad[j])))
            aspect = (e(0, 1) + e(3, 2)) / (e(0, 3) + e(1, 2) + 1e-6)
            aspect_score = max(0.0, 1.0 - abs(np.log(aspect / want)) / np.log(1.6))
            # opposite edges about equally long (not a long sliver or a strong trapezium)
            par = min(e(0, 1), e(3, 2)) / max(e(0, 1), e(3, 2)) * min(e(0, 3), e(1, 2)) / max(e(0, 3), e(1, 2))
            # touching the image border: probably not the whole card
            border = 2
            touches = np.any((quad[:, 0] <= border) | (quad[:, 1] <= border) |
                             (quad[:, 0] >= sw - 1 - border) | (quad[:, 1] >= sh - 1 - border))
            score = fill ** 2 * aspect_score * par * (0.3 if touches else 1.0)
            size = np.sqrt(qa / area_img)                         # prefer the bigger of two good candidates
            rank = score * (0.5 + size)
            if score > 0.25 and (best is None or rank > best[0]):
                best = (rank, score, cnt, quad)
    if best is None:
        return None
    _, score, cnt, quad = best
    quad = _refine_edges(cnt, quad)
    corners = _order_corners(quad) / k
    return {"corners": [[round(float(x), 1), round(float(y), 1)] for x, y in corners], "score": round(float(score), 2)}


def _find_bull(small: np.ndarray):
    """Largest dark, round blob with a light surround. Returns (cx, cy, w, h) in small pixels or None."""
    sh, sw = small.shape
    otsu, _ = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    levels = [otsu * 0.5, otsu * 0.6, otsu * 0.7, otsu * 0.8, otsu * 0.9, otsu]
    # a grey bull (much light) in front of a dark background: also split the light part (bull vs paper)
    light = small[small > otsu]
    if light.size > 0.05 * small.size:
        otsu2, _ = cv2.threshold(light.reshape(1, -1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        levels += [otsu2 * 0.9, otsu2]
    best = None
    for level in levels:
        mask = (small < level).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
        # LIST, not EXTERNAL: with a dark background the bull is a hole in a hole
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        for cnt in contours:
            a = cv2.contourArea(cnt)
            if a < 0.002 * sh * sw or a > 0.5 * sh * sw or len(cnt) < 20:
                continue
            (cx, cy), (ea, eb), ang = cv2.fitEllipse(cnt)
            ell = np.pi * ea * eb / 4
            if ell <= 0 or min(ea, eb) / max(ea, eb) < 0.6:
                continue
            fill = a / ell
            if not 0.85 < fill < 1.15:
                continue
            filled = np.zeros_like(mask)
            cv2.drawContours(filled, [cnt], -1, 255, -1)
            if cv2.mean(mask, filled)[0] < 0.85 * 255:       # solid dark, not a ring line around it
                continue
            _, _, w, h = cv2.boundingRect(cv2.ellipse2Poly((int(cx), int(cy)), (int(ea / 2), int(eb / 2)),
                                                           int(ang), 0, 360, 5))
            # light ring around it: wide, or narrow for a card that ends just outside the black (an insert card)
            inside = np.zeros_like(mask)
            cv2.ellipse(inside, ((cx, cy), (ea * 0.8, eb * 0.8), ang), 255, -1)
            dark_mean = cv2.mean(small, inside)[0]
            contrast = 0.0
            for outer, inner in ((1.5, 1.15), (1.1, 1.03)):
                ring = np.zeros_like(mask)
                cv2.ellipse(ring, ((cx, cy), (ea * outer, eb * outer), ang), 255, -1)
                cv2.ellipse(ring, ((cx, cy), (ea * inner, eb * inner), ang), 0, -1)
                contrast = max(contrast, cv2.mean(small, ring)[0] - dark_mean)
            if contrast < 25:
                continue
            # a bull is round and complete: a half-lit bull (only one half dark enough) is less round,
            # a bull glued to a shadow is less round too. Roundness and fill weigh more than size.
            fill_score = max(0.0, 1.0 - 4 * abs(1.0 - fill))
            round_score = min(ea, eb) / max(ea, eb)
            rank = np.sqrt(a) * min(1.0, contrast / 60) * fill_score ** 2 * round_score ** 3
            if best is None or rank > best[0]:
                best = (rank, (cx, cy, float(w), float(h)))
    return best[1] if best else None


def _fit_edge(grad: np.ndarray, coord: np.ndarray, lo: np.ndarray, hi: np.ndarray):
    """grad: gradient image where the edge runs along axis 1 (rows = search direction).

    coord: columns to sample; lo/hi: search range (rows) per column.
    Returns (points Nx2 as (col, row), mean strength) of the strongest edge per column.
    """
    rows = grad.shape[0]
    pts, strength = [], []
    for c, a, b in zip(coord, lo, hi):
        a, b = max(0, int(a)), min(rows, int(b))
        if b - a < 3:
            continue
        col = grad[a:b, int(c)]
        i = int(np.argmax(col))
        pts.append((float(c), float(a + i)))
        strength.append(float(col[i]))
    return np.float32(pts), (float(np.median(strength)) if strength else 0.0)


def _robust_line(pts: np.ndarray):
    """Line through points (col, row) as row = m*col + b, outliers removed. Returns (m, b, inlier fraction)."""
    if len(pts) < 8:
        return None
    keep = np.ones(len(pts), bool)
    for tol in (None, 6.0, 3.0, 2.0):
        if keep.sum() < 6:
            return None
        m, b = np.polyfit(pts[keep, 0], pts[keep, 1], 1)
        res = np.abs(pts[:, 1] - (m * pts[:, 0] + b))
        if tol is None:
            tol_now = max(3.0, 2.5 * float(np.median(res)))
            keep = res < tol_now
        else:
            keep = res < tol
    return float(m), float(b), float(keep.mean())


def find_card_by_bull(img: np.ndarray, width_mm: float, height_mm: float, bull_mm) -> dict | None:
    """Find the card from its black bull: first the bull, then the four edges where the card should end.

    Works also when the card touches other light things (table, a stack of cards), as long as each
    card edge is a visible step in brightness.
    """
    gray = to_gray(img)
    h, w = gray.shape
    k = 1280.0 / max(h, w) if max(h, w) > 1280 else 1.0
    small = cv2.resize(gray, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else gray.copy()
    blur = cv2.GaussianBlur(small, (0, 0), 2.0).astype(np.float32)
    sh, sw = small.shape

    find = _find_bull(cv2.GaussianBlur(small, (5, 5), 0))
    if find is None:
        return None
    cx, cy, bw, bh = find
    bx, by, br = bull_mm
    sx, sy = bw / (2 * br), bh / (2 * br)                         # px per mm around the bull

    gy = cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)                # + : getting lighter downwards
    gx = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3)
    # expected edges and where to look (as distance from the bull centre)
    sides = {
        "top": (by * sy, gy, -1), "bottom": ((height_mm - by) * sy, gy, 1),
        "left": (bx * sx, gx, -1), "right": ((width_mm - bx) * sx, gx, 1),
    }
    lines = {}
    strengths = []
    missing = []
    for name, (dist, g, sign) in sides.items():
        horizontal = name in ("top", "bottom")
        # card side → background: light → dark going outwards; use the strength of that step,
        # with a little of the other direction allowed (light background)
        step = (-sign) * g
        resp = np.maximum(step, 0) + 0.3 * np.maximum(-step, 0)
        if not horizontal:
            resp = resp.T                                          # search along rows of the transposed image
        centre_along, centre_across = (cx, cy) if horizontal else (cy, cx)
        half = (width_mm / 2 * sx) if horizontal else (height_mm / 2 * sy)
        coord = np.linspace(centre_along - 0.6 * half, centre_along + 0.6 * half, 80)
        coord = coord[(coord >= 0) & (coord < resp.shape[1])]
        expect = centre_across + sign * dist
        lo = np.full(len(coord), expect - 0.3 * dist)
        hi = np.full(len(coord), expect + 0.3 * dist)
        pts, _ = _fit_edge(resp, coord, lo, hi)
        line = _robust_line(pts)
        if line is None or line[2] < 0.35:
            missing.append(name)
            continue
        # second, narrow pass: follow the line closely, more samples
        m, b, _ = line
        coord = np.linspace(centre_along - 0.8 * half, centre_along + 0.8 * half, 200)
        coord = coord[(coord >= 0) & (coord < resp.shape[1])]
        mid = m * coord + b
        pts, s = _fit_edge(resp, coord, mid - 4, mid + 5)
        line = _robust_line(pts)
        if line is None or line[2] < 0.35:
            missing.append(name)
            continue
        lines[name] = (line, horizontal)
        strengths.append(s)

    # one side not visible (e.g. something light right against the card): from the opposite side and the size
    if len(missing) > 1:
        return None
    for name in missing:
        opposite = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}[name]
        (m, b, inl), horizontal = lines[opposite]
        size = height_mm * sy if horizontal else width_mm * sx
        b = b + size if name in ("bottom", "right") else b - size
        lines[name] = ((m, b, inl * 0.5), horizontal)

    def intersect(hname, vname):
        (mh, bh_, _), _ = lines[hname]                             # row = mh*x + bh   (y as function of x)
        (mv, bv, _), _ = lines[vname]                              # col = mv*y + bv   (x as function of y)
        y = (mh * bv + bh_) / (1 - mh * mv)
        x = mv * y + bv
        return [x, y]

    quad = np.float32([intersect("top", "left"), intersect("top", "right"),
                       intersect("bottom", "right"), intersect("bottom", "left")])
    if not cv2.isContourConvex(quad.reshape(-1, 1, 2)):
        return None
    if np.any(quad[:, 0] < -0.02 * sw) or np.any(quad[:, 0] > 1.02 * sw) or \
       np.any(quad[:, 1] < -0.02 * sh) or np.any(quad[:, 1] > 1.02 * sh):
        return None
    inl = float(np.mean([lines[n][0][2] for n in lines]))
    contrast = float(np.median(np.abs(gy))) + 1.0
    score = min(1.0, inl * min(1.0, min(strengths) / (8 * contrast)))
    if missing:
        score *= 0.8                                               # one side was guessed
    corners = quad / k
    return {"corners": [[round(float(x), 1), round(float(y), 1)] for x, y in corners],
            "score": round(score, 2), "method": "bull"}


def auto_corners(img: np.ndarray, width_mm: float, height_mm: float, bulls=None) -> dict | None:
    """Best guess of the four card corners: from the bull when the card has exactly one, else from the outline."""
    if bulls and len(bulls) == 1:
        r = find_card_by_bull(img, width_mm, height_mm, bulls[0])
        if r:
            return r
    r = find_card_corners(img, width_mm, height_mm)
    if r:
        r["method"] = "edge"
    return r


def find_bulls(rect: np.ndarray, card: CardSpec, expect: tuple[float, int] | None = None) -> list[list[float]]:
    """Measure the black bull(s) on a straightened, clean card.

    Returns [[x_mm, y_mm, r_mm], ...] (empty when there is no clear bull). Works for one big bull and
    for cards with several equal bulls. Uneven light is fine: several darkness levels are tried and per
    bull the roundest, most complete outline wins.
    expect: (black diameter in mm, number of bulls) of a known card type: only bulls of about that
    size count (within 20%), at most that many.
    """
    gray = cv2.GaussianBlur(to_gray(rect), (5, 5), 0)
    h, w = gray.shape
    k = card.px_per_mm
    otsu, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    min_r = 5.0 * k                                   # smaller than Ø 10 mm: a hole, a pen mark, text
    want_r = expect[0] / 2 * k if expect else None
    if want_r:
        min_r = min(min_r, 0.8 * want_r)
    max_area = 0.98 * h * w if want_r else 0.6 * h * w   # a known big bull may fill most of the card
    found = []                                        # (rank, cx, cy, r)
    for level in (otsu * 0.5, otsu * 0.6, otsu * 0.7, otsu * 0.8, otsu * 0.9, otsu):
        mask = (gray < level).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
        for cnt in contours:
            a = cv2.contourArea(cnt)
            if a < np.pi * min_r ** 2 or a > max_area or len(cnt) < 20:
                continue
            (cx, cy), (ea, eb), ang = cv2.fitEllipse(cnt)
            if min(ea, eb) / max(ea, eb) < 0.8:      # straightened: a bull is (nearly) a circle
                continue
            fill = a / (np.pi * ea * eb / 4)
            if not 0.88 < fill < 1.12:
                continue
            r = (ea + eb) / 4
            if want_r and not 0.8 < r / want_r < 1.2:
                continue
            # solid dark inside (a printed ring line around the bull also makes a round outline)
            filled = np.zeros_like(mask)
            cv2.drawContours(filled, [cnt], -1, 255, -1)
            if cv2.mean(mask, filled)[0] < 0.85 * 255:
                continue
            ring = np.zeros_like(mask)
            cv2.circle(ring, (int(cx), int(cy)), int(r * 1.35), 255, -1)
            cv2.circle(ring, (int(cx), int(cy)), int(r * 1.1), 0, -1)
            inside = np.zeros_like(mask)
            cv2.circle(inside, (int(cx), int(cy)), int(r * 0.8), 255, -1)
            contrast = cv2.mean(gray, ring)[0] - cv2.mean(gray, inside)[0]
            if contrast < 25:
                continue
            rank = (1 - 4 * abs(1 - fill)) ** 2 * (min(ea, eb) / max(ea, eb)) ** 3 * min(1.0, contrast / 60)
            found.append((rank, cx, cy, r))
    # one per bull: candidates whose centres lie within each other's radius are the same bull
    found.sort(key=lambda f: -f[0])
    bulls = []
    for rank, cx, cy, r in found:
        if all(np.hypot(cx - b[1], cy - b[2]) > max(r, b[3]) for b in bulls):
            bulls.append((rank, cx, cy, r))
    if not bulls:
        return []
    # keep the real bulls: about as big as the biggest good one (cards with several bulls have equal bulls)
    top = max(bulls, key=lambda b: b[3] * b[0])
    keep = [b for b in bulls if b[0] > 0.4 * top[0] and 0.75 < b[3] / top[3] < 1.33]
    if expect:
        keep = sorted(keep, key=lambda b: -b[0])[:expect[1]]
    keep.sort(key=lambda b: (round(b[2] / (top[3] * 2)), b[1]))   # rows top to bottom, then left to right
    plain = to_gray(rect)
    return [[round(cx / k, 1), round(cy / k, 1), round(_bull_edge(plain, cx, cy, r, k) / k, 1)] for _, cx, cy, r in keep]


def _bull_edge(gray: np.ndarray, cx: float, cy: float, r: float, k: float) -> float:
    """Radius of the bull's outer edge in px, more exact than the threshold outline.

    A threshold cuts a soft or grey edge too small (on a 25 mm bull easily 10%), and the score uses the
    measured bull for its scale. Here: the radius where a band just outside is the most lighter than a band
    just inside (median around the circle, so holes and print barely count). Bands of ~1.5 mm: a thin white
    ring line inside the black is not taken for the edge. No clear edge: the threshold radius stays.
    """
    step = 0.25
    band = max(2.0, 1.5 * k)
    radii = np.arange(max(1.0, 0.75 * r - band), 1.3 * r + band, step)
    ang = np.linspace(0, 2 * np.pi, 180, endpoint=False)
    xs = (cx + np.outer(radii, np.cos(ang))).astype(np.float32)
    ys = (cy + np.outer(radii, np.sin(ang))).astype(np.float32)
    prof = np.median(cv2.remap(gray.astype(np.float32), xs, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE), axis=1)
    n = int(round(band / step))
    best, best_r = 0.0, r
    for i in range(n, len(prof) - n):
        if not 0.75 * r <= radii[i] <= 1.3 * r:
            continue
        contrast = float(prof[i:i + n].mean() - prof[i - n:i].mean())
        if contrast > best:
            best, best_r = contrast, float(radii[i])
    return best_r if best >= 15 else r
