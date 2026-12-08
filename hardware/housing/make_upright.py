"""Make the upright version of the camera housing: the camera stands on its short side.

The lid (dvscam_top.stl) stays the same. This script makes:
  dvscam_base_upright.stl   dvscam_base.stl with the hinge ears moved from the long side to the USB end
  dvscam_stand_upright.stl  a new stand with higher ears, so a USB plug fits under the camera

Needs dvscam_base.stl (from the release) in this folder, and: pip install numpy manifold3d
Run: python make_upright.py
All sizes in mm. Licence: CC BY-SA 4.0 (see hardware/LICENSE).
"""
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, Error, Manifold, Mesh

HERE = Path(__file__).resolve().parent

# The original base: x = width, y = length (USB at y = 0, antenna at y = 84.3), z = depth (lid side up)
BODY_X0, BODY_X1 = 13.5, 46.8     # outside of the box, without the screw lugs
BASE_H = 12.2                     # depth of the base
MID_X = (BODY_X0 + BODY_X1) / 2

# Hinge (M4 bolts and nuts, same sizes as the original housing)
HOLE_D = 4.4
NUT_FLATS = 7.26
NUT_DEPTH = 3.4
EAR_W = 7.0                       # ears on the base
EAR_GAP = 25.3                    # between the base ears: room for both USB plugs
PIVOT_D = 8.0                     # from the hinge to the USB end of the box
PIVOT_Z = BASE_H / 2

# Stand
PLATE = (84.3, 75.0, 7.0)
PIVOT_H = 26.0                    # hinge above the plate: room for a USB plug and its cable
PIVOT_Y = 36.0                    # hinge from the back edge of the plate
STAND_EAR_W = 5.0
STAND_EAR_R = 6.0
PLAY = 0.3                        # between the ears of the base and those of the stand
SEG = 96


def load(path):
    """Read a binary STL as a solid."""
    data = np.fromfile(path, offset=84, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    verts, faces = np.unique(data["v"].reshape(-1, 3).round(5), axis=0, return_inverse=True)
    faces = faces.reshape(-1, 3)
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    solid = Manifold(Mesh(verts.astype(np.float32), faces.astype(np.uint32)))
    if solid.status() != Error.NoError:
        raise SystemExit(f"{path.name} is not a closed solid: {solid.status()}")
    return solid


def save(solid, path):
    """Write a binary STL."""
    mesh = solid.to_mesh()
    tri = np.asarray(mesh.vert_properties)[:, :3][np.asarray(mesh.tri_verts)]
    out = np.zeros(len(tri), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    out["n"] = normal / np.maximum(np.linalg.norm(normal, axis=1), 1e-12)[:, None]
    out["v"] = tri
    with open(path, "wb") as f:
        f.write(b"DVSCAM upright housing".ljust(80, b" ") + np.uint32(len(tri)).tobytes())
        out.tofile(f)
    print(f"{path.name}: {len(tri)} triangles, {solid.volume() / 1000:.1f} cm3")


def box(x0, x1, y0, y1, z0, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def along_x(section, x0, x1):
    """Extrude a (y, z) section along x."""
    return Manifold.extrude(section, x1 - x0).rotate((90, 0, 90)).translate((x0, 0, 0))


def disc(d, y, z):
    return CrossSection.circle(d / 2, SEG).translate((y, z))


def nut(y, z):
    """Hexagon with its flats towards +y and -y."""
    return CrossSection.circle(NUT_FLATS / np.sqrt(3), 6).rotate(30).translate((y, z))


def base_ears():
    """(x0, x1) of the two ears on the base."""
    return (MID_X - EAR_GAP / 2 - EAR_W, MID_X - EAR_GAP / 2), (MID_X + EAR_GAP / 2, MID_X + EAR_GAP / 2 + EAR_W)


def make_base(original):
    solid = original - box(-5, BODY_X0, 12, 72, -1, BASE_H + 1)            # the old ears
    y = -PIVOT_D
    # Round towards the lid, square at the bottom (no overhang on the print bed); 2 mm into the end wall and the lugs
    ear = disc(BASE_H, y, PIVOT_Z) + CrossSection.square((PIVOT_D, BASE_H)).translate((y, 0)) \
        + CrossSection.square((BASE_H / 2, PIVOT_Z)).translate((y - BASE_H / 2, 0))
    lug = CrossSection.square((2.5, BASE_H))
    left, right = base_ears()
    for (x0, x1), (nut0, nut1) in ((left, (left[1] - NUT_DEPTH, left[1] + 1)), (right, (right[0] - 1, right[0] + NUT_DEPTH))):
        solid += along_x(ear, x0, x1)
        # The ear is partly beside the box: fill up to the screw lug
        side0, side1 = (x0, BODY_X0 + 1) if x0 < MID_X else (BODY_X1 - 1, x1)
        solid += along_x(lug, side0, side1)
        solid -= along_x(disc(HOLE_D, y, PIVOT_Z), x0 - 1, x1 + 1)
        solid -= along_x(nut(y, PIVOT_Z), nut0, nut1)
    return solid


def make_stand():
    """Front (the side the lens looks at) is +y; the hinge is at y = 0."""
    w, depth, t = PLATE
    back, pivot = -PIVOT_Y, t + PIVOT_H
    solid = box(MID_X - w / 2, MID_X + w / 2, back, back + depth, 0, t)
    left, right = base_ears()
    for x0, x1, out in ((left[0] - PLAY - STAND_EAR_W, left[0] - PLAY, -1), (right[1] + PLAY, right[1] + PLAY + STAND_EAR_W, 1)):
        foot = CrossSection.square((26, 1)).translate((-13, t - 1))
        solid += along_x(CrossSection.batch_hull([disc(2 * STAND_EAR_R, 0, pivot), foot]), x0, x1)
        # Rib on the outside, below the bolt head
        edge = x0 if out < 0 else x1
        rib = CrossSection([[(edge - out, t - 1), (edge + out * 12, t - 1), (edge + out * 12, t), (edge, pivot - 8), (edge - out, pivot - 8)][::out]])
        solid += Manifold.extrude(rib, 5).rotate((90, 0, 0)).translate((0, 2.5, 0))
        solid -= along_x(disc(HOLE_D, 0, pivot), x0 - 1, x1 + 1)
    # Screw holes at the back (4.5 mm, countersunk) and a 1/4" nut from below, as in the original stand
    for x in (MID_X - w / 2 + 8, MID_X + w / 2 - 8):
        solid -= Manifold.cylinder(t + 2, 2.25, 2.25, SEG).translate((x, back + 8, -1))
        solid -= Manifold.cylinder(2.3, 2.25, 4.55, SEG).translate((x, back + 8, t - 2.29))
    solid -= Manifold.cylinder(t + 2, 3.3, 3.3, SEG).translate((MID_X, 24, -1))
    solid -= Manifold.extrude(CrossSection.circle(11.36 / np.sqrt(3), 6), 6.6).translate((MID_X, 24, -1))
    return solid


if __name__ == "__main__":
    source = HERE / "dvscam_base.stl"
    if not source.exists():
        raise SystemExit("dvscam_base.stl is missing: get it from the release (see README.md)")
    save(make_base(load(source)).simplify(0.01), HERE / "dvscam_base_upright.stl")
    save(make_stand(), HERE / "dvscam_stand_upright.stl")
