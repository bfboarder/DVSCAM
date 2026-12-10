"""Check the translations of the pages for shooters (server/i18n/<code>.json).

    python tools/check_i18n.py            # every language: what is missing, what is no longer used
    python tools/check_i18n.py --new de   # start a new language: server/i18n/de.json with all texts, empty

The texts are collected from the code: _("...") in the templates, T("...") in the JavaScript,
tr("...") and abort(code, "...") in the Python files of server/, problem("...") in server/targets.py, and the card
names in server/targets.json.
An empty translation counts as missing (the page then shows the English text).
Exit code 1 when a language misses texts, so it can run before a release.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server"
I18N = SERVER / "i18n"

STRING = r'"((?:[^"\\]|\\.)*)"'


def _unescape(s: str) -> str:
    return json.loads(f'"{s}"')


def collect() -> dict[str, str]:
    """Every text that can be translated -> where it was found (first place)."""
    found: dict[str, str] = {}

    def add(text: str, where: str) -> None:
        if text.strip():
            found.setdefault(text, where)

    for f in sorted((SERVER / "templates").rglob("*.html")):
        if f.parent.name == "help":
            continue                                    # the guide is one file per language
        for m in re.finditer(r"\b(?:_|T|say)\(\s*" + STRING, f.read_text(encoding="utf-8")):   # T(): script; say(): poster
            add(_unescape(m.group(1)), f.relative_to(ROOT).as_posix())
    for f in sorted((SERVER / "static").glob("*.js")):
        for m in re.finditer(r"\bT\(\s*" + STRING, f.read_text(encoding="utf-8")):
            add(_unescape(m.group(1)), f.relative_to(ROOT).as_posix())
    nodes = [(f.relative_to(ROOT).as_posix(), n) for f in sorted(SERVER.rglob("*.py"))
             for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))]
    for where, node in nodes:
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        args = node.args
        if node.func.id == "problem" and args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str):
            add(args[0].value, where)
        if node.func.id == "tr" and args and isinstance(args[0], ast.Constant) and isinstance(args[0].value, str):
            add(args[0].value, where)
        if node.func.id == "abort" and len(args) > 1 and isinstance(args[1], ast.Constant) and isinstance(args[1].value, str):
            add(args[1].value, where)
    data = json.loads((SERVER / "targets.json").read_text(encoding="utf-8"))
    for t in data.get("targets") or []:
        for key in ("name", "outside_label"):
            if t.get(key):
                add(t[key], "server/targets.json")
    return found


def placeholders(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", text))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--new", metavar="CODE", help="make server/i18n/CODE.json with all texts to translate")
    args = ap.parse_args()
    texts = collect()

    if args.new:
        code = args.new.lower()
        out = I18N / f"{code}.json"
        if out.exists():
            print(f"{out.relative_to(ROOT)} already exists")
            return 1
        out.write_text(json.dumps({"_name": "", **{t: "" for t in texts}}, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
        print(f"Made {out.relative_to(ROOT)} with {len(texts)} texts. Fill in \"_name\" (the language's own name)")
        print(f"and the translations; for the guide, copy server/templates/help/en.html to help/{code}.html.")
        return 0

    bad = False
    files = sorted(I18N.glob("*.json"))
    if not files:
        print("No languages in server/i18n/ (only English)")
    for f in files:
        table = json.loads(f.read_text(encoding="utf-8"))
        name = table.get("_name") or f.stem
        missing = [t for t in texts if not table.get(t)]
        unused = [k for k in table if not k.startswith("_") and k not in texts]
        wrong = [k for k, v in table.items() if v and not k.startswith("_") and placeholders(k) != placeholders(v)]
        help_page = (SERVER / "templates" / "help" / f"{f.stem}.html").is_file()
        print(f"{f.stem} ({name}): {len(texts) - len(missing)} of {len(texts)} texts translated"
              + ("" if help_page else "; no guide (help/%s.html), the English one is shown" % f.stem))
        for t in missing:
            print(f"  missing: {t!r}  ({texts[t]})")
        for k in wrong:
            print(f"  other {{names}} than the English text: {k!r} -> {table[k]!r}")
        for k in unused:
            print(f"  no longer used: {k!r}")
        bad |= bool(missing or wrong)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
