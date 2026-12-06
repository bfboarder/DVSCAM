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
    canvas.drawString(20 * mm, 12 * mm, "DVS CAM – roadmap, 3 December 2026")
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
    ["Setup", "Per lane an ESP32-S3 with an OV5640 camera on batteries, on the floor ~2.5 m in front of the card. A Raspberry Pi 3B+ near the shooters finds the new holes and runs the website."],
], [28 * mm, W - 28 * mm], header=False, zebra=False))

# ---------------------------------------------------------------- 1
s.append(Paragraph("1. Where I am now", h2))
s.append(Paragraph("The whole chain works: camera, wifi, Pi and website. The lens has been chosen and the hole detection has been tested on the home range. "
                   "The own wifi network works. Next up are the wifi range test and a shooting test in the final setup.", body))
s.append(table([
    ["Part", "State", "Status"],
    ["Placement", "Camera on the floor, 50 cm left of the lane centre, ~2.5 m in front of the card, aimed up at the card centre.", DONE],
    ["Camera board", "diymore ESP32-S3 N16R8 with OV5640 and an external antenna (IPEX), chosen. Freenove pin layout, confirmed. The Otronic board stays as a test board.", DONE],
    ["Lens", "12 mm M12 × 0.5 (F2.0). At 2.5 m: 3.0 px/mm, sharp across the whole 45 × 42 card. 3D-printed lens extender; lock it with a drop of glue or nail polish after focusing.", DONE],
    ["Firmware", "Arduino/PlatformIO. The camera makes the JPEG itself (2560 × 1920, greyscale) with adaptive quality (max ~780 kB). Camera off while sending and between photos. ~1.5–2.5 s per photo. The MicroPython version has been dropped.", DONE],
    ["Camera power", "4 × AA NiMH, straight on 5 V. Measured ~226 mA on average: a 2-hour session uses ~20%, so 4–5 sessions per charge.", DONE],
    ["Server", "Flask + OpenCV + SQLite on a Raspberry Pi 3B+ (Raspberry Pi OS Lite 64-bit, Trixie), as a systemd service on port 80. A series takes ~1.5 s, so the 1 GB Pi 3B+ is enough; a Pi 5 is not needed.", DONE],
    ["Website", "Lane page for shooters with only Series done, New card, the calibre and the scope's click size. For the admin: Camera test (card size, lane distance, Set up card, firmware) and Focus. Works on a phone: tap to enlarge, keeps the screen on, club logo and home screen icon.", DONE],
    ["Hole detection", "Finds the card automatically (edges as straight lines), measures the bull(s) for every card, second exposure for the bull, difference with ~1 mm shift tolerance. At home at 5 m: 11 of 11 holes, 0 false hits.", DONE],
    ["Source code", "In a GitHub repository, not public yet. Licence: GNU AGPL v3 for the software, CC BY-SA 4.0 for the 3D print files, so it stays open source.", DONE],
], COLS))

s.append(Paragraph("Lessons learned", h3))
s += bullets([
    "<b>The camera clock disturbs the wifi</b> on these boards. The camera must be off while sending; otherwise a photo takes 20 s instead of 1–2 s.",
    "<b>JPEG from the camera itself</b> is faster and gives more pixels than raw greyscale.",
    "<b>Camera off between photos</b> keeps it cool (otherwise up to ~60 °C) and gives less noise. A photo takes slightly longer; that is fine.",
    "<b>The 6 mm lens was too wide</b> (~2 px/mm at 2 m). The 12 mm at 2.5 m gives 3.0 px/mm, enough for .177. The sharp zone is narrow: turn in small steps.",
    "<b>Light from the front</b>, next to the camera. Slightly overexposed is fine, as long as the bull stays grey. Holes in the black only show with the second exposure or with light behind the card.",
])

# ---------------------------------------------------------------- 2
s.append(Paragraph("2. Own wifi network", h2))
s.append(Paragraph("The Pi becomes the access point for all cameras, so no router is needed on the range. "
                   "The ESP32 only does 2.4 GHz and the Pi has no connector for an external antenna, so a USB wifi adapter with an antenna is added. The built-in wifi stays connected to the home network.", body))
