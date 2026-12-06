"""Generate STL files for the M12 lens extender by revolving a 2D profile.

The extender slides over the round lens barrel of the camera module (lower part) and holds the
M12 lens in a slightly undersized bore at the top, in which the lens cuts its own thread.
"""
import math
import struct
import sys

SEGMENTS = 128


def revolve(profile, segments=SEGMENTS):
    """profile: closed list of (r, z) points, counter-clockwise in the r-z plane. Returns triangles."""
    tris = []
    n = len(profile)
    for i in range(n):
        (r1, z1), (r2, z2) = profile[i], profile[(i + 1) % n]
        for k in range(segments):
            a1 = 2 * math.pi * k / segments
            a2 = 2 * math.pi * (k + 1) / segments
            p1 = (r1 * math.cos(a1), r1 * math.sin(a1), z1)
            p2 = (r2 * math.cos(a1), r2 * math.sin(a1), z2)
            p3 = (r2 * math.cos(a2), r2 * math.sin(a2), z2)
            p4 = (r1 * math.cos(a2), r1 * math.sin(a2), z1)
            # skip degenerate triangles on the axis (r == 0 never happens here)
            # winding chosen so the normals point outward
            tris.append((p1, p3, p2))
            tris.append((p1, p4, p3))
    return tris


def normal(a, b, c):
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    l = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return nx / l, ny / l, nz / l


def write_stl(path, tris, name="part"):
    with open(path, "wb") as f:
        f.write(name.encode().ljust(80, b" ")[:80])
        f.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            f.write(struct.pack("<3f", *normal(a, b, c)))
            for p in (a, b, c):
                f.write(struct.pack("<3f", *p))
            f.write(b"\0\0")


def bus_profile(barrel_d, skirt_h, lens_bore_d, bore_h, wall):
    """Outer boundary of the cross-section, counter-clockwise (r outward, z up)."""
    r_skirt = barrel_d / 2          # inside of the skirt: slides over the barrel
    r_lens = lens_bore_d / 2        # inside of the top: the lens cuts its thread here
    r_out = r_skirt + wall
    top = skirt_h + bore_h
    return [
        (r_skirt, 0.0),
        (r_out, 0.0),
        (r_out, top),
        (r_lens, top),
        (r_lens, skirt_h),          # shelf: rests on top of the barrel
        (r_skirt, skirt_h),
    ]


def ring_profile(inner_d, outer_d, h):
    return [(inner_d / 2, 0.0), (outer_d / 2, 0.0), (outer_d / 2, h), (inner_d / 2, h)]


def translate(tris, dx, dy, dz=0.0):
    return [tuple((p[0] + dx, p[1] + dy, p[2] + dz) for p in t) for t in tris]


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "."
    BARREL_D = 14.1      # tested: ring 14.1 fits over the barrel
    SKIRT_H = 5.0        # how far the extender slides over the barrel
    LENS_BORE = 12.0     # tested: 11.9 slightly too tight
    BORE_H = 9.0         # length of the lens bore = focusing range
    WALL = 1.8

    write_stl(f"{out}/lens_extender_M12.stl",
              revolve(bus_profile(BARREL_D, SKIRT_H, LENS_BORE, BORE_H, WALL)), "lens_extender_M12")

    # fit test: three thin rings for the barrel fit and three for the lens bore, labelled by position
    tris = []
    for i, d in enumerate((14.1, 14.3, 14.5)):
        tris += translate(revolve(ring_profile(d, d + 3.6, 4.0)), i * 20.0, 0.0)
    for i, d in enumerate((11.5, 11.7, 11.9)):
        tris += translate(revolve(ring_profile(d, d + 5.0, 4.0)), i * 20.0, 22.0)
    write_stl(f"{out}/fit_test_rings.stl", tris, "fit_test_rings")
    print("ok")
