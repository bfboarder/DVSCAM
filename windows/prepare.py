"""Run by build.ps1 before PyInstaller: the icon, the version and the licences of the packages used.

python prepare.py <build folder> <version, e.g. 2026.12.8>"""
import io
import re
import sys
from importlib import metadata
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server.app import make_icon

build, version = Path(sys.argv[1]), sys.argv[2]

Image.open(io.BytesIO(make_icon(512, None))).save(build / "dvscam.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 256)])

numbers = tuple(int(n) for n in (version.split(".") + ["0"] * 4)[:4])
(build / "version.txt").write_text(f"""VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), kids=[
  StringFileInfo([StringTable('040904B0', [StringStruct('FileDescription', 'DVS CAM'), StringStruct('ProductName', 'DVS CAM'),
    StringStruct('CompanyName', 'DVSCAM contributors'), StringStruct('LegalCopyright', 'GNU AGPL v3'),
    StringStruct('FileVersion', '{version}'), StringStruct('ProductVersion', '{version}')])]),
  VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="utf-8")

for dist in metadata.distributions():
    name = dist.metadata["Name"]
    if name.lower() in ("pip", "setuptools"):
        continue
    for file in dist.files or []:
        if re.match(r"(?i)(licen[cs]e|copying|notice|authors)", file.name) and file.suffix not in (".py", ".pyc"):
            target = build / "licenses" / name / "_".join(file.parts[-2:])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(Path(dist.locate_file(file)).read_bytes())
python = Path(sys.base_prefix) / "LICENSE.txt"
if python.exists():
    (build / "licenses" / "Python").mkdir(parents=True, exist_ok=True)
    (build / "licenses" / "Python" / "LICENSE.txt").write_bytes(python.read_bytes())
