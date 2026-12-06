"""Languages of the pages for shooters.

English is written in the code itself. Every other language is one file, i18n/<code>.json, that maps
the English text to the translation, plus "_name" (the language's own name for the switch):

    {"_name": "Nederlands", "Series done": "Serie klaar", "{n} new holes": "{n} nieuwe gaten"}

A new language: copy nl.json to <code>.json (two letters, e.g. de.json), translate the values and
restart the server; it shows up in the language switch by itself. For the guide, add
templates/help/<code>.html (otherwise the English guide is shown). tools/check_i18n.py lists what
is still missing. Text in {braces} is filled in by the program: keep it as it is.
A text without a translation is shown in English, so a half-done language still works.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)

DIR = Path(__file__).with_name("i18n")
SOURCE = "en"


def fill(text: str, values: dict) -> str:
    """Put the values into {name} places (only the given names: other braces stay as they are)."""
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


class Languages:
    def __init__(self, folder: Path = DIR):
        self.tables: dict[str, dict[str, str]] = {}
        self.names: dict[str, str] = {SOURCE: "English"}
        for f in sorted(Path(folder).glob("*.json")):
            code = f.stem.lower()
            if not re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{2,8})?", code) or code == SOURCE:
                log.error("Language file %s left out: the name must be a language code like nl.json", f.name)
                continue
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
                    raise ValueError("must be one object of texts")
            except (OSError, ValueError) as e:
                log.error("Language file %s left out: %s", f.name, e)
                continue
            self.names[code] = data.pop("_name", code)
            self.tables[code] = {k: v for k, v in data.items() if not k.startswith("_") and v}

    def pick(self, chosen: str | None, accept) -> str:
        """The language for a request: the one chosen with the switch (a cookie), else the phone's."""
        if chosen in self.names:
            return chosen
        best = accept.best_match(list(self.names)) if accept is not None else None
        if best:
            return best
        # 'nl-NL' or 'nl-BE' on the phone, 'nl' here
        for value, _ in (accept or []):
            short = value.split("-")[0].lower()
            if short in self.names:
                return short
        return SOURCE

    def tr(self, lang: str, text: str, **values) -> str:
        out = self.tables.get(lang, {}).get(text, text)
        return fill(out, values) if values else out

    def table(self, lang: str) -> dict[str, str]:
        """All translations of a language, for the JavaScript on the page (empty for English)."""
        return self.tables.get(lang, {})
