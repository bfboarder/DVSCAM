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


def make(rng, data: dict, tr, lane_names: dict, subtitle: str) -> bytes:
    """data: report.build(...). Returns the PDF."""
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
    brand = rng.brand
    logo = rng.logo_path if brand.get("logo") and rng.logo_path.is_file() else None
    title = tr("Day report") + " · " + data["day"]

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
        canvas.drawString(14 * mm, 9 * mm, " · ".join(p for p in (subtitle, data["day"]) if p))
        canvas.drawRightString(width - 14 * mm, 9 * mm, tr("Page {n}", n=doc.page))
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=30 * mm,
                            bottomMargin=16 * mm, title=title, author=brand.get("title") or rng.title)
    col = (doc.width - 6 * mm) / 2
    story: list = []
    if not data["cards"]:
        story.append(Paragraph(_esc(tr("No series on this day.")), styles["empty"]))
    for card in data["cards"]:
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
        several = len(card["shooters"]) > 1
        cells = []
        for s in card["series"]:
            parts = [_photo(rng.data_dir / (s["annotated_path"] or s["raw_path"]), col - 8), Spacer(1, 2 * mm)]
            for kind, text in report.series_lines(s, tr, several):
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
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()
