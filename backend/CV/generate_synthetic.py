#!/usr/bin/env python3
"""
Synthetic Training Data Generator
===================================
Renders synthetic Form 137 field crops with known labels, to fine-tune
TrOCR without waiting for hundreds of hand-labelled real documents.

WHAT THIS TARGETS — AND WHAT IT DOESN'T
----------------------------------------
The most diagnosable failure in this project is a LANGUAGE-PRIOR bias, not
a visual one. TrOCR reads the digits fine but completes an isolated
two-digit grade into a plausible year:

    81      ->  1981
    83.20   ->  1983-30

That happens because TrOCR was trained on handwritten English prose, where
a bare two-digit number usually belongs to a date. Showing it thousands of
isolated grades labelled as grades is exactly the corrective signal needed,
and it does not require real documents.

What synthetic data will NOT fix: reading faded pencil on yellowed 1983
paper, or a washed-out photocopy. That is a visual domain gap - synthetic
crops look synthetic. Expect the year bias to improve and the degraded
documents to stay hard. Say so when reporting results rather than
attributing any overall gain to this data.

DESIGN NOTES
------------
- Labels are generated first and rendered second, so ground truth is exact
  by construction. No transcription step, no labelling errors.
- Degradation is applied to mimic photographed forms: ruling lines, paper
  texture, blur, noise, rotation, uneven lighting, JPEG artefacts. Without
  these the model learns to read clean renders and transfers poorly.
- Field types mirror the real regions files (grade, lrn, school_year,
  name, school) so the synthetic set matches what the pipeline asks for.
- A held-out split is written separately. Never train on it.

Usage:
    python generate_synthetic.py --out synthetic --count 2000
    python generate_synthetic.py --out synthetic --count 500 --fields grade lrn
    python generate_synthetic.py --out synthetic --count 20 --preview
"""

import argparse
import csv
import os
import random
import string

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Filipino surnames and given names, so synthetic names resemble the real
# distribution rather than generic English ones.
SURNAMES = [
    "ZABANAL", "NAELGA", "LIMPIO", "ALCABAZA", "DELA CRUZ", "SANTOS",
    "REYES", "MENDOZA", "GARCIA", "BAUTISTA", "OCAMPO", "RAMOS",
    "AQUINO", "VILLANUEVA", "CASTRO", "FLORES", "RIVERA", "TORRES",
    "GONZALES", "DOMINGO", "NAVARRO", "SALAZAR", "PASCUAL", "MARQUEZ",
    "ESTRADA", "BALTAZAR", "MAGPANTAY", "CABRERA", "DIZON", "GALVEZ",
]

GIVEN_NAMES = [
    "PEARLY", "ROWEGINE", "JOHN REY RENAN", "CELIA", "JUAN", "MARIA",
    "JOSE", "ANA", "PEDRO", "ROSA", "MIGUEL", "CARMEN", "ANGELO",
    "JASMINE", "MARK", "GRACE", "PAOLO", "KRISTINE", "DANIEL", "ALTHEA",
    "FRANCIS", "MICHELLE", "RAFAEL", "BEA", "NOEL", "IVY", "RENATO",
]

MIDDLE_NAMES = [
    "DE LA CRUZ", "MAYAO", "ALAIRA", "SANTOS", "REYES", "M.", "A.",
    "B.", "C.", "GARCIA", "LOPEZ", "TAN", "SY", "VELASCO",
]

SCHOOL_PREFIXES = [
    "GULOD", "TAWOG", "MARINIG", "SAN ROQUE", "CABUYAO", "BANLIC",
    "PULO", "MAMATID", "BIGAA", "BUTONG", "CASILE", "DIEZMO",
]

SCHOOL_SUFFIXES = [
    "NATIONAL HIGH SCHOOL", "HIGH SCHOOL", "NHS", "ELEMENTARY SCHOOL",
    "ELEM. SCHOOL", "BARANGAY HIGH SCHOOL", "INTEGRATED SCHOOL",
]

PLACES = [
    "CABUYAO", "LAGUNA", "CAMARINES SUR", "ANTIQUE", "BATANGAS",
    "CALOOCAN CITY", "QUEZON CITY", "CAVITE", "RIZAL", "BULACAN",
]


# ---------------------------------------------------------------------------
# Label generation - ground truth is decided before anything is drawn
# ---------------------------------------------------------------------------

def make_grade():
    """Grades cluster in the 70-95 band; decimals appear on some templates."""
    if random.random() < 0.45:
        return str(random.randint(70, 98))
    whole = random.randint(70, 97)
    frac = random.choice(["00", "20", "25", "40", "50", "60", "75", "80"])
    return f"{whole}.{frac}"


def make_lrn():
    """12 digits. Leading digit is non-zero, as real LRNs are."""
    return str(random.randint(1, 9)) + "".join(
        random.choice(string.digits) for _ in range(11)
    )


