from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                KeepTogether, PageBreak)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

HERE = __import__("pathlib").Path(__file__).resolve().parent
F = str(HERE / "fonts") + "/"
pdfmetrics.registerFont(TTFont("Sans", F + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("Sans-Bold", F + "DejaVuSans-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Sans-It", F + "DejaVuSans-Oblique.ttf"))
from reportlab.lib.fonts import addMapping
addMapping("Sans", 0, 0, "Sans"); addMapping("Sans", 1, 0, "Sans-Bold"); addMapping("Sans", 0, 1, "Sans-It")

ORANGE = colors.HexColor("#E8832A")
DARK = colors.HexColor("#2B2B2B")
GREY = colors.HexColor("#6B6B6B")
LIGHT = colors.HexColor("#F6F2EC")
GREEN = colors.HexColor("#3C8D4E")
AMBER = colors.HexColor("#C98A12")
BLUE = colors.HexColor("#3D6E9E")
LINE = colors.HexColor("#DDD6CC")

body = ParagraphStyle("body", fontName="Sans", fontSize=10, leading=14.5, textColor=DARK, spaceAfter=4)
small = ParagraphStyle("small", parent=body, fontSize=9, leading=12.5, textColor=GREY)
h1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=22, leading=27, textColor=DARK, spaceAfter=2)
sub = ParagraphStyle("sub", fontName="Sans", fontSize=11.5, leading=15, textColor=GREY, spaceAfter=10)
h2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=14.5, leading=19, textColor=DARK, spaceBefore=14, spaceAfter=6, keepWithNext=1)
h3 = ParagraphStyle("h3", fontName="Sans-Bold", fontSize=11, leading=15, textColor=DARK, spaceBefore=8, spaceAfter=3, keepWithNext=1)
cell = ParagraphStyle("cell", parent=body, fontSize=9.2, leading=12.5, spaceAfter=0)
cellb = ParagraphStyle("cellb", parent=cell, fontName="Sans-Bold")
bullet = ParagraphStyle("bullet", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=2)


def bullets(items):
    return [Paragraph(t, bullet, bulletText="•") for t in items]


def table(rows, widths, header=True, zebra=True):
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


def status(label, color):
    return f'<font color="{color.hexval()}"><b>{label}</b></font>'


DONE = status("Done", GREEN)
WAIT = status("Waiting for parts", AMBER)
TODO = status("To do", BLUE)
LATER = status("Later", GREY)


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Sans", 8)
    canvas.setFillColor(GREY)
    canvas.drawString(20 * mm, 12 * mm, "DVS CAM – roadmap, 9 December 2026")
    canvas.drawRightString(190 * mm, 12 * mm, f"page {doc.page}")
    canvas.setStrokeColor(ORANGE); canvas.setLineWidth(2)
    canvas.line(20 * mm, 285 * mm, 190 * mm, 285 * mm)
    canvas.restoreState()


W = 170 * mm
COLS = [48 * mm, 90 * mm, 32 * mm]
s = []
s.append(Spacer(1, 4))
s.append(Paragraph("DVS CAM", h1))
s.append(Paragraph("Roadmap: where I am, what is left to do and what could come later", sub))

s.append(table([
    ["Goal", "Shooters see their new holes on a screen or phone, without walking 100 m every time and without stopping the range."],
    ["Range", "Indoor 100 m range with 6 lanes, plus 10 m and 25 m ranges. A 5 m range at home. Nothing on the range changes: no cables, lines, winches or rails."],
    ["Card", "45 × 42 cm, centre at 1300 mm. Smaller cards too (14, 17, 22 cm). Calibres from .177 (4.5 mm), also at 100 m."],
    ["Setup", "Per lane an ESP32-S3 with an OV5640 camera on batteries, on the floor ~2.5 m in front of the card. "
              "A computer near the shooters finds the new holes and runs the website: a Raspberry Pi 5 with a touchscreen (my own version), "
              "or a Windows laptop (the version for other clubs)."],
], [28 * mm, W - 28 * mm], header=False, zebra=False))

# ---------------------------------------------------------------- 1
s.append(Paragraph("1. Where I am now", h2))
s.append(Paragraph("The whole chain works and has been used on a real range: a demo on 7 December went well. "
                   "Since then the software has grown a lot: score per hole, card recognition, a watch page, two languages, and a Windows version with an installer. "
                   "<b>New course (9 December):</b> the Windows version comes first for other clubs, because a laptop is usually there and a Pi costs money and know-how. "
                   "I keep using the Pi myself; both run the same server code.", body))
