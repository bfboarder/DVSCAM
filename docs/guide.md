# Installation and admin guide

For the person who installs DVS CAM at a range and looks after it. Shooters do not need this: their guide is on
the site itself, under **How does it work?** (`/help`).

**Contents**

1. [What you need](#1-what-you-need)
2. [Install the server](#2-install-the-server): [Windows PC](#windows-pc) or [Raspberry Pi](#raspberry-pi)
3. [Settings](#3-settings)
4. [Put the firmware on the cameras](#4-put-the-firmware-on-the-cameras)
5. [Place and set up a camera](#5-place-and-set-up-a-camera)
6. [On a shooting day](#6-on-a-shooting-day)
7. [Admin tasks](#7-admin-tasks)
8. [When something does not work](#8-when-something-does-not-work)

## 1. What you need

| Part | Notes |
|---|---|
| One camera per lane | ESP32-S3 N16R8 board with an OV5640 camera and a 12 mm M12 lens, in a [printed housing](../hardware/housing/README.md) |
| Power per camera | USB, for example a power bank, or 4 × AA NiMH. See the warnings below |
| One server | a Windows 10 or 11 laptop (64-bit), which most clubs already have; or a Raspberry Pi (3B+ or newer) |
| A 2.4 GHz wifi network | a small [travel router](#the-travel-router) (tested: GL.iNet GL-AR300M) on 4 × AA NiMH; a Pi makes its own with a USB wifi adapter, with the travel router as a repeater on long ranges |
| A Windows PC, once | the easiest way to put the firmware on the cameras, also when you use a Pi |
| Phones, or a screen | any recent browser; nothing to install |

**Before you connect a camera**

- Connect the antenna before the power. Sending without an antenna can damage the board.
- Use **USB or batteries, never both at the same time**.
- Batteries go on the 5V and GND pins: check plus and minus first, use a plug that only fits one way, and put a
  resettable fuse of about 500 mA in the plus wire. Only rechargeable **NiMH**: four alkaline cells give 6.4 V, which is too much.
  This battery connection has not been tested yet; USB has.

You can try everything without a camera: the Windows version has a lane *Demo*, and the Pi's example settings use
the photos in `examples/`.

## 2. Install the server

Choose one of the two. Do not run both on the same camera network. For most clubs the Windows PC is the easiest:
no commands, and everything is set up in the browser.

| | Windows PC | Raspberry Pi |
|---|---|---|
| Installing | one Setup file | with commands, step by step |
| Wifi for the cameras | a small travel router | its own network with a USB wifi adapter, plus the travel router as a repeater on long ranges |
| Best for | most clubs: a laptop you already have | a fixed place on the range, for someone who knows Linux |

### Windows PC

**1. Run `DVSCAM-Setup-<version>.exe`** from the [latest release](https://github.com/bfboarder/DVSCAM/releases/latest).
Python and everything else is in it. Windows warns about an unknown publisher, because the file is not signed: *More info* → *Run anyway*.

Does Windows 11 block it completely, without *Run anyway*? Then **Smart App Control** is on, and it blocks every
program that is not signed. Turn it off: *Start* → *Settings* → *Privacy & security* → *Windows Security* →
*App & browser control* → *Smart App Control settings* → *Off*. Then run the Setup file again.

**2. Start DVS CAM** with the shortcut. The first time, the *Settings* page opens: fill in the name of your club,
the number of lanes and a PIN, and choose *Save and restart* (see [Settings](#3-settings)). An icon appears next to the clock (perhaps behind the
little arrow). Right-click it for:

| Menu | What it does |
|---|---|
| *On a phone: http://…* | the address to open on phones |
| *Settings* | the Settings page in the browser |
| *Settings file* | opens `config.yaml`, for everything else; choose *Restart* after a change |
| *Folder with settings and photos* | `C:\ProgramData\DVSCAM` |
| *Start with Windows* | off by default |
| *Quit* | stops the server. Closing the browser does not stop it |

**3. Choose the network.** The PC does not make a wifi network itself:

- **At home, or to try it:** use the wifi the PC is already on. The cameras get their address from the router.
- **On the range:** a small travel router of your own. The laptop, the cameras and the phones of the shooters all join its wifi.
  - Wifi on **2.4 GHz** (the cameras cannot use 5 GHz), security **WPA2 (AES)**, a name and a password of your own.
  - Addresses: leave them as the router gives them, and flash the cameras with *From the router*. DVS CAM finds a camera that got
    another address by itself. Phones scan the QR code on the start page, which always shows the current address.
    Do you want fixed addresses (for example for a printed poster)? Set the router to 192.168.0.1 with addresses from .10 to .99,
    flash the cameras with *Fixed* (lane N is 192.168.0.(100 + N)) and give the laptop a fixed address, for example 192.168.0.2.
  - **Where:** the cameras lie on the floor near the cards, which costs signal over a long distance. Put the router about halfway
    along the range, **against the side wall, out of the line of fire**, with its antennas up, on a USB power box with 4 × AA
    rechargeable NiMH batteries: no lithium batteries on the range. Use **Admin → Signal** to find a good place
    (see [step 5](#5-place-and-set-up-a-camera)).
  - Setting up the router step by step: see [The travel router](#the-travel-router).
- Fill in the name of this wifi on the *Settings* page, so the start page can warn when the laptop is on another network.

**4. Get the laptop ready.** On the PC itself, the start page shows a box *Before you start* when something is not right:

- **Power:** use the charger if you can. A session of 2 hours is fine on a full battery.
- **Lid:** closing the lid normally puts a laptop to sleep, and then every lane stops. Keep it open, or in Windows search
  for *lid* (*Change what closing the lid does*) and choose *Do nothing*.
- **Sleep:** DVS CAM keeps the PC awake while someone uses the site. The screen may go dark; that does not matter.
- **Windows Update:** it may restart the PC by itself. Set the *active hours* to the times you shoot, or pause updates on a shooting day.

Good to know: the firewall rule lets every device on the same network open the site, whatever network the PC is on. Set a PIN
(below) and choose *Quit* when you do not need it.

### Raspberry Pi

**1. Prepare the Pi.** Put Raspberry Pi OS **64-bit** (Trixie; Bookworm may work but is not tested) on an SD card with Raspberry Pi
Imager. Set a user name and password, your home wifi and SSH there. Lite is enough; choose the desktop version
for a screen at the range. Start the Pi and log in.

**2. Install it with one command.** Put the USB wifi adapter in a **USB 2 port** first (the black one, not the
blue one; see d. below). With the Pi on the internet:

```bash
curl -fsSL https://raw.githubusercontent.com/bfboarder/DVSCAM/main/deploy/install.sh | sh
```

This takes a few minutes. It asks for your own password (for sudo) and for a new password for the wifi network `DVSCAM`. It installs the packages, puts the
program in `~/dvscam` with settings for 6 lanes and a Demo lane, starts the service on port 80, allows the
Shut down Pi button, sets up New camera, and makes the wifi network on the adapter. At the end it shows the address.
Then go on with [Settings](#3-settings). Running it again is safe: it keeps your settings, photos and wifi network.
Without New camera or without the wifi network: add `-s -- --no-flasher` or `-s -- --no-ap` after `sh`.
The Pi always makes the wifi network itself. On a long range, add the travel router as a repeater: see
[The travel router as a repeater for a Pi](#the-travel-router-as-a-repeater-for-a-pi).

**Or by hand**, step by step (this is what the script does):

**a. Install the software.** Everything comes from apt:

```bash
sudo apt update
sudo apt install -y git python3-flask python3-opencv python3-numpy python3-yaml python3-requests python3-reportlab
git clone https://github.com/bfboarder/DVSCAM.git ~/dvscam
cd ~/dvscam
cp deploy/config.pi.yaml config.yaml          # 6 lanes and a Demo lane
mkdir -p demo_photos && cp examples/*.jpg demo_photos/
python3 -m server
```

Open `http://<address of the Pi>:8000` on another device. Do you see the site? Stop it with Ctrl+C.

**b. Start it automatically**, on port 80, so the address needs no number:

```bash
sed "s/USER/$USER/g" deploy/dvscam.service | sudo tee /etc/systemd/system/dvscam.service
sudo systemctl enable --now dvscam
systemctl status dvscam          # should say "active (running)"
```

**c. Allow the Shut down Pi button** (recommended: pulling the plug can damage the SD card). The server may run only this one command:

```bash
sed "s/USER/$USER/g" deploy/dvscam-shutdown.sudoers | sudo tee /etc/sudoers.d/dvscam-shutdown
sudo chmod 440 /etc/sudoers.d/dvscam-shutdown
```

**d. The wifi network.** The Pi makes the network itself. Put the USB wifi adapter (tested: BrosTrend AXE3000) in a **USB 2 port**: the black one, not the blue one. In a
USB 3 port the Pi 5 said the network was up, but nothing was sent. `nmcli device` shows the name of the adapter;
below it is `wlan1`. Choose your own password:

```bash
sudo nmcli con add type wifi ifname wlan1 con-name dvscam-ap autoconnect yes ssid DVSCAM \
  mode ap wifi.band bg wifi.channel 6 \
  ipv4.method shared ipv4.addresses 192.168.0.1/24 ipv4.shared-dhcp-range 192.168.0.10,192.168.0.99 \
  wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
  wifi-sec.psk "<choose a password>"
sudo nmcli con up dvscam-ap
```

Join the network `DVSCAM` with your phone and open `http://192.168.0.1`.

- The built-in wifi stays free for your home network. If that also uses 192.168.0.x addresses, the two clash.
- `proto rsn`, `pairwise ccmp` and `group ccmp` mean WPA2 with AES only. Without them a camera joined the network,
  but the Pi could not find it. For a network that is already there:
  `sudo nmcli con modify dvscam-ap wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp`, then `sudo nmcli con up dvscam-ap`.
- Names like `wlan0` and `wlan1` can swap after a restart. To tie the network to the adapter itself, use its MAC address
  (`ip link`): `sudo nmcli con modify dvscam-ap connection.interface-name "" wifi.mac-address <MAC>`.
- A USB extension cable puts the antenna higher and away from the Pi.

**e. New camera** (recommended): flash new camera boards from the website, with the board in the Pi's USB.
This puts esptool and the camera firmware in `~/dvscam/flasher` (needs the internet, about 45 MB):

```bash
sudo apt install -y python3-venv
cd ~/dvscam && sh deploy/install_flasher.sh
sudo systemctl restart dvscam
```

Your user must be in the group `dialout` (it usually is; the script says so if not).

### The travel router

Tested: **GL.iNet GL-AR300M** (Shadow, firmware 4.3), 2.4 GHz only, on a USB power box with 4 × AA NiMH. Other routers
work too, with the same settings; only the menus differ. The router needs no internet.

**1. First login.** Screw on the antennas and give it power. Join its wifi (`GL-AR300M-…`; the password is on the label,
often `goodlife`), open `http://192.168.8.1`, choose a language and an **admin password**. Write the password down for
whoever looks after the kit.

**2. Wifi** (*Wireless*): switch off the guest network. For the 2.4 GHz network:

| Setting | Value |
|---|---|
| Name (SSID) | `DVSCAM`, or a name of your own (the same as for the cameras) |
| Security | **WPA2-PSK**: not the mixed WPA/WPA2, not WPA3 |
| Password | the one the cameras were flashed with |
| Channel | **6**, fixed (not *Auto*) |
| Bandwidth | 20 MHz |

**3. Addresses** (*Network* → *LAN*): router IP **192.168.0.1**, netmask 255.255.255.0. Save; the router then moves to that
address: join `DVSCAM` and open `http://192.168.0.1`.

**4. Keep .100 and up free for the cameras.** The router hands out addresses from .100 by default, which clashes with the
cameras (lane N is 192.168.0.(100 + N)). Firmware 4 has no setting for this in its own menus. On a PC on `DVSCAM`:

```bash
ssh root@192.168.0.1          # the admin password
uci set dhcp.lan.start=10; uci set dhcp.lan.limit=90; uci commit dhcp; /etc/init.d/dnsmasq restart
```

Or in LuCI (*System* → *Advanced Settings*): *Network* → *Interfaces* → *LAN* → *Edit* → *DHCP Server*: start 10, limit 90.
Phones then get an address from .10 to .99. They are not handed out in order; that is normal.

**5. Check.** Switch on a camera flashed for this network with *Fixed*, and open `http://192.168.0.10N/status` (N = lane)
on a PC or phone on `DVSCAM`. A camera with a fixed address often does **not** appear in the router's list of clients,
because it does not ask the router for an address: that is fine.

**On the range:** halfway, against the side wall, out of the line of fire, antennas up, as high as you can. The WAN port
stays empty.

This is the router as the network itself, for the Windows version. With a Pi, the Pi makes the network and the router is
only a repeater on long ranges: see below.

### The travel router as a repeater for a Pi

With a Pi, the Pi makes the wifi network `DVSCAM` and hands out the addresses. On a long range the travel router
can pass it on as a **repeater**, closer to the cameras. On a short range (up to about 50 m) you do not need it.

Tested at home (not yet on a range): the camera got about 20 dB more signal through the repeater, and a photo took about
0.1 s longer (small photos; to be measured with full-size ones).

**Set it up** once, at home, with the Pi switched on nearby:

1. **First login:** as in step 1 above (`http://192.168.8.1`, admin password).
2. **Its own wifi** (*Wireless*): the **same** name `DVSCAM` and password as the Pi, **WPA2-PSK**, guest network off.
3. **Network mode** (*More Settings* → *Network Mode*): choose **Extender**, pick the network `DVSCAM` of the Pi and
   enter its password. The router restarts and then passes everything on: no addresses of its own, no NAT, the cameras
   keep their addresses 192.168.0.10N.
4. **Check:** switch on a camera near the router and far from the Pi, and open `http://192.168.0.10N/status` from a phone
   on `DVSCAM`.

- Do **not** use the router's *Repeater* page in its normal (NAT) mode: then the router makes a network of its own and the
  Pi cannot reach the cameras behind it.
- After this the router's own pages are only reachable with a network cable in its LAN port, at `http://192.168.8.1`;
  from `DVSCAM` it does not answer. That is fine.
- A camera joins the strongest of the two. If the router goes off, the camera moves to the Pi by itself (if it can hear
  it). It does not move back by itself: switch the camera off and on. So switch on the Pi and the router **before** the cameras.

**On a 100 m range:** the Pi about a third down the range (33 m), the router at about two thirds (66 m), both against the
side wall, out of the line of fire, as high as you can. Phones at the firing line join whichever is closest. The Pi then
runs on a power bank: keep it in a closed box, and agree it with the range officer.

**Older setups** had the Pi join the router at 192.168.0.5 (profile `dvscam-router`). To go back to the Pi's own network:
`sudo nmcli con modify dvscam-router connection.autoconnect no`, `sudo nmcli con down dvscam-router`,
`sudo nmcli con modify dvscam-ap connection.autoconnect yes`, `sudo nmcli con up dvscam-ap`, and in `config.yaml`
`site: http://192.168.0.1`; then `sudo systemctl restart dvscam`.

## 3. Settings

**The Settings page.** Start page → Admin → *Settings* (Windows: also the icon next to the clock → *Settings*). On
Windows it only opens on the PC itself; on the Pi it opens from any phone or PC on the wifi, behind the admin PIN. There you set the name and the text under it, the logo, the number of lanes and their names, the Demo lane, the
admin PIN, the wifi for the QR codes, how long photos are kept, and (Windows) the port. *Save and restart* changes `config.yaml`
(the old one is kept as `config.yaml.bak`) and restarts DVS CAM; that takes a few seconds. A lane you remove keeps its
photos: add it again and they are back. For everything else, use the settings file below.

All settings are in one text file, `config.yaml`:

| | Where | After a change |
|---|---|---|
| Pi | `nano ~/dvscam/config.yaml` | `sudo systemctl restart dvscam` |
| Windows | icon next to the clock → *Settings* | icon → *Restart* |

Spaces at the start of a line matter; do not use tabs. The settings you are most likely to change:

| Setting | Meaning |
|---|---|
| `title`, `subtitle` | name of the site, and for example the name of your club |
| `admin_pin` | PIN for the admin pages. **Set this**: without it every shooter can change the cameras |
| `wifi:` `ssid`, `password`, `site` | for the QR codes on the start page and the poster. This does not change the wifi itself. Everyone who can open the site can see this password |
| `keep_days` | cards older than this are deleted (30), also from the day report; the current card of a lane is always kept; 0 = never delete |
| `hole_mm` | calibre to start with; the shooter chooses on the lane page |
| `lanes` | one entry per lane |

Your club's logo: on the Settings page, or as `branding/logo.png` next to `config.yaml`.

**Lanes.** Change the number of lanes and their names on the Settings page (the Windows version starts with lanes 1 to 6), or under `lanes:` in `config.yaml`. The camera of lane N has the
address 192.168.0.(100 + N):

```yaml
lanes:
  - {id: 1, name: Lane 1, camera: {url: "http://192.168.0.101"}, exposure: {ae: -2}}
  - {id: 2, name: Lane 2, camera: {url: "http://192.168.0.102"}, exposure: {ae: -2}}
```

The PIN keeps curious fingers away, but it is not strong security: the site uses plain http. Keep the network closed
and do not make the site reachable from the internet.

## 4. Put the firmware on the cameras

Every new board needs this once, over USB. It gives the board its lane number and wifi network.

### From the browser

On the **Windows version**: on the PC itself. On the **Pi**: from any phone or PC, behind the PIN, with the board in the
Pi's USB (set up by the install script, or by hand in [step e](#raspberry-pi)). Without that step, a Pi can also use the Windows
version on any PC, only for this.

1. Connect the antenna, then the USB cable. Two USB sockets on the board? Use the one marked **UART** or **COM**.
2. Open the start page → **Admin** → **New camera**. The board appears in the list by itself.
3. Choose the lane, the wifi network and the kind of address:

   | Your server | Wifi network | Address |
   |---|---|---|
   | Pi, board in the Pi | `DVSCAM` is filled in; leave the password empty to use the one in **Settings** (`wifi:` in `config.yaml`) | *Fixed* |
   | Pi, board in a Windows PC | `DVSCAM`, with the password you chose for it | *Fixed* |
   | Windows PC with its own router (192.168.0.x) | the network of that router | *Fixed* |
   | Windows PC on a home network | already filled in; leave the password empty to use the one Windows knows | *From the router* |

4. Click **Flash the camera**. This replaces everything on the board. It takes about a minute.
5. Wait for **The camera is ready**. Put a label with the lane number on the camera.

Flashing for the Pi on a Windows PC that is on another network? Then the page says that this PC cannot reach the camera. That is normal:
check on the Pi's site that the lane turns green.

### With PlatformIO

For developers: see [the firmware README](../esp32_arduino/README.md).

## 5. Place and set up a camera

Agree on the place with the range officer, and only go to the cards when the range is safe.

**Place it**

- On the floor in front of the card, about 50 cm to the side of the line of fire, aimed up at the middle of the card,
  with the **lens about 2.5 m from the middle of the card** (measured at an angle, for example with a laser distance
  meter; along the floor that is about 2.1 m). The distance matters: a lens that is sharp at 2.5 m is clearly less sharp at 3 m.
- Light on the card from the front, next to the camera. Avoid light from behind the card and moving shadows.
- The camera must not move during a card. Mark its place on the floor.

**Set it up.** Choose the lane on the start page, then **Camera test** at the bottom of the lane page (or **Admin** → *Camera test* of the lane):

1. **Status:** *Reachable* must say yes. Signal: above −67 dBm is excellent, down to −80 is usable, below that is weak.
   To compare all cameras at once, or to find a place for the router: start page → **Admin** → **Signal**. It shows every
   camera every 2 seconds, and the weakest value since you opened it. Open it on a phone and walk the router or a camera around.
2. **Turn the photos:** take a **Test photo**, whole frame. Is the card on its side or upside down? Choose another setting and **Save**.
   In the flat housing this is normally *90° to the left*, in the upright housing *180°*.
3. **Aim:** the whole card must be in the photo, with some space around it.
4. **Focus** (link at the top): **Start live view**. First the **camera distance**: it is calculated live from the size of
   the card in the image, and says how far to move the camera when it is not at the distance the lens is sharp at (2.5 m;
   `camera_focus_m` in `config.yaml`). Move it until it is green. More precise: measure once with a laser from the lens to
   the middle of the card (not along the floor) and choose **Calibrate**; the other lanes use it too, until they have their own.
   Then the sharpness: pick a spot with rings or numbers, and turn the lens about 1/16 turn
   at a time. Wait for a new image each time. Go just past the highest number, then turn back. Fix the lens with a drop of glue or nail varnish.
5. **Exposure:** start with *Automatic, −2*. A little too bright is fine, as long as the black stays grey and the rings can be seen. Are holes in the
   black hard to see? Switch on *Second, longer exposure for the black bull*; in a dark place shutter time 1200 and gain 15
   worked well. Then **Save for this lane**.
6. **Distance to the card:** the distance from the shooter to the card, in metres. It is used for MOA, mrad and scope clicks.
7. **Set up card:** check that the orange frame is on the edges of the card, and **Save**.

8. **Wifi test:** 10 photos in a row. All 10 should arrive.

**Try it:** on the lane page leave *Card* on *Recognise automatically*, tap **New card**, make a hole in the card (or
shoot a series), and tap **Series done**.

After moving the camera, do steps 3, 4 and 7 again. Changing *Turn the photos* clears the corners, so then do step 7 again.

## 6. On a shooting day

For a club kit in a case there is a printable [range guide](kit/range_guide.md) and [quick card](kit/quick_card.md)
(make the PDFs with `python docs/kit/make_pdf.py`).

**Before**

1. Switch on the router and the server, then the cameras.
2. Put the cameras on their marks.
3. Open the start page: every lane you use must be **green**. Windows: is there a box *Before you start*? Fix what it says.
4. On every lane: **New card** with a clean card. Does it ask for it? Tap **Set up card** first.
5. Hang up the poster: start page → **Admin** → **Poster**. It has QR codes for the wifi and the site.

**During:** shooters do everything themselves: their name on the lane, position, calibre, **New card**, **Series done**.
Others can follow a lane with the links under *Just watching?*, for example on a big screen. That page cannot change anything.

**Day report:** the start page, lane page and watch page link to the **Day report**: all series of a day with their
photos, score, group, position and notes, for one lane or one shooter, as a PDF to save, share or print. Anyone on
the wifi can open it. Make it on the day itself (or before `keep_days` has passed): older cards are deleted.

**Match:** start page → **Admin** → **Match** (a PIN must be set). Tick the lanes, optionally the number of series
and shots, and **Start match**. The range officer starts and stops every series; at Stop all match lanes take their
photo at the same time. Match lanes are locked for the shooters and have a 🏆 label on the start page; the other lanes
work as usual. Live results at **/match/results**, the photos of all lanes at **/match/watch**, and the results with
photos as a PDF. Shooters can ask for a review and mark on the photo what is wrong; the range officer edits the holes
and accepts or rejects. The step-by-step guide for the range officer is at **/match/help** (link on the match page).

**After**

1. Switch off the cameras (and the router) and charge the batteries.
2. Pi: start page → **Admin** → **Shut down Pi**. Wait until its green light stays off before you take the power away.
   Windows: *Quit* at the icon, or **Stop DVS CAM** under Admin on the PC itself.

## 7. Admin tasks

Start page → **Admin** asks for the PIN once; the browser remembers it for 12 hours. Everything for the range officer is on that page: Camera test and Focus per lane, Signal, New camera, Cards, Poster, Settings, the free disk space, and Shut down. On a shared screen, use **Log out** there.

### Your own cards

Start page → **Admin** → **Cards**: add, copy and change card types, and share them with another club as a file. See
[Your own cards](../README.md#your-own-cards).

### Update the server

Make a backup first (below).

- **Pi:** connect it to the internet, then `cd ~/dvscam && git pull && sudo systemctl restart dvscam`.
  For the newest camera firmware on **New camera**, also run `sh deploy/install_flasher.sh` again before the restart.
  From v0.7.0 the day report is also a PDF: once, `sudo apt install -y python3-reportlab` (without it the report
  page prints from the browser instead).
- **Windows:** run the new Setup. Settings, photos and cards stay.

### Update the cameras over wifi

Only needed when there is new firmware. The cameras keep their lane number and wifi.

1. Get the file `firmware.bin`: in `dvscam-camera-firmware.zip` of the [latest release](https://github.com/bfboarder/DVSCAM/releases/latest), on the Pi in `~/dvscam/flasher/firmware`, in the Windows version in `C:\Program Files\DVSCAM\_internal\firmware`, or build it with `pio run -e ota`.
2. **Camera test** of any lane → **Firmware** → choose the file → **Upload**. Once is enough for all lanes.
3. Per lane: **Update firmware**. The camera is back after about 15 seconds. Try one lane first.

If the new firmware cannot get on the wifi, the camera goes back to its old firmware by itself.

### Replace a camera

Flash the new board with the **same lane number** and switch the old one off. Then do
[step 5](#5-place-and-set-up-a-camera) again. Nothing changes in `config.yaml`.

### Change the wifi name or password

The cameras do not follow by themselves: flash every camera again over USB with the new name and password. Change `wifi:` in `config.yaml` too, and print a new
poster. With a travel router: change it in the router too (its own wifi and, with a Pi, the network it repeats).

### Backup

Copy these, with the server stopped (otherwise the database can be incomplete):

- `config.yaml`: the settings. It contains your PIN and wifi password, so keep the copy private.
- `data/`: photos, the database with the set-up of every lane, and your own cards (`my_targets.json`).
- `branding/`: the logo.

On Windows all three are in `C:\ProgramData\DVSCAM`. On the Pi:

```bash
cd ~/dvscam
sudo systemctl stop dvscam
tar -czf ~/dvscam-backup.tar.gz config.yaml data $(ls -d branding 2>/dev/null)
sudo systemctl start dvscam
```

Copy that file to another computer. To put it back: install the server, stop it, unpack the file in `~/dvscam`
(`tar -xzf ~/dvscam-backup.tar.gz -C ~/dvscam`) and start it again.

### Remove it (Windows)

Uninstall DVS CAM in the Windows settings. Photos and settings stay in `C:\ProgramData\DVSCAM`; delete that folder
yourself if you do not need them.

## 8. When something does not work

### The site

| Problem | What to do |
|---|---|
| The site does not open on a phone | Is the phone on the right wifi? "No internet" is normal there: stay connected, and switch off mobile data if needed. Type `http://` in front of the address |
| Nobody can open the site (Pi) | `systemctl status dvscam`. After a change in `config.yaml` it is often a typing mistake; the log says where: `journalctl -u dvscam -n 50` |
| Nobody can open the site (Windows) | Is the icon next to the clock there? Look in `dvscam.log` in `C:\ProgramData\DVSCAM` |
| The wifi network DVSCAM is not there | Windows with a travel router: is it on, with charged batteries? Pi: is the adapter in a USB 2 port? `nmcli device` should show `dvscam-ap`; start it with `sudo nmcli con up dvscam-ap` |
| Only the lanes far away are red (Pi with a repeater) | Is the router on, with charged batteries? Switch those cameras off and on, so they join the router |
| PIN forgotten | Look at `admin_pin` in `config.yaml` |

### A camera

| Problem | What to do |
|---|---|
| A lane is red | Check the power and the antenna; switch the camera off and on and wait a minute. Windows with addresses from the router: DVS CAM looks for a camera with a new address by itself (at once, then less often while it stays red); **New camera** → **Find cameras** does it now |
| Often red, or slow photos | Weak signal: look at **Admin** → **Signal**. Put the antennas of the camera and the router (or the Pi) higher, with nothing in between, or the router closer to the cameras |
| The first photo after switching on takes very long | Is the lens cap still on? A black photo is full of noise, and too big to send |
| The card is on its side or upside down | **Camera test** → *Turn the photos*, then **Set up card** |
| Photos are not sharp | Is the camera at the distance it was focused for? See the camera distance on **Focus**. Otherwise use **Focus** |

### Flashing a camera

| Problem | What to do |
|---|---|
| No board found | Try another cable: some only charge. On a Pi: is your user in the group `dialout`? Windows may need the driver of the USB chip (CH343 or CH340, from wch-ic.com) |
| The board does not answer | Hold BOOT, press RST (or EN) once, let go of BOOT, and try again |
| The port is in use | Close other programs that use it, such as the Serial Monitor in VS Code |
| It cannot join the wifi | Check the name and the password (capitals count), the antenna, and that the network sends on 2.4 GHz |
| The camera module does not answer | Take the power off and check the flat cable |

### Holes and scores

| Problem | What to do |
|---|---|
| Holes are missed or false | Fix the series with **Edit holes**. Does it happen often? Check focus, light and exposure. Holes in the black: use the second exposure |
| Many false holes at once | The card or the camera moved: **Set up card**, then **New card** |
| Wrong scores | Is the right card type chosen? Is the calibre right? |
| The card is not recognised | Choose it under *Card* on the lane page, then **Set up card** and **New card**. Not in the list? Add it under **Cards** |

Still stuck? Open an [issue](https://github.com/bfboarder/DVSCAM/issues) with what you did, the message you saw and the last lines
of the log. Remove passwords first.
