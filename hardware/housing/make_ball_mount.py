"""Ball mount for the upright camera housing: no bolts, no glue, no support.

A ball on the side of the housing sits in a cup on the stand. The cup is a collet: eight short
segments around the ball and a ring with a coarse thread. Loose, the ball turns freely; screw the
ring down and its cone squeezes the segments round the ball. Tilting the camera turns the ball about
its neck.

This script makes:
  test_ball.stl              a piece of side wall with the ball, printed like the base
  dvscam_ball_cup.stl        the cup, on a plate with dovetail edges (print it standing, opening up)
  dvscam_ball_ring.stl       the ring (printed upside down, as the file is)
  test_post.stl              a short piece of the post with the dovetail groove, to try the cup in it
  dvscam_base_ball.stl       dvscam_base.stl with the ball instead of the hinge ears
  dvscam_stand_ball.stl      the stand with the post; the cup slides into its groove from the top

Putting it together: slide the cup into the groove, screw the ring onto the cup by about half a turn
only, push the ball through the ring into the cup (it clicks in), aim the camera, and screw the ring down.

The lid (dvscam_top.stl, with its four screws) stays the same.

Needs dvscam_base.stl (from the release) in this folder, and: pip install numpy manifold3d
Run: python make_ball_mount.py
Print everything as the files are, in PETG, without support.
All sizes in mm. Licence: CC BY-SA 4.0 (see hardware/LICENSE).
"""
import numpy as np
from manifold3d import CrossSection, Manifold

from make_upright import BASE_H, BODY_X0, HERE, SEG, box, load, save

# Ball: on the left side of the base (where the hinge ears of the first housing were)
R = 9.0                           # ball radius (18 mm ball)
NECK_R = 3.5
BALL_Y = 30.0                     # along the housing, from the USB end
BALL_Z = R / np.sqrt(2)           # centre height while printing: the ball is cut flat where its side is at 45°
BALL_X = BODY_X0 - 10.5           # centre of the ball, beside the wall

# Socket: a collet. Six short segments around the ball and a ring with a thread that squeezes them
CLEAR = 0.0                       # around the ball: 0.15 slipped in the test print; printed holes come out a little bigger anyway
LIP = 20.0                        # degrees past the middle of the ball: the ball clicks in (0.4 mm) and is held before the ring is tight
SEG_WALL = 1.6                    # segments at their root
FLARE = 0.85                      # the segments get this much thinner towards the opening
SLOTS, SLOT_W = 8, 1.2
SQUEEZE = 0.5                     # how far the ring pushes the segments in when it is all the way down
RING_TAPER = 25.0                 # degrees: the ring's inside cone (the segments have ~6°)
PITCH, THREAD_E, THREAD_LEN = 5.0, 0.8, 6.5    # round thread: a circle off-centre by THREAD_E, twisted
THREAD_GAP = 0.35                 # between the thread of the cup and that of the ring
RING_R = 14.8                     # outside of the ring (1.45 mm over the thread), with grip bumps
CUP_PLATE = (30.0, 30.0, 4.0)     # the cup stands on this plate; its sides are a dovetail (30°)
DOVETAIL = 30.0
GROOVE_GAP = 0.2
USB_ROOM = 34.0                   # under the housing, for a USB plug and its cable

PLATE = (84.0, 75.0, 7.0)


def ball_feature():
    """The ball with its neck and a foot to the side wall, in the coordinates of the base."""
    ball = Manifold.sphere(R, SEG).translate((BALL_X, BALL_Y, BALL_Z)) - box(-50, 50, 0, 100, -20, 0)
    x_end = BODY_X0 + 0.5         # the neck reaches into the wall
    neck = Manifold.cylinder(x_end - BALL_X, NECK_R, NECK_R, SEG).rotate((0, 90, 0)).translate((BALL_X, BALL_Y, BALL_Z))
    # A foot under the neck carries it while printing; the whole neck is below the lid
    foot = box(BALL_X + np.sqrt(R ** 2 - NECK_R ** 2) - 0.5, x_end, BALL_Y - 5, BALL_Y + 5, 0, BALL_Z - NECK_R + 0.5)
    return ball + neck + foot


