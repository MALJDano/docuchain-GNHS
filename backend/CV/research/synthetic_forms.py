"""
Synthetic Form-137-like documents with exact geometric ground truth.

Nothing here is derived from a real record: the "form" is an invented printed
layout (grid, headings, labels) and every filled value is synthetic. The
generator exists so the pipeline can be benchmarked and regression-tested
end to end - including template registration - without processing student
documents.

A dataset consists of:
    reference.png          the blank printed layout (the template reference)
    regions.json           field boxes in the reference frame (fractional) +
                           _reference_image metadata, same format as regions_*.json
    pages/<id>.jpg         "photographs" of filled copies
    truth/<id>.json        per page: synthetic values, H_ref_to_photo (3x3),
                           photo size, capture parameters
    truth/<id>_clean.png   the filled page rendered in the reference frame
                           (used to check that a crop shows the intended field)

Geometry convention: pixel-centre coordinates, as used by OpenCV
(warpPerspective maps the centre of destination pixel (x, y)).
"""

import json
import os
import random
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(__file__).resolve().parents[1] / "fonts"
HANDWRITING_FONTS = sorted(str(p) for p in FONT_DIR.glob("*.ttf"))

REF_W, REF_H = 2000, 1500          # reference frame (template) size in pixels

# Synthetic, obviously fictitious values only.
SYNTHETIC_SURNAMES = ["REYES", "SANTOS", "BAUTISTA", "MENDOZA", "GARCIA", "TORRES", "VILLANUEVA", "AQUINO"]
SYNTHETIC_GIVEN = ["ANA", "JUAN", "MARIA", "JOSE", "LUZ", "PEDRO", "ROSA", "CARLO"]

# Field layout in the reference frame: (x1, y1, x2, y2) in pixels.
FIELD_LAYOUT = {
    "student_name":    {"box": (300, 230, 1150, 300), "type": "handwritten", "data_type": "name"},
    "lrn":             {"box": (1400, 230, 1900, 300), "type": "handwritten", "data_type": "lrn"},
    "school":          {"box": (300, 330, 1150, 400), "type": "printed", "data_type": "school"},
    "school_year":     {"box": (1400, 330, 1900, 400), "type": "handwritten", "data_type": "school_year"},
    "general_average": {"box": (1650, 1330, 1900, 1400), "type": "handwritten", "data_type": "grade"},
    # Grade-table cells (one subject row): tests small numeric cells.
    "rating_q1":       {"box": (900, 700, 1030, 760), "type": "handwritten", "data_type": "grade"},
    "rating_q2":       {"box": (1030, 700, 1160, 760), "type": "handwritten", "data_type": "grade"},
    "final_rating":    {"box": (1420, 700, 1560, 760), "type": "handwritten", "data_type": "grade"},
}

_LABEL_WORDS = ["FILIPINO", "ENGLISH", "MATHEMATICS", "SCIENCE", "HISTORY", "ARTS", "MUSIC",
                "HEALTH", "VALUES", "TECHNOLOGY", "CITIZENSHIP", "PHYSICAL ED", "HOMEROOM"]


def _put(draw_cv, text, org, scale, thick, s):
    cv2.putText(draw_cv, text, (int(org[0] * s), int(org[1] * s)), cv2.FONT_HERSHEY_SIMPLEX,
                scale * s, (25, 25, 25), max(1, int(round(thick * s))), cv2.LINE_AA)


