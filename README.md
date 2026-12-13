# DVS CAM

[![Tests](https://github.com/bfboarder/DVSCAM/actions/workflows/tests.yml/badge.svg)](https://github.com/bfboarder/DVSCAM/actions/workflows/tests.yml)

**Never walk 100 metres to check your target again.**

A small camera per lane sits on the floor in front of the target. After every series you see your card on
your phone, with the new holes marked, scored and measured. Built for an indoor 100 m range, for calibres
from .177 up. Free and open source.

<p align="center">
<img src="docs/img/screen_lane.png" width="31%" alt="The lane page on a phone: the card with the new holes numbered and scored, the group size and the scope correction">
&nbsp;
<img src="hardware/housing/img/camera_printed.jpg" width="31%" alt="The camera in its 3D-printed housing on the ball-mount stand, in front of a target card">
&nbsp;
<img src="docs/img/screen_watch.png" width="27%" alt="The watch page: others follow the lane on their own phone">
</p>

> **Status:** prototype, being tested on the range. What is being worked on is on the [project board](https://github.com/users/bfboarder/projects/5). See also the [roadmap](docs/reports/DVSCAM_roadmap.pdf)
> and the [white paper](docs/reports/DVSCAM_whitepaper.pdf).

## Why I started this

Walking to the target and back after every series takes time, and on a 100 m range the whole range has to
stop for it. Target cameras exist, but commercial systems are expensive, and most shooting clubs are run by
volunteers on a small budget. I started DVS CAM to make a simple system that every club can afford and build
itself: cheap parts that are easy to buy, a 3D-printed housing, and software that is free and stays free.

A rough estimate, while I am still trying things: about **€30 per lane** for a camera, and about **€40 once**
for the travel router. The laptop is usually already there. Six lanes then cost around €220.

## What it does

- 🎯 **New holes, marked and numbered** after every series; holes from earlier series stay visible as blue dots.
- 🔢 **Score per hole** for KNSA/ISSF cards (Woerden 100 m, 10 m air pistol and rifle, 12 m cards with 5 bulls, 25 m, 50 m, 300 m), with the inner ten as 10x.
- 📏 **Group size** in mm, MOA and mrad, and **scope clicks** to move the group onto the bull (1/4 MOA, 1/8 MOA or 0.1 mrad).
- 🃏 **Recognises the card** that hangs there, and warns when another card is chosen. [Add your own cards](#your-own-cards) on the website.
- 📱 **Any phone, no app:** the shooter taps **Series done**; friends follow along on a read-only **watch page** with a QR code.
- ✏️ **Edit holes** by hand when needed, swipe back through the series of a card.
- 👤 **Shooter, position and notes:** the shooter's name (and firearm, optic, ammunition), the position (prone, sitting, kneeling, standing, supported) and a note are stored with every series.
- 📄 **Day report as a PDF:** all series of a day with their photos, score and group, per lane or per shooter.
- 🏆 **Match mode:** the range officer starts and stops the series of the chosen lanes, all photos at once; live results per shooter, a review when a shooter disputes a series, and the results as a PDF.
- 🌍 English and Dutch, and [easy to translate](#languages).
- 🔋 **Nothing changes on the range:** no cables, no rails; the cameras run on AA NiMH batteries (no lithium).

## How it works

![Cameras at the cards send photos over wifi to the base unit, which shows the new holes on phones and a screen at the firing line](docs/img/overview.svg)

1. **Camera** (ESP32-S3 with OV5640, 12 mm lens): on the floor ~2.5 m in front of the card, beside the line of fire.
   It takes a 5 MP greyscale photo when asked, ~3 px per mm on the card, and sleeps in between.
2. **Base unit:** a **Windows laptop** with a small travel router, or a **Raspberry Pi** with its own wifi network.
   It finds the card in the photo, straightens it, compares it with the previous photo and marks the new holes.
3. **Phone or screen:** the shooter opens the site, picks their lane and taps **Series done**. A few seconds later
   the card is there.

<p align="center">
<img src="docs/reports/img/serie1.jpg" width="30%" alt="Series 1: three new holes, numbered">
<img src="docs/reports/img/serie2.jpg" width="30%" alt="Series 2: the new holes in orange, the old ones in grey">
<img src="docs/reports/img/serie3.jpg" width="30%" alt="Series 3: five new holes, also in the black">
<br><sub>Three series on a real card at 5 m (.177): only the new holes of each series are marked, also in the black.</sub>
</p>

### For the shooter

<p align="center">
<img src="docs/img/screen_start.png" width="30%" alt="Start page: choose your lane, green is online, red is offline">
</p>

The start page shows every lane, green when its camera is online, with the name of whoever shoots there. On the
lane page the shooter only needs **Series done**, **New card** and **Set up card**, plus their name, the card type,
the calibre (which can change between series) and their position. A **day report** with every series and its photo
can be saved as a PDF. **Hide marks** shows the bare photo. **Invite someone** on the start page shows a QR code for the wifi
and one for the site, and there is a printable **poster** with both. A guide for shooters is at **/help**.

### For the range officer

**Camera test** and **Focus** (behind a PIN) show the signal strength, exposure, test photos, a live view with a
sharpness score and the live camera-to-card distance. Cameras get new firmware over wifi; a new camera is
flashed from the browser, with the board in the USB of the PC or the Pi. The [guide](docs/guide.md) explains it all.

For a **match**, **Admin → Match** starts it on the chosen lanes. The range officer starts and stops every series;
at Stop all match lanes take their photo at the same time, and the shooters' lanes are locked meanwhile. The results
update live at **/match/results** (also for a big screen), with the photos of all lanes at **/match/watch**. A shooter
can ask for a review of a series and mark on the photo what is wrong. The guide for the range officer is at
**/match/help**.

## Installation and admin

The **[installation and admin guide](docs/guide.md)** takes you from a Windows PC (one Setup file) or an empty Raspberry Pi (one command) to a working lane,
and covers flashing the cameras, updates, backups and solving problems.

## Hardware (per lane)

| Part | Choice |
|---|---|
| Camera | ESP32-S3 N16R8 with OV5640 (Freenove/ESP32-S3-EYE pinout), e.g. Otronic OT7110 |
| Lens | M12 × 0.5, 12 mm, in a printed lens extender (`hardware/lens_extender/`) |
| Power | 4 × AA NiMH 2800 mAh, straight on 5 V (no alkaline: the voltage is too high) |
| Housing | 3D print (PETG) on a stand with a ball mount, no bolts or glue; STL files in the [release](https://github.com/bfboarder/DVSCAM/releases/latest), see [`hardware/housing/`](hardware/housing/); the camera sits turned: choose *Turn the photos* on the Camera test page, or `rotate` in `config.yaml` |

Base unit: a Windows 10 or 11 laptop with a small 2.4 GHz travel router (on a USB box with 4 × AA NiMH, so no lithium on
the range; being tested). Or a Raspberry Pi 3B+ (1 GB is enough: a series takes ~1.5 s) with Raspberry Pi OS Lite 64-bit,
and a USB wifi adapter with antenna as the access point (tested: BrosTrend AXE3000, MT7921AU). A newer Pi works the same.

## Safety

- The cameras sit **on the floor, beside the line of fire**. Agree on the placement with the range officer.
- **NiMH batteries**, no lithium: no fire risk if a camera gets hit.
- This system does not replace range rules: the range is only safe when the range officer says so.

## Your own cards

The standard cards are in `server/targets.json`. Does your club use another one? Add it on the website, no
files to edit: start page → **Admin** → **Cards** (or `/cards`; behind the PIN when `admin_pin` is set).

1. Tap **New card type**, or **Copy** next to a card that looks like it.
2. Fill in the card size, the diameter of the black and the diameter of the rings, in mm. With rings at equal
   distances, fill in the 10 and the 9 and let the page work out the rest.
3. Compare the drawing (to scale) with the real card and tap **Save**. Shooters can choose it right away, and it
   takes part in the automatic recognition.

Is a standard card a different size at your club? Copy it, change the size and choose it under *Use instead of a
standard card*. The camera can only read cards with a round, black bull.

**Download** makes a file you can send to another club, which adds it with **Add cards from a file**. That never
replaces a card that is already there. Own cards are kept in `data/my_targets.json`, so an update of the software
does not touch them; copy that file along when you make a backup.

## Languages

The code and the admin pages (Camera test, Focus) are in English. The pages for shooters (start page, lane
page, watch page, guide) can be shown in other languages; Dutch is there now. A translation is one file:

- `server/i18n/<code>.json`: the English text of the page -> the translation, plus `"_name"`, the
  language's own name. Text in `{braces}` is filled in by the program: keep it as it is.
- `server/templates/help/<code>.html`: the guide (optional; without it the English guide is shown).

To add a language, e.g. German:

```bash
python tools/check_i18n.py --new de        # server/i18n/de.json with every text, still empty
cp server/templates/help/en.html server/templates/help/de.html
```

Translate the values and the guide, then restart the server: the language shows up in the switch by itself.
A text that is not translated yet is shown in English. `python tools/check_i18n.py` lists what is missing
in every language (also after new features were added to the pages). New text for shooters in the code goes
through `_("...")` in the templates, `T("...")` in the JavaScript, and `tr("...")` or `abort(code, "...")`
in the Python files of `server/`.

## Folders

| Folder | Contents |
|---|---|
| `server/` | Web server (Flask) and image processing (OpenCV) for the Pi |
| `esp32_arduino/` | Camera firmware (Arduino/C, PlatformIO) |
| `tools/compare.py` | Stand-alone test: compare two photos of a card |
| `tools/convert_targets.py` | Turn a card list with Dutch keys into `server/targets.json` |
| `tools/check_i18n.py` | Check the translations in `server/i18n/`, or start a new language |
| `examples/` | Generated example photos to try things right away |
| `testdata/` | Put your own test photos here (not committed) |
| `deploy/` | Raspberry Pi: install script (`install.sh`), systemd service, New camera on the Pi |
| `tests/` | Automatic tests (`python -m pytest`), with recorded results in `tests/snapshots/` |
| `.github/` | Issue and pull request templates, and the tests that run on every push |
| `windows/` | Installer for a Windows PC |
| `docs/` | [Installation and admin guide](docs/guide.md), [range guide and quick card](docs/kit/range_guide.md) for a club kit, images |
| `docs/reports/` | White paper and roadmap (PDF + the Python scripts that make them) |
| `hardware/lens_extender/` | 3D-printed lens extender for the M12 lens (OpenSCAD, STL, generator) |
| `hardware/housing/` | 3D-printed camera and Pi housing (the STL files are in the [release](https://github.com/bfboarder/DVSCAM/releases/latest)) |

The name on the site is **DVS CAM**; the wifi network, the service, the folders and this repository are
called `DVSCAM` / `dvscam` (without the space).

## Developing on your PC

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp config.example.yaml config.yaml
```

By default the config uses the example photos in `examples/`. To use your own photos, put them in
`testdata/`, sorted by name (`01_clean.jpg`, `02_series1.jpg`, …), and set `folder: testdata`
in `config.yaml`. Start the server:

```bash
python -m server --debug
```

Open `http://localhost:8000`, choose **Lane 1**, go to **Camera test → Set up card**
(the corners are found automatically), then on the lane page tap **New card** and then
**Series done**. The folder of photos acts as the camera.

How the server is built:

| File | What it does |
|---|---|
| `server/app.py` | `create_app()`: puts the parts together, the admin PIN, error messages |
| `server/range.py` | `Range`: `config.yaml`, the database, the lanes and the card types |
| `server/lanes.py` | `Lane`: one lane's camera, taking a photo, online or not |
| `server/recorder.py` | `Recorder`: Set up card, New card, Series done, Edit holes |
| `server/host.py` | `Host`: what the computer can do (Windows version, Pi service) |
| `server/finder.py` | `CameraFinder`: cameras that got another address |
| `server/routes/` | The pages and the API (Flask blueprints); `@admin_page` / `@admin_api` (`server/web.py`) put one behind the PIN |
| `server/vision.py`, `recognise.py`, `targets.py` | Image processing, card recognition, card types and scores |
| `server/storage.py`, `cameras.py` | The SQLite database; the cameras (over wifi, or a folder of photos) |

Run the tests before a change goes to `main`:

```bash
python -m pytest                       # about 20 s; on a Pi 3B+ about 80 s (apt install python3-pytest)
UPDATE_SNAPSHOTS=1 python -m pytest    # after a change in the results that is meant (tests/snapshots)
```

To test only the hole detection, without the server:

```bash
python tools/compare.py examples/02_series1.jpg examples/03_series2.jpg --corners "700,300 1900,320 2050,1650 560,1620"
# or with your own photos, clicking the corners:
python tools/compare.py testdata/clean.jpg testdata/shot.jpg --pick
```

To make the Windows installer (Python 3.12, PlatformIO for the camera firmware, and `winget install JRSoftware.InnoSetup`):

```powershell
powershell -ExecutionPolicy Bypass -File windows\build.ps1
```

## Contributing

Questions, bug reports, ideas, translations and card types are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). Security problems: [SECURITY.md](SECURITY.md). Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## Licence

DVS CAM is free and open source, and must stay that way.

- **Software** (server, website, camera firmware, tools): **GNU AGPL v3**, see [LICENSE](LICENSE).
  You may use, change and even sell it, but if you pass on a changed version, or run one for others
  over a network (for example as a website), you must publish its source code under the same licence.
- **3D print files** (`hardware/`): **CC BY-SA 4.0**, see [hardware/LICENSE](hardware/LICENSE).
  Share and adapt them freely, give credit, and share your changes under the same licence.
- The club logo is not part of this repository and not covered by these licences.

Copyright © 2026 DVSCAM contributors.
