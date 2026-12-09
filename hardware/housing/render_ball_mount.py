"""Pictures of the ball mount for the documentation: every print file as it lies on the bed, and the
whole camera on its stand. Run make_ball_mount.py first; dvscam_top.stl (from the release) must be here.

Needs: pip install numpy manifold3d pyvista
Run: python render_ball_mount.py     (writes img/*.png)
Licence: CC BY-SA 4.0 (see hardware/LICENSE).
"""
import numpy as np
import pyvista as pv

import make_ball_mount as m
from make_upright import HERE, load

IMG = HERE / "img"
GREY, ORANGE, DARK = (0.82, 0.83, 0.85), (0.95, 0.55, 0.15), (0.35, 0.37, 0.41)


def part(name, simplify=0.03):
    solid = load(HERE / name)
    return solid.simplify(simplify) if simplify else solid


def to_pyvista(solid):
    mesh = solid.to_mesh()
    tri = np.asarray(mesh.tri_verts)
    faces = np.hstack([np.full((len(tri), 1), 3), tri]).ravel()
    return pv.PolyData(np.asarray(mesh.vert_properties)[:, :3].copy(), faces)


def draw(pieces, path, elev=22, azim=-55, size=(900, 900), zoom=1.0):
    """pieces: list of (manifold, colour). View from azimuth azim and elevation elev (degrees)."""
    plot = pv.Plotter(off_screen=True, window_size=size)
    plot.set_background("white")
    for solid, colour in pieces:
        plot.add_mesh(to_pyvista(solid), color=colour, smooth_shading=False, specular=0.15, ambient=0.15)
    a, e = np.radians(azim), np.radians(elev)
    plot.camera_position = "xy"
    centre = np.array(plot.bounds).reshape(3, 2).mean(1)
    plot.camera.focal_point = centre
    plot.camera.position = centre + 1000 * np.array([np.cos(e) * np.cos(a), np.cos(e) * np.sin(a), np.sin(e)])
    plot.camera.up = (0, 0, 1)
    plot.enable_parallel_projection()
    plot.reset_camera()
    plot.camera.zoom(zoom)
    plot.enable_anti_aliasing("ssaa")
    plot.screenshot(str(path))
    plot.close()
    print(path.name)


def base_to_stand(solid, centre_z):
    """Housing coordinates to stand coordinates: standing on its USB end, lid towards the card (+y)."""
    return solid.transform([[-1, 0, 0, m.BALL_X], [0, 0, 1, -m.BALL_Z], [0, 1, 0, centre_z - m.BALL_Y]])


def lid_to_base(solid):
    return solid.transform([[1, 0, 0, 8.5], [0, -1, 0, 84.3], [0, 0, -1, 28.4]])


if __name__ == "__main__":
    IMG.mkdir(exist_ok=True)
    centre_z = m.PLATE[2] + m.USB_ROOM + m.BALL_Y
    base, top, stand = part("dvscam_base_ball.stl"), part("dvscam_top.stl", 0.05), part("dvscam_stand_ball.stl")
    cup, ring = m.make_cup(), m.make_ring()

    camera = [(base_to_stand(base, centre_z), GREY), (base_to_stand(lid_to_base(top), centre_z), GREY),
              (m.cup_to_stand(cup, centre_z), ORANGE), (m.cup_to_stand(ring, centre_z), ORANGE), (stand, DARK)]
    draw(camera, IMG / "ball_mount_camera.png", elev=18, azim=125, size=(1000, 1100))
    draw(camera, IMG / "ball_mount_camera_back.png", elev=25, azim=-35, size=(1000, 1100))

    # The cup, the ring and the ball apart, along the axis of the cup
    apart = [(m.cup_to_stand(cup, centre_z), ORANGE),
             (m.cup_to_stand(ring.translate((0, 0, 22)), centre_z), ORANGE),
             (base_to_stand(base, centre_z).translate((-45, 0, 0)), GREY),
             (base_to_stand(lid_to_base(top), centre_z).translate((-45, 40, 0)), GREY), (stand, DARK)]
    draw(apart, IMG / "ball_mount_apart.png", elev=15, azim=105, size=(1200, 900))

    # Every print file as it lies on the bed
    for name, colour in (("dvscam_ball_cup.stl", ORANGE), ("dvscam_ball_ring.stl", ORANGE),
                         ("dvscam_base_ball.stl", GREY), ("dvscam_stand_ball.stl", DARK),
                         ("dvscam_top.stl", GREY), ("test_ball.stl", GREY), ("test_post.stl", DARK)):
        draw([(part(name, 0.05), colour)], IMG / ("print_" + name.replace(".stl", ".png")), size=(700, 700))
