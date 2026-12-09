from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                KeepTogether, PageBreak, Flowable)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping
from reportlab.graphics.shapes import Drawing, Rect, String, Line, Polygon, Circle

HERE = __import__("pathlib").Path(__file__).resolve().parent
F = str(HERE / "fonts") + "/"
pdfmetrics.registerFont(TTFont("Sans", F + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Sans-Bold", F + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Sans-It", F + "DejaVuSans-Oblique.ttf"))
addMapping("Sans", 0, 0, "Sans"); addMapping("Sans", 1, 0, "Sans-Bold"); addMapping("Sans", 0, 1, "Sans-It")

ORANGE = colors.HexColor("#E8832A")
DARK = colors.HexColor("#2B2B2B")
GREY = colors.HexColor("#6B6B6B")
LIGHT = colors.HexColor("#F6F2EC")
LINE = colors.HexColor("#DDD6CC")
BLUE = colors.HexColor("#3D6E9E")

body = ParagraphStyle("body", fontName="Sans", fontSize=10, leading=15, textColor=DARK, spaceAfter=6)
lead = ParagraphStyle("lead", parent=body, fontSize=11.5, leading=17)
small = ParagraphStyle("small", parent=body, fontSize=8.8, leading=12.5, textColor=GREY)
h1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=28, leading=33, textColor=DARK, spaceAfter=4)
sub = ParagraphStyle("sub", fontName="Sans", fontSize=13, leading=18, textColor=GREY, spaceAfter=18)
h2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=15, leading=20, textColor=DARK, spaceBefore=16, spaceAfter=6,
                    keepWithNext=1)
h3 = ParagraphStyle("h3", fontName="Sans-Bold", fontSize=11, leading=15, textColor=DARK, spaceBefore=8, spaceAfter=3,
                    keepWithNext=1)
cell = ParagraphStyle("cell", parent=body, fontSize=9.2, leading=12.5, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Sans-Bold")
bullet = ParagraphStyle("bullet", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=3)
callout = ParagraphStyle("callout", parent=body, fontSize=10, leading=14.5, textColor=DARK, spaceAfter=0)


def bullets(items):
    return [Paragraph(t, bullet, bulletText="•") for t in items]


def numbered(items):
    return [Paragraph(t, bullet, bulletText=f"{i}.") for i, t in enumerate(items, 1)]


def table(rows, widths, header=True):
    data = [[Paragraph(c, cellb if (header and i == 0) else cell) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
          ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
          ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), LIGHT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, ORANGE)]
    t.setStyle(TableStyle(st))
    return t


