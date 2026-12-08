# DVS CAM

**Never walk 100 metres to check your target again.**
A small camera per lane sits on the floor in front of the target. After every series you see
your card on your phone, with the new holes marked. Built for an indoor 100 m range, for
calibres from .177 up.

> **Status:** prototype, being tested. See the [roadmap](docs/reports/DVSCAM_roadmap.pdf)
> and the [test plan](docs/testplan.md).

The name on the site is **DVS CAM**; the wifi network, the service, the folders and this repository are
called `DVSCAM` / `dvscam` (without the space).

## How it works

![Cameras at the cards send photos over wifi to the Raspberry Pi, which shows the new holes on phones and a screen at the firing line](docs/img/overview.svg)

1. **Camera (ESP32-S3 + OV5640, Arduino/C):** takes a 5 MP (2560 × 1920) greyscale JPEG on
   request. 12 mm M12 lens, on the floor ~2.5 m in front of the card, ~3 px/mm.
   Runs on 4 × AA NiMH, straight on the 5 V pin. The camera is switched off between photos.
2. **Base unit (Raspberry Pi 3B+ or newer, Python):** runs its own wifi network (access point on a USB wifi
   adapter), finds the card automatically, straightens it, compares it with the previous photo and
   marks the new holes. The black bull is measured for every card; optionally a second, longer
   exposure is taken for the bull only.
