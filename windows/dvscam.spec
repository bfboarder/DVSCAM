# PyInstaller: makes the folder windows/build/dist/DVSCAM with DVSCAM.exe. Run by build.ps1.
import pathlib

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = pathlib.Path(SPECPATH).parent
build = root / "windows" / "build"

a = Analysis(
    [str(root / "windows" / "launcher.py")],
    pathex=[str(root), str(root / "windows")],
    datas=[(str(root / "server" / name), f"server/{name}") for name in ("templates", "static", "i18n")] + [
        (str(root / "server" / "targets.json"), "server"),
        (str(root / "windows" / "config.windows.yaml"), "windows"),
        (str(root / "LICENSE"), "."),
        (str(build / "licenses"), "licenses"),
        (str(build / "firmware"), "firmware"),
    ] + collect_data_files("esptool") + [(str(p), "examples") for p in (root / "examples").glob("*.jpg")],
    hiddenimports=["server.app", "pystray._win32", "pc_wifi", "pc_power", "serial.tools.list_ports_windows",
                   *collect_submodules("esptool"), *collect_submodules("esp_idf_nvs_partition_gen"),
                   *collect_submodules("reportlab")],      # the day report PDF; fonts are loaded by name
    excludes=["tkinter", "unittest", "pydoc"],
)
# video files are not used: leave out FFmpeg (28 MB)
a.binaries = [b for b in a.binaries if "opencv_videoio_ffmpeg" not in b[0]]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="DVSCAM", console=False, upx=False,
          icon=str(build / "dvscam.ico"), version=str(build / "version.txt"))
COLLECT(exe, a.binaries, a.datas, name="DVSCAM", upx=False)
