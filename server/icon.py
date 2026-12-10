"""The square app icon for a phone's home screen and the Windows tray: the club's logo, or a simple target."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def make_icon(size: int, logo: Path | None) -> bytes:
    """Square app icon: the logo on the dark header colour, or a simple target without a logo."""
    bg = (0x2e, 0x23, 0x18)                                   # #18232e in BGR
    icon = np.zeros((size, size, 3), np.uint8)
    icon[:] = bg
    picture = cv2.imread(str(logo), cv2.IMREAD_UNCHANGED) if logo else None
    if picture is not None:
        if picture.ndim == 2:
            picture = cv2.cvtColor(picture, cv2.COLOR_GRAY2BGRA)
        elif picture.shape[2] == 3:
            picture = cv2.cvtColor(picture, cv2.COLOR_BGR2BGRA)
        h, w = picture.shape[:2]
        f = size * 0.78 / max(h, w)                           # margin, so round icon masks do not cut it
        picture = cv2.resize(picture, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA)
        h, w = picture.shape[:2]
        y, x = (size - h) // 2, (size - w) // 2
        alpha = picture[:, :, 3:4].astype(np.float32) / 255
        area = icon[y:y + h, x:x + w].astype(np.float32)
        icon[y:y + h, x:x + w] = (picture[:, :, :3] * alpha + area * (1 - alpha)).astype(np.uint8)
    else:
        c = size // 2
        cv2.circle(icon, (c, c), int(size * 0.36), (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(icon, (c, c), int(size * 0.22), (30, 30, 30), -1, cv2.LINE_AA)
        cv2.circle(icon, (c, c), int(size * 0.07), (60, 140, 240), -1, cv2.LINE_AA)
    ok, buf = cv2.imencode(".png", icon)
    return buf.tobytes()
