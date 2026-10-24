#!/usr/bin/env python3
"""
Synthetic Full-Page Form 137 Generator
========================================
Renders complete form pages with exact bounding boxes for every field
value, so a field DETECTOR can be trained without anyone hand-drawing a
single box.

WHY FULL PAGES

generate_synthetic.py renders isolated field crops, which trains a model
to READ a crop it is handed. It cannot teach a model to FIND the fields.
Locating them is currently done with fractional coordinates calibrated by
hand per template, plus ORB alignment to a reference photo - no learning
involved, and it only works for templates someone has already calibrated.

Box annotations are the blocker for a learned detector: they normally mean
a person drawing rectangles on hundreds of documents. Rendering the page
ourselves removes that entirely - we place the text, so we know exactly
where it is.

THE HONEST RISK

Synthetic-to-real transfer already failed once on this project, for
recognition: a model fine-tuned on rendered crops scored 42% where the
pretrained model scored 88%. Betting that layout transfers better than
glyph appearance is a hypothesis, not a fact. The argument for it is that
box positions are geometric while recognition depends on fine stroke
texture, and geometry survives rendering differences better. That has to
be MEASURED on real pages, which is what real_boxes.py exists for - it
derives ground-truth boxes for the actual photographs from the existing
regions files, so the detector can be scored on real documents.

Do not skip that step. A detector that scores well on synthetic pages and
has never been checked against a real one tells you nothing.

OUTPUT

    out_dir/
      images/page_00000.png        the rendered, degraded page
      boxes.json                   per page: [{field, x1, y1, x2, y2}, ...]
      preview/page_00000_boxes.png (with --preview) boxes drawn on, to verify

Usage:
    python generate_pages.py --out ./pages --count 300 --preview
"""

import argparse
import json
import os
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from generate_synthetic import (
    GENERATORS, load_fonts, load_printed_fonts, paper_background,
)

# Fields placed as label/value rows in the page header block. The value box
# is what the detector learns to find; the printed label is context, and
# deliberately NOT a target - a detector that locates the word "Name:"
# rather than the name next to it would be useless.
#   (field, printed label, value generator, may_title_case)
# may_title_case is False for acronyms: .title() turns "LRN" into "Lrn",
# which no real form prints.
HEADER_FIELDS = [
    ("student_name",    "NAME",            "name",        True),
    ("lrn",             "LRN",             "lrn",         False),
    ("school",          "SCHOOL",          "school",      True),
    ("district",        "DISTRICT",        "place",       True),
    ("division",        "DIVISION",        "place",       True),
    ("school_year",     "SCHOOL YEAR",     "school_year", True),
    ("general_average", "GENERAL AVERAGE", "grade",       True),
]

SUBJECTS = [
    "English", "Filipino", "Mathematics", "Science", "Araling Panlipunan",
    "MAPEH", "Edukasyon sa Pagpapakatao", "TLE", "Values Education",
]


def _text_size(draw, text, font):
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1], box


