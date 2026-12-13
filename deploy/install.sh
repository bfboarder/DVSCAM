#!/bin/sh
# DVS CAM on a fresh Raspberry Pi (Raspberry Pi OS 64-bit, Trixie, Lite or desktop; Bookworm is not tested).
# Run it as your normal user (not root), with the Pi on the internet:
#
#   curl -fsSL https://raw.githubusercontent.com/bfboarder/DVSCAM/main/deploy/install.sh | sh
#
# or, in a copy of the repo:   sh deploy/install.sh
#
# It does, and can be run again safely (it keeps your config.yaml, photos and wifi network):
#   1. the packages from apt
#   2. the program in ~/dvscam (git clone; an existing git copy is updated)
#   3. config.yaml for 6 lanes and a Demo lane, if there is none yet
#   4. the service dvscam on port 80, started at boot
#   5. the sudoers rule for the Shut down Pi button
#   6. a journal that is kept after a restart
#   7. New camera: esptool and the camera firmware in ~/dvscam/flasher
#   8. the wifi network DVSCAM on the USB wifi adapter, if there is one (asks for a password)
#
# Options:  --no-flasher   skip 7
#           --no-ap        skip 8
# Environment: DVSCAM_DIR (default ~/dvscam), DVSCAM_REPO, DVSCAM_BRANCH (default main)
set -e

REPO="${DVSCAM_REPO:-https://github.com/bfboarder/DVSCAM.git}"
BRANCH="${DVSCAM_BRANCH:-main}"
DIR="${DVSCAM_DIR:-$HOME/dvscam}"
SSID=DVSCAM
FLASHER=1
AP=1
for arg in "$@"; do
    case "$arg" in
        --no-flasher) FLASHER=0 ;;
        --no-ap) AP=0 ;;
        *) echo "Unknown option: $arg"; exit 1 ;;
    esac
done

say() { printf '\n== %s\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Run this as your normal user, not as root (it asks for sudo itself)."; exit 1; }
[ "$(uname -s)" = Linux ] || { echo "This is for a Raspberry Pi with Raspberry Pi OS."; exit 1; }
case "$(uname -m)" in
    aarch64) ;;
    *) echo "Note: this is not a 64-bit system ($(uname -m)). DVS CAM is tested on 64-bit Raspberry Pi OS." ;;
esac
sudo -v

say "1. Packages"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
    git curl python3-flask python3-opencv python3-numpy python3-yaml python3-requests python3-reportlab python3-venv

say "2. Program in $DIR"
if [ -d "$DIR/.git" ]; then
    git -C "$DIR" pull --ff-only
elif [ -d "$DIR/server" ]; then
    echo "$DIR is not a git copy: kept as it is, not updated."
else
    git clone --branch "$BRANCH" "$REPO" "$DIR"
fi
cd "$DIR"

say "3. Settings (config.yaml)"
if [ -f config.yaml ]; then
    echo "config.yaml is there already: kept."
else
    cp deploy/config.pi.yaml config.yaml
    echo "Made config.yaml: lanes 1-6 (cameras 192.168.0.101-106) and a Demo lane."
fi
if [ ! -d demo_photos ] && [ -d examples ]; then
    mkdir demo_photos
    cp examples/*.jpg demo_photos/
fi

say "4. Service dvscam (port 80)"
sed -e "s|/home/USER/dvscam|$DIR|g" -e "s/USER/$(id -un)/g" deploy/dvscam.service \
    | sudo tee /etc/systemd/system/dvscam.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable dvscam

say "5. Shut down Pi button"
TMP=$(mktemp)
sed "s/USER/$(id -un)/g" deploy/dvscam-shutdown.sudoers > "$TMP"
if sudo visudo -cqf "$TMP"; then
    sudo install -m 440 -o root -g root "$TMP" /etc/sudoers.d/dvscam-shutdown
else
    echo "The sudoers rule is not valid: skipped."
fi
rm -f "$TMP"

say "6. Journal kept after a restart"
sudo mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=100M\n' \
    | sudo tee /etc/systemd/journald.conf.d/90-dvscam-persistent.conf >/dev/null
sudo systemctl restart systemd-journald

say "7. New camera (esptool and camera firmware)"
if [ "$FLASHER" = 1 ]; then
    sh deploy/install_flasher.sh || echo "Could not set up New camera. Later: cd $DIR && sh deploy/install_flasher.sh"
    if ! id -nG | grep -qw dialout; then
        sudo usermod -aG dialout "$(id -un)"
        echo "Added $(id -un) to the group dialout (for the USB of a camera board)."
    fi
else
    echo "Skipped (--no-flasher)."
fi

say "8. Wifi network $SSID"
adapter() {                       # a wifi adapter on USB (not the built-in wifi of the Pi)
    for dev in /sys/class/net/*; do
        [ -d "$dev/wireless" ] || continue
        case "$(readlink -f "$dev/device")" in */usb*) basename "$dev"; return ;; esac
    done
}
if [ "$AP" = 0 ]; then
    echo "Skipped (--no-ap)."
