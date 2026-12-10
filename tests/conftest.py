"""Shared test set-up: a server with a test config in a temporary folder.

Lane 1 uses the example photos (examples/) as its camera, lane 2 a camera address where nothing answers.
Run from the repo folder:  python -m pytest
Update the recorded results (tests/snapshots) after a change in behaviour that is meant:  UPDATE_SNAPSHOTS=1 python -m pytest
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / "examples"
SNAPSHOTS = Path(__file__).resolve().parent / "snapshots"
PIN = "1234"
# card corners of the example photos (examples/README.md)
CORNERS = [[700, 300], [1900, 320], [2050, 1650], [560, 1620]]


def write_config(folder: Path, extra: str = "") -> Path:
    path = folder / "config.yaml"
    path.write_text(f"""title: Test range
admin_pin: "{PIN}"
data_dir: {(folder / 'data').as_posix()}
wifi:
  ssid: TESTNET
  password: "testtest1"
  site: http://192.168.0.1
lanes:
  - id: 1
    name: Lane 1
    camera:
      folder: {EXAMPLES.as_posix()}
  - id: 2
    name: Lane 2
    camera:
      url: http://127.0.0.1:9
      timeout: 2
{extra}""", encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def not_a_service(monkeypatch):
    """Tests run as a plain program: systemd sets INVOCATION_ID (also on the GitHub runner), and then the
    server thinks it is the Pi service (Settings, restart)."""
    monkeypatch.delenv("INVOCATION_ID", raising=False)


@pytest.fixture
def config_file(tmp_path) -> Path:
    return write_config(tmp_path)


@pytest.fixture
def app(config_file):
    from server.app import create_app
    app = create_app(str(config_file))
    app.config["TESTING"] = True
    return app


@pytest.fixture
def anon(app):
    """A visitor without the PIN (a shooter)."""
    return app.test_client()


@pytest.fixture
def admin(app):
    """A visitor who typed the PIN (the range officer)."""
    client = app.test_client()
    assert client.post("/admin/login", data={"pin": PIN}).status_code == 302
    return client


# ---- recorded results ----------------------------------------------------------------------------
TOLERANCE = 1.0          # numbers may differ this much: OpenCV on the Pi (4.10) and on a PC (5.x) differ a little


def _same(a, b, where: str, problems: list[str]) -> None:
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None or isinstance(a, str) or isinstance(b, str):
        if a != b:
            problems.append(f"{where}: {a!r} != {b!r}")
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if not math.isclose(a, b, abs_tol=TOLERANCE, rel_tol=0.02):
            problems.append(f"{where}: {a!r} != {b!r}")
    elif isinstance(a, dict) and isinstance(b, dict):
        for key in sorted(set(a) | set(b)):
            if key not in a or key not in b:
                problems.append(f"{where}.{key}: only in {'now' if key in a else 'recorded'}")
            else:
                _same(a[key], b[key], f"{where}.{key}", problems)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            problems.append(f"{where}: {len(a)} items now, {len(b)} recorded")
        for i, (x, y) in enumerate(zip(a, b)):
            _same(x, y, f"{where}[{i}]", problems)
    elif a != b:
        problems.append(f"{where}: {a!r} != {b!r}")


@pytest.fixture
def snapshot():
    """snapshot(name, data): data must match tests/snapshots/<name>.json (numbers within TOLERANCE)."""
    def check(name: str, data) -> None:
        path = SNAPSHOTS / f"{name}.json"
        data = json.loads(json.dumps(data))
        if os.environ.get("UPDATE_SNAPSHOTS") or not path.exists():
            SNAPSHOTS.mkdir(exist_ok=True)
            path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            return
        problems: list[str] = []
        _same(data, json.loads(path.read_text(encoding="utf-8")), name, problems)
        assert not problems, "\n".join(problems[:30])
    return check
