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

## Raspberry Pi 3B+ (base unit)

For the Pi itself, which runs the server and the wifi network.

| File | Part |
|---|---|
| `pi_base.stl` | base |
| `pi_top.stl` | top (lid) |