def _load_font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def render_page(hand_fonts, printed_fonts, width=1240, height=1754,
                 printed_share=0.4):
    """
    Render one page and return (PIL image, [box dicts]).

    Boxes are in page pixel coordinates at this stage, before any
    degradation. degrade_page() transforms them to match.

    Layout is randomised within limits - margins, row spacing, which
    optional fields appear, label casing, whether a grades table is drawn
    - so a detector learns "the value sits to the right of its label"
    rather than memorising one fixed arrangement.
    """
    img = paper_background(width, height)
    draw = ImageDraw.Draw(img)
    boxes = []

    printed_font_path = random.choice(printed_fonts)
    label_size = random.randint(19, 25)
    label_font = _load_font(printed_font_path, label_size)
    ink = random.randint(20, 70)
    label_colour = (ink, ink, ink)

    margin_x = random.randint(60, 110)
    y = random.randint(50, 90)

    # ---- masthead -------------------------------------------------------
    title_font = _load_font(printed_font_path, label_size + random.randint(6, 12))
    for line in ("Republic of the Philippines",
                 "DEPARTMENT OF EDUCATION",
                 random.choice(["SCHOLASTIC RECORD", "PERMANENT RECORD",
                                 "FORM 137-A", "SECONDARY STUDENT'S PERMANENT RECORD"])):
        tw, th, bb = _text_size(draw, line, title_font)
        draw.text(((width - tw) / 2 - bb[0], y - bb[1]), line,
                   font=title_font, fill=label_colour)
        y += th + random.randint(8, 16)

    y += random.randint(14, 30)
    draw.line([(margin_x, y), (width - margin_x, y)], fill=label_colour, width=2)
    y += random.randint(18, 34)

    # ---- header field rows ----------------------------------------------
    # A page omits a field sometimes, as the real templates do (LRN exists
    # only on the 2015 form, district/division are missing from some).
    fields = [f for f in HEADER_FIELDS
              if f[0] in ("student_name", "school_year", "general_average")
              or random.random() < 0.75]
    random.shuffle(fields) if random.random() < 0.25 else None

    for field_name, label_text, gen_key, may_title in fields:
        label = (label_text.title()
                 if may_title and random.random() < 0.3 else label_text)
        label = label + random.choice([":", " :", ""])
        lw, lh, lbb = _text_size(draw, label, label_font)
        draw.text((margin_x - lbb[0], y - lbb[1]), label,
                   font=label_font, fill=label_colour)

        # The value starts after the label, at a column that varies a
        # little so the detector cannot rely on a fixed x.
        value_x = margin_x + lw + random.randint(18, 70)
        value_text = GENERATORS[gen_key]()

        is_printed = random.random() < printed_share
        vfont_path = random.choice(printed_fonts if is_printed else hand_fonts)
        vsize = label_size + (random.randint(-2, 3) if is_printed
                               else random.randint(2, 10))
        vfont = _load_font(vfont_path, vsize)

        vw, vh, vbb = _text_size(draw, value_text, vfont)
        # Keep the value on the page
        if value_x + vw > width - margin_x:
            value_x = max(margin_x + lw + 18, width - margin_x - vw)

        baseline_jitter = random.randint(-3, 3) if not is_printed else 0
        vy = y + (lh - vh) // 2 + baseline_jitter
        if is_printed:
            vink = random.randint(25, 95)
            vcolour = (vink, vink, vink)
        else:
            vink = random.randint(18, 78)
            vcolour = (vink, vink, min(255, vink + random.randint(0, 45)))
        draw.text((value_x - vbb[0], vy - vbb[1]), value_text,
                   font=vfont, fill=vcolour)

        # Underline the value area, as the real forms do
        rule_y = y + lh + random.randint(2, 7)
        if random.random() < 0.8:
            draw.line([(value_x - 6, rule_y), (width - margin_x, rule_y)],
                       fill=label_colour, width=1)

        pad = random.randint(3, 9)
        boxes.append({
            "field": field_name,
            "x1": max(0, value_x - pad),
            "y1": max(0, vy - pad),
            "x2": min(width, value_x + vw + pad),
            "y2": min(height, vy + vh + pad),
            "render_mode": "printed" if is_printed else "handwritten",
        })

        y += lh + random.randint(22, 44)

    # ---- grades table ----------------------------------------------------
    # Not a detection target, but real pages are dominated by it. Without
    # it the detector would learn that "page = a few lines of text", and
    # the ruling lines are exactly the kind of clutter it must ignore.
    if random.random() < 0.85 and y < height - 400:
        y += random.randint(10, 30)
        rows = random.randint(5, len(SUBJECTS))
        n_cols = random.choice([4, 5, 6])
        row_h = random.randint(34, 48)
        table_w = width - 2 * margin_x
        col_w = table_w * 0.45
        grade_col_w = (table_w - col_w) / (n_cols - 1)
        small_font = _load_font(printed_font_path, max(13, label_size - 5))

        header_y = y
        for j, head in enumerate(["SUBJECT"] + ["1", "2", "3", "4", "F"][:n_cols - 1]):
            hx = margin_x + (0 if j == 0 else col_w + (j - 1) * grade_col_w) + 8
            draw.text((hx, header_y + 6), head, font=small_font, fill=label_colour)
        y += row_h

        for i in range(rows):
            subject = SUBJECTS[i % len(SUBJECTS)]
            draw.text((margin_x + 8, y + 6), subject, font=small_font,
                       fill=label_colour)
            for j in range(n_cols - 1):
                gx = margin_x + col_w + j * grade_col_w
                gfont_path = random.choice(hand_fonts)
                gfont = _load_font(gfont_path, small_font.size + 4)
                gtext = str(random.randint(75, 98))
                draw.text((gx + grade_col_w / 2 - 12, y + 2), gtext,
                           font=gfont, fill=(40, 40, 90))
            y += row_h

        # grid
        table_top = header_y
        table_bottom = y
        for i in range(rows + 2):
            ly = table_top + i * row_h
            if ly <= table_bottom:
                draw.line([(margin_x, ly), (width - margin_x, ly)],
                           fill=label_colour, width=1)
        xs = [margin_x, margin_x + col_w] + [
            margin_x + col_w + k * grade_col_w for k in range(1, n_cols)]
        for lx in xs:
            draw.line([(lx, table_top), (lx, table_bottom)],
                       fill=label_colour, width=1)

    # ---- lower page --------------------------------------------------------
    # Real Form 137 pages are full. Leaving the bottom half blank taught the
    # detector that every field lives in a narrow band near the top - the
    # first draft put 100% of boxes between 10% and 30% of page height, which
    # is a detector that has learned the generator rather than the document.
    # The blocks below fill the page AND move some fields down it.
    y = _lower_page(draw, img, boxes, width, height, y, margin_x,
                     label_font, small_font_path=printed_font_path,
                     label_colour=label_colour, hand_fonts=hand_fonts,
                     printed_fonts=printed_fonts, label_size=label_size,
                     printed_share=printed_share)

    return img, boxes


