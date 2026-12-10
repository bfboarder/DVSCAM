"""Card recognition on the reference photos in testdata/cards (taken with a real camera; not in git, so
these tests are skipped where the photos are missing). A photo is named <card type>__<anything>.jpg; the
.json next to it is the answer of /api/lanes/N/preview, with the card's corners."""
from __future__ import annotations

import json
import math

import cv2
import numpy as np
import pytest

from conftest import REPO
from server import recognise, targets

# these look the same as another card (air pistol / 25 m precision, Woerden insert / 25 m rapid fire)
SAME_DRAWING = {"issf_10m_air_pistol", "knsa_100m_woerden_insert"}
PHOTOS = sorted(p for p in (REPO / "testdata" / "cards").glob("*.jpg") if p.with_suffix(".json").exists())


@pytest.fixture(scope="module")
def card_types():
    return {tid: t for tid, t in targets.load().items() if t.recognise}


@pytest.mark.skipif(not PHOTOS, reason="no reference photos in testdata/cards")
@pytest.mark.parametrize("photo", PHOTOS, ids=lambda p: p.stem)
def test_set_up_card_recognises_the_type(photo, card_types, snapshot):
    expected = photo.stem.split("__")[0]
    gray = cv2.imread(str(photo), cv2.IMREAD_GRAYSCALE)
    corners = json.loads(photo.with_suffix(".json").read_text())["auto"]["corners"]
    best, matches = recognise.recognise_framed(gray, corners, card_types)
    if expected in SAME_DRAWING:
        # the same drawing as another card, only bigger or smaller: without the scale of an earlier set-up
        # it stays undecided (and nothing is changed); with that scale it is found
        assert best is None and expected in [m.target.id for m in matches[:2]]
        w, h = card_types[expected].card          # the scale an earlier set-up of this card would have stored
        earlier = math.sqrt(cv2.contourArea(np.float32(corners)) / (w * h))
        scale = recognise.recognise_framed(gray, corners, card_types, earlier)[0]
        assert scale is not None and scale.target.id == expected
    else:
        assert best is not None and best.target.id == expected


@pytest.mark.skipif(not PHOTOS, reason="no reference photos in testdata/cards")
def test_no_card_is_not_recognised(card_types):
    """The example photos are a made-up card: the recognition must not fail on it."""
    gray = cv2.imread(str(REPO / "examples" / "01_clean.jpg"), cv2.IMREAD_GRAYSCALE)[::2, ::2]
    recognise.recognise(gray, 2.5 / 2, card_types)
