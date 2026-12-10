# Housings

3D-printed housings, all in PETG.

**Download:** the STL files are big (~210 MB), so they are not in the repository. Get
`dvscam-housing-stl.zip` from the [latest release](https://github.com/bfboarder/DVSCAM/releases/latest)
and unpack it here. Licence: CC BY-SA 4.0 (see `hardware/LICENSE`).

## Camera (one per lane)

For the ESP32-S3 board with the OV5640 and the 12 mm M12 lens. It stands on the floor in front
of the target card.

| File | Part |
|---|---|
| `dvscam_base.stl` | base: holds the camera board |
| `dvscam_top.stl` | top (lid) |
| `dvscam_stand.stl` | stand (foot) |

### The camera is turned 90 degrees

In this housing the camera sits 90 degrees turned. The OV5640 can only mirror the image, not turn
it, so the server turns every photo. Choose this per lane on the **Camera test** page (*Turn the
photos*), or set the starting value for all lanes in `config.yaml` on the Pi:

```yaml
rotate: left      # 90 degrees counter-clockwise; also right, 180 or none
```

The image is then 1920 × 2560 (portrait). After changing it, run **Set up card** again for
each lane, because the old card corners no longer fit.

### Upright version

The same housing on its short side (for the easier version without bolts, see [Ball mount](#ball-mount) below): antenna at the top, USB at the bottom. The lid
(`dvscam_top.stl`) stays the same; the base and the stand are different:

| File | Part |
|---|---|
| `dvscam_base_upright.stl` | base with the hinge at the USB end |
| `dvscam_stand_upright.stl` | stand with higher ears: ~34 mm under the housing for a USB plug |

Both are separate files in the [latest release](https://github.com/bfboarder/DVSCAM/releases/latest), printed and
tested. To change a size, make them again with `python make_upright.py` (needs `dvscam_base.stl` in this folder and
`pip install numpy manifold3d`). The hinge uses two M4 bolts (12 mm) and nuts, one on each side.
Print both flat on their underside, as the files are.

The photo is then landscape (2560 × 1920). Choose *180* for *Turn the photos* on the **Camera
test** page (is the card upside down with your camera module? Then *none*), and run **Set up card** again.

### Ball mount

Instead of the hinge with two bolts: an 18 mm ball on the side of the housing sits in a cup on a
post of the stand. The cup is a collet: eight short segments around the ball and a ring with a coarse
thread. With the ring loose the ball turns freely; screw the ring down and it squeezes the segments
round the ball. Tilting the camera turns the ball about its neck; turning left/right works up to
~20°. No bolts, no glue, no support.

<p>
<img src="img/camera_printed.jpg" width="40%" alt="The printed camera on the ball-mount stand, in front of a target card">
</p>

<p>
<img src="img/ball_mount_camera.png" width="32%" alt="The camera on the stand with the ball mount, seen from the card">
<img src="img/ball_mount_camera_back.png" width="32%" alt="The camera on the stand, seen from behind">
<img src="img/ball_mount_apart.png" width="34%" alt="Stand with cup and ring, housing with ball and lid, apart">
</p>

| File | Part |
|---|---|
| `test_ball.stl` | test print: a piece of side wall with the ball |
| `dvscam_ball_cup.stl` | cup on a plate with dovetail edges (prints standing, opening up) |
| `dvscam_ball_ring.stl` | ring with the thread (prints upside down, as the file is) |
| `test_post.stl` | test print: a short piece of the post with the groove for the cup |
| `dvscam_base_ball.stl` | base with the ball instead of the hinge ears; the lid and its four screws stay the same |
| `dvscam_stand_ball.stl` | stand with the post; ~34 mm under the housing for a USB plug |

The print files as they lie on the bed (cup, ring, base, lid, stand, and the two test prints):

<p>
<img src="img/print_dvscam_ball_cup.png" width="24%" alt="Cup">
<img src="img/print_dvscam_ball_ring.png" width="24%" alt="Ring">
<img src="img/print_dvscam_base_ball.png" width="24%" alt="Base with ball">
<img src="img/print_dvscam_top.png" width="24%" alt="Lid">
<img src="img/print_dvscam_stand_ball.png" width="24%" alt="Stand">
<img src="img/print_test_ball.png" width="24%" alt="Test print: ball">
<img src="img/print_test_post.png" width="24%" alt="Test print: post">
</p>

**Putting it together:** slide the cup into the groove of the post from the top, screw the ring
onto the cup by about half a turn only, push the ball through the ring into the cup (it clicks in),
aim the camera and screw the ring down (the last ~1/4 turn clamps).

Printed and tested: the ball holds well with the ring tight. The photo is landscape, as with the upright version:
choose *180* for *Turn the photos* on the **Camera test** page, and run **Set up card** again.

Make them with `python make_ball_mount.py` (needs `dvscam_base.stl` in this
folder and `pip install numpy manifold3d`). Print everything as the files are, in PETG, without support.
The pictures in `img/` are made with `python render_ball_mount.py` (also needs `dvscam_top.stl` and
`pip install pyvista`).

## Raspberry Pi 3B+ (base unit)

For the Pi itself, which runs the server and the wifi network.

| File | Part |
|---|---|
| `pi_base.stl` | base |
| `pi_top.stl` | top (lid) |
