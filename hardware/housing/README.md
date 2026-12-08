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

The same housing on its short side: antenna at the top, USB at the bottom. The lid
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

## Raspberry Pi 3B+ (base unit)

For the Pi itself, which runs the server and the wifi network.

| File | Part |
|---|---|
| `pi_base.stl` | base |
| `pi_top.stl` | top (lid) |
