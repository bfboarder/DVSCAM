"""The day report as a real PDF (report.pdf): the club's name and logo in a dark band at the top, per card a
heading, per series its photo with the lines under it, two photos side by side. Made with reportlab
(Raspberry Pi: apt install python3-reportlab; in the Windows version it is included). Without reportlab
the report page prints from the browser instead (available() is then False)."""
from __future__ import annotations

import io
from pathlib import Path

import cv2

from . import report

try:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (CondPageBreak, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
                                    Table, TableStyle)
    from reportlab.lib.utils import ImageReader
except ImportError:                     # pragma: no cover - only on a Pi without python3-reportlab
    A4 = None

INK = "#1f2937"
DARK = "#18232e"
ACCENT = "#f08a3c"
MUTED = "#5b6472"
LINE = "#e4e0d6"
PHOTO_PX = 900                          # photos are made smaller: a report of 20 series stays a few MB


def available() -> bool:
    return A4 is not None


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _photo(path: Path, width: float) -> "Image | Paragraph":
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        return Paragraph("–")
    h, w = img.shape[:2]
    if max(h, w) > PHOTO_PX:
        f = PHOTO_PX / max(h, w)
        img = cv2.resize(img, (round(w * f), round(h * f)), interpolation=cv2.INTER_AREA)
        h, w = img.shape[:2]
    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 82])
    return Image(io.BytesIO(jpg.tobytes()), width=width, height=width * h / w)


def _styles() -> dict:
    styles = {
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12.5, leading=15, textColor=colors.white),
        "shooter": ParagraphStyle("sh", fontName="Helvetica-Bold", fontSize=10, leading=13, textColor=colors.HexColor(INK)),
        "sum": ParagraphStyle("sum", fontName="Helvetica", fontSize=9.5, leading=12, textColor=colors.HexColor(MUTED)),
        "head": ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=9, leading=11.5, textColor=colors.HexColor(INK)),
        "line": ParagraphStyle("line", fontName="Helvetica", fontSize=8.5, leading=11, textColor=colors.HexColor(INK)),
        "note": ParagraphStyle("note", fontName="Helvetica-Oblique", fontSize=8.5, leading=11, textColor=colors.HexColor(ACCENT)),
        "empty": ParagraphStyle("empty", fontName="Helvetica", fontSize=11, leading=14),
    }
    styles["result"] = styles["offset"] = styles["shooter_line"] = styles["line"]
    return styles


def _page(rng, tr, title: str, footer: str):
    """Draws the dark band with the logo and the club's name at the top of every page, and the footer."""
    brand = rng.brand
    logo = rng.logo_path if brand.get("logo") and rng.logo_path.is_file() else None

    def page(canvas, doc):
        width, height = A4
        canvas.saveState()
        band = 22 * mm
        canvas.setFillColor(colors.HexColor(DARK))
        canvas.rect(0, height - band, width, band, stroke=0, fill=1)
        canvas.setFillColor(colors.HexColor(ACCENT))
        canvas.rect(0, height - band - 1.2 * mm, width, 1.2 * mm, stroke=0, fill=1)
        x = 14 * mm
        if logo:
            try:
                reader = ImageReader(str(logo))
                iw, ih = reader.getSize()
                size = 15 * mm
                w = size * iw / ih if ih else size
                canvas.drawImage(reader, x, height - band + (band - size) / 2, width=w, height=size, mask="auto")
                x += w + 5 * mm
            except Exception:                          # a logo that cannot be read: no logo
                pass
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 15)
        canvas.drawString(x, height - 10 * mm, brand.get("title") or rng.title)
        canvas.setFont("Helvetica", 10)
        canvas.drawString(x, height - 16 * mm, " · ".join(p for p in (brand.get("subtitle"), title) if p))
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(14 * mm, 9 * mm, footer)
        canvas.drawRightString(width - 14 * mm, 9 * mm, tr("Page {n}", n=doc.page))
        canvas.restoreState()
    return page


def _document(rng, buf, title: str):
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=30 * mm,
                             bottomMargin=16 * mm, title=title, author=rng.brand.get("title") or rng.title)


def make(rng, data: dict, tr, lane_names: dict, subtitle: str) -> bytes:
    """data: report.build(...). Returns the PDF."""
    styles = _styles()
    title = tr("Day report") + " · " + data["day"]
    buf = io.BytesIO()
    doc = _document(rng, buf, title)
    story: list = []
    if not data["cards"]:
        story.append(Paragraph(_esc(tr("No series on this day.")), styles["empty"]))
    story += _cards(rng, data["cards"], tr, lane_names, styles, doc)
    doc.build(story, onFirstPage=_page(rng, tr, title, " · ".join(p for p in (subtitle, data["day"]) if p)),
              onLaterPages=_page(rng, tr, title, " · ".join(p for p in (subtitle, data["day"]) if p)))
    return buf.getvalue()


