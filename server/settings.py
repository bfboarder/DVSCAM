"""The Settings page of the Windows version (/settings): change the main lines of config.yaml in a form.

Only these lines are changed: title, subtitle, keep_days, port, admin_pin, the wifi block and the lanes block.
Everything else in the file stays as it is, comments included. The old file is kept as config.yaml.bak.
The server reads config.yaml when it starts, so a change needs a restart (the launcher does that).
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import cv2
import numpy as np
import yaml

MAX_LANES = 20
CAMERA_NET = "192.168.0."                # lane N: camera at .(100 + N), like the firmware (STATIC_NET)
DEMO_FOLDER = "demo_photos"
LOGO_MAX_PX = 1024

# the comment behind each line, as in windows/config.windows.yaml
COMMENTS = {
    "title": "name shown on the site",
    "subtitle": "e.g. the name of your club, shown under the title",
    "keep_days": "delete cards (photos) older than this; 0 = never",
    "port": "the number at the end of the address, http://...:8000",
    "admin_pin": "PIN for Camera test, Focus, firmware, settings and your own cards; leave out = no PIN",
}


LABELS = {"title": "name of the site", "subtitle": "text under the name", "keep_days": "number of days to keep photos",
          "port": "port", "lanes": "number of lanes", "wifi_ssid": "name of the wifi"}


class SettingsError(Exception):
    pass


def read(path: Path) -> dict:
    """What the form shows. Never the wifi password or the PIN themselves."""
    config = _load(path.read_text(encoding="utf-8"))
    wifi = config.get("wifi") or {}
    lanes = config.get("lanes") or []
    return {
        "title": str(config.get("title") or "DVS CAM"),
        "subtitle": str(config.get("subtitle") or ""),
        "keep_days": int(config.get("keep_days", 30)),
        "port": int(config.get("port") or 8000),
        "has_pin": bool(str(config.get("admin_pin") or "").strip()),
        "wifi": {"ssid": str(wifi.get("ssid") or ""), "has_password": bool(wifi.get("password")),
                 "show_password": bool(wifi.get("show_password", True))},
        "lanes": [{"id": int(l["id"]), "name": str(l.get("name") or f"Lane {l['id']}")}
                  for l in lanes if not _is_demo(l)],
        "demo": any(_is_demo(l) for l in lanes),
    }


def write(path: Path, form: dict) -> dict:
    """Check the form, change config.yaml and keep the old one as config.yaml.bak. Returns what changed."""
    text = path.read_text(encoding="utf-8")
    config = _load(text)
    new = _check(form, config)

    for key in ("title", "subtitle", "keep_days", "port"):
        if new[key] is not None:                                # no port on the Pi: it is in the systemd service
            text = set_line(text, key, new[key])
    if new["pin"] is not None:                                  # None = keep the PIN as it is
        text = set_line(text, "admin_pin", new["pin"] or None)
    text = set_block(text, "wifi", _wifi_block(config.get("wifi") or {}, new["wifi"]))
    text = set_block(text, "lanes", _lanes_block(config.get("lanes") or [], new["lanes"], new["demo"]))

    check = _load(text)                                         # never write a file the server cannot read
    if check.get("title") != new["title"] or len(check.get("lanes") or []) != len(new["lanes"]) + new["demo"]:
        raise SettingsError("Could not change config.yaml safely; nothing was changed. Use the settings file instead.")
    shutil.copyfile(path, path.with_name(path.name + ".bak"))
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return {"port": new["port"], "pin": new["pin"]}


def save_logo(data: bytes, target: Path) -> None:
    """Any picture -> PNG (transparency kept), at most LOGO_MAX_PX on its longest side."""
    picture = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if picture is None:
        raise SettingsError("The logo must be a picture: PNG or JPG")
    h, w = picture.shape[:2]
    if max(h, w) > LOGO_MAX_PX:
        f = LOGO_MAX_PX / max(h, w)
        picture = cv2.resize(picture, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", picture)
    if not ok:
        raise SettingsError("Could not save the logo")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(buf.tobytes())


# ---- the form ------------------------------------------------------------------------------
def _check(form: dict, config: dict) -> dict:
    def text(key: str, longest: int, needed: bool = False) -> str:
        value = re.sub(r"\s+", " ", str(form.get(key) or "")).strip()
        if needed and not value:
            raise SettingsError(f"Fill in the {LABELS[key]}")
        if len(value) > longest:
            raise SettingsError(f"The {LABELS[key]} is too long (at most {longest} letters)")
        return value

    def number(key: str, low: int, high: int) -> int:
        try:
            value = int(str(form.get(key)).strip())
        except (TypeError, ValueError):
            raise SettingsError(f"The {LABELS[key]} must be a number") from None
        if not low <= value <= high:
            raise SettingsError(f"The {LABELS[key]} must be between {low} and {high}")
        return value

    new = {"title": text("title", 40, needed=True), "subtitle": text("subtitle", 80),
           "keep_days": number("keep_days", 0, 3650), "port": number("port", 80, 65535) if "port" in form else None}
    if new["port"] is not None and 80 < new["port"] < 1024:
        raise SettingsError("Use port 80, or a number from 1024 up (for example 8000)")

    new["pin"] = None
    if form.get("no_pin"):
        new["pin"] = ""
    elif str(form.get("pin") or "").strip():
        pin = str(form["pin"]).strip()
        if not re.fullmatch(r"[0-9A-Za-z]{4,12}", pin):
            raise SettingsError("The PIN must be 4 to 12 digits or letters")
        new["pin"] = pin

    ssid = text("wifi_ssid", 32)
    password = str(form.get("wifi_password") or "")
    if password and not 8 <= len(password) <= 63:
        raise SettingsError("A wifi password has 8 to 63 characters")
    old = config.get("wifi") or {}
    if not ssid:
        password = ""
    elif not password and not form.get("wifi_no_password"):
        password = str(old.get("password") or "") if str(old.get("ssid") or "") == ssid else ""
    new["wifi"] = {"ssid": ssid, "password": password, "show_password": bool(form.get("wifi_show_password"))}

    names = form.get("lane_names") or []
    if isinstance(names, str):
        names = json.loads(names)
    count = number("lanes", 1, MAX_LANES)
    names = [re.sub(r"\s+", " ", str(n or "")).strip() for n in list(names)[:count]]
    names += [""] * (count - len(names))
    for i, name in enumerate(names):
        if len(name) > 30:
            raise SettingsError(f"The name of lane {i + 1} is too long (at most 30 letters)")
    new["lanes"] = [name or f"Lane {i + 1}" for i, name in enumerate(names)]
    new["demo"] = bool(form.get("demo"))
    return new


# ---- blocks of config.yaml -------------------------------------------------------------------
def _wifi_block(old: dict, new: dict) -> list[str]:
    site = str(old.get("site") or "auto")
    lines = ["wifi:", f"  site: {_scalar(site)}" + ("   # the address of this PC" if site == "auto" else "")]
    if new["ssid"]:
        lines.append(f"  ssid: {_scalar(new['ssid'])}")
        if new["password"]:
            lines.append(f"  password: {_scalar(new['password'])}")
        lines.append(f"  show_password: {'true' if new['show_password'] else 'false'}   # also print it under the QR code")
    else:
        lines += ["  # ssid: DVSCAM          # with these two also a QR code to join the wifi (the poster shows the password)",
                  '  # password: "the wifi password"']
    return lines


def _lanes_block(old: list[dict], names: list[str], demo: bool) -> list[str]:
    by_id = {int(l["id"]): l for l in old if "id" in l and not _is_demo(l)}
    lanes = []
    for n, name in enumerate(names, start=1):
        lane = dict(by_id.get(n) or {"id": n, "camera": {"url": f"http://{CAMERA_NET}{100 + n}"}, "exposure": {"ae": -2}})
        lanes.append({"id": n, "name": name, **{k: v for k, v in lane.items() if k not in ("id", "name")}})
    if demo:
        lane = next((l for l in old if _is_demo(l)), None) or {
            "id": 9, "name": "Demo", "camera": {"folder": DEMO_FOLDER, "rotate": "none"}, "exposure": {"ae": -2}}
        lane_id = int(lane.get("id", 9))
        if lane_id <= len(names):                           # taken by a real lane now
            lane_id = 9 if len(names) < 9 else 99
        lanes.append({"id": lane_id, **{k: v for k, v in lane.items() if k != "id"}})
    lines = ["lanes:"]
    for lane in lanes:
        if lane is lanes[-1] and demo:
            lines.append("  # To try it without a camera: photos instead of a lane")
        lines.append("  - " + yaml.safe_dump(lane, default_flow_style=True, sort_keys=False, allow_unicode=True,
                                             width=10_000).strip())
    return lines


def _is_demo(lane: dict) -> bool:
    folder = (lane.get("camera") or {}).get("folder")
    return bool(folder) and Path(str(folder)).name == DEMO_FOLDER


# ---- changing lines in the text, so the comments stay --------------------------------------
def set_line(text: str, key: str, value) -> str:
    """'key: value' at the top level. None = comment the line out. A missing line comes after 'title:'."""
    comment = f"   # {COMMENTS[key]}" if key in COMMENTS else ""
    if value is None:
        line = f'# {key}: "1234"' if key == "admin_pin" else f"# {key}:"
    else:
        line = f"{key}: {_scalar(value)}"
    line = f"{line:<25} {comment.strip()}" if comment else line
    lines = text.splitlines()
    for i, old in enumerate(lines):
        if re.match(rf"^{key}\s*:", old) or (value is not None and re.match(rf"^#\s*{key}\s*:", old)):
            lines[i] = line
            return "\n".join(lines) + "\n"
    if value is None:
        return text
    at = next((i + 1 for i, old in enumerate(lines) if re.match(r"^title\s*:", old)), 0)
    lines.insert(at, line)
    return "\n".join(lines) + "\n"


def set_block(text: str, key: str, block: list[str]) -> str:
    """Replace 'key:' with everything under it (indented lines, '- ' lines of a list, and lines like
    '#   ssid:' that are commented out under it). A missing block is added at the end."""
    lines = text.splitlines()
    start = next((i for i, old in enumerate(lines) if re.match(rf"^#?\s?{key}\s*:", old)), None)
    if start is None:
        return "\n".join(lines + [""] + block) + "\n"
    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t" or lines[end].startswith("-")
                                or re.match(r"^#\s{2,}", lines[end])):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():      # blank lines at the end belong to what follows
        end -= 1
    return "\n".join(lines[:start] + block + lines[end:]) + "\n"


def _scalar(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)          # a JSON string is a YAML string too


def _load(text: str) -> dict:
    try:
        config = yaml.safe_load(text) or {}
    except yaml.YAMLError as e:
        raise SettingsError(f"config.yaml has a mistake; fix it in the settings file first ({e})") from None
    if not isinstance(config, dict):
        raise SettingsError("config.yaml has a mistake; fix it in the settings file first")
    return config
