"""The wifi network this PC is on, with the password Windows keeps for it (for flashing a camera)."""
from __future__ import annotations

import ctypes
import logging
import xml.etree.ElementTree as ET
from ctypes import wintypes

log = logging.getLogger("dvscam.windows")


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]


class InterfaceInfo(ctypes.Structure):
    _fields_ = [("guid", GUID), ("description", ctypes.c_wchar * 256), ("state", ctypes.c_uint)]


class SSID(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("name", ctypes.c_char * 32)]


class Connection(ctypes.Structure):              # the first part of WLAN_CONNECTION_ATTRIBUTES
    _fields_ = [("state", ctypes.c_uint), ("mode", ctypes.c_uint), ("profile", ctypes.c_wchar * 256), ("ssid", SSID)]


CONNECTED, QUERY_CONNECTION, QUERY_CHANNEL, PLAINTEXT_KEY = 1, 7, 8, 4


def current() -> dict | None:
    """{"ssid", "password" (None = Windows does not give it), "band": "2.4"/"5"}, or None without wifi."""
    try:
        return _current()
    except Exception:                            # no wifi card, or Windows refuses: the user can type it
        log.info("Wifi network of this PC not read", exc_info=True)
        return None


def _current() -> dict | None:
    api = ctypes.WinDLL("wlanapi")
    api.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    api.WlanFreeMemory.restype = None
    api.WlanQueryInterface.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), ctypes.c_uint, ctypes.c_void_p,
                                       ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    api.WlanGetProfile.argtypes = [wintypes.HANDLE, ctypes.POINTER(GUID), wintypes.LPCWSTR, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    api.WlanEnumInterfaces.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    api.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    handle, version = wintypes.HANDLE(), wintypes.DWORD()
    if api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
        return None
    interfaces = ctypes.c_void_p()
    try:
        if api.WlanEnumInterfaces(handle, None, ctypes.byref(interfaces)):
            return None
        count = ctypes.c_ulong.from_address(interfaces.value).value
        for info in (InterfaceInfo * count).from_address(interfaces.value + 8):
            if info.state == CONNECTED:
                return _network(api, handle, info.guid)
        return None
    finally:
        if interfaces:
            api.WlanFreeMemory(interfaces)
        api.WlanCloseHandle(handle, None)


def _query(api, handle, guid, what: int, kind):
    """A copy of what Windows says about this connection, or None."""
    size, data = wintypes.DWORD(), ctypes.c_void_p()
    if api.WlanQueryInterface(handle, ctypes.byref(guid), what, None, ctypes.byref(size), ctypes.byref(data), None):
        return None
    try:
        return kind.from_buffer_copy(ctypes.string_at(data, ctypes.sizeof(kind)))
    finally:
        api.WlanFreeMemory(data)


def _network(api, handle, guid) -> dict | None:
    connection = _query(api, handle, guid, QUERY_CONNECTION, Connection)
    if connection is None:
        return None
    raw = ctypes.string_at(ctypes.addressof(connection.ssid) + SSID.name.offset, connection.ssid.length)
    channel = _query(api, handle, guid, QUERY_CHANNEL, ctypes.c_ulong)

    password = None
    xml, flags = ctypes.c_void_p(), wintypes.DWORD(PLAINTEXT_KEY)
    if not api.WlanGetProfile(handle, ctypes.byref(guid), connection.profile, None, ctypes.byref(xml),
                              ctypes.byref(flags), None):
        try:
            root = ET.fromstring(ctypes.wstring_at(xml))
            key = next((e for e in root.iter() if e.tag.endswith("}sharedKey")), None)
            if key is not None:
                values = {e.tag.rsplit("}", 1)[-1]: e.text for e in key}
                if values.get("protected") == "false":
                    password = values.get("keyMaterial")
        finally:
            api.WlanFreeMemory(xml)
    return {"ssid": raw.decode("utf-8", "replace"), "password": password,
            "band": None if channel is None else "2.4" if channel.value <= 14 else "5"}