def render_blank_form(s: float = 1.0) -> np.ndarray:
    """The printed layout at scale s (s=1 -> REF_W x REF_H). Deterministic."""
    W, H = int(round(REF_W * s)), int(round(REF_H * s))
    img = np.full((H, W, 3), (236, 240, 242), np.uint8)
    line = lambda p, q, t=2: cv2.line(img, (int(p[0] * s), int(p[1] * s)), (int(q[0] * s), int(q[1] * s)),
                                       (30, 30, 30), max(1, int(round(t * s))), cv2.LINE_AA)
    # Header
    _put(img, "REPUBLIC OF SYNTHETICA", (620, 70), 1.3, 2, s)
    _put(img, "SAMPLE SECONDARY PERMANENT RECORD - TEST FORM 9", (360, 140), 1.25, 3, s)
    _put(img, "FORM T-9 (SYNTHETIC LAYOUT, NOT AN OFFICIAL DOCUMENT)", (520, 185), 0.8, 2, s)
    # Header fields: label + underline
    _put(img, "Name:", (90, 290), 1.1, 2, s); line((290, 300), (1160, 300))
    _put(img, "LRN:", (1250, 290), 1.1, 2, s); line((1390, 300), (1910, 300))
    _put(img, "School:", (90, 390), 1.1, 2, s); line((290, 400), (1160, 400))
    _put(img, "School Year:", (1180, 390), 0.9, 2, s); line((1390, 400), (1910, 400))
    # Grade table
    x_cols = [80, 900, 1030, 1160, 1290, 1420, 1560, 1700, 1920]
    y_rows = [560, 640, 700] + [700 + 60 * i for i in range(1, 11)]
    for y in y_rows:
        line((x_cols[0], y), (x_cols[-1], y))
    for x in x_cols:
        line((x, y_rows[0]), (x, y_rows[-1]))
    _put(img, "SUBJECT", (330, 615), 1.0, 2, s)
    for i, lab in enumerate(["Q1", "Q2", "Q3", "Q4"]):
        _put(img, lab, (x_cols[1 + i] + 40, 615), 1.0, 2, s)
    _put(img, "FINAL", (x_cols[5] + 20, 615), 0.9, 2, s)
    _put(img, "UNITS", (x_cols[6] + 20, 615), 0.9, 2, s)
    _put(img, "REMARKS", (x_cols[7] + 40, 615), 0.9, 2, s)
    for i, word in enumerate(_LABEL_WORDS[:11]):
        _put(img, word, (100, y_rows[2] + 60 * i + 42), 0.85, 2, s)
    # Footer
    _put(img, "General Average:", (1300, 1385), 1.0, 2, s); line((1640, 1400), (1910, 1400))
    _put(img, "Certified true copy - synthetic test layout", (90, 1460), 0.75, 2, s)
    rng = random.Random(7)   # fixed decorative marks give extra stable features
    for k in range(40):
        x, y = rng.randint(60, 1940), rng.randint(1420, 1480)
        _put(img, str(k % 10), (x, y), 0.5, 1, s)
    return img


def _font(path: str, px: int):
    return ImageFont.truetype(path, px)


def synthetic_values(rng: random.Random) -> dict:
    grade = lambda: str(rng.randint(75, 98))
    year = rng.randint(1985, 2015)
    return {
        "student_name": f"{rng.choice(SYNTHETIC_SURNAMES)}, {rng.choice(SYNTHETIC_GIVEN)}",
        "lrn": "".join(str(rng.randint(0, 9)) for _ in range(12)),
        "school": "SAMPLE NATIONAL HIGH SCHOOL",
        "school_year": f"{year}-{year + 1}",
        "general_average": f"{rng.randint(75, 97)}.{rng.randint(0, 99):02d}",
        "rating_q1": grade(), "rating_q2": grade(), "final_rating": grade(),
    }


