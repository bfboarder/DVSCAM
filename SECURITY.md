# Security policy

## Reporting a problem

Please do **not** open a public issue for a security problem. Use a private report instead: the **Security** tab
of this repository → **Report a vulnerability**. Only I can see it. I build this alone in my spare time, so an
answer can take a few days.

Say what the problem is, how to reproduce it, and which version you use (Raspberry Pi or Windows, release or commit).

## What DVS CAM is made for

DVS CAM is made for a **closed network at the shooting range**: the cameras, the base unit and the phones of
the shooters on one wifi network with a password. It is **not made to be reachable from the internet**; do not
forward a port to it.

On that network:

- Anyone on the wifi can use the lane pages; that is on purpose.
- Admin pages (Camera test, Focus, firmware, settings, cards, shutting down) are behind a PIN, if `admin_pin` is set.
- The camera firmware can be protected with an OTA token (`OTA_TOKEN` in `config.h`).
- The Windows version can flash cameras and stop the program only from the PC itself.

Problems that matter even on such a network, for example getting around the PIN, reading files outside the
photos, or running commands on the base unit, are very welcome.

## Supported versions

Only the newest release and `main` get fixes.
