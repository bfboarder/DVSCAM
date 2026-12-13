"""DVS CAM on a Windows PC: runs the server in the background, with an icon next to the clock.

DVSCAM.exe                    start the server and open the site (already running: only open the site)
DVSCAM.exe --background       start without opening the site ('Start with Windows')
DVSCAM.exe --autostart on|off switch 'Start with Windows' on or off, and stop
DVSCAM.exe --selftest         is everything for flashing a camera in the program? (build.ps1; exit code 0 = yes)

Settings, photos and the database are in C:\\ProgramData\\DVSCAM. Not in the user's own folder: OpenCV
cannot open files in a folder with letters like é in its name.
"""
from __future__ import annotations

import argparse
import ctypes
import io
import logging
import logging.handlers
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
import winreg
from pathlib import Path

NAME = "DVS CAM"
FILES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))        # the program's own files
HOME = Path(os.environ.get("DVSCAM_HOME") or Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "DVSCAM")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
DEFAULT_PORT = 8000
AWAKE_S = 15 * 60                 # the PC stays awake until this long after the last request

log = logging.getLogger("dvscam.windows")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]


def ask(text: str, yes_no: bool = False) -> bool:
    """A message on the screen; True = OK or Yes."""
    flags = (0x04 if yes_no else 0x00) | 0x30 | 0x10000         # Yes/No or OK, warning sign, in front
    return ctypes.windll.user32.MessageBoxW(None, text, NAME, flags) in (1, 6)


# ---- one copy at a time ---------------------------------------------------------------------
def only_copy(wait_s: float) -> bool:
    """False when DVS CAM already runs. The mutex goes away by itself when the program stops."""
    end = time.monotonic() + wait_s
    while True:
        handle = kernel32.CreateMutexW(None, False, "DVSCAM-running")
        if ctypes.get_last_error() != 183:                      # ERROR_ALREADY_EXISTS
            return True
        kernel32.CloseHandle(handle)
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)


# ---- start with Windows: for this user, after logging in --------------------------------------
def autostart() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, "DVSCAM")[0])
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, "DVSCAM", 0, winreg.REG_SZ, subprocess.list2cmdline(command("--background")))
        else:
            try:
                winreg.DeleteValue(key, "DVSCAM")
            except FileNotFoundError:
                pass


def command(*args: str) -> list[str]:
    me = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(Path(__file__).resolve())]
    return [*me, *args]


# ---- settings and address ---------------------------------------------------------------------
def prepare_home() -> bool:
    """First start: the settings, and the photos of the Demo lane. An update never touches them.
    True on the very first start (then the Settings page opens)."""
    HOME.mkdir(parents=True, exist_ok=True)
    first = not (HOME / "config.yaml").exists()
    if first:
        shutil.copyfile(FILES / "windows" / "config.windows.yaml", HOME / "config.yaml")
    if not (HOME / "demo_photos").exists():
        shutil.copytree(FILES / "examples", HOME / "demo_photos")
    (HOME / "branding").mkdir(exist_ok=True)                   # for logo.png
    return first


def read_port() -> int:
    import yaml
    try:
        with (HOME / "config.yaml").open(encoding="utf-8") as f:
            return int((yaml.safe_load(f) or {}).get("port") or DEFAULT_PORT)
    except Exception:
        return DEFAULT_PORT                                     # a broken file is reported when the server starts


def own_addresses() -> list[str]:
    try:
        return socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []


def is_this_pc(address: str | None) -> bool:
    return bool(address) and (address.startswith("127.") or address in own_addresses() or address == lan_address())


def lan_address() -> str | None:
    """This PC's address for phones: on the camera network (192.168.0.x) if it is there."""
    found = [ip for ip in own_addresses() if not ip.startswith(("127.", "169.254."))]
    for ip in found:
        if ip.startswith("192.168.0."):
            return ip
    try:                                                       # the one used for the internet; nothing is sent
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return found[0] if found else None


def site(port: int) -> str:
    # not localhost: the QR codes on the page use the address of the page, and phones must be able to open it
    return f"http://{lan_address() or '127.0.0.1'}:{port}"


# ---- the server -------------------------------------------------------------------------------
last_request = 0.0


def start_server(port: int):
    with socket.socket() as s:                                  # Windows lets two programs share a port: check first
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(("0.0.0.0", port))
        except OSError:
            raise RuntimeError(f"Another program already uses port {port}. Choose another number in the settings, "
                               f"for example:\nport: {port + 80}") from None
    from werkzeug.serving import make_server

    from server.app import create_app
    app = create_app(str(HOME / "config.yaml"))
    inner = app.wsgi_app

    def wsgi(environ, start_response):
        global last_request
        last_request = time.monotonic()
        return inner(environ, start_response)

    app.wsgi_app = wsgi
    server = make_server("0.0.0.0", port, app, threaded=True)
    threading.Thread(target=server.serve_forever, name="server", daemon=True).start()
    log.info("Server started on port %d, files in %s", port, HOME)
    return server


def stay_awake() -> None:
    """No sleep mode while someone uses the site (an open lane page asks for the camera every 15 s)."""
    while True:
        if last_request and time.monotonic() - last_request < AWAKE_S:
            kernel32.SetThreadExecutionState(0x00000001)        # ES_SYSTEM_REQUIRED: starts the idle time again
        time.sleep(30)