def _lower_page(draw, img, boxes, width, height, y, margin_x, label_font,
                 small_font_path, label_colour, hand_fonts, printed_fonts,
                 label_size, printed_share):
    """
    Fill the rest of the page: an attendance block, a certification
    paragraph, and signature lines - the furniture a real record carries.

    The attendance block contributes real detection targets low on the
    page, which is the point: it spreads the boxes vertically instead of
    leaving them bunched under the masthead.
    """
    small = _load_font(small_font_path, max(13, label_size - 4))

    # --- a second block of label/value rows, placed lower down ----------
    if y < height - 430 and random.random() < 0.8:
        y += random.randint(26, 60)
        heading = random.choice(["ATTENDANCE RECORD", "REMARKS",
                                  "ELIGIBILITY FOR ADMISSION", "CERTIFICATION"])
        draw.text((margin_x, y), heading, font=label_font, fill=label_colour)
        y += label_font.size + random.randint(12, 22)

        # one or two more detectable values, far from the header block
        for field_name, label_text, gen_key in random.sample(
                [("school_year", "DATE OF ADMISSION", "school_year"),
                 ("general_average", "FINAL AVERAGE", "grade"),
                 ("school", "SCHOOL LAST ATTENDED", "school")],
                k=random.choice([1, 2])):
            label = label_text + random.choice([":", " :", ""])
            lw, lh, lbb = _text_size(draw, label, small)
            draw.text((margin_x - lbb[0], y - lbb[1]), label, font=small,
                       fill=label_colour)

            value_x = margin_x + lw + random.randint(16, 50)
            value_text = GENERATORS[gen_key]()
            is_printed = random.random() < printed_share
            vfont = _load_font(
                random.choice(printed_fonts if is_printed else hand_fonts),
                small.size + (1 if is_printed else random.randint(3, 8)))
            vw, vh, vbb = _text_size(draw, value_text, vfont)
            if value_x + vw > width - margin_x:
                value_x = max(margin_x + lw + 16, width - margin_x - vw)
            vink = random.randint(20, 90)
            vcolour = ((vink, vink, vink) if is_printed
                        else (vink, vink, min(255, vink + 40)))
            draw.text((value_x - vbb[0], y - vbb[1]), value_text,
                       font=vfont, fill=vcolour)

            pad = random.randint(3, 8)
            boxes.append({
                "field": field_name,
                "x1": max(0, value_x - pad), "y1": max(0, y - pad),
                "x2": min(width, value_x + vw + pad),
                "y2": min(height, y + vh + pad),
                "render_mode": "printed" if is_printed else "handwritten",
            })
            y += max(lh, vh) + random.randint(18, 34)

    # --- certification paragraph ----------------------------------------
    if y < height - 260 and random.random() < 0.85:
        y += random.randint(18, 40)
        para = ("This is to certify that the above is a true record of the "
                "scholastic standing of the student named herein, as it "
                "appears in the permanent records of this school.")
        words, line = para.split(), ""
        for wd in words:
            trial = (line + " " + wd).strip()
            if _text_size(draw, trial, small)[0] > width - 2 * margin_x:
                draw.text((margin_x, y), line, font=small, fill=label_colour)
                y += small.size + 7
                line = wd
            else:
                line = trial
        if line:
            draw.text((margin_x, y), line, font=small, fill=label_colour)
            y += small.size + 7

    # --- signature lines --------------------------------------------------
    if y < height - 150:
        # Usually sit these at the foot of the page, as a real record does,
        # rather than immediately under whatever came before.
        if random.random() < 0.7:
            y = height - random.randint(110, 210)
        else:
            y = min(height - random.randint(90, 150), y + random.randint(40, 110))
        slots = random.choice([1, 2, 2, 3])
        slot_w = (width - 2 * margin_x) / slots
        for s in range(slots):
            sx = margin_x + s * slot_w
            line_w = slot_w * random.uniform(0.6, 0.88)
            draw.line([(sx, y), (sx + line_w, y)], fill=label_colour, width=1)
            cap = random.choice(["Principal", "Registrar", "Class Adviser",
                                  "School Head", "Date"])
            draw.text((sx + 6, y + 6), cap, font=small, fill=label_colour)

    return y