def _cards(rng, cards: list[dict], tr, lane_names: dict, styles: dict, doc) -> list:
    """Per card a heading bar, the shooter and the totals, then the photo of every series, two side by side."""
    col = (doc.width - 6 * mm) / 2
    story: list = []
    for card in cards:
        name = lane_names.get(card["lane_id"]) or tr("Lane {n}", n=card["lane_id"])
        heading = " · ".join(p for p in (name, tr("card of {time}", time=card["started"][11:16]),
                                         tr(card["target"]) if card["target"] else None) if p)
        bar = Table([[Paragraph(_esc(heading), styles["h2"])]], colWidths=[doc.width])
        bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(DARK)),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 5),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LINEBELOW", (0, 0), (-1, -1), 2, colors.HexColor(ACCENT))]))
        summary, one = report.card_lines(card, tr)
        top = [bar, Spacer(1, 2 * mm)]
        if one:
            top.append(Paragraph(_esc(one), styles["shooter"]))
        top += [Paragraph(_esc(summary), styles["sum"]), Spacer(1, 3 * mm)]
        cells = []
        for s in card["series"]:
            parts = [_photo(rng.data_dir / (s["annotated_path"] or s["raw_path"]), col - 8), Spacer(1, 2 * mm)]
            for kind, text in report.series_lines(s, tr, card["common"]):
                parts.append(Paragraph(_esc(text), styles["head" if kind == "head" else "note" if kind == "note" else "line"]))
            cells.append(parts)
        rows = [cells[i:i + 2] + [""] * (2 - len(cells[i:i + 2])) for i in range(0, len(cells), 2)]
        grid = Table(rows, colWidths=[col, col], hAlign="LEFT", spaceBefore=0)
        grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]
                                 + [("BOX", (c, r), (c, r), 0.6, colors.HexColor(LINE))
                                    for r, row in enumerate(rows) for c, cell in enumerate(row) if cell]))
        # a heading only at the bottom of a page, with its photos on the next: start on the next page instead
        story.append(CondPageBreak(125 * mm))
        story.append(KeepTogether(top))
        story.append(grid)
        story.append(Spacer(1, 6 * mm))
    return story


def make_match(rng, status: dict, tr, lane_names: dict, footer: str) -> bytes:
    """The results of a match (matches.status()): the ranking with the score per series, then per lane the
    photos of its series."""
    styles = _styles()
    day = status["started"][:10]
    title = " · ".join(p for p in (tr("Match"), status["name"], day) if p)
    buf = io.BytesIO()
    doc = _document(rng, buf, title)
    numbers = list(range(1, status["series"] + 1))
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=9, leading=11, textColor=colors.HexColor(INK))
    bold = ParagraphStyle("cellb", parent=cell, fontName="Helvetica-Bold")
    white = ParagraphStyle("cellw", parent=bold, textColor=colors.white)
    scored = any(r["score"] is not None for r in status["results"])
    head = [Paragraph(_esc(t), white) for t in ["#", tr("Lane"), tr("Shooter")]
            + [tr("S{n}", n=n) for n in numbers] + [tr("Total") if scored else tr("Holes"), "X" if scored else ""]]
    rows = [head]
    for r in status["results"]:
        per = []
        for n in numbers:
            s = r["series"].get(str(n))
            per.append("" if not s else "–" if s.get("missed") else str(s["holes"]) if not scored
                       else ("0" if not s.get("holes") else "") if s.get("score") is None else str(s["score"]))
        total = (str(r["score"]) if r["score"] is not None else "") if scored else str(r["holes"])
        rows.append([Paragraph(str(r["rank"] or ""), bold), Paragraph(_esc(lane_names.get(r["lane_id"]) or str(r["lane_id"])), cell),
                     Paragraph(_esc(r["shooter"] or "–"), bold)] + [Paragraph(p, cell) for p in per]
                    + [Paragraph(total, bold), Paragraph(str(r["x_count"] or "") if scored else "", cell)])
    fixed = 9 * mm + 22 * mm + 16 * mm + 10 * mm
    shooter_w = max(doc.width - fixed - 13 * mm * len(numbers), 35 * mm)
    widths = [9 * mm, 22 * mm, shooter_w] + [13 * mm] * len(numbers) + [16 * mm, 10 * mm]
    table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(DARK)),
                               ("LINEBELOW", (0, 0), (-1, 0), 2, colors.HexColor(ACCENT)),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f4ef")]),
                               ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor(LINE)),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    heading = ParagraphStyle("mh", fontName="Helvetica-Bold", fontSize=16, leading=20, textColor=colors.HexColor(INK))
    when = tr("Started {time}", time=status["started"][11:16])
    if status["ended"]:
        when += " · " + tr("ended {time}", time=status["ended"][11:16])
    story: list = [Paragraph(_esc(status["name"] or tr("Match")), heading),
                   Paragraph(_esc(" · ".join((day, when, tr("{n} series", n=status["series"])))), styles["sum"]),
                   Spacer(1, 4 * mm), table, Spacer(1, 8 * mm)]
    series = [s for s in rng.storage.match_series(status["id"]) if s["number"] > 0]
    story += _cards(rng, report.cards(rng, series), tr, lane_names, styles, doc)
    page = _page(rng, tr, title, " · ".join(p for p in (footer, day) if p))
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
