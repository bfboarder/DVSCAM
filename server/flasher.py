"""Put the firmware on a new camera over USB, with its lane number and wifi (page /camera/new).

Used by the Windows version (windows/launcher.py). The firmware is the same file for every camera (the 'ota' build);
it reads lane number, wifi and token from the settings part of the flash (NVS, see loadSettings in main.cpp).
That part is made here for this one camera, so nothing has to be compiled. After writing, the camera starts
and says over the same USB cable whether it joined the wifi and which address it got.
"""
from __future__ import annotations

import io
import logging
import re
import threading
import time
from pathlib import Path

log = logging.getLogger("dvscam.flasher")

# where everything goes: default_16MB.csv of the Arduino framework (platformio.ini)
NVS_AT, NVS_SIZE = 0x9000, 0x5000
APP_AT = 0x10000
FILES = {0x0: "bootloader.bin", 0x8000: "partitions.bin", 0xE000: "boot_app0.bin", APP_AT: "firmware.bin"}
STATIC_NET = "192.168.0."                # STATIC_NET in config_example.h; lane N gets .(100 + N)
# USB chips on these boards: WCH (CH340, CH343), Silicon Labs, FTDI, Espressif itself
KNOWN_CHIPS = {0x1A86, 0x10C4, 0x0403, 0x303A}
NATIVE_USB = 0x303A                      # the board's other USB socket: writing works, its messages do not come out there
WIFI_TIMEOUT = 75                        # s: two tries of the firmware (20 s each) and the start of the camera


class FlashError(Exception):
    """Something the user can do something about; the text is shown on the page."""


def settings_image(lane: int, ssid: str, password: str, token: str, static_ip: bool) -> bytes:
    """The settings part of the flash, as the firmware's Preferences would have written it."""
    from esp_idf_nvs_partition_gen import nvs_partition_gen as nvs
    out = io.BytesIO()
    with nvs.nvs_open(out, NVS_SIZE - 0x1000, nvs.Page.VERSION2) as image:          # one page stays free
        nvs.write_entry(image, "dvscam", "namespace", "", "")
        nvs.write_entry(image, "lane", "data", "i32", str(lane))
        for key, value in (("ssid", ssid), ("password", password), ("hostname", f"dvscam{lane}"), ("token", token)):
            nvs.write_entry(image, key, "data", "string", value)
        nvs.write_entry(image, "static_ip", "data", "u8", "1" if static_ip else "0")
    data = out.getvalue()
    if len(data) != NVS_SIZE:
        raise RuntimeError(f"Settings image is {len(data)} bytes instead of {NVS_SIZE}")
    return data


def check_wifi(ssid: str, password: str) -> None:
    if not 1 <= len(ssid.encode("utf-8")) <= 32:
        raise FlashError("Fill in the name of the wifi network (at most 32 characters).")
    if password and not 8 <= len(password.encode("utf-8")) <= 64:
        raise FlashError("A wifi password has 8 to 63 characters.")
    if "\0" in ssid + password:
        raise FlashError("The name or password has a character that is not allowed.")


