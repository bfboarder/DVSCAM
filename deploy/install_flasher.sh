#!/bin/sh
# New camera on the Raspberry Pi: flash a camera board over the Pi's USB, from the website (Admin -> New camera).
# Puts esptool and the camera firmware in ~/dvscam/flasher (next to server/). Run it as the user of the
# dvscam service, in the dvscam folder:   sh deploy/install_flasher.sh
# Again after a new release, for the newest camera firmware. Then: sudo systemctl restart dvscam
set -e
HERE=$(pwd)
[ -d "$HERE/server" ] || { echo "Run this in the dvscam folder (the one with server/ in it)"; exit 1; }
DEST="$HERE/flasher"
FIRMWARE_URL="${FIRMWARE_URL:-https://github.com/bfboarder/DVSCAM/releases/latest/download/dvscam-camera-firmware.zip}"

python3 -m venv --help >/dev/null 2>&1 || { echo "First: sudo apt install python3-venv"; exit 1; }
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

echo "esptool (into $DEST/python)..."
python3 -m venv "$WORK/venv"                       # only for its pip; Raspberry Pi OS has no pip of its own
rm -rf "$DEST/python"
"$WORK/venv/bin/pip" install --quiet --disable-pip-version-check --target "$DEST/python" \
    esptool==5.7.0 esp-idf-nvs-partition-gen==0.4.0

echo "Camera firmware (into $DEST/firmware)..."
curl -fsSL -o "$WORK/firmware.zip" "$FIRMWARE_URL"
python3 -m zipfile -e "$WORK/firmware.zip" "$WORK/firmware"
mkdir -p "$DEST/firmware"
for f in bootloader.bin partitions.bin boot_app0.bin firmware.bin; do
    [ -f "$WORK/firmware/$f" ] || { echo "$f is not in the firmware zip"; exit 1; }
    cp "$WORK/firmware/$f" "$DEST/firmware/"
done

# the USB port of a board belongs to the group dialout
id -nG | grep -qw dialout || echo "Note: add yourself to dialout: sudo usermod -aG dialout $(id -un), then restart the Pi"
echo "Done. Now: sudo systemctl restart dvscam"