# ---- the icon next to the clock ---------------------------------------------------------------
def run_icon(server, port: int) -> None:
    import pystray
    from PIL import Image

    from server.app import make_icon

    def stop(icon, restart: bool = False) -> None:
        icon.visible = False
        server.shutdown()
        if restart:
            subprocess.Popen(command("--background", "--wait"), close_fds=True,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        icon.stop()

    item, line = pystray.MenuItem, pystray.Menu.SEPARATOR
    menu = pystray.Menu(
        item("Open DVS CAM", lambda: webbrowser.open(site(port)), default=True),
        item(lambda _: f"On a phone: {site(port)}", None, enabled=False),
        line,
        item("Settings", lambda: webbrowser.open(site(port) + "/settings")),
        item("Settings file (restart after a change)", lambda: subprocess.Popen(["notepad.exe", str(HOME / "config.yaml")])),
        item("Folder with settings and photos", lambda: os.startfile(HOME)),
        item("Start with Windows", lambda: set_autostart(not autostart()), checked=lambda _: autostart()),
        line,
        item("Restart", lambda icon: stop(icon, restart=True)),
        item("Quit", lambda icon: stop(icon)),
    )
    picture = Image.open(io.BytesIO(make_icon(192, None)))
    import pc_power
    import pc_wifi
    from server.flasher import Flasher
    flasher = Flasher(firmware_dir())
    icon = pystray.Icon("DVSCAM", picture, NAME, menu)
    # 'Stop DVS CAM' on the start page: one second later, so the answer still reaches the browser
    server.app.config.update(IS_THIS_PC=is_this_pc, STOP_PROGRAM=lambda: threading.Timer(1, stop, [icon]).start(),
                             RESTART_PROGRAM=lambda: stop(icon, restart=True),     # the Settings page
                             PC_ADDRESS=lan_address,            # also: look for cameras that got a new address
                             PC_WIFI=pc_wifi.current, PC_POWER=pc_power.state)    # the check on the start page
    if flasher.available():                                     # 'New camera' on the start page
        server.app.config.update(FLASHER=flasher)
    icon.run()


def selftest() -> None:
    sys.path.insert(0, str(FILES))
    import esptool.cmds
    from esptool.loader import StubFlasher
    from esptool.targets import ESP32S3ROM

    import pc_wifi
    from server.flasher import Flasher, settings_image
    flasher = Flasher(firmware_dir())
    assert flasher.available(), "firmware is missing"
    assert len(settings_image(1, "test", "password", "", False)) > 0
    assert StubFlasher(ESP32S3ROM).text, "esptool's flasher is missing"
    flasher.ports(), pc_wifi.current(), esptool.cmds.write_flash
    # the day report as a PDF: reportlab with its fonts
    from reportlab.pdfgen.canvas import Canvas
    pdf = Canvas(io.BytesIO())
    for font in ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique"):
        pdf.setFont(font, 10)
        pdf.drawString(10, 10, "Dagverslag é ë")
    pdf.save()


def firmware_dir() -> Path:
    return FILES / "firmware" if getattr(sys, "frozen", False) else FILES / "windows" / "build" / "firmware"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--background", action="store_true")
    parser.add_argument("--autostart", choices=("on", "off"))
    parser.add_argument("--wait", action="store_true", help="wait for the copy that is stopping (Restart)")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        try:
            selftest()
        except Exception as e:                                  # no window, so a message box would hang the build
            (Path(os.environ["TEMP"]) / "dvscam-selftest.txt").write_text(repr(e), encoding="utf-8")
            sys.exit(1)
        return
    if args.autostart:
        set_autostart(args.autostart == "on")
        return
    if not only_copy(60 if args.wait else 0):
        if args.wait:                                           # Restart: the old copy did not stop in time
            HOME.mkdir(parents=True, exist_ok=True)
            with (HOME / "dvscam.log").open("a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} ERROR Restart: the old copy did not stop within 60 s\n")
            ask("DVS CAM could not restart, because the old copy did not stop.\n\nStart it again with the DVS CAM shortcut.")
        elif not args.background:
            webbrowser.open(site(read_port()))
        return

    try:
        first = prepare_home()
        handler = logging.handlers.RotatingFileHandler(HOME / "dvscam.log", maxBytes=1_000_000, backupCount=2,
                                                       encoding="utf-8")
        logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
        logging.getLogger("werkzeug").setLevel(logging.WARNING)      # not a line for every request
        logging.getLogger("urllib3").setLevel(logging.ERROR)         # looking for cameras: odd answers of other devices
        os.environ["DVSCAM_HOME"] = str(HOME)                        # before the server is imported
        sys.path.insert(0, str(FILES))
        port = read_port()
        server = start_server(port)
    except Exception as e:
        log.exception("Starting the server")
        if ask(f"DVS CAM could not start.\n\n{e}\n\nOpen the settings?", yes_no=True):
            subprocess.Popen(["notepad.exe", str(HOME / "config.yaml")])
        sys.exit(1)

    threading.Thread(target=stay_awake, name="awake", daemon=True).start()
    if first:
        webbrowser.open(site(port) + "/settings?welcome")
    elif not args.background:
        webbrowser.open(site(port))
    run_icon(server, port)


if __name__ == "__main__":
    main()
