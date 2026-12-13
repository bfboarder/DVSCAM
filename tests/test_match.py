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
    lanes = {x["id"]: x["match"] for x in anon.get("/api/lanes").json}
    assert lanes[1] == "between" and lanes[2] is None                              # badge on the start page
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


def test_review(admin, anon):
    """The shooter asks for a review of a match series; the range officer sees it and decides."""
    set_up_lane_1(admin)
    admin.post("/api/match", json={"lanes": [1]})
    admin.post("/api/match/series/start")
    row = admin.post("/api/match/series/stop").json["results"][0]
    series_id = row["series"]["1"]["id"]
    clean_id = anon.get("/api/lanes/1").json["series"][0]["id"]
    assert anon.post(f"/api/lanes/1/series/{clean_id}/review", json={"reason": "x"}).status_code == 404
    r = anon.post(f"/api/lanes/1/series/{series_id}/review", json={"reason": "  hole 2   is two holes "})
    assert r.status_code == 200 and r.json["meta"]["review"]["reason"] == "hole 2 is two holes"
    status = anon.get("/api/match").json
    assert status["reviews"][0]["state"] == "open" and status["reviews"][0]["lane"] == "Lane 1"
    assert status["results"][0]["series"]["1"]["review"] == "open"
    assert status["results"][0]["photo"]
    assert anon.post(f"/api/match/review/{series_id}", json={"decision": "accepted"}).status_code == 401
    assert admin.post(f"/api/match/review/{series_id}", json={"decision": "maybe"}).status_code == 400
    r = admin.post(f"/api/match/review/{series_id}", json={"decision": "accepted"})
    assert r.json["reviews"][0]["state"] == "accepted"
    assert anon.get("/api/lanes/1").json["series"][-1]["meta"]["review"]["state"] == "accepted"
    admin.post("/api/match/end")
    assert anon.post(f"/api/lanes/1/series/{series_id}/review", json={"reason": "x"}).status_code == 409


def test_match_pages(admin, anon):
    set_up_lane_1(admin)
    admin.post("/api/match", json={"lanes": [1]})
    for path in ("/match/watch", "/match/results", "/match"):
        assert admin.get(path).status_code == 200, path
    assert anon.get("/match/watch").status_code == 200
    assert anon.get("/api/lanes/1").json["admin"] is False
    assert admin.get("/api/lanes/1").json["admin"] is True


def test_range_officer_guide(anon):
    for lang, word in (("nl", "Herbeoordeling"), ("en", "Review")):
        anon.set_cookie("lang", lang)
        r = anon.get("/match/help")
        assert r.status_code == 200 and word in r.text


def test_series_and_shots(admin, anon):
    """Optional number of series and shots per series: shown, editable, and a warning when the holes differ."""
    set_up_lane_1(admin)
    assert admin.post("/api/match", json={"lanes": [1], "planned_series": "x"}).status_code == 400
    r = admin.post("/api/match", json={"lanes": [1], "planned_series": 3, "shots": 5})
    assert r.json["planned_series"] == 3 and r.json["shots"] == 5
    assert anon.get("/api/lanes/1").json["match"]["shots"] == 5
    admin.post("/api/match/series/start")
    row = admin.post("/api/match/series/stop").json["results"][0]
    assert row["series"]["1"]["holes"] == 2 and row["series"]["1"]["count_off"] is True
    r = admin.post("/api/match/settings", json={"planned_series": 2, "shots": 2})
    assert r.json["planned_series"] == 2 and r.json["results"][0]["series"]["1"]["count_off"] is False
    r = admin.post("/api/match/settings", json={"planned_series": None, "shots": ""})
    assert r.json["planned_series"] is None and r.json["shots"] is None
    assert anon.post("/api/match/settings", json={"shots": 5}).status_code == 401


def test_end_during_a_series(admin, anon):
    """Ending while shooting drops that series; a new match can start right after on the same lanes."""
    set_up_lane_1(admin)
    admin.post("/api/match", json={"name": "A", "lanes": [1]})
    admin.post("/api/match/series/start")
    admin.post("/api/match/series/stop")
    admin.post("/api/match/series/start")
    r = admin.post("/api/match/end")
    assert r.json["state"] == "ended" and r.json["series"] == 1
    r = admin.post("/api/match", json={"name": "B", "lanes": [1]})
    assert r.status_code == 200 and r.json["name"] == "B" and r.json["series"] == 0


def test_review_with_marks(admin, anon):
    """The shooter taps where it is wrong; the marks go with the review, a reason is not needed then."""
    set_up_lane_1(admin)
    admin.post("/api/match", json={"lanes": [1]})
    admin.post("/api/match/series/start")
    series_id = admin.post("/api/match/series/stop").json["results"][0]["series"]["1"]["id"]
    url = f"/api/lanes/1/series/{series_id}/review"
    assert anon.post(url, json={"reason": "", "marks": []}).status_code == 400
    assert anon.post(url, json={"marks": [{"x": 1}]}).status_code == 400
    r = anon.post(url, json={"marks": [{"x_mm": 10.04, "y_mm": -3}, {"x_mm": 0, "y_mm": 0}]})
    assert r.status_code == 200, r.text
    assert r.json["meta"]["review"]["marks"] == [{"x_mm": 10.0, "y_mm": -3.0}, {"x_mm": 0.0, "y_mm": 0.0}]
    assert anon.get("/api/match").json["reviews"][0]["marks"]


def test_no_position_in_a_match(admin, anon):
    """The position is agreed before a match: a match series does not take the lane's position."""
    set_up_lane_1(admin)
    assert anon.post("/api/lanes/1/position", json={"position": "prone", "supported": True}).status_code == 200
    admin.post("/api/match", json={"lanes": [1]})
    admin.post("/api/match/series/start")
    admin.post("/api/match/series/stop")
    meta = anon.get("/api/lanes/1").json["series"][-1]["meta"]
    assert meta["match"]["series"] == 1 and "position" not in meta and "supported" not in meta


def test_match_needs_a_pin_set(app, admin):
    """Without a PIN everybody counts as the range officer and could edit their own holes: no match then."""
    set_up_lane_1(admin)
    app.extensions["dvscam"].range.admin_pin = ""
    r = admin.post("/api/match", json={"lanes": [1]})
    assert r.status_code == 409 and "PIN" in r.json["error"]
    assert "disabled" in admin.get("/match").get_data(as_text=True).split('id="btn-start"')[1].split(">")[0]