s.append(table([
    ["Part", "State", "Status"],
    ["Placement", "Camera on the floor, 50 cm left of the lane centre, ~2.5 m in front of the card, aimed up at the card centre. "
                  "The distance matters: at 3 m the picture is clearly less sharp.", DONE],
    ["Camera board", "ESP32-S3 N16R8 with OV5640, Freenove pin layout. 4 of the 6 diymore boards died (5 December); lanes 3 and 4 now have Otronic boards, "
                     "replacements for lanes 5 and 6 are on order. No more diymore.", WAIT],
    ["Lens", "12 mm M12 × 0.5 (F2.0). At 2.5 m: 3.0 px/mm, sharp across the whole 45 × 42 card. 3D-printed lens extender; lock it with a drop of glue or nail polish after focusing.", DONE],
    ["Camera housing", "PETG, upright version: base with a tilting head, antenna on top, USB at the bottom. Printed and tested (8 December). "
                       "STL files in the GitHub release.", DONE],
    ["Firmware", "Arduino/PlatformIO, version 0.4.0. The camera makes the JPEG itself (2560 × 1920, greyscale) with adaptive quality. Camera off while sending and between photos. "
                 "Lane number and wifi stored on the board; updates over wifi from the website.", DONE],
    ["Server on the Pi", "Raspberry Pi 5 with a 10.1\" touchscreen since 6 December, runs on a 10,000 mAh power bank for a 2-hour session. "
                         "A series takes ~4.5 s, of which ~4.3 s is the photo (camera and wifi). The Pi 3B+ is the spare.", DONE],
    ["Windows version", "One Setup file with everything in it, an icon by the clock, a Settings page (name, logo, lanes, PIN, wifi), "
                        "flashing a new camera from the browser, finding cameras that got a new address, and a check of the laptop (charger, lid, wifi). "
                        "Tested on a clean PC; pre-release v0.5.0-beta.2 on GitHub.", DONE],
    ["Hole detection", "Finds the card and the bull(s) by itself, also holes in the black and odd-shaped holes. "
                       "First real series in the shed: 12 of 12 holes; no false hits in 40 stored series.", DONE],
    ["Score and cards", "Score per hole for 10 card types (KNSA/ISSF ring sizes), card type recognised at Set up card and New card, a warning when the wrong card is chosen, "
                        "and own card types on the website.", DONE],
    ["Website for shooters", "Lane page with Series done, New card and Set up card; calibre and scope clicks; group size and clicks; Edit holes; "
                             "leaf through the series on the photo; old holes as blue dots. Watch page with QR code, wifi QR code, English and Dutch, help page.", DONE],
    ["Website for the admin", "Behind a PIN: Camera test, Focus with live view and the live camera distance, firmware updates, Signal page, own cards, poster with QR codes.", DONE],
    ["Documents", "Install and admin guide (Pi and Windows), README, white paper and this roadmap (9 December).", DONE],
    ["Source code", "On GitHub, private for now. Licence: GNU AGPL v3 for the software, CC BY-SA 4.0 for the 3D print files.", DONE],
], COLS))

s.append(Paragraph("Lessons learned", h3))
s += bullets([
    "<b>The camera clock disturbs the wifi</b> on these boards. The camera must be off while sending; otherwise a photo takes 20 s instead of 1–2 s.",
    "<b>Camera off between photos</b> keeps it cool (otherwise up to ~60 °C) and gives less noise.",
    "<b>The distance to the card is critical.</b> The 12 mm lens is focused for 2.5 m; the sharp zone is narrow. Hence the live distance on the Focus page.",
    "<b>Light from the front</b>, next to the camera. Holes in the black only show with a second, longer exposure of the bull, or with light behind the card.",
    "<b>USB 3 disturbs 2.4 GHz.</b> The wifi adapter on the Pi must be in a USB 2 port, otherwise the access point sends nothing.",
    "<b>Only WPA2/AES</b> on the access point: with WPA1 allowed, the Pi could not find a camera that was connected.",
    "<b>An SD card is slow to commit.</b> SQLite in WAL mode brought a series from ~7 s to ~4.5 s.",
    "<b>Cheap boards and plugs fail.</b> 4 of 6 boards from one seller died, and ready-made USB-C plugs on the battery holder melted.",
    "<b>A wrong card type gives wrong scores.</b> Hence card recognition and the warning.",
])

# ---------------------------------------------------------------- 2
s.append(Paragraph("2. Wifi network", h2))
s.append(Paragraph("The cameras need their own 2.4 GHz network. With the Pi, the Pi itself is the access point. "
                   "With a Windows laptop, a small travel router does that job, halfway down the range against the side wall, on AA NiMH batteries: "
                   "no lithium on the range and no soldering for the club.", body))