elif ! command -v nmcli >/dev/null 2>&1; then
    echo "NetworkManager (nmcli) is not there: make the network by hand, see docs/guide.md."
elif nmcli -t -f NAME con show | grep -qx dvscam-ap; then
    echo "The network dvscam-ap is there already: kept."
elif [ -z "$(adapter)" ]; then
    echo "No USB wifi adapter found. Put it in a USB 2 port (black, not blue) and run this script again."
elif ! [ -r /dev/tty ] || ! (: </dev/tty) 2>/dev/null; then
    echo "Cannot ask for a password here. Run the script again in a terminal."
else
    IF=$(adapter)
    MAC=$(cat "/sys/class/net/$IF/address")
    echo "USB wifi adapter: $IF ($MAC). Is it in a USB 2 port (black)? In a blue USB 3 port it may send nothing."
    trap 'stty echo </dev/tty 2>/dev/null' EXIT INT
    while :; do
        printf 'Choose a password for the wifi network %s (8 or more characters): ' "$SSID" >/dev/tty
        stty -echo </dev/tty; read -r PASS </dev/tty; stty echo </dev/tty; echo >/dev/tty
        [ "${#PASS}" -ge 8 ] && [ "${#PASS}" -le 63 ] && break
        echo "8 to 63 characters, please." >/dev/tty
    done
    sudo nmcli con add type wifi ifname "*" con-name dvscam-ap autoconnect yes ssid "$SSID" \
        mode ap wifi.band bg wifi.channel 6 wifi.mac-address "$MAC" \
        ipv4.method shared ipv4.addresses 192.168.0.1/24 ipv4.shared-dhcp-range 192.168.0.10,192.168.0.99 \
        wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp wifi-sec.group ccmp \
        wifi-sec.psk "$PASS" >/dev/null
    sudo nmcli con up dvscam-ap >/dev/null && echo "The network $SSID is on: the Pi is 192.168.0.1."
    # the QR codes on the start page and New camera use this wifi
    DVSCAM_SSID="$SSID" DVSCAM_PASS="$PASS" python3 - <<'EOF'
import os
from pathlib import Path
from server import settings
path = Path("config.yaml")
text = path.read_text(encoding="utf-8")
old = (settings._load(text).get("wifi") or {})
block = settings._wifi_block({"site": old.get("site") or "http://192.168.0.1"},
                             {"ssid": os.environ["DVSCAM_SSID"], "password": os.environ["DVSCAM_PASS"],
                              "show_password": True})
path.write_text(settings.set_block(text, "wifi", block), encoding="utf-8")
EOF
    PASS=
    echo "Wifi name and password are in config.yaml, for the QR codes and New camera."
fi

say "Start"
sudo systemctl restart dvscam
ADDR=$(hostname -I | awk '{print $1}')
for i in $(seq 1 30); do
    curl -fs -o /dev/null http://localhost/ && break
    sleep 1
done
if curl -fs -o /dev/null http://localhost/; then
    echo "DVS CAM runs: http://$ADDR (and http://192.168.0.1 on the wifi $SSID)."
else
    echo "The site does not answer yet. Look at: journalctl -u dvscam -n 30"
fi
echo "Next: start page -> Admin -> Settings: name, PIN and lanes. See docs/guide.md."
