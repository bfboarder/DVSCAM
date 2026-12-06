# Test plan, phase 1

> **Status (December 2026):** steps 1 and 2 were done at home, with different choices than below
> (Arduino firmware with JPEG, 12 mm lens, camera at ~2.5 m, 4 × AA NiMH instead of a LiFe battery).
> See the [roadmap](reports/DVSCAM_roadmap.pdf) for the current results and open items.
> This plan stays here as background.

Goal: find out whether one ESP32-S3 + OV5640 is good enough, before building 7 of them.

## Step 1: Does the camera work? (at home) ✅ done

- The OV5640 is detected; greyscale photos up to 3 MP (2048×1536) work.
- JPEG on the camera does not work: we send raw greyscale to the Pi. *(Later solved: the Arduino firmware sends JPEG.)*
- Exposure: `ae −2` gave the best contrast; a fixed exposure is best for comparing.

Still to do: add the camera to `config.yaml` (`url: http://<ip>`), start the server and open
**Camera test**. Check the exposure there: a low "overexposed" percentage and the holes clearly visible.

## Step 2: Does it see the .177 holes? (at home)

Needed: a clean and a shot card from the range, with .177 holes in the white and in the black.

1. Hang the card with its centre at 1.30 m.
2. Put the camera **1.0 m** in front of the card: first on the floor, then on a ~50 cm stand, aimed up at the card.
3. For each position, take a photo of the clean card and, without moving the camera, of the shot card.
4. Easiest via the server: **Set up card**, then **New card** with the clean card,
   swap it for the shot card, and **Series done**. Or stand-alone: `python tools/compare.py clean.png shot.png --pick`

| Setup | Holes in white found | Holes in black found | False holes |
|---|---|---|---|
| floor, 1 m | … / … | … / … | … |
| 50 cm stand, 1 m | … / … | … / … | … |
| stand + second exposure for the bull | … / … | … / … | … |

✅ **Passed if:** all holes in the white are found and there are few false holes,
in at least one position. Try `--threshold` if needed (lower = more sensitive).

## Step 3: Wifi (on the range)

Base unit halfway down the range on the side wall. Measure in **both directions**:

1. Camera at the target → base unit (~50 m)
2. Base unit → phone at the firing line (~50 m)

On the phone, open the lane's **Camera test**, choose **Card only** and press **Start wifi test** (10 photos).

✅ **Passed if:** RSSI better than −80 dBm and every photo within 5 seconds, 10 out of 10 times.

## Step 4: Battery (at home)

2S LiFe → fuse → 5 V step-down → camera. Take a photo every minute for 3 hours
(for example with a small script on your PC that requests `/capture`).

✅ **Passed if:** it still runs after 3 hours, with the battery above 6.4 V.

*(Replaced by 4 × AA NiMH straight on 5 V: measured ~226 mA on average, 4–5 two-hour sessions per charge.)*