s.append(table([
    ["Task", "Details", "Status"],
    ["Access point on the Pi", "USB adapter BrosTrend AXE3000, network DVSCAM, WPA2/AES only, Pi at 192.168.0.1, cameras at .101–.106.", DONE],
    ["Firmware over wifi", "Upload one update file on the Camera test page and press Update firmware per lane; an update that cannot get on the wifi rolls back by itself.", DONE],
    ["Signal page", "Signal of every camera every 2 s, large on a phone, with the weakest value: for placing the router and the cameras.", DONE],
    ["Travel router", "GL.iNet Shadow-Ext (2.4 GHz, under 2 W, 5 V, two RP-SMA antennas) on a 4 × AA box with USB. Measure voltage, current and run time; "
                      "then write the step-by-step setup for the guide.", WAIT],
    ["Test antennas", "Long ~30 cm whip and a patch antenna (RP-SMA); they also fit the travel router.", WAIT],
], COLS))

# ---------------------------------------------------------------- 3
s.append(Paragraph("3. What is left to do", h2))

s.append(Paragraph("Testing", h3))
s.append(table([
    ["Task", "Details", "Status"],
    ["Wifi range test", "Signal at 30–50 m with the camera on the floor, with the Pi and with the travel router. Above –67 dBm is good, below –80 dBm too weak.", WAIT],
    ["Calibrate the distance", "Measure camera to card with the laser measure and calibrate on the Focus page; check whether the default lens value is right.", WAIT],
    ["Shooting test, 12 mm", "At 2.5 m on the 45 × 42 card in the 100 m setup: found, missed and false per series, in the white and in the bull.", TODO],
    ["12 m cards", "Real series on the cards with 5 bulls.", TODO],
    ["Real phones", "Scan the QR codes, swipe through the series, the new lane page; the wrong-card warning with a real camera.", TODO],
    ["Tests at the club", "After approval by the club board: first 10 m, then 25 m, then 100 m.", LATER],
], COLS))

s.append(Paragraph("Hardware", h3))
s.append(table([
    ["Task", "Details", "Status"],
    ["Boards for lanes 5 and 6", "Flash them from the browser (New camera), then Set up card and the distance. Order a spare.", WAIT],
    ["Camera battery", "4 × AA NiMH. First try the AA box with USB (ordered for the router) on a camera; if that works, no own holder with a plug is needed.", WAIT],
    ["Roll-out to 6 lanes", "After successful tests: boards, lenses, housings and batteries for all lanes.", LATER],
], COLS))

s.append(Paragraph("Software and documents", h3))
s.append(table([
    ["Task", "Details", "Status"],
    ["Version 0.5.0", "When the beta works well in practice, make it the normal release, and put the new version on the Pi.", TODO],
    ["Router guide", "Short step-by-step setup of the travel router (name, password, 2.4 GHz, addresses) in the guide.", WAIT],
    ["More card types", "KNSA 4402, 5462, 25 m small-bore rifle, \"Breda\", PG100 Open / PG300.", TODO],
    ["White paper", "Version 0.5: Pi 5 and the Windows version, travel router, score and card recognition, new test results.", DONE],
    ["Code signing", "Windows 11 Smart App Control blocks an unsigned program. Free signing (SignPath) needs a public repository and a build on GitHub.", LATER],
    ["Publish", "Make the GitHub repository public. Not yet.", LATER],
], COLS))

# ---------------------------------------------------------------- 4
s.append(Paragraph("4. Ideas for later", h2))
s.append(Paragraph("None of this is needed to start. Most of it is computation on the server; the camera does not need to do anything for it.", body))

s.append(Paragraph("Shooting and scoring", h3))
s += bullets([
    "<b>Mean radius</b> as a second group measure next to the extreme spread: less sensitive to one flyer.",
    "<b>History</b> per shooter or per lane: look back at series and export them.",
])

s.append(Paragraph("Image and detection", h3))
s += bullets([
    "<b>Average several photos</b> against noise; costs about one extra second.",
    "<b>Touching holes</b> (a tight group): separate them even better.",
    "<b>Remember the JPEG quality</b> on the camera, so the first photo after a restart is quick.",
])

s.append(Paragraph("System", h3))
s += bullets([
    "<b>Overview page</b> with all 6 lanes side by side; tap for the large view.",
    "<b>Battery voltage</b> of every camera on the screen, with a warning when it runs low.",
])

s.append(Spacer(1, 10))
s.append(Paragraph("Status as of 9 December 2026. The wifi range on the range, the travel router on AA batteries and a shooting test in the 100 m setup still have to be confirmed in practice.", small))

doc = SimpleDocTemplate(str(HERE / "DVSCAM_roadmap.pdf"), pagesize=A4,
                        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
                        title="DVS CAM – roadmap", author="DVS CAM project")
doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("ok")
