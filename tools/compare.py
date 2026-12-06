"""Test tool (step 2 of the test plan): compare two photos of a card and mark the new holes.

Example:
    python tools/compare.py clean.jpg shot.jpg --pick
    python tools/compare.py clean.jpg shot.jpg --corners "412,188 2210,205 2230,1720 395,1700"

--pick opens a window in which you click the 4 corners of the card
(top left, top right, bottom right, bottom left). This needs `opencv-python`
(not the headless version), see requirements-dev.txt.
The result goes to the folder `results/`.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server.vision import CardSpec, annotate, find_new_holes, rectify  # noqa: E402


def pick_corners(img) -> list[list[float]]:
    names = ["top left", "top right", "bottom right", "bottom left"]
    scale = min(1.0, 1400 / img.shape[1], 900 / img.shape[0])
    view = cv2.resize(img, None, fx=scale, fy=scale)
    points: list[list[float]] = []
    window = "Click the corners of the card"

    def on_click(event, x, y, *_):
        if event == cv2.EVENT_LBUTTONDOWN and len(points) < 4:
            points.append([x / scale, y / scale])
            cv2.circle(view, (x, y), 6, (40, 140, 255), -1)
            cv2.imshow(window, view)
            if len(points) < 4:
                print("Now:", names[len(points)])

    print("Click:", names[0])
    cv2.namedWindow(window)
    cv2.setMouseCallback(window, on_click)
    cv2.imshow(window, view)
    while len(points) < 4:
        if cv2.waitKey(50) == 27:  # Esc
            sys.exit("Cancelled")
    cv2.waitKey(400)
    cv2.destroyAllWindows()
    return points


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before", help="photo of the card before the series (e.g. the clean card)")
    parser.add_argument("after", help="photo of the card after the series")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--pick", action="store_true", help="click the corners in a window")
    group.add_argument("--corners", help='"x,y x,y x,y x,y" in pixels of the photo')
    parser.add_argument("--hole-mm", type=float, default=4.5, help="calibre in mm (default 4.5 = .177)")
    parser.add_argument("--threshold", type=int, default=28, help="sensitivity: lower = more sensitive")
    parser.add_argument("--width-mm", type=float, default=450)
    parser.add_argument("--height-mm", type=float, default=420)
    args = parser.parse_args()

    before_raw = cv2.imread(args.before)
    after_raw = cv2.imread(args.after)
    if before_raw is None or after_raw is None:
        sys.exit("Cannot open one of the photos")

    if args.pick:
        corners = pick_corners(before_raw)
        print("Corners:", " ".join(f"{int(x)},{int(y)}" for x, y in corners))
    else:
        corners = [[float(v) for v in p.split(",")] for p in args.corners.split()]

    card = CardSpec(args.width_mm, args.height_mm)
    before = rectify(before_raw, corners, card)
    after = rectify(after_raw, corners, card)
    holes, mask = find_new_holes(before, after, card, args.hole_mm, args.threshold)

    out = Path("results")
    out.mkdir(exist_ok=True)
    cv2.imwrite(str(out / "before_rect.jpg"), before)
    cv2.imwrite(str(out / "after_rect.jpg"), after)
    cv2.imwrite(str(out / "difference.png"), mask)
    cv2.imwrite(str(out / "marked.jpg"), annotate(after, holes, [], card))

    print(f"{len(holes)} new holes found:")
    for i, h in enumerate(holes, 1):
        print(f"  {i:2d}. x={h.x_mm:6.1f} mm  y={h.y_mm:6.1f} mm  (r={h.r_mm} mm)")
    print(f"See {out / 'marked.jpg'}")


if __name__ == "__main__":
    main()
