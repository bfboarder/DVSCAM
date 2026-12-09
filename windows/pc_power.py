"""Is this PC ready for a session? Mains power, battery, and what closing the lid does (start page)."""
from __future__ import annotations

import ctypes
import logging
import uuid
from ctypes import wintypes

log = logging.getLogger("dvscam.windows")

SUB_BUTTONS = uuid.UUID("4f971e89-eebd-4455-a8de-9e59040e7347")
LID_ACTION = uuid.UUID("5ca83367-6e45-459f-a27b-476b1d01c936")
LID_WORDS = {0: "nothing", 1: "sleep", 2: "hibernate", 3: "shut down"}


class PowerStatus(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                ("saver", ctypes.c_ubyte), ("life", wintypes.DWORD), ("full_life", wintypes.DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    @classmethod
    def of(cls, u: uuid.UUID) -> "GUID":
        g = cls()
        g.data[:] = list(u.bytes_le)
        return g


def state() -> dict:
    """{"mains": True/False/None, "battery": percent or None (no battery), "lid": {"ac": word, "dc": word} or None}"""
    result = {"mains": None, "battery": None, "lid": None}
    try:
        s = PowerStatus()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            result["mains"] = {0: False, 1: True}.get(s.ac)
            no_battery = s.flag == 128 or s.flag == 255
            result["battery"] = None if no_battery or s.percent == 255 else int(s.percent)
    except Exception:
        log.info("Power status not read", exc_info=True)
    if result["battery"] is not None:                          # only a laptop has a lid
        try:
            result["lid"] = _lid()
        except Exception:
            log.info("Lid setting not read", exc_info=True)
    return result


def _lid() -> dict | None:
    power = ctypes.WinDLL("powrprof")
    scheme = ctypes.POINTER(GUID)()
    if power.PowerGetActiveScheme(None, ctypes.byref(scheme)):
        return None
    try:
        sub, setting = GUID.of(SUB_BUTTONS), GUID.of(LID_ACTION)
        values = {}
        for key, read in (("ac", power.PowerReadACValueIndex), ("dc", power.PowerReadDCValueIndex)):
            value = wintypes.DWORD()
            if read(None, scheme, ctypes.byref(sub), ctypes.byref(setting), ctypes.byref(value)) == 0:
                values[key] = LID_WORDS.get(value.value, "something else")
        return values or None
    finally:
        ctypes.windll.kernel32.LocalFree(scheme)


if __name__ == "__main__":
    print(state())
