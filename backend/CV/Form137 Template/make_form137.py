"""DECS Form 137-A (Revised March, 1960) - blank template traced from photos.

All geometry below is in "trace px": the units of the two straightened reference photos,
where the ruled frame runs x 300..3300 and the Section II table top is y ~705.
Positions are the average of both photos. They are converted to mm on an A3 landscape
page keeping the original proportions (no stretching).

RECONSTRUCTION STATUS (1994-95 template, 2026-12):
This script produces a RECONSTRUCTED working layout. It is based on authorized
school material, and its geometry was traced from two photographs of filled forms.
It is NOT a scan of an original blank form and must never be presented as one.
Every output carries the label in RECONSTRUCTION_LABEL below.

Fonts: the TeX Gyre fonts are read from ./fonts next to this script (vendored,
GUST Font License), or from the folder named by $DOCUCHAIN_FORM137_FONT_DIR.
Nothing depends on the working directory or on any absolute path.

Usage:  python make_form137.py [--out-dir DIR]
Outputs (in --out-dir, default: this script's folder):
    Form137-A_1994-95_Reconstructed_A3.pdf
    Form137-A_1994-95_Reconstructed_regions.json
The earlier outputs Form137-A_Blank_A3.pdf / Form137-A_regions.json are left
untouched; their 969 regions are reproduced unchanged.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib.colors import black, Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

HERE = Path(__file__).resolve().parent
RECONSTRUCTION_LABEL = "RECONSTRUCTED \u2014 BASED ON AUTHORIZED SCHOOL MATERIAL \u2014 NOT AN AUTHENTICATED ORIGINAL BLANK"
PDF_NAME = "Form137-A_1994-95_Reconstructed_A3.pdf"
REGIONS_NAME = "Form137-A_1994-95_Reconstructed_regions.json"
FONT_FILES = {
    "Schola": "texgyreschola-regular.ttf",
    "Schola-Bold": "texgyreschola-bold.ttf",
    "Schola-BoldItalic": "texgyreschola-bolditalic.ttf",
    "HerosCn-Bold": "texgyreheroscn-bold.ttf",
    "Heros-Bold": "texgyreheros-bold.ttf",
}


def font_dir():
    """Project-relative font folder; $DOCUCHAIN_FORM137_FONT_DIR overrides it."""
    env = os.environ.get("DOCUCHAIN_FORM137_FONT_DIR")
    return Path(env).expanduser().resolve() if env else HERE / "fonts"


def register_fonts(folder):
    missing = [f for f in FONT_FILES.values() if not (folder / f).is_file()]
    if missing:
        sys.exit(f"make_form137: missing font file(s) in {folder}: {', '.join(missing)}. "
                 "See fonts/README.md (or set DOCUCHAIN_FORM137_FONT_DIR).")
    for name, fname in FONT_FILES.items():
        pdfmetrics.registerFont(TTFont(name, str(folder / fname)))


_ap = argparse.ArgumentParser(description="Generate the reconstructed DECS Form 137-A blank (A3) and its regions JSON.")
_ap.add_argument("--out-dir", default=str(HERE), help="output folder (default: this script's folder)")
ARGS = _ap.parse_args()
OUT_DIR = Path(ARGS.out_dir).resolve()
OUT_DIR.mkdir(parents=True, exist_ok=True)
register_fonts(font_dir())

PAGE_W, PAGE_H = 420.0, 297.0
S = 0.108                       # mm per trace px
OX, OY = 300, 310               # trace px that maps to the top-left of the printed area
LEFT = (PAGE_W - 3000 * S) / 2  # centre the 3000 px wide frame
TOP = 16.0
GRID, RULE, ULINE = 0.6, 0.55, 0.45  # line widths in pt

c = canvas.Canvas(str(OUT_DIR / PDF_NAME), pagesize=(PAGE_W * mm, PAGE_H * mm), invariant=1)
c.setTitle("DECS Form 137-A (Revised March, 1960) - RECONSTRUCTED working layout for 1994-95 records - A3")
c.setSubject(RECONSTRUCTION_LABEL)
c.setKeywords("reconstructed; not an original blank; DocuChain; Form 137-A; 1994-95")
c.setAuthor("DocuChain reconstruction (not an official DECS printing)")
c.setCreator("make_form137.py")
regions = {}


def X(px):
    return LEFT + (px - OX) * S


def Y(py):
    return TOP + (py - OY) * S


def P(xmm, ymm):
    return xmm * mm, (PAGE_H - ymm) * mm


# ---------------- drawing primitives (trace px) ----------------
def L(x1, y1, x2, y2, w=GRID):
    c.setLineWidth(w)
    a, b = P(X(x1), Y(y1))
    d, e = P(X(x2), Y(y2))
    c.line(a, b, d, e)


def H(x1, x2, y, w=GRID):
    L(x1, y, x2, y, w)


def V(x, y1, y2, w=GRID):
    L(x, y1, x, y2, w)


def HH(x1, x2, y, gap=6, w=RULE):
    """double horizontal rule; y = upper line"""
    H(x1, x2, y, w)
    H(x1, x2, y + gap, w)


def VV(x, y1, y2, gap=6, w=GRID):
    V(x, y1, y2, w)
    V(x + gap, y1, y2, w)


def fsize(cap_px, font):
    cap = pdfmetrics.getFont(font).face.capHeight / 1000.0 if hasattr(pdfmetrics.getFont(font), "face") else 0.72
    return cap_px * S / cap / 0.352778


def T(s, x, base, cap=14, font="Schola", align="l", x1=None, minsc=0.75, maxsc=1.35, sc=None):
    """Draw text. x,base in trace px. If x1 is given, scale horizontally to span x..x1."""
    size = fsize(cap, font)
    w_nat = pdfmetrics.stringWidth(s, font, size) / mm
    if sc is None:
        sc = 1.0
    if x1 is not None:
        sc = max(minsc, min(maxsc, (X(x1) - X(x)) / w_nat))
    w = w_nat * sc
    if align == "c":
        xm = X(x) - w / 2
    elif align == "r":
        xm = X(x) - w
    else:
        xm = X(x)
    t = c.beginText()
    t.setFont(font, size)
    t.setHorizScale(sc * 100)
    t.setTextOrigin(*P(xm, Y(base)))
    t.textLine(s)
    c.drawText(t)
    T.last_sc = sc
    return X(x) + w if align == "l" else None


def TC(lines, x0, x1, y0, y1, cap=10, font="Schola", lead=1.55):
    """lines centred in a cell"""
    n = len(lines)
    lh = cap * lead
    first = (y0 + y1) / 2 - (n - 1) * lh / 2 + cap / 2
    for i, s in enumerate(lines):
        T(s, (x0 + x1) / 2, first + i * lh, cap, font, "c")


def TV(lines, x0, x1, y0, y1, cap=9, font="Schola", lead=1.45):
    """vertical (rotated 90 deg) text centred in a cell"""
    size = fsize(cap, font)
    cx, cy = (X(x0) + X(x1)) / 2, (Y(y0) + Y(y1)) / 2
    c.saveState()
    c.translate(*P(cx, cy))
    c.rotate(90)
    c.setFont(font, size)
    n = len(lines)
    for i, s in enumerate(lines):
        off = ((i - (n - 1) / 2) * cap * lead + cap / 2) * S
        c.drawCentredString(0, -off * mm, s)
    c.restoreState()


def R(name, x0, y0, x1, y1, **extra):
    xm, ym, wm, hm = X(x0), Y(y0), (x1 - x0) * S, (y1 - y0) * S
    regions[name] = {"x_mm": round(xm, 2), "y_mm": round(ym, 2), "w_mm": round(wm, 2), "h_mm": round(hm, 2),
                     "x": round(xm / PAGE_W, 5), "y": round(ym / PAGE_H, 5),
                     "w": round(wm / PAGE_W, 5), "h": round(hm / PAGE_H, 5), **extra}


def field(label, x, x_lab_end, base, x_end, name=None, cap=18, font="Schola", uy=None):
    """printed label followed by an underline"""
    T(label, x, base, cap, font, x1=x_lab_end)
    uy = base + 2 if uy is None else uy
    H(x_lab_end + 4, x_end, uy, ULINE)
    if name:
        R(name, x_lab_end + 4, base - 34, x_end, uy + 6)


def box(x, base, sz=15):
    c.setLineWidth(0.5)
    a, b = P(X(x), Y(base))
    c.rect(a, b, sz * S * mm, sz * S * mm, stroke=1, fill=0)


FX0, FX1 = 300, 3300

# ============================ HEADER ============================
T("DECS Form 137-A", 330, 343, 20, "Schola-BoldItalic", x1=600)
T("Revised March, 1960", 325, 370, 19, "Schola-Bold", x1=612)
T("Republic of the Philippines", 1635, 330, 19, "Schola", x1=1995)
T("Department of Education Culture and Sports", 1590, 356, 12, "Schola", x1=2040)
T("Bureau of Public Schools", 1650, 383, 17, "Schola", x1=1980)
T("SECONDARY SCHOOL PERMANENT CUMULATIVE RECORD", 1053, 452, 31, "Heros-Bold", x1=2557, minsc=0.5, maxsc=1.6)
# photo guide (pasted photo, not printed on the form)
c.setDash(3, 3); c.setStrokeColor(Color(.6, .6, .6)); c.setLineWidth(0.5)
a, b = P(X(3110), Y(460)); c.rect(a, b, 205 * S * mm, 228 * S * mm); c.setDash(); c.setStrokeColor(black)
c.setFillColor(Color(.6, .6, .6)); T("PHOTO", 3212, 352, 12, "Schola", "c"); c.setFillColor(black)
R("photo", 3110, 232, 3315, 460, note="pasted photo area; not printed on the original")

# ============================ I. PERSONAL DATA ============================
b1, b2, b3 = 527, 587, 641
field("I. Name", 305, 425, b1, 1218, "I.name")
T("(Surname)", 553, 551, 13, align="c"); T("(Given name)", 805, 554, 13, align="c"); T("(Middle name)", 1065, 557, 13, align="c")
field("Division", 1222, 1332, b1, 1926, "I.division")
field("School", 1930, 2023, b1, 2766, "I.school")
field("Curriculum", 2770, 2922, b1, FX1, "I.curriculum")
field("Sex", 400, 452, b2, 710, "I.sex")
field("Place of birth", 715, 907, b2, 1628, "I.place_of_birth")
T("(Barrio)", 1060, 617, 13, align="c"); T("(Town)", 1253, 619, 13, align="c"); T("(Province)", 1437, 621, 13, align="c")
field("Date of birth", 1632, 1800, b2, 2428, "I.date_of_birth")
field("Date of entrance", 2432, 2657, b2, FX1, "I.date_of_entrance")
field("Elementary course completed:", 305, 747, b3, 1232, "I.elem_course_completed")
field("School", 1238, 1330, b3, 1812, "I.elem_school")
field("Division", 1815, 1915, b3, 2457, "I.elem_division")
field("Year", 2460, 2527, b3, 2800, "I.elem_year")
field("General average", 2803, 3015, b3, FX1, "I.elem_general_average")
HH(FX0, FX1, 655, gap=7)

# ============================ II. FAMILY DATA ============================
T("II.  FAMILY DATA", 1680, 697, 17, "Schola-Bold", x1=1922)
IIt, IIh, IIrows, IIb = 707, 786, [824, 858, 892, 924, 957], 968
HH(FX0, 2486, IIt - 3, gap=5)            # heavy top
H(2486, FX1, IIt - 3, RULE); H(2486, FX1, IIt + 2, RULE)
cols2 = [300, 605, 1024, 1124, 1366, 1524, 1685, 1805, 2066, 2172, 2270, 2480]
H(FX0, 2480, IIh)
for y in IIrows:
    H(605, 2480, y)
for i, x in enumerate(cols2[1:]):
    V(x, IIt + 2 if x != 2270 else 745, IIb)
V(2486, IIt + 2, IIb)
H(2172, 2480, 745)
hdr2 = [["PARENTS OR", "GUARDIANS"], ["NAME"], ["DATE OF", "BIRTH"], ["PLACE OF BIRTH"], ["EDUCATIONAL", "ATTAINMENT"],
        ["RELIGIOUS", "SECT"], ["OCCUPATION"], ["PHONE OR", "BUSINESS ADDRESS"], ["LIVING OR", "DEAD"]]
for i, lines in enumerate(hdr2):
    TC(lines, cols2[i], cols2[i + 1], IIt, IIh, 15 if lines == ["NAME"] else 11)
TC(["DEATH"], 2172, 2480, IIt, 745, 12)
TC(["DATE"], 2172, 2270, 745, IIh, 11); TC(["CAUSE"], 2270, 2480, 745, IIh, 11)
fam = [("Father (Stepfather)", "father"), ("Mother (Stepmother)", "mother"), ("Guardian", "guardian"), ("Other adults", "other_adults")]
keys2 = ["name", "date_of_birth", "place_of_birth", "educational_attainment", "religious_sect", "occupation",
         "phone_or_business_address", "living_or_dead", "death_date", "death_cause"]
ytop = IIh
for (lab, k), y in zip(fam, IIrows):
    e = T(lab, 320, y - 6, 15.5)
    H((e - LEFT) / S + OX + 3, 605, y - 5, ULINE)
    for j, kk in enumerate(keys2):
        R(f"II.{k}.{kk}", cols2[j + 1], ytop, cols2[j + 2] if j + 2 < len(cols2) else 2480, y)
    ytop = y
# right panel
rp = 2500
field("CIVIL STATUS:", rp, 2620, 730, FX1, "II.civil_status", cap=10.5, uy=726)
H(2486, FX1, 737)
T("ECONOMIC STATUS:", rp, 787, 10.5, x1=2660); H(2664, 2705, 787, ULINE)
H(2705, FX1, 781, ULINE)
T("1. Good", 2710, 768, 9.5, x1=2775); box(2825, 768)
T("3. Low", 2965, 768, 9.5, x1=3005); box(3070, 768)
T("2. Moderate", 2710, 806, 9.5, x1=2795); box(2825, 806)
T("4. Unknown", 2965, 804, 9.5, x1=3062); box(3070, 804)
R("II.economic_status", 2705, 740, FX1, 815)
H(2486, FX1, 817); H(2486, FX1, 853); H(2486, FX1, 886)
V(2739, 817, 886); V(2998, 817, 886)
T("CHILDREN IN THE FAMILY", 2500, 842, 9.5, x1=2727)
T("OLDER CHILDREN", 2869, 840, 9.5, "Schola", "c"); T("YOUNGER CHILDREN", 3130, 840, 9.5, "Schola", "c")
for x0, x1, k in ((2500, 2730, "all"), (2748, 2990, "older"), (3008, 3290, "younger")):
    T("Boys___Girls___Total___", x0, 878, 12, x1=x1 - 8)
    R(f"II.children.{k}", x0 - 10, 853, x1, 886)
field("LANGUAGE USED AT HOME", rp, 2727, 918, FX1, "II.language_at_home", cap=9.5, uy=920)
field("OTHER LANGUAGES SPOKEN", rp, 2738, 950, FX1, "II.other_languages", cap=9.5, uy=953)
HH(FX0, FX1, IIb, gap=6)

# ============================ III. STANDARD TEST RECORD ============================
T("III.  SECONDARY SCHOOL – STANDARD TEST RECORD", 1440, 1005, 17, "Schola-Bold", x1=2152)
t3, h3, rows3, b3_ = 1010, 1082, [1121, 1155, 1188, 1221], 1231
HH(FX0, FX1, t3, gap=6)
H(FX0, FX1, h3)
for y in rows3:
    H(FX0, FX1, y)
panels = [[300, 666, 747, 821, 895, 969, 1043, 1116, 1192, 1263, 1343],
          [1349, 1646, 1719, 1790, 1855, 1927, 2000, 2075, 2146, 2220, 2292],
          [2298, 2590, 2664, 2742, 2818, 2894, 2970, 3046, 3123, 3199, 3300]]
hdr3 = [["TEST"], ["FORM"], ["DATE"], ["SCORE"], ["GRADE", "EQUIV-", "ALENT"], ["AGE", "EQUIV-", "ALENT"],
        ["%ILE", "RANK"], ["C.A."], ["M.A."], ["I.Q."]]
key3 = ["test", "form", "date", "score", "grade_equivalent", "age_equivalent", "pctile_rank", "ca", "ma", "iq"]
for p, xs in enumerate(panels):
    for j in range(10):
        if j:
            V(xs[j], t3 + 6, b3_)
        if hdr3[j] == ["TEST"]:
            T("TEST", (xs[0] + xs[1]) / 2, 1053, 15, "Schola", "c")
        else:
            TC(hdr3[j], xs[j], xs[j + 1], t3 + 6, h3, 10.5)
        for r, (ya, yb) in enumerate(zip([h3] + rows3[:-1], rows3)):
            R(f"III.panel{p+1}.row{r+1}.{key3[j]}", xs[j], ya, xs[j + 1], yb)
VV(1343, t3 + 6, b3_); VV(2292, t3 + 6, b3_)

# ============================ IV. SECONDARY SCHOOL PROGRESS ============================
HH(FX0, FX1, b3_, gap=6)
T("IV.  SECONDARY SCHOOL PROGRESS", 1580, 1264, 17, "Schola-Bold", x1=2068)
t4, yl4, h4top, h4mid, h4bot = 1269, 1320, 1333, 1380, 1425
rows4 = [1467, 1501, 1533, 1567, 1601, 1635, 1670, 1702, 1736]
foot4 = [1781, 1812, 1846]
b4_ = 1857
HH(FX0, FX1, t4, gap=6)
blocks = [
    # x0, [teacher, periods, r1..r6, final, units] left edges, x_end, year-line offsets
    (300, [629, 679, 722, 765, 812, 857, 905, 950, 994, 1043], 1084,
     dict(year=(330, 390, 520), school=(525, 600, 925), sy1=(935, 955, 995), sy2=(1000, 1022, 1075))),
    (1090, [1361, 1405, 1450, 1496, 1542, 1585, 1632, 1675, 1719, 1763], 1807,
     dict(year=(1105, 1165, 1240), school=(1290, 1365, 1650), sy1=(1665, 1685, 1725), sy2=(1735, 1755, 1797))),
    (1813, [2067, 2114, 2161, 2205, 2252, 2295, 2340, 2386, 2432, 2474], 2522,
     dict(year=(1830, 1890, 1945), school=(1975, 2050, 2340), sy1=(2360, 2385, 2425), sy2=(2435, 2465, 2505))),
    (2528, [2810, 2853, 2896, 2945, 2993, 3040, 3086, 3133, 3178, 3226], 3300,
     dict(year=(2545, 2605, 2690), school=(2700, 2780, 3080), sy1=(3100, 3125, 3170), sy2=(3180, 3205, 3250))),
]
names4 = ["subject", "teacher", "periods_per_wk"] + [f"rating_{i}" for i in range(1, 7)] + ["final_rating", "units"]
for bi, (x0, cx, xend, yl) in enumerate(blocks):
    blk = f"IV.block{bi+1}"
    # YEAR / SCHOOL / 19__ - 19__
    T("YEAR", yl["year"][0], yl4, 10, x1=yl["year"][1] - 6)
    H(yl["year"][1], yl["year"][2], yl4 + 2, ULINE)
    T("SCHOOL", yl["school"][0], yl4, 10, x1=yl["school"][1] - 6)
    H(yl["school"][1], yl["school"][2], yl4 + 2, ULINE)
    T("19", yl["sy1"][0], yl4, 10)
    H(yl["sy1"][1], yl["sy1"][2], yl4 + 2, ULINE)
    T("-19", yl["sy2"][0] - 8, yl4, 10)
    H(yl["sy2"][1], yl["sy2"][2], yl4 + 2, ULINE)
    R(f"{blk}.year", yl["year"][1], yl4 - 38, yl["year"][2], yl4 + 8)
    R(f"{blk}.school", yl["school"][1], yl4 - 38, yl["school"][2], yl4 + 8)
    R(f"{blk}.sy_from", yl["sy1"][0], yl4 - 38, yl["sy1"][2], yl4 + 8)
    R(f"{blk}.sy_to", yl["sy2"][0] - 8, yl4 - 38, yl["sy2"][2], yl4 + 8)
    # header
    H(x0, xend, h4top); H(cx[2], cx[8], h4mid); H(x0, xend, h4bot)
    edges = [x0] + cx + [xend]
    for j, x in enumerate(cx):
        V(x, h4mid if 3 <= j + 0 <= 7 and j >= 3 else h4top, rows4[-1])
    TC(["SUBJECTS"], x0, cx[0], h4top, h4bot, 12)
    TV(["TEACHERS" if bi == 0 else "TEACHER"], cx[0], cx[1], h4top, h4bot, 10.5)
    TV(["PERIODS", "PER WK."], cx[1], cx[2], h4top, h4bot, 9.5)
    TC(["PERIODIC RATINGS"], cx[2], cx[8], h4top, h4mid, 11)
    for k in range(6):
        TC([str(k + 1)], cx[2 + k], cx[3 + k], h4mid, h4bot, 12)
    TV(["FINAL", "RATING"], cx[8], cx[9], h4top, h4bot, 9.5)
    TV(["UNITS"], cx[9], xend, h4top, h4bot, 10.5)
    # subject rows
    for r, (ya, yb) in enumerate(zip([h4bot] + rows4[:-1], rows4)):
        H(x0, xend, yb)
        for j, nm in enumerate(names4):
            R(f"{blk}.row{r+1:02d}.{nm}", edges[j], ya, edges[j + 1], yb)
    H(x0, xend, rows4[-1] + 5)
    R(f"{blk}.table", x0, h4bot, xend, rows4[-1])
    # footer lines
    for y in foot4:
        H(x0, xend, y)
    if bi == 0:
        for lab, y, k in (("Teacher in charge", foot4[0], "teacher_in_charge"), ("School", foot4[1], "footer_school"),
                          ("Division", foot4[2], "footer_division")):
            T(lab, 330, y - 3, 13)
    for y0, y1, k in ((rows4[-1] + 5, foot4[0], "teacher_in_charge"), (foot4[0], foot4[1], "footer_school"),
                      (foot4[1], foot4[2], "footer_division")):
        R(f"{blk}.{k}", x0, y0, xend, y1)
    R(f"{blk}.below_table_right", cx[7], rows4[-1], xend, b4_,
      note="general average / total units are usually hand-written here, under FINAL RATING and UNITS")
    if bi:
        VV(x0 - 6, t4 + 6, b4_)
HH(FX0, FX1, b4_, gap=6)

# ============================ V. ACTIVITIES AND HONORS ============================
t5, mid6, h5, b5_ = 1902, 1930, 1966, 2327
rows5 = [2006, 2041, 2077, 2112, 2151, 2184, 2216, 2249, 2281, 2318]
T("V.  ACTIVITIES AND HONORS", 620, 1895, 17, "Schola-Bold", x1=1016)
T("VI.  APPRAISAL OF STUDENT BEHAVIOR AND CONDUCT", 1878, 1893, 17, "Schola-Bold", x1=2615)
HH(FX0, FX1, t5, gap=6)
H(FX0, FX1, h5)
for y in rows5:
    H(FX0, FX1, y)
acts = [["Arts", "Band", "Boy Scout", "Class Officer", "Club Membership", "Club Officer", "Dramatics", "Girl Scout",
         "Glee Club", "Junior Police"],
        ["Officer (P.M.T.)", "Orchestra", "School Paper", "Specialized Ball Games", "Student Council", "Swimming",
         "Track and Field", "Community Service", "Average", "Honors:"]]
vcols = [[300, 610, 665, 721, 774, 826], [826, 1091, 1148, 1206, 1259, 1311]]
for hi, cols in enumerate(vcols):
    TC(["ACTIVITY"], cols[0], cols[1], t5 + 6, h5, 13.5)
    for k, rn in enumerate(["I", "II", "III", "IV"]):
        V(cols[1 + k], t5 + 6, rows5[-1])
        TC([rn], cols[1 + k], cols[2 + k], t5 + 6, h5, 12)
    for r, a in enumerate(acts[hi]):
        T(a, cols[0] + (25 if hi == 0 else 10), rows5[r] - 4, 15.5)
        key = a.lower().replace(" ", "_").replace("(", "").replace(")", "").replace(".", "").replace(":", "")
        for k in range(4):
            R(f"V.{key}.yr{k+1}", cols[1 + k], ([h5] + rows5)[r], cols[2 + k], rows5[r])
V(826, t5 + 6, rows5[-1])

# ============================ VI. APPRAISAL ============================
VV(1311, t5 + 6, b5_)
q = [["Cleanliness", "Courage and Bravery", "Courtesy and Politeness", "Helpfulness and Cooperation",
      "Honesty and Truthfulness", "Industriousness", "Leadership and Initiative", "Loyalty and Patriotism",
      "Modesty and Simplicity", "Obedience"],
     ["Promptness and Punctuality", "Self-control", "Sportsmanship", "Thrift and Economy", "", "", "Average", "", "", ""]]
vi = [[1317, 1638, 1683, 1736, 1789, 1846, 1896, 1953, 2008, 2064, 2121, 2176, 2234, 2285],
      [2291, 2607, 2667, 2723, 2780, 2837, 2894, 2949, 3003, 3058, 3118, 3170, 3226, 3300]]
for hi, cols in enumerate(vi):
    TC(["QUALITIES"], cols[0], cols[1], t5 + 6, h5, 13.5)
    H(cols[1], cols[13], mid6)
    for k in range(12):
        V(cols[1 + k], t5 + 6 if k % 2 == 0 else mid6, rows5[-1])
        TC(["P" if k % 2 == 0 else "T"], cols[1 + k], cols[2 + k], mid6, h5, 11)
    for k, rn in enumerate(["I", "II", "III", "IV"]):
        TC([rn], cols[1 + 2 * k], cols[3 + 2 * k], t5 + 6, mid6, 11)
    for r, qq in enumerate(q[hi]):
        if not qq:
            continue
        e = T(qq, cols[0] + 15, rows5[r] - 4, 15.5)
        H((e - LEFT) / S + OX + 4, cols[1] - 6, rows5[r] - 5, ULINE)
        key = qq.lower().replace(" ", "_").replace("-", "_")
        for k in range(12):
            R(f"VI.{key}.{'P' if k % 2 == 0 else 'T'}{k//2+1}", cols[1 + k], ([h5] + rows5)[r], cols[2 + k], rows5[r])
VV(2285, t5 + 6, b5_)
HH(FX0, FX1, b5_, gap=6)

# ============================ VII - X ============================
t7, g7, h7, b7_ = 2371, 2418, 2461, 2680
rows7 = [2503, 2541, 2575, 2608, 2642]
T("VII.  ATTENDANCE RECORD", 635, 2363, 17, "Schola-Bold", x1=1018)
T("VIII.  WITHDRAWAL RECORD", 1515, 2363, 17, "Schola-Bold", x1=1910)
T("IX.  RE-ENTRY RECORD", 2335, 2365, 17, "Schola-Bold", x1=2650)
T("X.  LIBRARY", 2995, 2360, 17, "Schola-Bold", x1=3170)
HH(FX0, FX1, t7, gap=6)
H(FX0, FX1, h7)
for y in rows7:
    H(FX0, FX1, y)


def table(cols, heads, prefix, keys, sub=None):
    for j in range(len(cols) - 1):
        top = t7 + 6
        if sub and j in sub["cols"]:
            top = g7
        if j:
            V(cols[j], top, b7_)
        if heads[j]:
            TC(heads[j], cols[j], cols[j + 1], top, h7, 10.5)
        if keys[j]:
            for r, (ya, yb) in enumerate(zip([h7] + rows7, rows7 + [b7_])):
                R(f"{prefix}.row{r+1}.{keys[j]}", cols[j], ya, cols[j + 1], yb)
    if sub:
        for lab, (a, b) in sub["groups"].items():
            H(cols[a], cols[b + 1], g7)
            TC([lab], cols[a], cols[b + 1], t7 + 6, g7, 10.5)


c7 = [300, 442, 524, 601, 812, 895, 1096, 1307]
table(c7, [["YEAR"], ["DAYS", "PRESENT"], ["TIMES", "ABSENT"], ["CHIEF CAUSE"], ["TIMES", "TARDY"], ["CHIEF CAUSE"], None],
      "VII", ["year", "days_present", "times_absent", "absence_cause", "times_tardy", "tardiness_cause", None],
      {"cols": [2, 3, 4, 5], "groups": {"ABSENCE": (2, 3), "TARDINESS": (4, 5)}})
V(1096, t7 + 6, b7_)
VV(1307, t7 + 6, b7_)
table([1313, 1413, 1618, 2090], [["DATE"], ["CAUSE"], ["TRANSFERRED TO"]], "VIII", ["date", "cause", "transferred_to"])
VV(2090, t7 + 6, b7_)
table([2096, 2202, 2402, 2870], [["DATE"], ["CAUSE"], ["RECEIVED FROM"]], "IX", ["date", "cause", "received_from"])
V(2870, t7 + 6, b7_, 1.0)
table([2870, 2978, 3082, 3183, 3300], [["YEAR"], ["ABILITY", "TO USE", "MATERIALS"], ["READING", "INTEREST"],
                                       ["NUMBER", "OF APPR'D", "BOOKS", "READ"]],
      "X", ["year", "ability_to_use_materials", "reading_interest", "books_read"])
HH(FX0, FX1, b7_, gap=7)

# ============================ CODE USED ============================
lt, lb = b7_ + 7, 2825
for x in (485, 846, 1228, 1596, 2096, 2611, 3031):
    V(x, lt, lb)
T("CODE", 395, 2748, 19, "Schola-Bold", "c")
T("USED", 395, 2778, 19, "Schola-Bold", "c")
lg = [
    (520, [(2722, "III.", 0, "C.A. =Chronological Age"), (2745, "", 0, "M.A. =Mental Age"), (2768, "", 0, "I.Q.  =Intelligence Quotient")], 42),
    (875, [(2720, "V.", 0, "E =Exceptional participation =1"), (2742, "", 0, "A =Average participation    =2"),
           (2764, "", 0, "N =No participation         =3")], 32),
    (1258, [(2714, "VI.", 0, "1.  Superior ............. 95-100"), (2736, "", 0, "2.  Above average...... 85- 94"),
            (2758, "", 0, "3.  Average ............. 75- 84"), (2780, "", 0, "4.  Below average .... 65- 74"),
            (2802, "", 0, "5.  Low ................. ........")], 40),
    (1632, [(2720, "VII.", 0, "1. Sickness          5. Truancy"), (2742, "", 0, "2. Home chores    6. Indifference"),
            (2764, "", 0, "3. Employment     7. Classroom atmosphere"), (2786, "", 0, "4. Bad weather     8. Distance of home")], 46),
    (2148, [(2710, "VIII.", 0, "1. Transferred         6. Home chores"), (2732, "", 0, "2. Employment        7. School atmosphere"),
            (2754, "", 0, "3. Poor health         8. Financial difficulty"), (2776, "", 0, "4. Marriage             9. Death"),
            (2798, "", 0, "5. Poor scholarship 10. Distance of home")], 52),
    (2643, [(2707, "IX.", 0, "1. Transfer from another school"), (2729, "", 0, "2. Loss of job"),
            (2751, "", 0, "3. Health regained"), (2773, "", 0, "4. Desire for additional schooling"),
            (2795, "", 0, "5. Persuasion by school authorities")], 44),
    (3048, [(2714, "X.", 0, "A =Above average"), (2736, "", 0, "B =Average"), (2758, "", 0, "C =Below average"),
            (2780, "", 0, "D =Unsatisfactory")], 30),
]
span_end = {520: 805, 875: 1195, 1258: 1555, 1632: 1930, 2148: 2500, 2643: 2972, 3048: 3255}
cap = 13
for x, items, ind in lg:
    sc = None
    for i, (y, num, _, s) in enumerate(items):
        if num:
            T(num, x, y, cap)
        if i == 0:
            T(s, x + ind, y, cap, x1=span_end[x], minsc=0.7, maxsc=1.4)
            sc = T.last_sc
        else:
            T(s, x + ind, y, cap, sc=sc)

# ======================= RECONSTRUCTION LABEL =======================
# Printed in the top and bottom margins, outside the ruled frame and every field region.
def stamp_label(y_mm, size_pt=7.5):
    c.saveState()
    c.setFillColor(Color(.25, .25, .25))
    c.setFont("Heros-Bold", size_pt)
    c.drawCentredString(PAGE_W / 2 * mm, (PAGE_H - y_mm) * mm, RECONSTRUCTION_LABEL)
    c.restoreState()


stamp_label(8.0)
stamp_label(293.0)

c.showPage()
c.save()

meta = {
    "form": "DECS Form 137-A (Revised March, 1960) - Secondary School Permanent Cumulative Record",
    "label": RECONSTRUCTION_LABEL,
    "template_status": "reconstructed_for_evaluation",
    "intended_records": "1994-95 school-year records (assumed: the Revised March 1960 printing was still in use)",
    "provenance": {
        "basis": "Generated, cleaned layout supplied under the school's authorization to digitize its records.",
        "geometry_origin": "Traced from two straightened photographs of filled forms (Gulod NHS); positions averaged. "
                           "Accepted by the project owner on 2026-12-03 as the reconstruction basis.",
        "is_original_blank_scan": False,
        "original_blank_available": False,
        "calibration_against_class_b_photos": "none performed for this reconstruction; validation used synthetic pages only",
        "generator": "make_form137.py (TeX Gyre Schola / Heros typefaces stand in for the original printing's typefaces)",
    },
    "page": {"size": "A3 landscape", "width_mm": PAGE_W, "height_mm": PAGE_H},
    "printed_area_mm": {"x": round(X(300), 2), "y": round(Y(310), 2), "w": round(3000 * S, 2), "h": round(2515 * S, 2)},
    "coordinates": "x_mm/y_mm/w_mm/h_mm from the page's top-left corner; x/y/w/h are the same box as fractions of "
                   "page width/height.",
    "source": "Traced from two straightened photos of real forms (Gulod NHS); positions averaged; typical error "
              "about 1 mm.",
    "notes": {
        "IV.blockN": "Section IV: 4 year-blocks left to right, 9 subject rows each (row09 often holds the general average).",
        "general_average": "Not a printed field. Usually written in FINAL RATING on the first empty row after the "
                           "subjects, or below the table (IV.blockN.below_table_right).",
    },
    "regions": regions,
}
with open(OUT_DIR / REGIONS_NAME, "w", encoding="utf-8") as f:
    json.dump(meta, f, indent=1, ensure_ascii=False)
print(len(regions), "regions ->", OUT_DIR / PDF_NAME, "and", OUT_DIR / REGIONS_NAME)