# ---------------------------------------------------------------------------
# Page-level degradation, with boxes carried along
# ---------------------------------------------------------------------------

def degrade_page(img, boxes, perspective=True):
    """
    Simulate photographing the page, and move the boxes with it.

    The perspective warp is the reason this function exists rather than
    reusing the crop degrader. A warped page whose boxes were left at
    their original coordinates would train the detector on targets that
    drift further off-field the stronger the warp - and nothing in the
    loss curve or the box count would reveal it. The same homography is
    therefore applied to the box corners, and the result is re-fitted to
    an axis-aligned rectangle.
    """
    arr = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    h, w = arr.shape[:2]
    pts = [[b["x1"], b["y1"], b["x2"], b["y2"]] for b in boxes]

    if perspective:
        # Corners nudged independently: a page held by hand is never flat.
        m = min(w, h) * random.uniform(0.004, 0.022)
        src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        dst = np.float32([[random.uniform(-m, m), random.uniform(-m, m)],
                           [w + random.uniform(-m, m), random.uniform(-m, m)],
                           [w + random.uniform(-m, m), h + random.uniform(-m, m)],
                           [random.uniform(-m, m), h + random.uniform(-m, m)]])
        H = cv2.getPerspectiveTransform(src, dst)
        arr = cv2.warpPerspective(arr, H, (w, h),
                                   borderMode=cv2.BORDER_REPLICATE)

        new_pts = []
        for x1, y1, x2, y2 in pts:
            corners = np.float32([[[x1, y1]], [[x2, y1]],
                                   [[x2, y2]], [[x1, y2]]])
            moved = cv2.perspectiveTransform(corners, H).reshape(-1, 2)
            new_pts.append([moved[:, 0].min(), moved[:, 1].min(),
                             moved[:, 0].max(), moved[:, 1].max()])
        pts = new_pts

    # lighting gradient
    if random.random() < 0.8:
        gx, gy = np.meshgrid(np.linspace(0, 1, w), np.linspace(0, 1, h))
        ang = random.uniform(0, 2 * np.pi)
        grad = (np.cos(ang) * gx + np.sin(ang) * gy)
        # np.ptp(x), not x.ptp() - the ndarray method was removed in numpy 2.
        grad = (grad - grad.min()) / (np.ptp(grad) + 1e-6)
        strength = random.uniform(0.10, 0.34)
        arr = np.clip(arr * (1 - strength * grad[..., None]), 0, 255).astype(np.uint8)

    if random.random() < 0.5:
        k = random.choice([3, 3, 5])
        arr = cv2.GaussianBlur(arr, (k, k), random.uniform(0.3, 1.2))

    if random.random() < 0.7:
        noise = np.random.normal(0, random.uniform(2, 9), arr.shape)
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)

    if random.random() < 0.6:
        ok, enc = cv2.imencode(".jpg", arr,
                                [int(cv2.IMWRITE_JPEG_QUALITY),
                                 random.randint(38, 88)])
        if ok:
            arr = cv2.imdecode(enc, cv2.IMREAD_COLOR)

    out_boxes = []
    for b, (x1, y1, x2, y2) in zip(boxes, pts):
        x1 = max(0, min(int(round(x1)), w - 1))
        y1 = max(0, min(int(round(y1)), h - 1))
        x2 = max(x1 + 1, min(int(round(x2)), w))
        y2 = max(y1 + 1, min(int(round(y2)), h))
        nb = dict(b)
        nb.update({"x1": x1, "y1": y1, "x2": x2, "y2": y2})
        out_boxes.append(nb)

    return Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)), out_boxes


