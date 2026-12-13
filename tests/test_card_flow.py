"""A whole card on lane 1 with the example photos: Set up card, New card, two times Series done, Edit holes."""
from __future__ import annotations

from conftest import CORNERS

# changes from run to run, or a path: left out of the recorded results
VARIABLE = {"seconds", "total_seconds", "kbytes", "annotated", "raw", "created", "image"}


def clean(data):
    if isinstance(data, dict):
        return {k: clean(v) for k, v in data.items() if k not in VARIABLE}
    if isinstance(data, list):
        return [clean(v) for v in data]
    return data


def set_up(client, target: str | None = None) -> dict:
    r = client.post("/api/lanes/1/preview")
    assert r.status_code == 200, r.text
    if target:
        assert client.post("/api/lanes/1/target", json={"target": target}).status_code == 200
    r = client.post("/api/lanes/1/corners", json={"corners": CORNERS})
    assert r.status_code == 200, r.text
    return r.json


def play_card(client) -> list[dict]:
    series = []
    for path in ["/api/lanes/1/card", "/api/lanes/1/series", "/api/lanes/1/series"]:
        r = client.post(path, json={})
        assert r.status_code == 200, r.text
        series.append(r.json)
    return series


def test_preview_finds_the_card(anon, snapshot):
    r = anon.post("/api/lanes/1/preview")
    assert r.status_code == 200
    data = r.json
    assert data["scale"] == 2 and data["auto"]["method"] == "edge"
    snapshot("preview", clean({k: v for k, v in data.items() if k != "image"}))


def test_series_need_a_card(anon):
    assert anon.post("/api/lanes/1/card", json={}).status_code == 409       # no corners yet
    set_up(anon)
    assert anon.post("/api/lanes/1/series", json={}).status_code == 409     # no card yet


def test_whole_card_free_size(anon, snapshot):
    setup = set_up(anon)
    assert setup["px_per_mm"] == 2.5
    card, s1, s2 = play_card(anon)
    assert [len(s["holes"]) for s in (card, s1, s2)] == [0, 2, 5]
    assert [s["number"] for s in (card, s1, s2)] == [0, 1, 2]
    assert all(h["score"] is None for h in s1["holes"] + s2["holes"])     # free size: no score
    snapshot("card_free_size", clean({"setup": setup, "series": [card, s1, s2]}))

    lane = anon.get("/api/lanes/1").json
    assert lane["card_id"] == card["card_id"] and len(lane["series"]) == 3
    snapshot("lane_after_card", clean({k: v for k, v in lane.items() if k != "series"}))


def test_whole_card_with_score(anon, snapshot):
    setup = set_up(anon, "knsa_100m_woerden")
    card, s1, s2 = play_card(anon)
    assert [len(s["holes"]) for s in (s1, s2)] == [2, 5]
    assert all(h["score"] is not None for h in s1["holes"] + s2["holes"])
    snapshot("card_woerden", clean({"setup": setup, "series": [card, s1, s2]}))


def test_edit_holes(anon, snapshot):
    set_up(anon, "knsa_100m_woerden")
    card, s1, s2 = play_card(anon)
    holes = [{"x_mm": h["x_mm"], "y_mm": h["y_mm"]} for h in s1["holes"]][1:] + [{"x_mm": 225.0, "y_mm": 210.0}]
    sid = anon.get("/api/lanes/1").json["series"][1]["id"]
    r = anon.post(f"/api/lanes/1/series/{sid}/holes", json={"holes": holes})
    assert r.status_code == 200, r.text
    snapshot("edit_holes", clean(r.json))
    assert anon.post(f"/api/lanes/1/series/{sid}/holes", json={"holes": [{"x_mm": -5, "y_mm": 10}]}).status_code == 400


def test_calibre_changes_hole_size(anon):
    set_up(anon)
    r = anon.post("/api/lanes/1/calibre", json={"name": ".22 LR", "hole_mm": 5.6})
    assert r.status_code == 200, r.text
    lane = anon.get("/api/lanes/1").json
    assert lane["hole_mm"] == 5.6 and lane["calibre"] == ".22 LR"
    assert anon.post("/api/lanes/1/calibre", json={"hole_mm": 40}).status_code == 400


def test_shooter_is_kept_for_today_and_stored_with_each_series(anon, app):
    set_up(anon)
    assert anon.post("/api/lanes/1/shooter", json={"firearm": "Tikka"}).status_code == 400     # no name
    r = anon.post("/api/lanes/1/shooter", json={"name": " Jan ", "firearm": "Tikka T3x", "optic": "", "x": "y"})
    assert r.status_code == 200 and r.json["shooter"] == {"name": "Jan", "firearm": "Tikka T3x"}
    assert anon.get("/api/lanes/1").json["shooter"] == {"name": "Jan", "firearm": "Tikka T3x"}
    assert [l["shooter"] for l in anon.get("/api/lanes").json] == ["Jan", None]
    series = play_card(anon)
    assert all(s["meta"]["shooter"]["name"] == "Jan" for s in series)
    # another shooter on the same card: from the next series on
    anon.post("/api/lanes/1/shooter", json={"name": "Piet"})
    assert anon.post("/api/lanes/1/series", json={}).json["meta"]["shooter"] == {"name": "Piet"}
    # nobody: empty fields
    assert anon.post("/api/lanes/1/shooter", json={}).json["shooter"] is None
    assert "shooter" not in anon.post("/api/lanes/1/series", json={}).json["meta"]