3. **Phone or screen:** the shooter opens the Pi's website, picks their lane and taps
   **Series done** after every series. The lane page only has **Series done**, **New card**, **Set up card**, the card type and the calibre, which the shooter
   can change between series (some shoot several calibres on one card). With a card type from the list
   (`server/targets.json`: KNSA/ISSF ring sizes, e.g. Woerden 100 m, 10 m air pistol, the 12 m cards with 5 bulls)
   every hole gets a score: the highest ring the edge of the hole touches, with the inner ten as "10x"; the
   measured bull corrects the scale. By default **New card recognises the card type** (`server/recognise.py`):
   the camera does not move, so the lane's last set-up gives the scale; the size and number of black bulls and,
   for one bull, the ring lines around it (as multiples of the black's radius) pick the type, and its corners are
   found with its size. The shooter can also choose the card, or **Other size…** for any card without a score. If another card hangs there than
   the one that is set, the lane page warns and offers the right one. **New card** checks where the card hangs:
   a small shift is followed automatically, a big one asks the shooter to tap **Set up card** (no PIN needed). Each series shows the group size
   (centre to centre of the two outermost holes) in mm, and in MOA and mrad when the lane's distance is set.
   With a distance it also gives the scope correction to move the group onto the bull, in clicks of
   1/4 MOA, 1/8 MOA or 0.1 mrad (the shooter picks their scope; the phone remembers it).
   **Edit holes** fixes a series by hand: tap a false mark to remove it, tap a missed hole to add it.
   **Hide marks** shows the photo without the rings, to look at the holes themselves.
   **Invite someone** on the start page shows a QR code that puts a phone on the DVSCAM wifi and one that
   opens the site; a printable **poster** with the same codes is under Admin (`wifi:` in `config.yaml`,
   see `config.example.yaml`).
   Others can follow a lane on their own phone or a screen at **/lane/N/watch** (linked from the start page and
   at the bottom of the lane page): read only, it shows each new series by itself.
   A guide for shooters is at **/help** (linked from the start and lane pages; printable).
   The pages for shooters are in English and Dutch (switch at the top right; without a choice the phone's
   language is used). Adding a language is easy: see [Languages](#languages).
4. **Camera test** (for the range officer or admin; behind a PIN when `admin_pin` is set in `config.yaml`): status and signal strength, exposure, test photos, a
   wifi test, distance to the card, **Set up card** (automatic corners with a check) and **Focus** (live view with a sharpness score).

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
| `deploy/` | Start automatically on the Pi (systemd) |
| `windows/` | Installer for a Windows PC |
| `docs/` | Test plan, images for this README |
| `docs/reports/` | White paper and roadmap (PDF + the Python scripts that make them) |
| `hardware/lens_extender/` | 3D-printed lens extender for the M12 lens (OpenSCAD, STL, generator) |
| `hardware/housing/` | 3D-printed camera and Pi housing (the STL files are in the [release](https://github.com/bfboarder/DVSCAM/releases/latest)) |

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
in `server/app.py`.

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

To test only the hole detection, without the server:

```bash
python tools/compare.py examples/02_series1.jpg examples/03_series2.jpg --corners "700,300 1900,320 2050,1650 560,1620"
# or with your own photos, clicking the corners:
python tools/compare.py testdata/clean.jpg testdata/shot.jpg --pick
```

## On the Raspberry Pi

Raspberry Pi OS **64-bit** (Bookworm, Trixie or newer). All packages come from apt, no venv needed:

```bash
sudo apt install -y python3-flask python3-opencv python3-numpy python3-yaml python3-requests
```

Get the code on the Pi:

```bash
git clone https://github.com/bfboarder/DVSCAM.git ~/dvscam && cd ~/dvscam
cp config.example.yaml config.yaml   # fill in the camera addresses (nano config.yaml)
python3 -m server                    # test: http://<pi-address>:8000, stop with Ctrl+C
```

Start automatically at boot (on port 80, so just `http://<pi-address>`):

```bash
sed -i "s/USER/$USER/g" deploy/dvscam.service
sudo cp deploy/dvscam.service /etc/systemd/system/
sudo systemctl enable --now dvscam
systemctl status dvscam          # should say "active (running)"
journalctl -u dvscam -f          # follow the log
```

Optional, for the **Shut down Pi** button on the start page: allow the server to switch the Pi off
(only that command):

```bash
sed "s/USER/$USER/g" deploy/dvscam-shutdown.sudoers | sudo tee /etc/sudoers.d/dvscam-shutdown
sudo chmod 440 /etc/sudoers.d/dvscam-shutdown
```

To update: `git pull && sudo systemctl restart dvscam`.

### Own wifi network

The Pi runs its own 2.4 GHz network for the cameras and the phones, on a USB wifi adapter
(the built-in wifi stays free, e.g. for your home network). With NetworkManager (the default on
Raspberry Pi OS); the adapter may have another name than `wlan1`, see `nmcli device`:

```bash
sudo nmcli con add type wifi ifname wlan1 con-name dvscam-ap autoconnect yes ssid DVSCAM \
  mode ap wifi.band bg wifi.channel 6 \
  ipv4.method shared ipv4.addresses 192.168.0.1/24 ipv4.shared-dhcp-range 192.168.0.10,192.168.0.99 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
  wifi-sec.psk "<choose a password>"
```

The Pi is then `http://192.168.0.1`. Phones get an address from .10 to .99; the camera of lane N
has the fixed address 192.168.0.(100 + N), so lanes 1 to 6 are .101 to .106.

`proto rsn`, `pairwise ccmp` and `group ccmp` mean WPA2 with AES only. Without them a camera was connected to
the network, but the Pi could not find it. For a network that is already there:

```bash
sudo nmcli con modify dvscam-ap wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp
sudo nmcli con up dvscam-ap
```

Put the adapter in a **USB 2 port** (black, not blue on a Pi 4 or 5). In a USB 3 port the Pi 5 said the
network was up, but nothing was sent: USB 3 is known to interfere with 2.4 GHz wifi. The built-in
wifi also had trouble connecting while the adapter was in a USB 3 port. A USB extension cable helps
too: it puts the antenna away from the Pi.

## On a Windows PC

A Windows 10 or 11 PC (64-bit) can do the work of the Pi. Run `DVSCAM-Setup-<version>.exe`; Python and everything else
is in it. Windows warns about an unknown publisher, because the file is not signed: *More info* → *Run anyway*.

- The **DVS CAM** shortcut starts the server and opens the site. Right-click the icon next to the clock for the
  address for phones, the settings, *Start with Windows* (off by default), *Restart* and *Quit*.
- To stop it: *Quit* at the icon, or **Stop DVS CAM** on the start page under Admin (only on the PC itself). Closing
  the browser does not stop it, so phones keep working.
- Settings, photos and your own cards are in `C:\ProgramData\DVSCAM`. They stay there after an update (run the new
  Setup) and after uninstalling. Lanes 1 to 6 are already set to the cameras' fixed addresses.
- The lane *Demo* works without a camera.
- While someone uses the site, the PC does not go to sleep by itself. Closing the lid of a laptop still does that.
- The firewall lets devices on the same network open the site, on any network the PC is on. Set `admin_pin`, and
  choose *Quit* when you do not need it.

### A new camera

Start page → **Admin** → **New camera** puts the firmware on a board over USB; no PlatformIO needed. It only works in
the browser of the PC itself.

1. Connect the antenna and the USB cable (the socket marked UART or COM).
2. Choose the lane and the wifi network. The network of the PC is already filled in, and the PC's own password is used
   when you leave the password empty. The camera only uses 2.4 GHz.
3. Choose the address: *From the router* on a home network, *Fixed* (192.168.0.101 for lane 1, and so on) on a
   separate camera network.
4. **Flash the camera**. This replaces everything on the board. The page shows when the camera is on the wifi, and keeps
   its address for that lane.

Is a camera offline later, because the router gave it another address? **Find cameras** on the same page finds it again.

### A separate network for the cameras

The PC does not make the wifi network. Use a small router: 2.4 GHz, WPA2 (AES), address 192.168.0.1,
and DHCP from .10 to .99. Give the PC a fixed address, for example
192.168.0.2, so the address for phones stays the same. Do not use it at the same time as the Pi's own network.

To make the installer yourself (Python 3.12, PlatformIO for the camera firmware, and `winget install JRSoftware.InnoSetup`):

```powershell
powershell -ExecutionPolicy Bypass -File windows\build.ps1
```

## Cameras

How to build, flash and update the camera firmware is in
[esp32_arduino/README.md](esp32_arduino/README.md). Flash each board once over USB with its lane
number; after that, updates go over wifi from the **Camera test** page. The Windows version can flash a new board
from the browser, see [A new camera](#a-new-camera).

## Hardware (per lane)

| Part | Choice |
|---|---|
| Camera | ESP32-S3 N16R8 with OV5640, external IPEX antenna (diymore/GoouuuTech) |
| Lens | M12 × 0.5, 12 mm, in a printed lens extender (`hardware/lens_extender/`) |
| Power | 4 × AA NiMH 2800 mAh, straight on 5 V (no alkaline: the voltage is too high) |
| Housing | 3D print (PETG), STL files in the [release](https://github.com/bfboarder/DVSCAM/releases/latest), see `hardware/housing/`; the camera sits turned: choose *Turn the photos* on the Camera test page, or `rotate` in `config.yaml` |

Base unit: Raspberry Pi 3B+ (1 GB is enough: a series takes ~1.5 s) with Raspberry Pi OS Lite 64-bit,
and a USB wifi adapter with antenna as the access point (tested: BrosTrend AXE3000, MT7921AU).
A newer Pi works the same.

## Safety

- The cameras sit **on the floor, beside the line of fire**. Agree on the placement with the range officer.
- **NiMH batteries**, no lithium: no fire risk if a camera gets hit.
- This system does not replace range rules: the range is only safe when the range officer says so.

## Licence

DVS CAM is free and open source, and must stay that way.

- **Software** (server, website, camera firmware, tools): **GNU AGPL v3**, see [LICENSE](LICENSE).
  You may use, change and even sell it, but if you pass on a changed version, or run one for others
  over a network (for example as a website), you must publish its source code under the same licence.
- **3D print files** (`hardware/`): **CC BY-SA 4.0**, see [hardware/LICENSE](hardware/LICENSE).
  Share and adapt them freely, give credit, and share your changes under the same licence.
- The club logo is not part of this repository and not covered by these licences.

Copyright © 2026 DVSCAM contributors.