def make_school_year():
    """Both the modern 2015-2016 form and the older 1983-84 short form."""
    start = random.randint(1975, 2024)
    if random.random() < 0.3:
        return f"{start}-{(start + 1) % 100:02d}"
    return f"{start}-{start + 1}"


def make_name():
    surname = random.choice(SURNAMES)
    given = random.choice(GIVEN_NAMES)
    if random.random() < 0.5:
        return f"{surname}, {given} {random.choice(MIDDLE_NAMES)}"
    return f"{surname}, {given}"


def make_school():
    return f"{random.choice(SCHOOL_PREFIXES)} {random.choice(SCHOOL_SUFFIXES)}"


def make_place():
    return random.choice(PLACES)


GENERATORS = {
    "grade": make_grade,
    "lrn": make_lrn,
    "school_year": make_school_year,
    "name": make_name,
    "school": make_school,
    "place": make_place,
}


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def load_fonts(font_dir):
    fonts = []
    if os.path.isdir(font_dir):
        for f in sorted(os.listdir(font_dir)):
            if f.lower().endswith((".ttf", ".otf")):
                fonts.append(os.path.join(font_dir, f))
    if not fonts:
        raise SystemExit(
            f"No fonts found in {font_dir!r}.\n"
            "Download a few handwriting fonts, e.g.:\n"
            "  curl -L -o fonts/Caveat.ttf https://raw.githubusercontent.com/"
            "google/fonts/main/ofl/caveat/Caveat%5Bwght%5D.ttf"
        )
    return fonts