s.append(table([
    ["Task", "Details", "Status"],
    ["USB wifi adapter", "BrosTrend AXE3000 (MT7921AU): works as an access point without extra drivers. On a USB extension cable, antenna high up.", DONE],
    ["Access point on the Pi", "Network DVSCAM on 2.4 GHz, Pi at 192.168.0.1. Other devices via DHCP (.10–.99). Bound to the MAC address of the adapter. The home network stays connected on the built-in wifi.", DONE],
    ["Fixed camera addresses", "Option STATIC_IP in the firmware (0.3.2): lane N gets 192.168.0.(100 + N). Server settings to .101–.106.", DONE],
    ["Firmware over wifi", "Upload one update file on the Camera test page and press Update firmware per lane (0.4.0). Lane number and wifi stay in the board's flash, so one file fits every lane; an update that cannot get on the wifi rolls back by itself.", DONE],
        ["Test antennas", "Long ~30 cm whip (RP-SMA) and a patch antenna (~6–8 dBi). Check whether the pigtail is SMA or RP-SMA.", WAIT],
], COLS))

# ---------------------------------------------------------------- 3
s.append(Paragraph("3. What is left to do", h2))

s.append(Paragraph("Testing", h3))
s.append(table([
    ["Task", "Details", "Status"],
    ["Wifi range test", "Signal (RSSI) at 30–50 m with the camera on the floor, with the test antennas. Above –67 dBm is good, below –75 dBm is tight. A camera on the floor loses extra signal.", WAIT],
    ["Shooting test, 12 mm", "At 2.5 m on the 45 × 42 card: note found, missed and false per series, in the white and in the bull.", TODO],
    ["Tests at the club", "After approval by the club board: first 10 m, then 25 m, then 100 m.", LATER],
], COLS))

s.append(Paragraph("Hardware", h3))
s.append(table([
    ["Task", "Details", "Status"],
    ["Battery connection", "USB-C plug on the battery holder, so a power bank can serve as a spare. Mark the plug (never into a laptop or phone) and secure it. Alternative: JST-XH on the 5 V pin.", TODO],
    ["Camera housing", "PETG. Heavy, low base with a tilting head (~25° up, ~11° sideways), lens extender with sun shade, antenna upright, switch and LED, ventilation. Waits until all parts are in.", WAIT],
    ["Pi power", "Mains power or a battery near the shooters (5 V, 2.5 A with the wifi adapter).", TODO],
    ["Roll-out to 6 lanes", "After successful tests: boards, lenses and batteries for all lanes. Each board is flashed once over USB with its own lane number; after that, updates go over wifi.", LATER],
], COLS))

s.append(Paragraph("Software and documents", h3))
s.append(table([
    ["Task", "Details", "Status"],
    ["Old holes in the bull", "Mark old holes in the black bull more visibly.", TODO],
    ["Card and calibre", "Card size moved to the Camera test page. The calibre stays on the lane page: the shooter can change it between series (several calibres on one card).", DONE],
    ["Group size and scope clicks", "Per series: extreme spread (centre to centre) in mm, and in MOA and mrad with the lane distance. Centre of the group against the nearest bull, as clicks of 1/4 MOA, 1/8 MOA or 0.1 mrad.", DONE],
    ["Edit holes", "The shooter can remove a false hole or add a missed one by tapping; group size and clicks are worked out again.", DONE],
    ["White paper", "Updated to the 12 mm lens, the camera at ~2.5 m and the Pi 3B+.", DONE],
    ["Publish", "Make the GitHub repository public, with a short guide.", LATER],
], COLS))

# ---------------------------------------------------------------- 4
s.append(Paragraph("4. Ideas for later", h2))
s.append(Paragraph("None of this is needed to start. Most of it is computation on the Pi; the camera does not need to do anything for it.", body))

s.append(Paragraph("Shooting and scoring", h3))
s += bullets([
    "<b>Score per hole</b>: ring value per hole, total per series and per card. The bull is already measured.",
    "<b>Mean radius</b> as a second group measure next to the extreme spread: less sensitive to one flyer.",
    "<b>History</b> per shooter or per lane: look back at series and export them.",
])

s.append(Paragraph("Image and detection", h3))
s += bullets([
    "<b>Average several photos</b> against noise; costs about one extra second.",
    "<b>Touching holes</b> (a tight group): separate them even better.",
])

s.append(Paragraph("System", h3))
s += bullets([
    "<b>Overview page</b> with all 6 lanes side by side; tap for the large view.",
    "<b>Kiosk mode</b>: the Pi boots straight into the website, full screen on the 10.1\" display.",
    "<b>Battery voltage</b> of every camera on the screen, with a warning when it runs low.",
])

s.append(Spacer(1, 10))
s.append(Paragraph("Status as of 3 December 2026. The wifi range at the club and the shooting test with the 12 mm lens still have to be confirmed in practice.", small))

doc = SimpleDocTemplate(str(HERE / "DVSCAM_roadmap.pdf"), pagesize=A4,
                        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
                        title="DVS CAM – roadmap", author="DVS CAM project")
doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("ok")
