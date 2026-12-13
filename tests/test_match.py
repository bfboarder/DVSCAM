"""Match mode (#52): the range officer starts and stops the series of the match lanes; the shooters cannot."""
from __future__ import annotations

from conftest import CORNERS


def set_up_lane_1(client) -> None:
    assert client.post("/api/lanes/1/preview").status_code == 200
    assert client.post("/api/lanes/1/corners", json={"corners": CORNERS}).status_code == 200


def test_match_needs_the_pin(anon):
    assert anon.post("/api/match", json={"lanes": [1]}).status_code == 401
    assert anon.post("/api/match/series/start").status_code == 401
    assert anon.get("/match").status_code == 302                     # to the login page
    assert anon.get("/api/match").json is None                       # no match yet
    assert anon.get("/match/results").status_code == 200


def test_match_needs_a_set_up_card(admin):
    r = admin.post("/api/match", json={"lanes": [1]})
    assert r.status_code == 409 and "Set up the card" in r.json["error"]
    assert admin.post("/api/match", json={"lanes": []}).status_code == 409


def test_whole_match(admin, anon):
    set_up_lane_1(admin)
    assert anon.post("/api/lanes/1/shooter", json={"name": "Jan"}).status_code == 200
    r = admin.post("/api/match", json={"name": "Club evening", "lanes": [1]})
    assert r.status_code == 200, r.text
    assert r.json["state"] == "between" and r.json["series"] == 0 and r.json["lanes"] == [1]
    assert admin.post("/api/match", json={"lanes": [1]}).status_code == 409        # one at a time

    # the lane is locked for the shooter, and shows the match
    lane = anon.get("/api/lanes/1").json
    assert lane["match"]["name"] == "Club evening" and lane["match"]["state"] == "between"
    assert anon.post("/api/lanes/1/series", json={}).status_code == 409
    assert anon.post("/api/lanes/1/card", json={}).status_code == 409
    assert anon.post("/api/lanes/1/corners", json={"corners": CORNERS}).status_code == 409

    assert admin.post("/api/match/series/stop").status_code == 409                 # nothing running yet
    totals = []
    for number in (1, 2):
        r = admin.post("/api/match/series/start")
        assert r.json["state"] == "shooting" and r.json["series"] == number
        assert anon.get("/api/lanes/1").json["match"]["state"] == "shooting"
        r = admin.post("/api/match/series/stop")
        assert r.status_code == 200, r.text
        assert r.json["state"] == "between" and r.json["failed"] == []
        totals.append(r.json["results"][0]["holes"])
    assert totals == [2, 7]
    row = anon.get("/api/match").json["results"][0]
    assert row["shooter"] == "Jan" and row["lane"] == "Lane 1"
    assert [s["holes"] for s in row["series"].values()] == [2, 5]
    assert row["score"] is None and row["rank"] is None                            # free size: no score

    # disputed holes: only the range officer, and the totals follow
    series_id = row["series"]["2"]["id"]
    holes = anon.get("/api/lanes/1").json["series"][-1]["holes"]
    assert anon.post(f"/api/lanes/1/series/{series_id}/holes", json={"holes": holes[:4]}).status_code == 409
    assert admin.post(f"/api/lanes/1/series/{series_id}/holes", json={"holes": holes[:4]}).status_code == 200
    assert anon.get("/api/match").json["results"][0]["holes"] == 6

    pdf = anon.get("/match/results.pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")

    r = admin.post("/api/match/end")
    assert r.json["state"] == "ended" and r.json["ended"]
    assert anon.get("/api/lanes/1").json["match"] is None
    assert anon.post("/api/lanes/1/series", json={}).status_code == 200            # the lane is free again
    assert anon.get("/api/match").json["state"] == "ended"                         # the results stay


def test_camera_offline_is_bad_luck(admin, app):
    """Lane 2 has no camera: the match goes on, lane 2 has no photo for that series."""
    set_up_lane_1(admin)
    storage = app.extensions["dvscam"].range.storage
    storage.set_corners(2, CORNERS)
    r = admin.post("/api/match", json={"lanes": [1, 2]})
    assert r.status_code == 200, r.text
    admin.post("/api/match/series/start")
    r = admin.post("/api/match/series/stop")
    assert r.json["failed"] == [2]
    rows = {row["lane_id"]: row for row in r.json["results"]}
    assert rows[1]["holes"] == 2 and rows[2]["series"]["1"] == {"missed": True}
