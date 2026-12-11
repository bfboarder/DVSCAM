"""Make a printable PDF of the range guide or the quick card (A4), with Edge or Chrome (headless).

    python docs/kit/make_pdf.py docs/kit/range_guide.md range_guide.pdf
    python docs/kit/make_pdf.py docs/kit/quick_card.md quick_card.pdf --card
    python docs/kit/make_pdf.py my_guide_nl.md handleiding.pdf --lang nl --logo branding/logo.png --subtitle "My club"

Needs: pip install markdown, and Microsoft Edge or Google Chrome. Pictures in the text (![..](file)) are put
inside the PDF. --card makes everything smaller, to fit one page (to laminate).
"""
from __future__ import annotations

import argparse
import base64
import mimetypes
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import markdown

BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            "microsoft-edge", "google-chrome", "chromium", "chromium-browser"]

CSS = """
@page { size: A4; margin: 16mm 16mm 18mm;
        @bottom-right { content: counter(page) " / " counter(pages); font: 8pt sans-serif; color: #777; } }
body { font: 10.5pt/1.45 'Segoe UI', Arial, sans-serif; color: #1d2833; margin: 0; }
header { display: flex; gap: 16px; align-items: center; background: #22303d; color: #fff;
         border-bottom: 4px solid #f08a3c; padding: 14px 18px; margin-bottom: 16px; -webkit-print-color-adjust: exact; }
header img { height: 56px; }
header h1 { font-size: 20pt; margin: 0; line-height: 1.15; border: 0; }
header p { margin: 3px 0 0; }
h1 { display: none; }
h2 { font-size: 14pt; border-bottom: 2px solid #f08a3c; padding-bottom: 3px; margin: 20px 0 8px; break-after: avoid; }
h3 { font-size: 11.5pt; margin: 14px 0 4px; break-after: avoid; }
p, ul, ol { margin: 6px 0; } li { margin: 3px 0; }
p:has(+ul), p:has(+ol), p:has(+table) { break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; }
td, th { border: 1px solid #cfd4d8; padding: 5px 8px; text-align: left; vertical-align: top; }
th { background: #eef0f1; -webkit-print-color-adjust: exact; }
tr, li, img { break-inside: avoid; }
td:first-child { width: 32%; }
code { font: 9pt Consolas, monospace; background: #f1f2f2; padding: 0 2px; -webkit-print-color-adjust: exact; }
img { max-width: 100%; max-height: 90mm; display: block; margin: 8px auto; }
a { color: inherit; text-decoration: none; }
"""

CARD_CSS = """
@page { margin: 10mm 12mm; @bottom-right { content: none; } }
body { font-size: 12.5pt; line-height: 1.35; }
header { padding: 8px 14px; margin-bottom: 8px; } header img { height: 44px; } header h1 { font-size: 18pt; }
h2 { font-size: 14pt; margin: 10px 0 4px; }
p, ul, ol { margin: 3px 0; } li { margin: 2px 0; } td, th { padding: 3px 6px; }
ol { padding-left: 30px; } ol li::marker { font-weight: 700; color: #c0631d; }
"""


def browser() -> str:
    for b in BROWSERS:
        found = b if Path(b).is_file() else shutil.which(b)
        if found:
            return found
    sys.exit("Edge or Chrome is needed to make the PDF")


def inline_pictures(html: str, base: Path) -> str:
    def one(m: re.Match) -> str:
        src = m.group(2)
        if src.startswith(("http:", "https:", "data:")):
            return m.group(0)
        path = (base / src).resolve()
        kind = mimetypes.guess_type(path.name)[0] or "image/png"
        return f'{m.group(1)}data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"'
    return re.sub(r'(<img[^>]*?src=")([^"]+)"', one, html)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", type=Path)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--card", action="store_true", help="smaller, to fit one page")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--logo", type=Path, help="picture at the top left")
    ap.add_argument("--subtitle", default="", help="under the title, e.g. the name of the club")
    args = ap.parse_args()

    text = args.source.read_text(encoding="utf-8")
    title = re.search(r"^# (.+)$", text, re.M).group(1)
    body = markdown.markdown(text, extensions=["tables", "sane_lists"])
    body = inline_pictures(body, args.source.parent)
    logo = ""
    if args.logo:
        logo = f'<img src="data:image/png;base64,{base64.b64encode(args.logo.read_bytes()).decode()}" alt="">'
    subtitle = " · ".join(s for s in (args.subtitle, date.today().strftime("%d-%m-%Y")) if s)
    css = CSS + (CARD_CSS if args.card else "")
    page = (f'<!doctype html><html lang="{args.lang}"><meta charset="utf-8"><title>{title}</title><style>{css}</style>'
            f'<header>{logo}<div><h1 style="display:block">{title}</h1><p>{subtitle}</p></div></header>{body}')

    with tempfile.TemporaryDirectory() as work:
        html = Path(work) / "page.html"
        html.write_text(page, encoding="utf-8")
        out = Path(work) / "page.pdf"
        subprocess.run([browser(), "--headless=new", "--disable-gpu", f"--user-data-dir={work}/profile",
                        "--no-pdf-header-footer", f"--print-to-pdf={out}", html.as_uri()],
                       check=True, capture_output=True)
        for _ in range(60):                       # Edge can return before the file is complete
            if out.exists() and out.stat().st_size:
                break
            time.sleep(0.5)
        time.sleep(1)
        args.pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out, args.pdf)
    print(f"{args.pdf}")


if __name__ == "__main__":
    main()