# The cup, in its own coordinates: standing on its plate at z = 0, opening up (as printed)
RC = R + CLEAR
THREAD_Z = (CUP_PLATE[2], CUP_PLATE[2] + THREAD_LEN)
CUP_Z = THREAD_Z[1] + 5.15                    # centre of the ball: the segments start 5 mm below its middle
MOUTH_Z = CUP_Z + RC * np.sin(np.radians(LIP))
THREAD_R = RC + SEG_WALL + FLARE + 0.3 - THREAD_GAP + 2 * THREAD_E   # outside of the cup's thread: the ring's clears the segments


def segment_r(z):
    """Outside radius of the segments at height z: a cone, narrower towards the opening."""
    return RC + SEG_WALL + FLARE - FLARE * (z - THREAD_Z[1]) / (MOUTH_Z - THREAD_Z[1])


def thread(r0, z0, z1):
    """A round single-start thread: a circle r0 off-centre by THREAD_E, twisted along z."""
    h = z1 - z0
    turns = h / PITCH
    cs = CrossSection.circle(r0, SEG).translate((THREAD_E, 0))
    return Manifold.extrude(cs, h, int(turns * 72), turns * 360).translate((0, 0, z0))


def make_cup():
    w, l, t = CUP_PLATE
    narrow = t * np.tan(np.radians(DOVETAIL))
    plate = Manifold.extrude(CrossSection([[(-w / 2, 0), (w / 2, 0), (w / 2 - narrow, t), (-w / 2 + narrow, t)]]), l)
    plate = plate.rotate((90, 0, 0)).translate((0, l / 2, 0))
    cup = plate + thread(THREAD_R - THREAD_E, THREAD_Z[0] - 0.01, THREAD_Z[1])
    r0, r1 = segment_r(THREAD_Z[1]), segment_r(MOUTH_Z)
    cup += Manifold.cylinder(MOUTH_Z - THREAD_Z[1] + 0.01, r0, r1, SEG).translate((0, 0, THREAD_Z[1] - 0.01))
    cup -= Manifold.sphere(RC, SEG).translate((0, 0, CUP_Z))
    cup -= Manifold.cylinder(5, RC * np.cos(np.radians(LIP)), RC * np.cos(np.radians(LIP)) + 5, SEG).translate((0, 0, MOUTH_Z - 0.01))
    slot = box(0, r1 + 2, -SLOT_W / 2, SLOT_W / 2, THREAD_Z[1], MOUTH_Z + 1)
    for k in range(SLOTS):
        cup -= slot.rotate((0, 0, 360 / SLOTS * k + 180 / SLOTS))
    return cup


def make_ring():
    """In the coordinates of the cup when screwed all the way down; printed upside down (see __main__)."""
    z0, z1 = THREAD_Z[0], MOUTH_Z + 0.7
    ring = Manifold.cylinder(z1 - z0, RING_R, RING_R, SEG).translate((0, 0, z0))
    for k in range(16):
        a = 2 * np.pi * k / 16
        ring += Manifold.cylinder(z1 - z0, 1.0, 1.0, 24).translate((RING_R * np.cos(a), RING_R * np.sin(a), z0))
    ring -= thread(THREAD_R - THREAD_E + THREAD_GAP, z0 - 0.01, THREAD_Z[1] + 0.01)
    # Inside cone, steeper than the segments: it presses only on their tips, SQUEEZE at the end. Because it
    # is steeper, half a turn back already gives the tips room to let the ball click in.
    k = np.tan(np.radians(RING_TAPER))
    tip = segment_r(MOUTH_Z) - SQUEEZE
    bore = THREAD_R + THREAD_GAP + 0.01                 # never wider than the thread: keeps the wall
    cone = Manifold.cylinder(z1 - THREAD_Z[1] + 0.02, tip + k * (MOUTH_Z - THREAD_Z[1] + 0.01),
                             tip - k * (z1 - MOUTH_Z + 0.01), SEG).translate((0, 0, THREAD_Z[1] - 0.01))
    ring -= cone ^ Manifold.cylinder(z1 + 1, bore, bore, SEG)
    return ring


