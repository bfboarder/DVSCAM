"""Load config.yaml (copy config.example.yaml to get started)."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

from .vision import CardSpec

# config.yaml, data/ and branding/ are here: next to server/, or in DVSCAM_HOME (the Windows version)
ROOT = Path(os.environ.get("DVSCAM_HOME") or Path(__file__).resolve().parent.parent)


def load_config(path: str | Path | None = None) -> dict:
    path = Path(path) if path else ROOT / "config.yaml"
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found. Copy config.example.yaml to config.yaml and edit it."
        )
    with path.open(encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}

    card = config.get("card", {})
    config["card_spec"] = CardSpec(
        width_mm=card.get("width_mm", 450),
        height_mm=card.get("height_mm", 420),
        px_per_mm=card.get("px_per_mm", 2.0),
    )
    data_dir = Path(config.get("data_dir", "data"))
    config["data_dir"] = data_dir if data_dir.is_absolute() else ROOT / data_dir
    for lane in config.get("lanes", []):
        cam = lane.get("camera", {})
        if "folder" in cam and not Path(cam["folder"]).is_absolute():
            cam["folder"] = str(ROOT / cam["folder"])
    return config
