"""Day report (lane page -> Day report): the series of one day, per lane and card, with the photo of every
series, the score, the group, where the group sits, the position, the calibre and the note; for one lane or
one shooter. The page prints as a PDF from the browser (no PDF package needed on the Pi or in Windows)."""
from __future__ import annotations

from datetime import date

from .range import Range


def shooter_of(series: dict) -> dict:
    """Who shot this series: stored with the series (since #49), else only the name stored with the card."""
    sh = (series.get("meta") or {}).get("shooter")
    if sh and sh.get("name"):
        return sh
    return {"name": series["card_shooter"]} if series.get("card_shooter") else {}


def build(rng: Range, day: str | None, lane_id: int | None, shooter: str | None) -> dict:
    """The report of one day: {day, days, lanes, shooters, cards: [{lane_id, card_id, started, target,
    series, common, score, x_count, holes}]}. Filters: one lane, and/or one shooter's series."""
    days = rng.storage.report_days()
    day = day if day in days else (days[0] if days else date.today().isoformat())
    every = rng.storage.series_on(day)
    names = sorted({shooter_of(s).get("name") for s in every} - {None}, key=str.lower)
    chosen = [s for s in every if (not lane_id or s["lane_id"] == lane_id)
              and (not shooter or shooter_of(s).get("name") == shooter)]
    lanes = sorted({s["lane_id"] for s in every})
    return {"day": day, "days": days, "lanes": lanes, "shooters": names, "cards": cards(rng, chosen)}


def cards(rng: Range, series: list[dict]) -> list[dict]:
    """Series (from storage.series_on or match_series, in card order) grouped per card:
    [{lane_id, card_id, started, target, series, common, score, x_count, holes}]."""
    cards: list[dict] = []
    for s in series:
        who = shooter_of(s)
        if not cards or cards[-1]["card_id"] != s["card_id"]:
            meta = s.get("meta") or {}
            target = rng.card_types.get(meta.get("target") or "")
            cards.append({"lane_id": s["lane_id"], "card_id": s["card_id"], "started": s["card_started"],
                          "target": target.name if target else None, "series": []})
        cards[-1]["series"].append({**s, "shooter": who})
    for card in cards:
        # what all series of this card share goes at the top; each series shows what differs from it
        details = [s["shooter"] for s in card["series"]]
        card["common"] = {k: v for k, v in details[0].items() if all(d.get(k) == v for d in details)} if details else {}
        scored = [s["meta"]["score"] for s in card["series"] if s["meta"].get("score") is not None]
        card["score"] = sum(scored) if scored else None
        card["x_count"] = sum(s["meta"].get("x_count") or 0 for s in card["series"])
        card["holes"] = sum(len(s["holes"]) for s in card["series"])
    return cards


# ---- texts: the same lines on the page and in the PDF ------------------------------------------------
POSITIONS = {"prone": "Prone", "sitting": "Sitting", "kneeling": "Kneeling", "standing": "Standing"}


def who(sh: dict, tr) -> str:
    """'Jan · Firearm: Tikka T3x · Ammunition: Lapua 155': the name, then every other detail with its label."""
    labels = {"firearm": tr("Firearm"), "optic": tr("Optic"), "ammo": tr("Ammunition"), "member": tr("Member")}
    parts = [sh["name"]] if sh.get("name") else []
    parts += [f"{labels[k]}: {sh[k]}" for k in labels if sh.get(k)]
    return " · ".join(parts)


def series_lines(s: dict, tr, common: dict) -> list[tuple[str, str]]:
    """Lines under the photo of a series, as (kind, text): kind 'head', 'result', 'offset', 'shooter', 'note'."""
    m = s.get("meta") or {}
    head = [tr("Series {n}", n=s["number"]), s["created"][11:16]]
    pos = tr(POSITIONS[m["position"]]) if m.get("position") in POSITIONS else ""
    if pos and m.get("supported"):
        head.append(tr("{position}, supported", position=pos))
    elif pos or m.get("supported"):
        head.append(pos or tr("Supported"))
    if m.get("calibre") or m.get("hole_mm"):
        head.append(m.get("calibre") or "%g mm" % m["hole_mm"])
    n = len(s["holes"])
    result = [tr("1 new hole") if n == 1 else tr("{n} new holes", n=n)]
    if m.get("score") is not None:
        result.append(tr("score {n}", n=m["score"]) + (f" ({m['x_count']}x)" if m.get("x_count") else ""))
    if m.get("group_mm") is not None:
        size = "%d mm" % round(m["group_mm"])
        if m.get("group_moa") is not None:
            size += " (%.1f MOA, %.2f mrad)" % (m["group_moa"], m["group_mrad"])
        result.append(tr("group {size}", size=size))
    lines = [("head", " · ".join(head)), ("result", " · ".join(result) + (" " + tr("(edited)") if m.get("edited") else ""))]
    if m.get("offset_mm"):
        right, up = m["offset_mm"]
        lines.append(("offset", (tr("Group centre {up} mm high", up="%.0f" % abs(up)) if up >= 0
                                 else tr("Group centre {up} mm low", up="%.0f" % abs(up))) + ", " +
                      (tr("{right} mm right of the bull.", right="%.0f" % abs(right)) if right >= 0
                       else tr("{right} mm left of the bull.", right="%.0f" % abs(right)))))
    own = {k: v for k, v in (s.get("shooter") or {}).items() if common.get(k) != v}
    if own:                    # another shooter, or the same shooter with another firearm, optic or ammunition
        lines.append(("shooter", who(own, tr)))
    if m.get("remark"):
        lines.append(("note", tr("Note: {note}", note=m["remark"])))
    review = m.get("review")
    if review:                 # match: the shooter asked the range officer to look at this series again
        state = {"open": tr("Review asked"), "accepted": tr("Review accepted"), "rejected": tr("Review rejected")}
        lines.append(("note", state.get(review.get("state"), tr("Review asked")) +
                      (": " + review["reason"] if review.get("reason") else "")))
    return lines


def card_lines(card: dict, tr) -> tuple[str, str]:
    """The summary of a card, and the shooter's details that are the same in all its series."""
    n, holes = len(card["series"]), card["holes"]
    parts = [tr("1 series") if n == 1 else tr("{n} series", n=n), tr("1 hole") if holes == 1 else tr("{n} holes", n=holes)]
    if card["score"] is not None:
        parts.append(tr("total score {n}", n=card["score"]) + (f" ({card['x_count']}x)" if card["x_count"] else ""))
    return " · ".join(parts), who(card["common"], tr)