class Flasher:
    def __init__(self, firmware_dir: Path):
        self.dir = Path(firmware_dir)
        self._lock = threading.Lock()
        self._state: dict = {"step": "idle"}

    def available(self) -> bool:
        return all((self.dir / name).is_file() for name in FILES.values())

    def ports(self) -> list[dict]:
        from serial.tools import list_ports
        found = [{"port": p.device, "name": p.description or p.device, "board": p.vid in KNOWN_CHIPS,
                  "native": p.vid == NATIVE_USB} for p in list_ports.comports()
                 if p.vid is not None]           # only USB: not the Pi's own serial ports, or COM1 of a PC
        return sorted(found, key=lambda p: (not p["board"], p["native"], p["port"]))

    def state(self) -> dict:
        with self._lock:
            return {**self._state, "log": list(self._state.get("log", []))}

    def _set(self, **values) -> None:
        with self._lock:
            self._state.update(values)

    def _line(self, text: str) -> None:
        text = text.strip()
        if text:
            with self._lock:
                self._state["log"] = (self._state.get("log", []) + [text[:300]])[-200:]

    def start(self, port: str, lane: int, ssid: str, password: str, token: str, static_ip: bool, on_address) -> None:
        """Runs in the background: see state(). on_address(lane, url) -> bool: keep the camera's address, and can
        this PC reach it? The password is not kept, not logged and not in state()."""
        check_wifi(ssid, password)
        if port not in [p["port"] for p in self.ports()]:
            raise FlashError("That USB port is gone. Is the cable still in?")
        with self._lock:
            if self._state["step"] not in ("idle", "done", "failed"):
                raise FlashError("Another camera is being flashed. Wait until it is ready.")
            self._state = {"step": "connecting", "lane": lane, "percent": 0, "log": [], "warnings": []}
        image = settings_image(lane, ssid, password, token, static_ip)
        threading.Thread(target=self._run, args=(port, lane, ssid, image, on_address), name="flasher", daemon=True).start()

    def _run(self, port: str, lane: int, ssid: str, image: bytes, on_address) -> None:
        try:
            self._write(port, image)
            self._set(step="starting", percent=100)
            address, rssi = self._listen(port, ssid)
            url = f"http://{address}"
            reachable = on_address(lane, url)
            log.info("Lane %s: camera flashed on %s, address %s", lane, port, address)
            self._set(step="done", url=url, rssi=rssi, reachable=reachable)
        except FlashError as e:
            log.warning("Flashing on %s: %s", port, e)
            self._set(step="failed", error=str(e))
        except Exception as e:
            log.exception("Flashing on %s", port)
            self._set(step="failed", error=f"Flashing failed: {e}")

    # ---- writing ------------------------------------------------------------------------------
    def _write(self, port: str, image: bytes) -> None:
        import serial
        from esptool import cmds
        from esptool.logger import EsptoolLogger, TemplateLogger
        from esptool.util import FatalError
        me = self

        class Logger(TemplateLogger):                    # esptool's messages go to the page, not to a console
            def print(self, *args, **kwargs):
                me._line(" ".join(str(a) for a in args))

            def note(self, message):
                me._line(message)

            warning = error = note

            def stage(self, finish=False):
                pass

            def set_verbosity(self, verbosity):
                pass

            def progress_bar(self, cur_iter, total_iters, prefix="", suffix="", bar_length=30):
                if total_iters > 10:                     # the firmware; the other parts are ready at once
                    me._set(percent=round(100 * cur_iter / total_iters))

        EsptoolLogger().set_logger(Logger())             # not log.set_logger(): that only works once
        esp = None
        try:
            try:
                esp = cmds.detect_chip(port, connect_attempts=5)
            except (FatalError, serial.SerialException) as e:
                self._line(str(e))
                if isinstance(e.__cause__ or e, PermissionError) or "denied" in str(e).lower() or "busy" in str(e).lower():
                    raise FlashError(f"{port} is in use by another program. Close the Serial Monitor, for example in "
                                     "VS Code, and try again.") from e
                raise FlashError("The board does not answer. Hold its BOOT button, press RST (or EN) once, let go of BOOT, "
                                 "and try again. Use a USB cable that also carries data.") from e
            if esp.CHIP_NAME != "ESP32-S3":
                raise FlashError(f"This is an {esp.CHIP_NAME}. The cameras need an ESP32-S3 (N16R8).")
            esp = cmds.run_stub(esp)
            cmds.attach_flash(esp)
            size = cmds.detect_flash_size(esp)
            if size != "16MB":
                raise FlashError(f"This board has {size or 'an unknown amount of'} flash. The cameras need 16 MB (N16R8).")
            esp.change_baud(460800)
            self._set(step="writing")
            parts = [(at, (self.dir / name).read_bytes()) for at, name in FILES.items()] + [(NVS_AT, image)]
            cmds.write_flash(esp, sorted(parts))         # also compares what was written
        except (FatalError, serial.SerialException) as e:
            self._line(str(e))
            raise FlashError(f"Writing to the board failed: {e}. Try again, perhaps with another cable or USB port.") from e
        finally:
            if esp is not None:
                try:
                    cmds.reset_chip(esp, "hard-reset")
                except Exception:
                    pass                                 # started again below
                esp._port.close()

    # ---- listening: what does the camera say when it starts? ---------------------------------------
    def _listen(self, port: str, ssid: str) -> tuple[str, int | None]:
        """Wait until the camera is on the wifi. Returns (address, signal strength)."""
        import serial
        s = serial.Serial()
        s.port, s.baudrate, s.timeout = port, 115200, 0.5
        s.dtr = s.rts = False                            # opening the port must not stop the board
        address = rssi = None
        refused = 0
        heard = False
        try:
            s.open()
            s.rts = True                                 # press and release its reset button, to hear it from the start
            time.sleep(0.1)
            s.rts = False
            end = time.monotonic() + WIFI_TIMEOUT
            while time.monotonic() < end:
                text = s.readline().decode("utf-8", "replace")
                if not text.strip():
                    continue
                self._line(text)
                heard = heard or "DVSCAM-FW" in text
                if text.startswith("Lane "):
                    self._set(step="wifi")
                elif "No lane number and wifi stored" in text:
                    raise FlashError("The camera does not read its settings. Flash it again.")
                elif "No wifi, restarting" in text:
                    refused += 1
                    if refused == 2:
                        raise FlashError(f"The firmware is on the camera, but it cannot join the wifi network '{ssid}'. Check the name and "
                                         "the password (capitals count), that the network also sends on 2.4 GHz, and "
                                         "that the antenna is connected. Then flash it again.")
                elif m := re.search(r"Connected: (\d+\.\d+\.\d+\.\d+)\s+RSSI (-?\d+)", text):
                    address, rssi = m.group(1), int(m.group(2))
                    self._set(step="camera")
                elif "no PSRAM found" in text:
                    self._warn("The board has no working PSRAM: it needs an ESP32-S3 with 8 MB PSRAM (N16R8).")
                elif "Camera does not work" in text or "Camera start failed" in text:
                    self._warn("The camera module does not answer. Take the power off and check its flat cable.")
                elif "Brownout" in text:
                    self._warn("The board gets too little power. Use another USB port or a shorter cable.")
                elif "Ready: http://" in text and address:
                    return address, rssi
        except serial.SerialException as e:
            raise FlashError("The firmware is on the board, but the USB connection stopped. Put the cable in again "
                             "and use Find cameras.") from e
        finally:
            s.close()
        if address:                                      # on the wifi, but the camera module hangs
            self._warn("The camera did not say that it is ready. Check the flat cable of the camera module.")
            return address, rssi
        if not heard:
            raise FlashError("The firmware is on the board, but it says nothing over this USB socket. Is there another socket on the board "
                             "(UART or COM)? Use that one. Or wait a minute and use Find cameras.")
        raise FlashError("The firmware is on the board, but it did not get on the wifi in time. Wait a minute and use Find cameras.")

    def _warn(self, text: str) -> None:
        with self._lock:
            if text not in self._state["warnings"]:
                self._state["warnings"].append(text)


def find_cameras(own_address: str) -> list[dict]:
    """Ask every address of this PC's network (x.x.x.1 to .254) whether it is a DVSCAM camera."""
    from concurrent.futures import ThreadPoolExecutor

    import requests
    net = own_address.rsplit(".", 1)[0]

    def ask(n: int) -> dict | None:
        url = f"http://{net}.{n}"
        try:
            data = requests.get(f"{url}/status", timeout=(1.5, 5)).json()
            if data.get("firmware") == "arduino" and str(data.get("hostname", "")).startswith("dvscam"):
                return {"url": url, "lane": int(data["lane"]), "rssi": data.get("rssi"), "version": data.get("version")}
        except (requests.RequestException, ValueError, AttributeError, KeyError, TypeError):
            pass
        return None

    with ThreadPoolExecutor(max_workers=64) as pool:
        return [c for c in pool.map(ask, range(1, 255)) if c]