def draw_boxes(img, boxes, colour=(220, 20, 40)):
    """Overlay boxes with labels, for eyeballing that they still fit."""
    out = img.copy()
    d = ImageDraw.Draw(out)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 15)
    except OSError:
        f = ImageFont.load_default()
    for b in boxes:
        d.rectangle([b["x1"], b["y1"], b["x2"], b["y2"]], outline=colour, width=3)
        d.text((b["x1"], max(0, b["y1"] - 17)), b["field"], fill=colour, font=f)
    return out


def generate(out_dir, count, font_dir, seed=42, preview=False,
              printed_share=0.4, width=1240, height=1754, perspective=True):
    random.seed(seed)
    np.random.seed(seed)

    hand_fonts = load_fonts(font_dir)
    printed_fonts = load_printed_fonts(font_dir)
    if not printed_fonts:
        print("  WARNING: no printed fonts found; every value will be "
              "handwriting. See generate_synthetic.py --printed-share.")
        printed_fonts = hand_fonts

    images_dir = os.path.join(out_dir, "images")
    os.makedirs(images_dir, exist_ok=True)
    preview_dir = os.path.join(out_dir, "preview")
    if preview:
        os.makedirs(preview_dir, exist_ok=True)

    print(f"Handwriting fonts: {len(hand_fonts)}   Printed fonts: {len(printed_fonts)}")
    print(f"Rendering {count} page(s) at {width}x{height}...")

    manifest, field_counts = [], {}
    for i in range(count):
        page, boxes = render_page(hand_fonts, printed_fonts, width, height,
                                   printed_share=printed_share)
        page, boxes = degrade_page(page, boxes, perspective=perspective)

        name = f"page_{i:05d}.png"
        page.save(os.path.join(images_dir, name))
        for b in boxes:
            field_counts[b["field"]] = field_counts.get(b["field"], 0) + 1
        manifest.append({"image": name, "width": width, "height": height,
                          "boxes": boxes})

        if preview and i < 12:
            draw_boxes(page, boxes).save(
                os.path.join(preview_dir, f"page_{i:05d}_boxes.png"))

        if (i + 1) % 50 == 0:
            print(f"  {i + 1}/{count}")

    with open(os.path.join(out_dir, "boxes.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)

    total = sum(field_counts.values())
    print(f"\n{count} pages, {total} boxes")
    for k in sorted(field_counts, key=lambda k: -field_counts[k]):
        print(f"  {k:18} {field_counts[k]:>6}")
    print(f"\n  images -> {images_dir}")
    print(f"  boxes  -> {os.path.join(out_dir, 'boxes.json')}")
    if preview:
        print(f"  preview-> {preview_dir}   <- LOOK AT THESE FIRST")
        print("\nCheck that every red box sits on its field, especially near "
              "the page corners where the perspective warp moves things most. "
              "A box that has drifted off its value would train the detector "
              "on the wrong target, and nothing downstream would reveal it.")


def main():
    p = argparse.ArgumentParser(
        description="Render synthetic full Form 137 pages with field boxes.")
    p.add_argument("--out", default="pages")
    p.add_argument("--count", type=int, default=300)
    p.add_argument("--font-dir", default="fonts")
    p.add_argument("--printed-share", type=float, default=0.4)
    p.add_argument("--width", type=int, default=1240)
    p.add_argument("--height", type=int, default=1754)
    p.add_argument("--no-perspective", action="store_true",
                    help="Skip the perspective warp (flat pages only)")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--preview", action="store_true",
                    help="Also write the first 12 pages with boxes drawn on")
    a = p.parse_args()

    generate(a.out, a.count, a.font_dir, seed=a.seed, preview=a.preview,
              printed_share=a.printed_share, width=a.width, height=a.height,
              perspective=not a.no_perspective)


if __name__ == "__main__":
    main()
