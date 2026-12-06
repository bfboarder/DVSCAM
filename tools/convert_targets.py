"""Turn a card list with Dutch keys (knsa_targets.json) into server/targets.json (English keys).

Usage: python tools/convert_targets.py knsa_targets.json [server/targets.json]

Only the keys are translated. Free text (names, notes) stays as it is, so check it afterwards:
everything in the repo is English. Card sizes are [width, height] in mm.
"""
import json
import sys
from pathlib import Path

KEYS = {
    "uitleg": "explanation", "bronnen": "sources", "eenheid": "unit", "nog_niet_gevonden": "not_found_yet",
    "naam": "name", "knsa_nr": "knsa_no", "afstand_m": "distance_m", "ringen": "rings",
    "binnentien": "inner_ten", "zwart_diameter": "black_diameter", "zwart_ringen": "black_rings",
    "kleur_10": "ten_colour", "ringlijn": "ring_line", "kaart": "card", "visuelen": "visuals",
    "opmerkingen": "notes", "bron": "source", "prioriteit": "priority", "gecontroleerd": "checked",
    "opdruk": "print", "past_in": "fits_in", "tien": "ten", "max_score": "max_score",
    "buiten_label": "outside_label", "x_regel": "x_rule",
    "ringen_relatief_reglement": "rings_as_in_rules",
}
STATUS = {"officieel": "official", "gecontroleerd": "checked", "afgeleid": "derived"}


def convert(value, top=False):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k == "status" and isinstance(v, str):
                out[k] = next((e for d, e in STATUS.items() if v.startswith(d)), v)
            else:
                out[KEYS.get(k, k)] = convert(v)
        return out
    if isinstance(value, list):
        return [convert(v) for v in value]
    return value


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1])
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "server" / "targets.json"
    data = convert(json.loads(src.read_text(encoding="utf-8")))
    for t in data.get("targets", []):
        # the insert card: a hole outside it lands on the mother card, not a miss
        if t.get("fits_in") and "outside_label" not in t:
            t["outside_label"] = "outside insert"
        unknown = [k for k in t if k not in set(KEYS.values()) | {"id", "disciplines", "status"}]
        if unknown:
            print(f"{t.get('id')}: unknown keys kept as they are: {', '.join(unknown)}")
    dst.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from server import targets
    print(f"Written {dst}: {len(targets.load(dst))} of {len(data.get('targets', []))} card types pass the checks")


if __name__ == "__main__":
    main()
