"""The computer the server runs on: the Windows version, the Raspberry Pi as a service, or a PC while developing.

The Windows version (windows/launcher.py) puts its parts in app.config after create_app(): IS_THIS_PC (is an
address this PC itself?), STOP_PROGRAM, RESTART_PROGRAM, FLASHER, PC_WIFI, PC_ADDRESS and PC_POWER. On the
Raspberry Pi, systemd runs the server (deploy/dvscam.service); New camera needs esptool and the firmware in
flasher/ next to server/ (deploy/install_flasher.sh). Host answers the questions the pages ask about that.
"""
from __future__ import annotations

import logging
import os
import socket
import sys

from flask import Flask

from . import flasher
from .config import ROOT

log = logging.getLogger("dvscam")


class Host:
    def __init__(self, app: Flask, wifi: dict):
        self.app = app
        self.wifi = wifi                          # wifi: in config.yaml (the Pi's access point)
        self._pi_flasher: flasher.Flasher | None | bool = False      # False: not looked for yet

    def _has(self, key: str) -> bool:
        return key in self.app.config

    @property
    def windows(self) -> bool:
        """The Windows version (windows/launcher.py)."""
        return self._has("RESTART_PROGRAM")

    @property
    def pi_service(self) -> bool:
        """The Raspberry Pi, with systemd running the server."""
        return not self.windows and sys.platform.startswith("linux") and bool(os.environ.get("INVOCATION_ID"))

    def is_this_pc(self, address: str | None) -> bool:
        return self._has("IS_THIS_PC") and self.app.config["IS_THIS_PC"](address)

    # ---- stop, restart, shut down ----------------------------------------------------------------------
    def can_stop(self, address: str | None) -> bool:
        """Only on the PC itself: a phone must not stop the server for everyone."""
        return self._has("STOP_PROGRAM") and self.is_this_pc(address)

    def stop(self) -> None:
        self.app.config["STOP_PROGRAM"]()

    @property
    def can_shut_down(self) -> bool:
        return sys.platform.startswith("linux")

    def can_settings(self, address: str | None) -> bool:
        """Settings: on Windows only on the PC itself (the form can change the PIN and the wifi password);
        on the Pi from any phone, behind the PIN (it often has no screen)."""
        return self.is_this_pc(address) if self.windows else self.pi_service

    def restart(self) -> None:
        """Start the server again, to read config.yaml again."""
        if self.windows:
            self.app.config["RESTART_PROGRAM"]()
        else:
            log.info("Stopping, so that systemd starts the server again")
            os._exit(3)                           # Restart=on-failure in deploy/dvscam.service

    # ---- New camera ----------------------------------------------------------------------------------
    @property
    def flasher(self) -> flasher.Flasher | None:
        if self._has("FLASHER"):
            return self.app.config["FLASHER"]
        if not self.pi_service:
            return None
        if self._pi_flasher is False:
            self._pi_flasher = self._find_pi_flasher()
        return self._pi_flasher

    @staticmethod
    def _find_pi_flasher() -> flasher.Flasher | None:
        lib, firmware = ROOT / "flasher" / "python", ROOT / "flasher" / "firmware"
        if lib.is_dir() and str(lib) not in sys.path:
            sys.path.append(str(lib))                 # after the packages from apt
        try:
            import esp_idf_nvs_partition_gen  # noqa: F401
            import esptool  # noqa: F401
            import serial  # noqa: F401
        except ImportError:
            log.info("New camera: no esptool (deploy/install_flasher.sh)")
            return None
        tool = flasher.Flasher(firmware)
        if not tool.available():
            log.info("New camera: no firmware in %s (deploy/install_flasher.sh)", firmware)
            return None
        return tool

    @property
    def flashes_on_pi(self) -> bool:
        """New camera with the board in the Pi's USB (not in the PC of the Windows version)."""
        return not self._has("FLASHER")

    def can_flash(self, address: str | None) -> bool:
        if self.flasher is None:
            return False
        return self.flashes_on_pi or self.is_this_pc(address)

    def camera_wifi(self) -> dict:
        """The wifi the cameras use: the PC's own (Windows), or the Pi's access point (wifi: in config.yaml).
        {"ssid", "password" (None: unknown), "band"}."""
        if self._has("PC_WIFI"):
            return self.app.config["PC_WIFI"]() or {}
        return {"ssid": self.wifi.get("ssid"), "password": str(self.wifi["password"]) if self.wifi.get("password") else None}

    def pc_wifi_name(self) -> str | None:
        """The wifi network the Windows PC is on now."""
        return (self.app.config["PC_WIFI"]() or {}).get("ssid") if self._has("PC_WIFI") else None

    def pc_power(self) -> dict | None:
        return self.app.config["PC_POWER"]() if self._has("PC_POWER") else None

    @property
    def looks_for_cameras(self) -> bool:
        """The Windows version looks for cameras with a new address by itself (a router gives out addresses)."""
        return self._has("PC_ADDRESS")

    def own_address(self, camera_urls: list[str]) -> str | None:
        """This computer's address on the camera network. The Pi: the address it uses to reach a camera."""
        if self._has("PC_ADDRESS"):
            return self.app.config["PC_ADDRESS"]()
        for url in camera_urls:
            host = url.split("//", 1)[-1].split("/")[0].split(":")[0]
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.connect((host, 80))             # sends nothing
                    mine = s.getsockname()[0]
            except OSError:
                continue
            if mine.rsplit(".", 1)[0] == host.rsplit(".", 1)[0]:
                return mine
        return None