def box(text):
    t = Table([[Paragraph(text, callout)]], colWidths=[170 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                           ("LINEBEFORE", (0, 0), (0, -1), 3, ORANGE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return t


# ------------------------------------------------------------------ diagrams
def arrow(d, x1, y1, x2, y2, col=GREY, label=None, w=1.2):
    d.add(Line(x1, y1, x2, y2, strokeColor=col, strokeWidth=w))
    import math
    a = math.atan2(y2 - y1, x2 - x1)
    L = 6
    p1 = (x2 - L * math.cos(a - 0.4), y2 - L * math.sin(a - 0.4))
    p2 = (x2 - L * math.cos(a + 0.4), y2 - L * math.sin(a + 0.4))
    d.add(Polygon([x2, y2, p1[0], p1[1], p2[0], p2[1]], fillColor=col, strokeColor=col))
    if label:
        d.add(String((x1 + x2) / 2, (y1 + y2) / 2 + 5, label, fontName="Sans", fontSize=7.5,
                     fillColor=GREY, textAnchor="middle"))


def node(d, x, y, w, h, title, lines, fill=colors.white, edge=DARK):
    d.add(Rect(x, y, w, h, rx=5, ry=5, fillColor=fill, strokeColor=edge, strokeWidth=0.9))
    d.add(String(x + w / 2, y + h - 14, title, fontName="Sans-Bold", fontSize=9, fillColor=DARK, textAnchor="middle"))
    for i, l in enumerate(lines):
        d.add(String(x + w / 2, y + h - 27 - i * 10.5, l, fontName="Sans", fontSize=7.5, fillColor=GREY,
                     textAnchor="middle"))


from reportlab.platypus import Image

IMG = str(HERE / "img") + "/"
cap = ParagraphStyle("cap", parent=body, fontSize=8.3, leading=11, textColor=GREY, spaceAfter=0, alignment=1)


def img(name, width):
    from reportlab.lib.utils import ImageReader
    iw, ih = ImageReader(IMG + name).getSize()
    return Image(IMG + name, width=width, height=width * ih / iw)


def figure_row(items, total=170 * mm, gap=5 * mm, caption=None, same_height=False):
    """items: [(file, caption)] side by side, one caption under each. same_height: scale to equal heights."""
    from reportlab.lib.utils import ImageReader
    n = len(items)
    avail = total - gap * n
    if same_height:
        ratios = [(lambda wh: wh[0] / wh[1])(ImageReader(IMG + f).getSize()) for f, _ in items]
        widths = [avail * r / sum(ratios) for r in ratios]
    else:
        widths = [avail / n] * n
    row = [img(f, w) for (f, _), w in zip(items, widths)]
    caps = [Paragraph(c, cap) for _, c in items]
    t = Table([row, caps], colWidths=[w + gap for w in widths])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (0, 0), (-1, 0), "CENTER"),
                           ("LEFTPADDING", (0, 0), (-1, -1), gap / 2), ("RIGHTPADDING", (0, 0), (-1, -1), gap / 2),
                           ("TOPPADDING", (0, 1), (-1, 1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    out = [t]
    if caption:
        out += [Spacer(1, 4), Paragraph(caption, small)]
    return KeepTogether(out)


def architecture():
    W, H = 482, 230
    d = Drawing(W, H)
    d.add(String(70, H - 10, "At the targets (100 m)", fontName="Sans-Bold", fontSize=8.5, fillColor=ORANGE,
                 textAnchor="middle"))
    ys = [H - 70, H - 140, H - 215]
    for y, lab in zip(ys, ["Lane 1", "Lane 2", "Lane 6"]):
        node(d, 10, y, 120, 52, f"DVS CAM · {lab}", ["ESP32-S3 + OV5640", "12 mm M12 · 4×AA NiMH"])
    d.add(String(70, H - 152, "⋮", fontName="Sans-Bold", fontSize=12, fillColor=GREY, textAnchor="middle"))
    px, py, pw, ph = 200, 62, 140, 116
    d.add(String(px + pw / 2, H - 10, "Base unit (~50 m)", fontName="Sans-Bold", fontSize=8.5, fillColor=ORANGE,
                 textAnchor="middle"))
    node(d, px, py, pw, ph, "Raspberry Pi 5 or laptop", ["own wifi: Pi as access point,", "or a travel router",
                                               "web server (Flask)", "detection (OpenCV)", "storage (SQLite)"],
         fill=LIGHT, edge=ORANGE)
    for y in ys:
        arrow(d, 130, y + 26, px, py + ph / 2)
    d.add(String(136, 10, "wifi 2.4 GHz · JPEG on request", fontName="Sans", fontSize=7.5, fillColor=GREY,
                 textAnchor="start"))
    cx = 390
    node(d, cx, 140, 88, 40, "Screen", ["kiosk at the line"])
    node(d, cx, 85, 88, 40, "Phone", ["browser, per lane"])
    node(d, cx, 30, 88, 40, "PC / tablet", ["setup and testing"])
    for y in (160, 105, 50):
        arrow(d, px + pw, py + ph / 2, cx, y)
    return d


def pipeline():
    steps = ["Photo", "Find\ncard", "Straigh-\nten", "Align", "Match\nbrightness",
             "Difference\n(per area)", "Threshold\n+ shape", "New\nholes"]
    W, H = 482, 70
    d = Drawing(W, H)
    n = len(steps)
    bw = 52
    gap = (W - n * bw) / (n - 1)
    for i, s_ in enumerate(steps):
        x = i * (bw + gap)
        fill = LIGHT if i not in (0, n - 1) else colors.white
        edge = ORANGE if i == n - 1 else DARK
        d.add(Rect(x, 12, bw, 46, rx=5, ry=5, fillColor=fill, strokeColor=edge, strokeWidth=0.9))
        parts = s_.split("\n")
        for j, part in enumerate(parts):
            d.add(String(x + bw / 2, 39 - j * 11 + (5 if len(parts) == 1 else 0), part, fontName="Sans",
                         fontSize=7.3, fillColor=DARK, textAnchor="middle"))
        if i < n - 1:
            arrow(d, x + bw + 1, 35, x + bw + gap - 1, 35)
    return d


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Sans", 8)
    canvas.setFillColor(GREY)
    canvas.drawString(20 * mm, 12 * mm, "DVS CAM – white paper, version 0.5 (prototype), 9 December 2026")
    canvas.drawRightString(190 * mm, 12 * mm, f"{doc.page}")
    canvas.setStrokeColor(ORANGE); canvas.setLineWidth(2)
    canvas.line(20 * mm, 285 * mm, 190 * mm, 285 * mm)
    canvas.restoreState()


def eur(x):
    return "€%.2f" % x


# prices of the parts bought for the prototype
BOARD, LENS, HOLDER, CELL, CHARGER = 35.88 / 2, 4.00, 9.99 / 4, 23.41 / 16, 13.99
per_lane = BOARD + LENS + HOLDER + 4 * CELL

W = 170 * mm
s = []
s.append(Spacer(1, 16 * mm))
s.append(Paragraph("DVS CAM", h1))
s.append(Paragraph("A low-cost camera per lane that shows new bullet holes automatically – "
                   "no walking, no cables, no changes to the range", sub))
s.append(box("<b>Summary.</b> On a 100 m indoor range, shooters walk back and forth after every series to look at "
             "their card. DVS CAM puts a small wifi camera on the floor in front of each card. After every series "
             "the shooter taps <b>Series done</b>; a computer at the line (a Raspberry Pi or a Windows laptop) compares the new photo with the previous one and "
             "marks only the <b>new holes</b>, with the score per hole. The result shows on a screen at the line or on the shooter's own "
             "phone. The system runs on AA batteries and its own wifi network, needs no changes "
             f"to the range and costs about <b>€{round(per_lane)} per lane</b> in parts. In the first shooting tests with .177 "
             "it found <b>11 out of 11</b> and <b>12 out of 12</b> holes, with no false hits, and a first demo on the real "
             "range went well. The project is open source."))
s.append(Spacer(1, 10))
s.append(table([
    ["Feature", "Value (prototype)"],
    ["Camera per lane", "ESP32-S3 N16R8 with OV5640, 5 MP (2560 × 1920), on the 2.4 GHz wifi"],
    ["Lens", "M12 × 0.5, 12 mm (F2.0), in a 3D-printed lens extender"],
    ["Placement", "On the floor, ~2.5 m in front of the card and 50 cm beside the lane centre, aimed up"],
    ["Time per series", "~4.5 s from button to result (Raspberry Pi 5), of which ~4.3 s is taking and sending the photo"],
    ["Resolution on the card", "3.0 px/mm measured at 2.5 m, sharp across the whole 45 × 42 cm card"],
    ["Smallest calibre", ".177 / 4.5 mm; tested: 11 out of 11 and 12 out of 12 holes found, also in the black"],
    ["Camera power", "4 × AA NiMH (2800 mAh), straight on 5 V, no converter; ~226 mA on average"],
    ["Base unit", "Raspberry Pi 5 with a 10.1\" touchscreen, or a Windows laptop with a one-file installer"],
    ["Network", "Own 2.4 GHz wifi, separate from the internet: the Pi as access point, or a travel router on AA batteries"],
    ["Operation", "Web browser: screen at the line, phone or PC – no app needed. English and Dutch"],
    ["Scoring", "Score per hole for 10 standard card types; the card type is recognised automatically"],
    ["Changes to the range", "None: no cables, lines or winches"],
    ["Licence", "Open source: AGPL v3 (software), CC BY-SA 4.0 (3D files)"],
], [50 * mm, W - 50 * mm]))
s.append(PageBreak())

# ---------------------------------------------------------------- 1
s.append(Paragraph("1. The problem", h2))
s.append(Paragraph("At 100 m you cannot see bullet holes with the naked eye, and often not well through the "
                   "scope either. Anyone who wants to know where their shots went walks to the card and back after "
                   "every series: 200 m per series, and the whole range has to stop for it. With 6 lanes and several "
                   "series per evening, that costs a lot of time and keeps interrupting the shooting.", body))
s.append(Paragraph("Existing solutions are either expensive (electronic scoring systems, target carriers on "
                   "rails or cables) or need changes to the range. On a shared indoor range with a "
                   "concrete floor, that is usually not possible.", body))
s.append(Paragraph("Starting points", h3))
s += bullets([
    "Indoor range, 6 lanes in one open space ~10 m wide, concrete floor.",
    "<b>Nothing on the range changes</b>: no cables, lines, winches or rails.",
    "Standard 100 m card of 45 × 42 cm, centre at 1300 mm; smaller cards must work too.",
    "Calibres from .177 (4.5 mm).",
    "Cheap, safe (no lithium batteries at the targets) and buildable with a 3D printer.",
    "Works on its own: no internet or club network needed.",
])

# ---------------------------------------------------------------- 2
s.append(Paragraph("2. The solution", h2))
s.append(Paragraph("Instead of bringing the card to the shooter, DVS CAM brings an <b>image</b> of "
                   "the card to the shooter. Earlier ideas with a moving target carrier (laser or "
                   "line guided) were explored and dropped: too complex for a range without guidance. What "
                   "shooters really want to know is <i>where the new holes are</i> – and a camera can "
                   "show that.", body))
s.append(Paragraph("How it works for the shooter", h3))
s += numbered([
    "Hang a clean card and tap <b>New card</b>. The camera takes a reference photo, recognises the card type "
    "and measures the black bull or bulls. A different card can be set up by the shooter (<b>Set up card</b>).",
    "Shoot a series and tap <b>Series done</b>.",
    "Within seconds the card appears with the new holes marked in orange, numbered and scored. Holes from "
    "earlier series are blue dots; swipe over the photo to look back at earlier series.",
    "Below the card: the group size in mm (and in MOA and mrad), and the scope correction in clicks "
    "to move the group onto the bull. A false or missed hole can be fixed by tapping (<b>Edit holes</b>).",
    "Repeat until the card is full; then a new card.",
])
s.append(Paragraph("Others can watch along on their own phone: a QR code opens a watch-only page for the lane "
                   "that updates by itself after every series.", body))

# ---------------------------------------------------------------- 3
s.append(KeepTogether([Paragraph("3. System design", h2), architecture()]))
s.append(Spacer(1, 6))
s.append(Paragraph("The system consists of <b>simple cameras</b> and <b>one smart base unit</b>. The cameras only "
                   "do what they must: take a photo when asked and send it over wifi. All the "
                   "computing happens in the base unit. That keeps the cameras cheap, frugal and easy to "
                   "replace, and every improvement to the detection is in one place.", body))

s.append(Paragraph("DVS CAM (per lane)", h3))
s.append(table([
    ["Part", "Choice", "Notes"],
    ["Microcontroller", "ESP32-S3, 16 MB flash, 8 MB PSRAM (N16R8)", "Built-in wifi, enough memory for 5 MP images"],
    ["Camera", "OV5640, 5 MP, 24-pin DVP", "Makes greyscale JPEG itself; the ESP does not need to compress"],
    ["Firmware", "Arduino/C (PlatformIO)", "Camera only on during a photo; adjusts the JPEG quality itself "
     "so the image always fits in memory"],
    ["Lens", "M12 × 0.5, 12 mm (F2.0), in a 3D-printed lens extender", "Narrow field: 3.0 px/mm at 2.5 m, sharp "
     "across the whole card. The extender makes focusing possible."],
    ["Antenna", "PCB antenna, or an external antenna on an IPEX pigtail", "The external antenna gives more range, but the small "
     "IPEX connector is fragile: secure it with hot glue"],
    ["Power", "4 × AA NiMH 2800 mAh, straight on the 5 V pin", "4.0–5.6 V fits without a converter; safe, "
     "available everywhere and charged separately"],
    ["Housing", "3D print (PETG), upright", "Base with a tilting head, antenna on top, USB at the bottom; on the floor "
     "beside the line of fire. Printed and tested"],
], [30 * mm, 56 * mm, W - 86 * mm]))

s.append(Paragraph("Base unit", h3))
s.append(Paragraph("The same server software runs on two kinds of base unit.", body))
s += bullets([
    "<b>Raspberry Pi</b> (my own setup): a Raspberry Pi 5 with a 10.1\" touchscreen at the firing line, on Raspberry Pi OS (Trixie). "
    "The software runs as a systemd service on port 80. The computing takes only ~0.2 s per series; a Pi 3B+ "
    "(~1.5 s) works too and is the spare. A 10,000 mAh power bank lasts a 2-hour session.",
    "<b>Windows laptop</b> (for other clubs): a laptop is usually there already, and a Pi costs money and some know-how. "
    "One Setup file installs everything; an icon by the clock opens the website. A Settings page sets the club name, logo, "
    "lanes and PIN, a new camera is flashed from the browser over USB, cameras that get a new address are found by themselves, "
    "and a check on the start page warns about a missing charger, sleep when the lid closes, or the wrong wifi.",
])
s.append(Paragraph("<b>Wifi.</b> There is no network on the range: the Pi creates its own wifi network (access point) "
                   "on 2.4 GHz, the only band the ESP32 supports. The Pi's built-in antenna is small "
                   "and there is no connector for an external antenna. So a "
                   "<b>USB wifi adapter with an external antenna</b> on an extension cable is added, with a MediaTek chip "
                   "(for example MT7921AU, MT7610U or MT7612U) that works as an access point under Linux without extra "
                   "drivers; it must be in a USB 2 port, because USB 3 disturbs 2.4 GHz. Each camera gets a fixed address derived from its lane number. "
                   "A laptop cannot do this well, so for the Windows version a small <b>travel router</b> (2.4 GHz, under 2 W, 5 V) "
                   "stands halfway down the range against the side wall, on a box with 4 × AA NiMH batteries: no lithium on the range "
                   "and no soldering. A Signal page shows the signal of every camera while placing the router and the cameras.", body))

# ---------------------------------------------------------------- 4
s.append(KeepTogether([Paragraph("4. How the detection works", h2),
                       Paragraph("The software does not look for holes as such, but for <b>changes</b> between two photos "
                                 "of the same card. Everything that was already on the card – print, rings, earlier holes – "
                                 "drops out that way.", body), pipeline()]))
s.append(Spacer(1, 4))
s += bullets([
    "<b>Find the card.</b> The software first looks for the black bull, which tells it how large the card is in the image. "
    "Then it looks for the four card edges at that distance, fits straight lines through them and takes the intersections "
    "as corners. A curled or torn corner therefore does not skew the result. If that fails, it "
    "looks for the light outline of the card. The user checks the corners and can move one with a single "
    "tap.",
    "<b>Straighten.</b> With the four corners, the card photographed at an angle becomes a straight top view with "
    "a fixed scale in pixels per mm.",
    "<b>Measure the bull.</b> For every new card the software measures the black bull or bulls: centre and radius in "
    "mm. That works for any card size and for cards with several bulls. Uneven light is no problem: "
    "per bull, the roundest, most complete shape wins.",
    "<b>Align and match brightness.</b> Small shifts and differences in exposure between two photos are "
    "corrected automatically.",
    "<b>Difference per area.</b> On white paper a hole is darker; in the black bull lighter or darker. On the "
    "white the comparison tolerates a ~1 mm shift, so existing holes that move slightly do not give false "
    "hits.",
    "<b>Holes in the black.</b> Against a dark background a hole in the bull is only slightly darker than the print. "
    "Inside the bull the threshold follows the noise of the image, and a spot grows from its darkest pixels. "
    "Optionally a second, longer photo is taken for the bull; only the part inside the measured bull is used from it.",
    "<b>Threshold and shape.</b> Only spots of the right size for the chosen calibre count as holes. "
    "Odd shapes count too: a hole cut through a printed number, or a bullet that went through sideways.",
])
s.append(Paragraph("Card type and score", h3))
s += bullets([
    "<b>Card types.</b> Ten standard cards (KNSA/ISSF ring sizes), from the 10 m air pistol card to the 100 m card, "
    "including cards with five bulls. Clubs can add their own cards on the website.",
    "<b>Recognising the card.</b> The camera does not move, so the scale on the card is known. The size and number of black "
    "bulls and the ring lines around them tell which card hangs there. If the chosen card does not match what the camera "
    "sees, a warning offers the right one: a wrong card type gives wrong scores.",
    "<b>Score per hole.</b> The highest ring the edge of the hole touches, for the chosen calibre, with the inner ten as X. "
    "On cards with five bulls each hole counts for the nearest bull.",
])
s.append(Spacer(1, 6))
s.append(figure_row([("detect_photo.jpg", "Photo from the camera, with the card found automatically"),
                     ("detect_rect.jpg", "The same card, straightened")], same_height=True,
                    caption="Automatic straightening on a real test photo: the card is skewed and curled on "
                            "a table, with other white cards in front of it. The bull gives the scale, the edges become "
                            "straight lines."))

# ---------------------------------------------------------------- 5 interface
s.append(Paragraph("5. The interface", h2))
s.append(Paragraph("Everything runs in the web browser, in English or Dutch. Each lane has its own page with a large "
                   "<b>Series done</b> button under the photo, <b>New card</b> and <b>Set up card</b>, plus the calibre and the click size "
                   "of the shooter's scope (1/4 MOA, 1/8 MOA or 0.1 mrad). The admin pages are behind a PIN: Camera test, "
                   "Focus (live view with a sharpness score and the live distance from camera to card), firmware updates "
                   "over wifi, the Signal page and own card types. The shooter only sees what they need.", body))
s.append(figure_row([
    ("ui_lane.jpg", "<b>Lane page.</b> New holes orange and numbered."),
    ("ui_setup.jpg", "<b>Set up card.</b> The corners are already there; one tap moves one."),
    ("ui_camera.jpg", "<b>Camera test.</b> Exposure, test photo and wifi test."),
    ("ui_focus.jpg", "<b>Focus.</b> Live view with a sharpness score."),
], caption="Screenshots of the website on a phone, made with the example photos from the repository "
           "(an earlier version: the pages now look slightly different)."))

# ---------------------------------------------------------------- 6 design choices
s.append(KeepTogether([Paragraph("6. Design choices and lessons learned", h2), table([
    ["Choice", "Why"],
    ["JPEG from the camera itself", "A first version sent raw greyscale (MicroPython, 2048 × 1536, ~3.3 s). The "
     "Arduino/C version lets the OV5640 make the JPEG itself: 5 MP in ~1.5–2.5 s."],
    ["Camera off while sending", "On these boards the camera's 20 MHz clock disturbs the 2.4 GHz wifi. With the "
     "camera on, a photo took 20 s; with the camera off, ~1 s."],
    ["Camera off between photos", "Keeps the camera cool (otherwise up to ~60 °C), with less noise in the image. "
     "A photo takes slightly longer, which is fine."],
    ["External antenna", "Checked with a measurement with and without the antenna that the external antenna is active. A "
     "drop of hot glue on the IPEX connector keeps it from coming loose."],
    ["12 mm M12 lens + extender", "The stock lens gives too few pixels on the card for .177, and a 6 mm lens gave "
     "only ~2 px/mm at 2 m. The 12 mm lens gives 3.0 px/mm at 2.5 m. An M12 lens falls out of the stock holder "
     "before it is sharp; a printed extender (bore 12.1 mm, the lens cuts its own thread) solves that. The depth "
     "of focus is small: steps of ~1/16 turn, then lock the lens with a drop of glue or nail polish."],
    ["Camera on the floor, 2.5 m in front", "Out of the line of fire and with nothing attached to the range. Aimed up at "
     "the card centre at 1.30 m; the straightening removes the perspective."],
    ["Light from the front", "In a dark room the sensor amplifies strongly and grain and stripes become visible. "
     "A lamp close to the camera removes that and prevents a half-exposed bull."],
    ["Light behind the card", "A hole in the black shows what is behind it. A light background or the "
     "second exposure makes holes in the bull visible."],
    ["NiMH instead of lithium", "4 × AA NiMH delivers 4.0–5.6 V: usable straight on the 5 V pin, without a "
     "converter. Not a fire hazard, sold everywhere and charged separately. Regular alkaline batteries (6.4 V when full) "
     "are too high."],
    ["Measure the bull per card", "A fixed bull in the settings is only right for one card size. Measuring it for "
     "every new card works for any size and for cards with five bulls."],
    ["Own wifi network", "No dependence on the club's network; the setup works the same at home and "
     "on the range. Only WPA2/AES: with WPA1 allowed as well, the Pi could not find a camera that was connected."],
    ["Camera distance on the Focus page", "The lens is focused for 2.5 m and the sharp zone is narrow: at 3 m the image is "
     "clearly softer. The Focus page finds the card in the live view and shows the distance while the camera is moved; "
     "a laser measure calibrates it."],
    ["Recognise the card type", "On the first day on the range the wrong card type had been chosen, and the scores were wrong. "
     "Now the software recognises the card and warns when the choice does not match."],
    ["Windows first for other clubs", "A Pi costs money and needs some Linux knowledge; a laptop is usually there. "
     "Flashing and setting up cameras already works from the browser, so a club needs no programming tools."],
    ["SQLite in WAL mode", "On an SD card every commit waited for the card to finish writing (up to 9 s). "
     "WAL mode brought a series from ~7 s to ~4.5 s."],
], [44 * mm, W - 44 * mm])]))

# ---------------------------------------------------------------- 7 status
s.append(KeepTogether([Paragraph("7. State of the prototype", h2), Paragraph("The whole chain works: camera, wifi, base unit and website. The first shooting test below was "
                   "done on a 5 m air rifle range with .177, still with a 6 mm lens at 2.5 px/mm. With the 12 mm lens, "
                   "real series in a shed (.177, 5 m) and a first demo on the real range (9 mm) followed. A shooting test "
                   "in the 100 m setup and a wifi range test over 30–50 m are still to come.", body),
    figure_row([
    ("serie0.jpg", "Clean card"),
    ("serie1.jpg", "Series 1: 3 new"),
    ("serie2.jpg", "Series 2: 3 new"),
    ("serie3.jpg", "Series 3: 5 new"),
], caption="First real shooting test (.177 on a 14 × 14 cm card): all 11 holes found, also in the black "
           "and in a tight group, with no false hits. (Old holes were then shown as grey circles; now as blue dots.)")]))
s.append(Spacer(1, 8))
s.append(KeepTogether(table([
    ["Measurement", "MicroPython firmware (dropped)", "Arduino firmware"],
    ["Image format", "2048 × 1536, raw greyscale", "2560 × 1920, greyscale JPEG"],
    ["Time per photo (total)", "~3.3 s", "~1.5–2.5 s"],
    ["Image impression", "calmer, slightly softer", "slightly grainier, holes clear"],
], [52 * mm, 59 * mm, 59 * mm])))
s.append(Spacer(1, 10))
s.append(table([
    ["Test", "Result"],
    ["Shooting test .177, 3 series", "11 out of 11 holes found, 0 false hits"],
    ["Series in a shed, .177, 12 mm lens", "12 out of 12 holes on the last card, most of them in the black; no false hits "
     "when all 40 stored series were checked again"],
    ["Demo on the range, 9 mm", "Went well. Found that a wrong card type gives wrong scores and that a hole through a printed "
     "number was missed; both solved"],
    ["Score", "Synthetic cards of 8 types with holes in known places: every hole found got the right score"],
    ["Card recognition", "6 out of 6 real photos recognised, also with a 10% wrong scale; no false hits without a card"],
    ["Speed (Raspberry Pi 5)", "~4.5 s per series, of which ~4.3 s is the photo (camera and wifi)"],
    ["Windows version", "Installed and used on a clean PC; a new camera flashed from the browser"],
    ["12 mm lens at 2.5 m", "3.0 px/mm on the 45 × 42 cm card, sharp across the whole card, little noise"],
    ["Automatic straightening", "Good on all test photos, also with a skewed, curled card and light from the side"],
    ["Measuring the bull", "Good on small cards (14–22 cm), on the 45 × 42 cm card and on a card with 5 bulls"],
    ["Camera power", "~226 mA on average (192 mAh in 51 minutes): a 2-hour session uses ~20% of the batteries"],
    ["Camera memory", "Stable over many photos; JPEGs that are too large are caught automatically"],
], [52 * mm, W - 52 * mm]))

# ---------------------------------------------------------------- 8 costs
s.append(KeepTogether([Paragraph("8. Costs", h2),
    Paragraph("Based on the parts actually bought for the prototype. Filament, wiring and the "
                   "base unit are not included. Note: 4 of the 6 cheap boards from the first seller died; "
                   "a branded board with the same pin layout costs a few euros more.", body),
    table([
    ["Per lane", "Price"],
    ["ESP32-S3 N16R8 with OV5640 camera and antenna (2 for €35.88)", eur(BOARD)],
    ["M12 lens 12 mm", eur(LENS)],
    ["Battery holder 4 × AA with switch (4 for €9.99)", eur(HOLDER)],
    ["4 × AA NiMH 2800 mAh (16 for €23.41)", eur(4 * CELL)],
    ["<b>Total per lane</b>", "<b>" + eur(per_lane) + "</b>"],
], [W - 35 * mm, 35 * mm])]))
s.append(Spacer(1, 6))
s.append(KeepTogether(table([
    ["Once for the whole range", "Price"],
    ["2 chargers for AA NiMH", eur(2 * CHARGER)],
    ["Spare batteries: a second set of 4 per lane, to swap", eur(6 * 4 * CELL)],
    ["Pi: USB wifi adapter with external antenna (BrosTrend AXE3000)", "bought"],
    ["Windows: travel router (GL.iNet Shadow-Ext) and a 4 × AA box with USB (~€6)", "ordered"],
    ["Base unit: Raspberry Pi 5 with screen, or an existing laptop", "own stock"],
], [W - 35 * mm, 35 * mm])))
s.append(Spacer(1, 4))
s.append(Paragraph(f"For 6 lanes that comes to about {eur(6 * per_lane + 2 * CHARGER + 6 * 4 * CELL)} "
                   "in parts, without the wifi and the base unit.", small))

# ---------------------------------------------------------------- 9 safety
s.append(Paragraph("9. Safety", h2))
s += bullets([
    "The cameras sit <b>on the floor, beside the line of fire</b>, ~2.5 m in front of the card. If one is hit anyway, "
    f"that is no disaster: with NiMH batteries there is no fire risk, and a camera costs ~€{round(per_lane)} to replace.",
    "<b>NiMH batteries</b> instead of lithium: no fire risk if a housing is hit. Charging "
    "happens off the range in ordinary chargers.",
    "A switch on the battery holder, and no soldering for the club: the batteries go in a ready-made box.",
    "No cables across the range floor: no tripping hazard and nothing to shoot at.",
    "Everything is operated from the firing line; nobody has to go downrange to check a card.",
])

# ---------------------------------------------------------------- 10 next
s.append(Paragraph("10. Next steps", h2))
s.append(Paragraph("Short term", h3))
s += bullets([
    "Measure the travel router on the AA battery box (voltage, current, run time), then try a camera on the same box; "
    "write a short setup guide for the router.",
    "Wifi range test over 30–50 m with the camera on the floor, with the Pi and with the travel router.",
    "Calibrate the camera distance with the laser measure on every lane.",
    "Shooting test with the 12 mm lens at 2.5 m on the 45 × 42 cm card, and real series on the 12 m cards with five bulls.",
    "Tests at the club after approval by the board: first 10 m, then 25 m, then 100 m. Then roll-out to all 6 lanes.",
])
s.append(Paragraph("After that", h3))
s += bullets([
    "Version 0.5.0 as a normal release; more card types.",
    "Code signing for the Windows version (Windows 11 Smart App Control blocks unsigned programs), "
    "once the repository is public.",
    "Mean radius as a second group measure, an overview of all lanes, battery voltage on the screen.",
])

s.append(KeepTogether([Paragraph("11. Open source", h2), Paragraph(
    "All software – camera firmware, server, detection and website – and the 3D print files are "
    "will be published as open source: the software under the GNU AGPL v3, the 3D print files under CC BY-SA 4.0. "
    "Other clubs can build the system themselves, adapt it to their "
    "own range and send improvements back. Anyone who passes on a changed version, or runs one as a "
    "web service, must publish it as open source too.", body), Spacer(1, 8),
    Paragraph("This document describes a prototype. Most figures were measured in tests at home and in a shed, "
              "and may differ on the real range.", small)]))

doc = SimpleDocTemplate(str(HERE / "DVSCAM_whitepaper.pdf"), pagesize=A4,
                        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
                        title="DVS CAM – white paper", author="DVS CAM project")
doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("ok")