def cup_to_stand(solid, centre_z):
    """Cup coordinates to stand coordinates: the cup opens towards -x, the ball centre at (0, 0, centre_z)."""
    return solid.transform([[0, 0, -1, CUP_Z], [-1, 0, 0, 0], [0, 1, 0, centre_z]])


def groove():
    """The dovetail groove in the post for the cup's plate, in cup coordinates: open at the top."""
    w, l, t = CUP_PLATE
    g = GROOVE_GAP
    narrow = t * np.tan(np.radians(DOVETAIL))
    section = CrossSection([[(-w / 2 - g, -g), (w / 2 + g, -g), (w / 2 + g - narrow, t + 0.01), (-w / 2 - g + narrow, t + 0.01)]])
    return Manifold.extrude(section, 60).rotate((90, 0, 0)).translate((0, -l / 2 - g + 60, 0))


def post(bottom_z, centre_z):
    """The post with the groove, in stand coordinates."""
    w, l, t = CUP_PLATE
    p = box(-w / 2 - 4, w / 2 + 4, bottom_z - centre_z, l / 2 + 0.5, -t - 0.2 - 4, t)
    return cup_to_stand(p - groove(), centre_z)


def make_base(original):
    solid = original - box(-5, BODY_X0, 12, 72, -1, BASE_H + 1)            # the old hinge ears
    return solid + ball_feature()


def make_stand():
    """x: sideways (the housing is at -x), y: towards the card, z: up. Ball centre at x = 0, y = 0."""
    w, depth, t = PLATE
    centre_z = t + USB_ROOM + BALL_Y
    x0 = -52.0
    solid = box(x0, x0 + w, -depth / 2, depth / 2, 0, t) + post(t - 0.01, centre_z)
    # Screw holes at the back (4.5 mm, countersunk) and a 1/4" nut from below, as in the other stands
    for x in (x0 + 8, x0 + w - 8):
        solid -= Manifold.cylinder(t + 2, 2.25, 2.25, SEG).translate((x, -depth / 2 + 8, -1))
        solid -= Manifold.cylinder(2.3, 2.25, 4.55, SEG).translate((x, -depth / 2 + 8, t - 2.29))
    mid = x0 + w / 2
    solid -= Manifold.cylinder(t + 2, 3.3, 3.3, SEG).translate((mid, 0, -1))
    solid -= Manifold.extrude(CrossSection.circle(11.36 / np.sqrt(3), 6), 6.6).translate((mid, 0, -1))
    return solid


def make_test_ball():
    wall = box(BODY_X0 - 0.01, BODY_X0 + 5, BALL_Y - 12, BALL_Y + 12, 0, BASE_H)
    return (wall + ball_feature()).translate((-BALL_X, -BALL_Y, 0))


def make_test_post():
    """A short piece of the post with its groove, on a small foot, to try the cup in it."""
    w, l, t = CUP_PLATE
    piece = post(0, l / 2 + 3)
    lo = piece.bounding_box()
    foot = box(lo[0] - 3, lo[3] + 3, lo[1] - 3, lo[4] + 3, 0, 2)
    return piece.translate((0, 0, 2)) + foot


if __name__ == "__main__":
    save(make_test_ball(), HERE / "test_ball.stl")
    save(make_cup(), HERE / "dvscam_ball_cup.stl")
    save(make_ring().rotate((180, 0, 0)).translate((0, 0, MOUTH_Z + 0.7)), HERE / "dvscam_ball_ring.stl")
    save(make_test_post(), HERE / "test_post.stl")
    if not (HERE / "dvscam_base.stl").exists():
        raise SystemExit("dvscam_base.stl is missing: get it from the release (see README.md)")
    save(make_base(load(HERE / "dvscam_base.stl")).simplify(0.01), HERE / "dvscam_base_ball.stl")
    save(make_stand(), HERE / "dvscam_stand_ball.stl")