def paper_background(w, h):
    """Aged paper: a warm base with blotches and a lighting gradient."""
    base = random.randint(198, 246)
    warmth = random.randint(0, 26)
    img = Image.new("RGB", (w, h),
                     (min(255, base + warmth), min(255, base + warmth // 2), base))

    arr = np.array(img).astype(np.float32)

    # Low-frequency blotching - uneven ageing and paper grain
    small = np.random.normal(0, 9, (max(2, h // 16), max(2, w // 16), 1))
    blotch = np.array(Image.fromarray(
        np.clip(small + 128, 0, 255).astype(np.uint8).squeeze()
    ).resize((w, h), Image.BICUBIC)).astype(np.float32) - 128
    arr += blotch[:, :, None]

    # Lighting gradient - photographs are rarely evenly lit
    gx = np.linspace(random.uniform(-14, 14), random.uniform(-14, 14), w)
    gy = np.linspace(random.uniform(-10, 10), random.uniform(-10, 10), h)
    arr += (gx[None, :] + gy[:, None])[:, :, None]

    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def draw_ruling(draw, w, h, style):
    """
    Ruling lines, which every real crop contains and which the model must
    learn to ignore rather than read as characters.
    """
    ink = (random.randint(40, 110),) * 3
    if style == "underline":
        y = h - random.randint(4, max(5, h // 6))
        draw.line([(0, y), (w, y)], fill=ink, width=random.choice([1, 1, 2]))
    elif style == "dotted":
        y = h - random.randint(4, max(5, h // 6))
        for x in range(0, w, random.randint(5, 9)):
            draw.line([(x, y), (x + 2, y)], fill=ink, width=1)
    elif style == "box":
        draw.rectangle([0, 0, w - 1, h - 1], outline=ink, width=1)
    elif style == "double":
        y = h - random.randint(5, max(6, h // 6))
        draw.line([(0, y), (w, y)], fill=ink, width=1)
        draw.line([(0, y + 3), (w, y + 3)], fill=ink, width=1)


def render_field(text, font_path, printed=False):
    """Render one field crop at a realistic size with ruling and margins."""
    size = random.randint(34, 52)
    try:
        font = ImageFont.truetype(font_path, size)
    except OSError:
        font = ImageFont.load_default()

    tmp = Image.new("RGB", (10, 10))
    box = ImageDraw.Draw(tmp).textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]

    pad_x = random.randint(18, 60)
    pad_y = random.randint(10, 24)
    w, h = tw + pad_x * 2, th + pad_y * 2

    img = paper_background(w, h)
    draw = ImageDraw.Draw(img)
    draw_ruling(draw, w, h, random.choice(
        ["underline", "underline", "dotted", "box", "double", "none"]))

    ink = random.randint(18, 78)
    # Blue-black or black ink, as on the real forms
    colour = (ink, ink, min(255, ink + random.randint(0, 45)))
    draw.text((pad_x - box[0], pad_y - box[1]), text, font=font, fill=colour)
    return img


def degrade(img):
    """
    Simulate photographing a document: rotation, blur, noise, contrast
    loss, compression. Without this the model learns clean renders and
    transfers poorly to real photos.
    """
    # Slight rotation - handheld photos are never square
    if random.random() < 0.8:
        img = img.rotate(random.uniform(-2.2, 2.2), resample=Image.BICUBIC,
                          expand=False, fillcolor=(226, 222, 212))

    if random.random() < 0.75:
        img = img.filter(ImageFilter.GaussianBlur(random.uniform(0.3, 1.5)))

    arr = np.array(img).astype(np.float32)

    # Sensor noise
    arr += np.random.normal(0, random.uniform(2, 11), arr.shape)

    # Contrast/fade - the 1983 and 2008 failure modes
    if random.random() < 0.45:
        factor = random.uniform(0.55, 0.9)
        arr = (arr - 128) * factor + 128 + random.randint(-12, 18)

    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    # JPEG artefacts, since source photos are compressed
    if random.random() < 0.55:
        import io
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=random.randint(45, 88))
        buf.seek(0)
        img = Image.open(buf).convert("RGB")

    return img


# ---------------------------------------------------------------------------
# Dataset generation
# ---------------------------------------------------------------------------

def generate(out_dir, count, fields, font_dir, val_split=0.15, seed=42,
              preview=False):
    random.seed(seed)
    np.random.seed(seed)

    fonts = load_fonts(font_dir)
    print(f"Using {len(fonts)} font(s): "
          f"{', '.join(os.path.basename(f) for f in fonts)}")

    images_dir = os.path.join(out_dir, "images")
    os.makedirs(images_dir, exist_ok=True)

    rows = []
    per_field = max(1, count // len(fields))

    for field in fields:
        gen = GENERATORS[field]
        # 'school' and 'place' are printed on several templates; render a
        # share of them with a non-handwriting font so the model sees both.
        printed_share = 0.5 if field in ("school", "place") else 0.0

        for i in range(per_field):
            text = gen()
            font = random.choice(fonts)
            img = render_field(text, font)
            img = degrade(img)

            name = f"{field}_{i:05d}.png"
            img.save(os.path.join(images_dir, name))
            rows.append({"crop_filename": name, "source_image": "synthetic",
                          "field_name": field, "label": text})

        print(f"  {field}: {per_field}")

    random.shuffle(rows)
    n_val = int(len(rows) * val_split)
    val_rows, train_rows = rows[:n_val], rows[n_val:]

    for split, data in (("labels.csv", train_rows), ("labels_val.csv", val_rows)):
        path = os.path.join(out_dir, split)
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f, fieldnames=["crop_filename", "source_image", "field_name", "label"])
            writer.writeheader()
            writer.writerows(data)

    print(f"\nTotal: {len(rows)} crops")
    print(f"  train      -> {out_dir}/labels.csv       ({len(train_rows)})")
    print(f"  validation -> {out_dir}/labels_val.csv   ({len(val_rows)})")
    print(f"  images     -> {images_dir}")

    if preview:
        sheet = os.path.join(out_dir, "preview.png")
        make_preview(images_dir, rows[:24], sheet)
        print(f"  preview    -> {sheet}")

    print("\nNext:")
    print(f"  python finetune_trocr.py {out_dir} -o finetuned_model --epochs 5")
    print("\nThen evaluate on the REAL documents, which were never trained on:")
    print("  python hwr_accuracy.py dataset --by-field "
          "--model microsoft/trocr-base-handwritten")
    print("  python hwr_accuracy.py dataset --by-field --model ./finetuned_model")


def make_preview(images_dir, rows, out_path, cols=3):
    """Contact sheet so you can eyeball whether the synthetic crops look
    anything like the real ones before spending hours training."""
    thumbs = []
    for r in rows:
        img = Image.open(os.path.join(images_dir, r["crop_filename"]))
        scale = 70 / img.height
        img = img.resize((int(img.width * scale), 70), Image.LANCZOS)
        thumbs.append((img, r["label"]))

    cell_w = max(t[0].width for t in thumbs) + 16
    cell_h = 70 + 22
    rows_n = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cell_w * cols, cell_h * rows_n), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)

    for idx, (img, label) in enumerate(thumbs):
        x = (idx % cols) * cell_w + 8
        y = (idx // cols) * cell_h
        sheet.paste(img, (x, y))
        draw.text((x, y + 72), label[:32], fill=(160, 0, 0))

    sheet.save(out_path)


def main():
    parser = argparse.ArgumentParser(
        description="Generate synthetic Form 137 field crops with exact labels."
    )
    parser.add_argument("--out", default="synthetic", help="Output directory")
    parser.add_argument("--count", type=int, default=2000,
                         help="Total crops across all fields")
    parser.add_argument("--fields", nargs="*",
                         default=["grade", "lrn", "school_year", "name", "school"],
                         choices=list(GENERATORS),
                         help="Which field types to generate")
    parser.add_argument("--font-dir", default="fonts",
                         help="Folder of .ttf/.otf handwriting fonts")
    parser.add_argument("--val-split", type=float, default=0.15)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--preview", action="store_true",
                         help="Write a contact sheet of the first 24 crops")
    args = parser.parse_args()

    generate(args.out, args.count, args.fields, args.font_dir,
              val_split=args.val_split, seed=args.seed, preview=args.preview)


if __name__ == "__main__":
    main()