def test_shooter_of_yesterday_no_longer_counts(anon, app):
    from server.range import Range
    assert Range.lane_shooter({"shooter": {"name": "Jan", "day": "2000-01-01"}}) is None
    assert Range.lane_shooter({"shooter": None}) is None


def test_position_and_note_per_series(anon):
    set_up(anon)
    assert anon.post("/api/lanes/1/position", json={"position": "lying"}).status_code == 400
    assert anon.post("/api/lanes/1/position", json={"position": "bench"}).status_code == 400
    r = anon.post("/api/lanes/1/position", json={"position": "prone", "supported": True})
    assert r.json == {"position": "prone", "supported": True}
    lane = anon.get("/api/lanes/1").json
    assert lane["position"] == "prone" and lane["supported"] is True
    played = play_card(anon)
    assert all(s["meta"]["position"] == "prone" and s["meta"]["supported"] for s in played[1:])
    card, s1, s2 = anon.get("/api/lanes/1").json["series"]
    # a note, later too; empty removes it; the holes stay as they were
    r = anon.post(f"/api/lanes/1/series/{s1['id']}/remark", json={"remark": "  wind  from the left "})
    assert r.status_code == 200 and r.json["meta"]["remark"] == "wind from the left"
    lane = anon.get("/api/lanes/1").json
    assert lane["series"][1]["meta"]["remark"] == "wind from the left" and len(lane["series"][1]["holes"]) == 2
    # Edit holes keeps the note and the position
    holes = lane["series"][1]["holes"]
    edited = anon.post(f"/api/lanes/1/series/{s1['id']}/holes", json={"holes": holes}).json
    assert edited["meta"]["remark"] == "wind from the left" and edited["meta"]["position"] == "prone"
    r = anon.post(f"/api/lanes/1/series/{s1['id']}/remark", json={"remark": ""})
    assert "remark" not in r.json["meta"]
    assert anon.post(f"/api/lanes/1/series/{card['id']}/remark", json={"remark": "x"}).status_code == 409   # clean card
    anon.post("/api/lanes/1/position", json={"position": ""})
    meta = anon.post("/api/lanes/1/series", json={}).json["meta"]
    assert "position" not in meta and "supported" not in meta


def test_day_report(anon):
    assert anon.get("/report").status_code == 200                          # nothing shot yet
    set_up(anon)
    anon.post("/api/lanes/1/shooter", json={"name": "Jan", "firearm": "Tikka"})
    anon.post("/api/lanes/1/position", json={"position": "prone", "supported": True})
    play_card(anon)
    s1 = anon.get("/api/lanes/1").json["series"][1]
    anon.post(f"/api/lanes/1/series/{s1['id']}/remark", json={"remark": "gusty wind"})
    page = anon.get("/report?lane=1", headers={"Accept-Language": "en"}).get_data(as_text=True)
    assert "Jan · Firearm: Tikka" in page and "Prone, supported" in page and "Note: gusty wind" in page
    assert page.count("<figure>") == 2 and "2 new holes" in page and "5 new holes" in page
    assert "<figure>" not in anon.get("/report?shooter=Piet").get_data(as_text=True)
    assert "<figure>" not in anon.get("/report?lane=2").get_data(as_text=True)
    assert anon.get("/report?day=1999-01-01").status_code == 200           # unknown day: the newest
    r = anon.get("/report.pdf?lane=1")
    assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
    assert "dvscam-" in r.headers["Content-Disposition"] and "lane1" in r.headers["Content-Disposition"]
    assert anon.get("/report.pdf?shooter=Piet").data.startswith(b"%PDF")    # no series: one page that says so
    # the same shooter changes ammunition on this card: the card keeps what is shared, the series show the change
    anon.post("/api/lanes/1/shooter", json={"name": "Jan", "firearm": "Tikka", "ammo": "Lapua 155"})
    anon.post("/api/lanes/1/series", json={})
    page = anon.get("/report?lane=1", headers={"Accept-Language": "en"}).get_data(as_text=True)
    head = page.split('class="report-shooter">')[1].split("<")[0]
    assert head == "Jan · Firearm: Tikka" and page.count("Ammunition: Lapua 155") == 1


def test_new_card_starts_again(anon):
    set_up(anon)
    first = play_card(anon)
    second = play_card(anon)
    assert second[0]["card_id"] == first[0]["card_id"] + 1
    assert [len(s["holes"]) for s in second] == [0, 2, 5]