def render_filled(values: dict, s: float, rng: random.Random, font_path: str) -> np.ndarray:
    """Blank form + values, all drawn at scale s (crisp at capture resolution)."""
    base = render_blank_form(s)
    pil = Image.fromarray(cv2.cvtColor(base, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    for name, spec in FIELD_LAYOUT.items():
        x1, y1, x2, y2 = spec["box"]
        text = values[name]
        if spec["type"] == "printed":
            # Printed values use a plain bitmap-like rendering via OpenCV later.
            continue
        box_h = (y2 - y1) * s
        size = int(box_h * 0.80)
        font = _font(font_path, size)
        tx = x1 * s + 0.05 * (x2 - x1) * s
        ty = y1 * s + 0.02 * box_h
        ink = (20, 40, 140) if rng.random() < 0.6 else (25, 25, 25)   # blue or black ballpoint
        draw.text((tx, ty), text, font=font, fill=ink)
    out = cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR).copy()
    for name, spec in FIELD_LAYOUT.items():
        if spec["type"] == "printed":
            x1, y1, x2, y2 = spec["box"]
            _put(out, values[name], (x1 + 15, y2 - 18), 1.0, 2, s)
    return out


@dataclass
class CaptureParams:
    scale: float = 2.4             # page pixels per reference pixel
    margin: float = 0.08           # desk margin around the page (fraction of page size)
    tilt: float = 0.03             # perspective corner jitter (fraction of page size)
    quarter_turns: int = 0         # 0..3, counter-clockwise (np.rot90)
    illumination: float = 0.25     # strength of a lighting gradient
    noise: float = 3.0             # gaussian noise sigma
    jpeg_quality: int = 92
    seed: int = 0
    extra: dict = field(default_factory=dict)


def _rot90_matrix(k: int, w: int, h: int) -> np.ndarray:
    """Matrix for np.rot90(img, k) on an image of width w, height h (pixel centres)."""
    k %= 4
    M = np.eye(3)
    cw, ch = w, h
    for _ in range(k):
        # one CCW quarter turn: (x, y) -> (y, cw - 1 - x); size becomes (ch, cw)
        R = np.array([[0, 1, 0], [-1, 0, cw - 1], [0, 0, 1]], dtype=np.float64)
        M = R @ M
        cw, ch = ch, cw
    return M


def capture(filled_page: np.ndarray, p: CaptureParams):
    """
    Simulate a phone photo of a page. Returns (photo, H_page_to_photo) where the
    page is the filled page at its own pixel grid.
    """
    rng = np.random.RandomState(p.seed)
    ph, pw = filled_page.shape[:2]
    mx, my = int(pw * p.margin), int(ph * p.margin)
    W, H = pw + 2 * mx, ph + 2 * my
    src = np.float32([[0, 0], [pw - 1, 0], [pw - 1, ph - 1], [0, ph - 1]])
    jit = lambda: rng.uniform(-p.tilt, p.tilt)
    dst = np.float32([[mx + jit() * pw, my + jit() * ph],
                      [mx + pw - 1 + jit() * pw, my + jit() * ph],
                      [mx + pw - 1 + jit() * pw, my + ph - 1 + jit() * ph],
                      [mx + jit() * pw, my + ph - 1 + jit() * ph]])
    Hm = cv2.getPerspectiveTransform(src, dst).astype(np.float64)
    desk = np.zeros((H, W, 3), np.uint8)
    desk[:] = (40, 52, 70)                      # dark desk
    photo = cv2.warpPerspective(filled_page, Hm, (W, H), dst=desk, borderMode=cv2.BORDER_TRANSPARENT,
                                flags=cv2.INTER_LINEAR)
    # Lighting gradient and sensor noise (non-generative degradations)
    gx = np.linspace(1.0 - p.illumination, 1.0, W, dtype=np.float32)[None, :, None]
    photo = np.clip(photo.astype(np.float32) * gx + rng.normal(0, p.noise, photo.shape), 0, 255).astype(np.uint8)
    if p.quarter_turns % 4:
        R = _rot90_matrix(p.quarter_turns, W, H)
        photo = np.ascontiguousarray(np.rot90(photo, p.quarter_turns))
        Hm = R @ Hm
    return photo, Hm


def build_dataset(out_dir: str, n_pages: int = 6, seed: int = 1234, capture_variants=None,
                  reference_scale: float = 2.4) -> dict:
    """
    Write a complete synthetic dataset to out_dir and return its manifest.
    capture_variants: list of CaptureParams overrides (dicts), cycled over pages.
    reference_scale: resolution of reference.png relative to the 2000x1500 base
        frame. The Phase 0 pipeline registers at the reference photo's own
        resolution (real references are ~24 MP photos), so a photo-like
        reference resolution reproduces its behaviour. Ground-truth
        homographies are always expressed in the base frame.
    """
    out = Path(out_dir)
    (out / "pages").mkdir(parents=True, exist_ok=True)
    (out / "truth").mkdir(parents=True, exist_ok=True)
    ref = render_blank_form(reference_scale)
    cv2.imwrite(str(out / "reference.png"), ref)
    regions = {
        "_reference_image": "reference.png",
        "_raw_aspect": "landscape",
        "_fixed_rotation": 0,
        "_synthetic": True,
    }
    for name, spec in FIELD_LAYOUT.items():
        x1, y1, x2, y2 = spec["box"]
        regions[name] = {
            "coordinates": [round(x1 / REF_W, 6), round(y1 / REF_H, 6), round(x2 / REF_W, 6), round(y2 / REF_H, 6)],
            "unit": "fraction", "type": spec["type"], "data_type": spec["data_type"],
            "ocr_psm": 7,
        }
    with open(out / "regions.json", "w", encoding="utf-8") as f:
        json.dump(regions, f, indent=2)

    variants = capture_variants or [{}]
    rng = random.Random(seed)
    pages = []
    for i in range(n_pages):
        v = dict(variants[i % len(variants)])
        params = CaptureParams(seed=seed + i, **v)
        values = synthetic_values(rng)
        font = HANDWRITING_FONTS[i % len(HANDWRITING_FONTS)]
        filled = render_filled(values, params.scale, rng, font)
        photo, H_page_to_photo = capture(filled, params)
        S = np.array([[params.scale, 0, 0.5 * params.scale - 0.5],
                      [0, params.scale, 0.5 * params.scale - 0.5], [0, 0, 1]], dtype=np.float64)
        H_ref_to_photo = H_page_to_photo @ S
        pid = f"synthetic_{i:03d}"
        cv2.imwrite(str(out / "pages" / f"{pid}.jpg"), photo, [cv2.IMWRITE_JPEG_QUALITY, params.jpeg_quality])
        clean_ref_frame = render_filled(values, 1.0, random.Random(seed + i), font)
        cv2.imwrite(str(out / "truth" / f"{pid}_clean.png"), clean_ref_frame)
        truth = {
            "page_id": pid, "synthetic": True, "values": values, "font": os.path.basename(font),
            "photo_size": [photo.shape[1], photo.shape[0]],
            "reference_size": [REF_W, REF_H],
            "H_ref_to_photo": H_ref_to_photo.tolist(),
            "capture": {k: getattr(params, k) for k in ("scale", "margin", "tilt", "quarter_turns",
                                                         "illumination", "noise", "jpeg_quality", "seed")},
        }
        with open(out / "truth" / f"{pid}.json", "w", encoding="utf-8") as f:
            json.dump(truth, f, indent=2)
        pages.append(pid)
    manifest = {"synthetic": True, "pages": pages, "regions": "regions.json", "reference": "reference.png",
                "reference_scale": reference_scale, "base_frame": [REF_W, REF_H],
                "generator": "CV/research/synthetic_forms.py", "seed": seed}
    with open(out / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Generate a synthetic benchmark dataset (no real data).")
    ap.add_argument("out_dir")
    ap.add_argument("--pages", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1234)
    args = ap.parse_args()
    variants = [
        {"scale": 2.4},                                  # ~5.3k x 4.0k photo, landscape
        {"scale": 2.4, "quarter_turns": 1},              # sideways photo (portrait)
        {"scale": 1.6, "tilt": 0.05},                    # lower resolution, stronger perspective
        {"scale": 2.9, "illumination": 0.4},             # ~24 MP-class, uneven light
    ]
    m = build_dataset(args.out_dir, args.pages, args.seed, variants)
    print(json.dumps(m, indent=2))
