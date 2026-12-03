#!/usr/bin/env python3
"""
Composite Page Generator — synthetic values on real Form 137 pages
====================================================================
Training data for a field DETECTOR that looks like the real document,
because it IS the real document with the values swapped out.

WHY NOT RENDER THE WHOLE PAGE

generate_pages.py draws a Form 137 from scratch. Put its output beside a
real scan and the gap is obvious: the real Form 137-A is landscape, built
from ten numbered sections of wall-to-wall ruled grid, carries eight
side-by-side grade tables, pasted photographs and a school seal, and the
field values are perhaps 1% of the page width. A rendered imitation has
large text on a sparse page. A detector trained on it learns to find big
text in white space, which is not the problem.

This script takes the opposite approach:

    1. load a REAL photographed page
    2. erase the existing value inside each calibrated field region
    3. render a new synthetic value into that same region
    4. the region IS the ground-truth box - nothing to annotate

What comes out has the real grid, the real photographs, the real seal, the
real paper, the real camera angle and the real value scale. Only the text
differs. The regions_*.json files already hold the coordinates, so the
annotation that normally blocks detector work is simply already done.

HONEST LIMITS

  - Layout diversity is whatever source pages you have. A detector trained
    this way learns YOUR templates, not arbitrary forms. For digitising
    these records that is the requirement, not a shortcut.
  - Erasing the old value is imperfect. Inpainting reconstructs paper from
    the surrounding pixels and can leave faint ghosting, and a printed
    ruling line crossing the box may be partly rebuilt. --preview exists
    so you look at this rather than trusting it.
  - Every page descends from a handful of originals, so the backgrounds
    repeat. Use several source photos.

Usage:
    python composite_pages.py --page images/2015/IMG_0957.HEIC \\
        -r regions_2015_tight.json --out ./real_pages --count 200 --preview

    # several source photos of the same template
    python composite_pages.py --pages-dir images/2015 \\
        -r regions_2015_tight.json --out ./real_pages --count 400 --preview
"""

import argparse
import glob
import json
import os
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from form137_ocr import (load_image_as_cv2, load_regions, load_region_metadata,
                          orient_image, extract_region)
from generate_synthetic import GENERATORS, load_fonts, load_printed_fonts

# Which value generator feeds each field name in the regions files.
FIELD_GENERATORS = {
    "general_average": "grade",
    "lrn": "lrn",
    "school_year": "school_year",
    "student_name": "name",
    "school": "school",
    "district": "place",
    "division": "place",
}


def region_box(image, region):
    """Pixel box for a region, honouring fractional coordinates."""
    h, w = image.shape[:2]
    x1, y1, x2, y2 = region["coordinates"]
    if region.get("unit") == "fraction":
        x1, x2 = x1 * w, x2 * w
        y1, y2 = y1 * h, y2 * h
    x1 = max(0, min(int(x1), w - 1))
    y1 = max(0, min(int(y1), h - 1))
    x2 = max(x1 + 1, min(int(x2), w))
    y2 = max(y1 + 1, min(int(y2), h))
    return x1, y1, x2, y2


def sample_ink_colour(crop):
    """
    The pen colour actually used on this page, taken as the mean of the
    darkest few percent of pixels.

    Writing new values in a generic black would make every composite
    distinguishable from its source at a glance, and would teach a
    detector that synthetic ink looks a particular way.
    """
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    # Darkest 1.5%, not 4%. At 4% the mean pulled in the grey shoulder
    # around each stroke and came out at 54 on a page whose real ink
    # reaches 7 - the composited values were visibly lighter than the pen
    # beside them, and no later step could darken them past the sampled
    # value.
    thresh = np.percentile(g, 1.5)
    mask = g <= thresh
    if mask.sum() < 12:
        return (40, 40, 60)
    bgr = crop[mask].mean(axis=0)
    return tuple(int(c) for c in bgr)


def stroke_width(gray):
    """
    Mean thickness, in pixels, of the ink strokes in a crop.

    Threshold to an ink mask, distance-transform it so every ink pixel
    carries its distance to the nearest paper pixel, and take twice the
    80th percentile of those distances. A pixel in the middle of a stroke
    sits half the stroke's width from the edge, so doubling recovers the
    width; the percentile rather than the max keeps junctions and blobs
    from dominating.

    This replaced an ink-COVERAGE match (what fraction of the box is
    ink), which failed badly: coverage depends on how much text is in the
    box as well as how thick it is, so matching a box whose real contents
    were longer than the new value forced the strokes enormously fat to
    make up the area - the value came out as an illegible black bar.
    Stroke width is independent of how much text there is.
    """
    mask = (gray < np.median(gray) - 25).astype(np.uint8)
    if mask.sum() < 20:
        return 0.0
    dt = cv2.distanceTransform(mask, cv2.DIST_L2, 3)
    return float(2.0 * np.percentile(dt[mask > 0], 80))


def erase_value(page, box, dilate=5):
    """
    Clear a field box back to bare paper.

    Method: estimate the paper by median-blurring each colour channel with
    a kernel wider than any pen stroke - that keeps the paper tone, the
    lighting gradient and the page shadow while losing thin dark marks -
    then replace every ink pixel with its paper estimate and restore a
    little grain so the patch is not conspicuously smooth.

    Two earlier attempts were worse:

      - cv2.inpaint with a 92nd-percentile ink mask removed only the
        darkest few percent of pixels. 'REDACTED,' was still plainly
        readable after erasing, and a detector trained on that would see
        two overlapping values in one box.
      - Thresholding on absolute darkness erased printed ruling lines
        unevenly, leaving broken fragments that look stranger than a clean
        field.

    Ruling lines crossing the box are removed along with the ink. That is
    accepted: a short clean gap in a line is far less damaging than a
    half-erased previous value, and the lines outside the box are
    untouched.
    """
    x1, y1, x2, y2 = box
    box_h = max(1, y2 - y1)

    # Pad generously: the median needs to see more paper than ink. A pad of
    # 8px around a tight box left the window sampling mostly strokes, and
    # the background estimate came back containing the very text it was
    # meant to remove - 'REDACTED,' survived erasure, faint but readable.
    pad = max(10, box_h)
    X1, Y1 = max(0, x1 - pad), max(0, y1 - pad)
    X2, Y2 = min(page.shape[1], x2 + pad), min(page.shape[0], y2 + pad)
    patch = page[Y1:Y2, X1:X2]
    if patch.size < 12:
        return

    # Kernel scales with TEXT height, not patch size: stroke width tracks
    # the writing, and a window well wider than a stroke is what makes the
    # median return paper. Measured on a ghosting case: k=25 left the text
    # legible, k=41 (2x box height) cleared it.
    k = int(np.clip(2 * box_h + 1, 11, 61))
    if k % 2 == 0:
        k += 1
    k = min(k, (min(patch.shape[:2]) // 2) * 2 - 1) if min(patch.shape[:2]) > 12 else k
    k = max(k, 5)
    if k % 2 == 0:
        k += 1
    bg = np.dstack([cv2.medianBlur(patch[:, :, c], k) for c in range(3)])

    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    darker = cv2.subtract(cv2.cvtColor(bg, cv2.COLOR_BGR2GRAY), gray)

    inner = darker[y1 - Y1:y2 - Y1, x1 - X1:x2 - X1]
    if inner.size == 0:
        return

    # Otsu finds the ink/paper split from the data instead of a fixed
    # percentile, which was the previous bug. The floor stops it inventing
    # a split in a box that happens to be empty already.
    if int(inner.max()) < 20:
        return
    thr, _ = cv2.threshold(inner, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    thr = max(12.0, thr * 0.75)

    mask = np.zeros(gray.shape, np.uint8)
    mask[y1 - Y1:y2 - Y1, x1 - X1:x2 - X1] = (inner > thr).astype(np.uint8) * 255
    if dilate:
        mask = cv2.dilate(mask, np.ones((dilate, dilate), np.uint8))

    out = patch.copy()
    sel = mask > 0
    out[sel] = bg[sel]

    # A perfectly smooth fill reads as a patch. Match the local grain.
    grain = float(np.std(cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY))) * 0.12
    if grain > 0.4 and sel.any():
        noise = np.random.normal(0, min(grain, 4.0), out.shape)
        out = np.clip(out.astype(float) + noise * sel[..., None], 0, 255).astype(np.uint8)

    page[Y1:Y2, X1:X2] = out


def text_height(gray):
    """
    Height in pixels of the writing in a crop, ignoring ruling lines.

    Rows that are more than 60% ink are the printed rule the value sits
    on, not the value, so they are dropped before the extent is taken -
    otherwise every field measures the full height of its box.
    """
    mask = gray < np.median(gray) - 25
    # Require real ink mass, not just a few dark pixels. A nearly blank
    # field still has specks and paper grain: the empty LRN box measured
    # 6px of "writing", and the new value was rendered at 6px - a third
    # the size of everything around it on the page.
    if mask.sum() < max(60, 0.02 * mask.size):
        return 0
    rows = mask.sum(1).astype(float)
    rows[rows > 0.6 * mask.shape[1]] = 0
    if rows.max() < 2:
        return 0
    ink = np.flatnonzero(rows >= 0.15 * rows.max())
    return int(ink[-1] - ink[0] + 1) if len(ink) else 0


def _fit_font(draw, text, font_paths, box_w, box_h, target_ink_h=None,
               size_basis=None):
    """
    Largest font that keeps the text inside the box.

    Matching the real value scale is the whole point of compositing onto a
    real page: a value rendered twice the size of the one it replaced
    would undo the realism the real background buys.

    Size comes from target_ink_h - how tall the writing in this box
    actually was - and only falls back to a fraction of the box when that
    could not be measured. Sizing off the box alone made the rendered
    value's size depend on how LONG it was: a short value grew until it
    filled the box height, a long one hit the width limit and shrank, so
    the same field came out at wildly different sizes from page to page
    while the real writing on those pages is all about one size.

    The measurement is CLAMPED into 0.35..0.72 of the box height, not
    accepted-or-discarded against those bounds. Discarding created a
    cliff: a field measuring 0.78 of its box was sized at 0.78, while one
    measuring 0.81 fell through to a 0.54 fallback. Two photos of the
    same form landed on opposite sides of that edge, so one field was
    drawn at 28px on one page and 19px on the next - and the accept-or-
    discard version reported a WIDER size spread than the naive code it
    replaced. Clamping keeps the measurement's information and still
    refuses to believe a blank or misaligned box that reads full height.
    """
    # size_basis is the field's TRUE height; box_h is the axis-aligned
    # box actually being drawn into, which is taller whenever the page is
    # tilted. Clamping against the AABB let a 1.4-degree tilt scale the
    # text by 41%.
    basis = size_basis or box_h
    if target_ink_h:
        target_h = min(max(target_ink_h, 0.35 * basis), 0.72 * basis)
        target_h *= random.uniform(0.96, 1.04)
    else:
        target_h = basis * random.uniform(0.50, 0.58)
    path = random.choice(font_paths)

    # Point size is not rendered height - a face typically draws caps at
    # about 0.7 of its nominal size, and that ratio differs per font. So
    # converge on the target by measuring, instead of assuming.
    size = max(8, int(target_h / 0.72))
    for _ in range(4):
        try:
            font = ImageFont.truetype(path, size)
        except OSError:
            return ImageFont.load_default(), (0, 0, 0, 0)
        bb = draw.textbbox((0, 0), text, font=font)
        th = bb[3] - bb[1]
        if th <= 0:
            break
        adjust = target_h / th
        if 0.97 <= adjust <= 1.03:
            break
        size = max(8, int(size * adjust))

    # Only now shrink, and only a little, if the text is too wide.
    #
    # The old loop shrank the whole font until the text fitted the box
    # width, so size became a function of how LONG the value was: a long
    # name rendered at half the height of a short one in the same field,
    # which is the variation that made these pages look wrong. Someone
    # writing a long name on a form squeezes the letters together, they do
    # not switch to half-height handwriting. So height is allowed to drop
    # only to 80% of target here; write_value condenses horizontally for
    # whatever still does not fit.
    floor = max(8, int(size * 0.90))
    for _ in range(14):
        try:
            font = ImageFont.truetype(path, size)
        except OSError:
            return ImageFont.load_default(), (0, 0, 0, 0)
        bb = draw.textbbox((0, 0), text, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if (tw <= box_w * 0.96 and th <= box_h * 0.95) or size <= floor:
            return font, bb
        size = max(floor, int(size * 0.92))
    return ImageFont.truetype(path, max(8, size)), draw.textbbox(
        (0, 0), text, font=ImageFont.truetype(path, max(8, size)))


def sharpness(gray):
    """Laplacian variance - the standard cheap measure of edge crispness."""
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def write_value(page, box, text, font_paths, ink, target_sharpness=None,
                 supersample=3, jitter=True, printed=False,
                 target_stroke_width=None, target_text_height=None,
                 field_height=None):
    """
    Draw a new value into an erased box, matched to the photograph.

    Rendering text straight onto the page produces hard, perfectly even
    glyphs sitting among soft, unevenly inked handwriting that a camera
    captured. The difference is obvious by eye, and a detector would
    happily learn it: "the field is wherever the crisp text is" works
    perfectly on this training set and not at all on a real page.

    Four steps close the gap, in rough order of how much they matter:

      1. Match stroke WEIGHT to the ink that was in this box before it
         was erased, by dilating the glyph mask until its strokes measure
         the same thickness. This is the big one - see stroke_width().
      2. Break the regularity: each character is drawn separately with a
         little rotation, baseline drift and spacing variation, so the
         same letter is not identical everywhere.
      3. Render at `supersample` x and downscale, so edges carry the same
         antialiasing a real photo has rather than aliased pixel steps,
         then blur toward the measured local sharpness.
      4. Vary ink density across the text with a smooth random field,
         standing in for pen pressure and uneven absorption.

    target_sharpness is the Laplacian variance of the original crop,
    target_stroke_width its stroke_width() and target_text_height its
    text_height(); pass None to skip any of the three matches.
    """
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    if bw < 4 or bh < 4:
        return None

    # --- render the glyphs as an alpha mask, supersampled ---------------
    S = max(1, int(supersample))
    probe = Image.new("L", (8, 8))
    font, bb = _fit_font(ImageDraw.Draw(probe), text, font_paths, bw, bh,
                          target_ink_h=target_text_height,
                          size_basis=field_height)
    try:
        big_font = ImageFont.truetype(font.path, font.size * S)
    except (AttributeError, OSError):
        big_font, S = font, 1

    # Draw into a canvas wide enough for the text even when the text is
    # wider than the box, then condense it horizontally to fit. Keeping
    # the height and squeezing the letters is what a person does when a
    # long name has to go in a short field; shrinking the whole font
    # instead is what made size depend on value length.
    probe_draw = ImageDraw.Draw(Image.new("L", (8, 8)))
    full = probe_draw.textbbox((0, 0), text, font=big_font)
    need_w = max(bw * S, int((full[2] - full[0]) * 1.06) + 4 * S)

    layer = Image.new("L", (need_w, bh * S), 0)
    ld = ImageDraw.Draw(layer)
    bbb = ld.textbbox((0, 0), text, font=big_font)
    tw, th = bbb[2] - bbb[0], bbb[3] - bbb[1]
    ox = random.randint(1, max(2, int((need_w - tw) * 0.35) + 1))
    oy = (bh * S - th) // 2 + random.randint(-2, 2) * S

    if jitter and not printed:
        # Draw CHARACTER BY CHARACTER with small random rotation, baseline
        # drift and spacing.
        #
        # This is what actually makes rendered text read as handwriting.
        # Measured Laplacian variance says the composited text is already
        # LESS sharp than the ink it replaced, yet it still looks obviously
        # synthetic - because every 'A' is identical, every stroke is the
        # same width and the baseline is perfectly flat. No amount of blur
        # fixes regularity; only breaking it does.
        pen_x = ox - bbb[0]
        base_y = oy - bbb[1]
        for ch in text:
            if ch == " ":
                pen_x += ld.textlength(" ", font=big_font)
                continue
            cb = ld.textbbox((0, 0), ch, font=big_font)
            cw, chh = max(1, cb[2] - cb[0]), max(1, cb[3] - cb[1])
            pad = int(max(cw, chh) * 0.5) + 4
            glyph = Image.new("L", (cw + 2 * pad, chh + 2 * pad), 0)
            ImageDraw.Draw(glyph).text((pad - cb[0], pad - cb[1]), ch,
                                        font=big_font, fill=255)
            glyph = glyph.rotate(random.uniform(-5.0, 5.0), expand=False,
                                  resample=Image.BILINEAR)
            # Place each glyph by its OWN box offsets (cb[0], cb[1]) within
            # the line, not by its top edge. Dropping cb[1] aligned every
            # character's top to the same y, which lifted commas and periods
            # to cap height - "SYNTHETIC, STUDENT ALPHA" came out as "REDACTED' REDACTED".
            # Baseline drift is scaled off the line height, not the glyph's,
            # so punctuation drifts by the same small amount as letters
            # instead of being effectively pinned.
            dy = int(random.uniform(-0.05, 0.05) * max(chh, th * 0.5))
            px = int(pen_x + cb[0]) - pad
            py = int(base_y + cb[1]) + dy - pad
            gx0, gy0 = max(0, px), max(0, py)
            gx1 = min(layer.width, px + glyph.width)
            gy1 = min(layer.height, py + glyph.height)
            if gx1 > gx0 and gy1 > gy0:
                sub = glyph.crop((gx0 - px, gy0 - py, gx1 - px, gy1 - py))
                existing = layer.crop((gx0, gy0, gx1, gy1))
                layer.paste(Image.fromarray(
                    np.maximum(np.array(existing), np.array(sub))), (gx0, gy0))
            pen_x += ld.textlength(ch, font=big_font) * random.uniform(0.95, 1.07)
    else:
        ld.text((ox - bbb[0], oy - bbb[1]), text, font=big_font, fill=255)

    # Condense to the box width, keeping the height. Jitter can push the
    # last glyph past where the font said the text would end, so this is
    # measured after drawing rather than predicted before it.
    if layer.width > bw * S:
        layer = layer.resize((bw * S, bh * S), Image.LANCZOS)

    big = np.array(layer)
    if big.max() < 13:
        return None
    rendered_h = max(1, int(round((bbb[3] - bbb[1]) / S)))

    # --- uneven ink density ---------------------------------------------
    field = np.random.rand(max(2, bh // 6), max(2, bw // 6)).astype(np.float32)
    field = cv2.resize(field, (bw, bh), interpolation=cv2.INTER_CUBIC)
    field = cv2.GaussianBlur(field, (0, 0), max(1.0, bh / 10))
    field = 0.78 + 0.30 * (field - field.min()) / (np.ptp(field) + 1e-6)

    region = page[y1:y2, x1:x2].astype(np.float32)
    ink_arr = np.array(ink, dtype=np.float32).reshape(1, 1, 3)

    def alpha_from(mask_big):
        a = np.array(Image.fromarray(mask_big).resize((bw, bh), Image.LANCZOS))
        return np.clip(a.astype(np.float32) / 255.0 * field, 0, 1)

    def composite(a):
        a3 = a[..., None]
        return np.clip(region * (1 - a3) + ink_arr * a3, 0, 255).astype(np.uint8)

    alpha = alpha_from(big)
    if alpha.max() < 0.05:
        return None

    # --- match the local blur -------------------------------------------
    # Measure the COMPOSITED result, not the glyph mask. Scoring a
    # black-on-white rendering of the text instead gave variances far above
    # anything the page contains, so the search compensated with heavy blur
    # and the text came out mushier than the original ink it replaced.
    def pick_blur(a0):
        if not target_sharpness or target_sharpness <= 0:
            return a0, 0.0
        best, best_s, best_gap = a0, 0.0, None
        for sigma in (0.0, 0.3, 0.6, 0.9, 1.3, 1.8):
            a = cv2.GaussianBlur(a0, (0, 0), sigma) if sigma > 0 else a0
            gap = abs(sharpness(cv2.cvtColor(composite(a), cv2.COLOR_BGR2GRAY))
                       - target_sharpness)
            if best_gap is None or gap < best_gap:
                best, best_s, best_gap = a, sigma, gap
        return best, best_s

    alpha, sigma = pick_blur(alpha)

    # --- match stroke weight ---------------------------------------------
    # Thicken the strokes toward the width of the pen that wrote in this
    # box. Dilating the SUPERSAMPLED mask means one step is 1/S of a pixel
    # on the page, so weight is adjustable far more finely than a 3x3
    # kernel on the final crop would allow.
    #
    # Stroke weight, not blur, is what made composited values read as
    # typed: the font's strokes measured 1.9px against real handwriting at
    # 2.7-3.8px on the same page, while Laplacian variance insisted the
    # composite was already the softer of the two.
    #
    # Growth is capped at one page pixel. The weight metric is quantised
    # (the distance transform only resolves ~0.9px steps at this scale),
    # so an uncapped search can chase a target it cannot actually hit.
    #
    # The blur chosen above is re-applied to every candidate before it is
    # scored; measuring the unblurred mask let the search settle on a
    # weight that was right before blurring and wrong after it.
    if target_stroke_width and target_stroke_width > 0:
        def blurred(a):
            return cv2.GaussianBlur(a, (0, 0), sigma) if sigma > 0 else a

        def gap_of(a):
            return abs(stroke_width(cv2.cvtColor(composite(a), cv2.COLOR_BGR2GRAY))
                        - target_stroke_width)

        best_a, best_gap = alpha, gap_of(alpha)
        grown, k = big, np.ones((3, 3), np.uint8)
        for _ in range(S):
            grown = cv2.dilate(grown, k)
            a = blurred(alpha_from(grown))
            gap = gap_of(a)
            if gap < best_gap:
                best_a, best_gap = a, gap
            else:
                break        # past the target - stop before it blobs
        alpha = best_a

    page[y1:y2, x1:x2] = composite(alpha)
    return rendered_h


def photo_jitter(page):
    """
    Mild capture variation on top of what the source photo already has.

    Deliberately gentler than the crop degrader: the background is a real
    photograph and already carries real blur, real shadow and real sensor
    noise. Piling synthetic degradation on top is the double-degradation
    mistake that made train-time augmentation harmful for recognition.
    """
    out = page
    if random.random() < 0.7:
        alpha = random.uniform(0.92, 1.08)      # contrast
        beta = random.uniform(-14, 14)          # brightness
        out = cv2.convertScaleAbs(out, alpha=alpha, beta=beta)
    if random.random() < 0.3:
        out = cv2.GaussianBlur(out, (3, 3), random.uniform(0.2, 0.8))
    if random.random() < 0.4:
        noise = np.random.normal(0, random.uniform(1.5, 5), out.shape)
        out = np.clip(out + noise, 0, 255).astype(np.uint8)
    if random.random() < 0.5:
        ok, enc = cv2.imencode(".jpg", out, [int(cv2.IMWRITE_JPEG_QUALITY),
                                               random.randint(55, 92)])
        if ok:
            out = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return out


def draw_boxes(page, boxes):
    out = page.copy()
    for b in boxes:
        cv2.rectangle(out, (b["x1"], b["y1"]), (b["x2"], b["y2"]), (40, 20, 220), 3)
        cv2.putText(out, b["field"], (b["x1"], max(14, b["y1"] - 8)),
                     cv2.FONT_HERSHEY_SIMPLEX, 0.9, (40, 20, 220), 2, cv2.LINE_AA)
    return out


def _find_reference(ref_name, regions_path, page_paths, reference_dir=None):
    """Locate the photo the regions file was calibrated against."""
    candidates = [ref_name]
    if reference_dir:
        candidates.append(os.path.join(reference_dir, ref_name))
        try:
            for sub in os.listdir(reference_dir):
                d = os.path.join(reference_dir, sub)
                if os.path.isdir(d):
                    candidates.append(os.path.join(d, ref_name))
        except OSError:
            pass
    for p in page_paths:
        if os.path.basename(p) == ref_name:
            return p
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(p)), ref_name))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(regions_path)),
                                    ref_name))
    return next((c for c in candidates if os.path.isfile(c)), None)


def boxes_for_page(page, regions, ref_shape, H_page_to_ref,
                    return_heights=False):
    """
    Where each field sits ON THIS PAGE.

    Region coordinates are fractions of the REFERENCE photo, so they only
    land correctly on the reference itself. For any other photo they must
    be mapped through the alignment homography first - skipping that step
    put student_name on the 'Elementary Course Completed' row and school
    across the page title. (This is the same divergence recorded as bug 4
    in CURRENT_PROBLEMS.md, where label_tool aligned and the pipeline did
    not.)

    The boxes are moved into the page's frame rather than the page being
    warped into the reference's. Warping would flatten every output to one
    identical camera angle and throw away the real perspective variety
    that compositing on real photos is for.
    """
    rh, rw = ref_shape[:2]
    ph, pw = page.shape[:2]
    H_inv = None if H_page_to_ref is None else np.linalg.inv(H_page_to_ref)

    out, heights, inframe = {}, {}, {}
    for field, region in regions.items():
        x1, y1, x2, y2 = region["coordinates"]
        if region.get("unit") == "fraction":
            x1, x2 = x1 * rw, x2 * rw
            y1, y2 = y1 * rh, y2 * rh

        if H_inv is None:
            bx = [x1, y1, x2, y2]
            heights[field] = y2 - y1
        else:
            corners = np.float32([[[x1, y1]], [[x2, y1]],
                                   [[x2, y2]], [[x1, y2]]])
            moved = cv2.perspectiveTransform(corners, H_inv).reshape(-1, 2)
            bx = [moved[:, 0].min(), moved[:, 1].min(),
                  moved[:, 0].max(), moved[:, 1].max()]
            # The axis-aligned box above is what gets cropped and erased,
            # but it is NOT the field's height once the page is tilted:
            # the bounding box of a rotated rectangle is taller than the
            # rectangle. For a 500x30 field at 1.4 degrees - the measured
            # tilt of IMG_0958 against the reference - the AABB is 42px,
            # a 41% inflation. Sizing text off that made the same field
            # 41% bigger on one photo of a form than on another, which is
            # most of the size spread these pages showed.
            #
            # The true height is the length of the box's own vertical
            # edges, which rotation does not change.
            heights[field] = float(
                0.5 * (np.linalg.norm(moved[3] - moved[0]) +
                        np.linalg.norm(moved[2] - moved[1])))

        X1 = max(0, min(int(round(bx[0])), pw - 1))
        Y1 = max(0, min(int(round(bx[1])), ph - 1))
        X2 = max(X1 + 1, min(int(round(bx[2])), pw))
        Y2 = max(Y1 + 1, min(int(round(bx[3])), ph))
        out[field] = (X1, Y1, X2, Y2)

        # How much of the field is actually inside the photograph.
        #
        # The clamping above keeps the box in bounds, but a field that
        # falls off the edge becomes a sliver pinned to the border - and
        # that sliver would be erased, written into, and emitted as
        # ground truth, teaching a detector that this field lives at the
        # edge of the image. IMG_0959 and IMG_0960 are photographed with
        # part of the page out of frame, so their district and division
        # boxes do exactly this. The photos are still usable; the fields
        # that are not in them are not.
        want = max(1.0, (bx[2] - bx[0]) * (bx[3] - bx[1]))
        got = max(0, X2 - X1) * max(0, Y2 - Y1)
        inframe[field] = min(1.0, got / want)
    return (out, heights, inframe) if return_heights else out


def load_source_pages(page_paths, regions_path, max_dim, min_inliers=250,
                       reference_dir=None, exclude=()):
    """
    Load and orient each source photo, and work out where the calibrated
    regions land on it.

    A photo that will not align to the reference is DROPPED, not used with
    approximate boxes. Training a detector on boxes that sit beside the
    field rather than on it is worse than having fewer pages, and the
    error would be invisible once the data is in a training loop.
    """
    meta = load_region_metadata(regions_path)
    ref_name = meta.get("_reference_image")
    ref_path = _find_reference(ref_name, regions_path, page_paths,
                                reference_dir) if ref_name else None

    ref_img = None
    if ref_path:
        ref_img = orient_image(load_image_as_cv2(ref_path),
                                regions_path=regions_path)
        rh, rw = ref_img.shape[:2]
        if max_dim and max(rh, rw) > max_dim:
            s = max_dim / max(rh, rw)
            ref_img = cv2.resize(ref_img, (int(rw * s), int(rh * s)),
                                  interpolation=cv2.INTER_AREA)
        print(f"  reference: {os.path.basename(ref_path)} "
              f"{ref_img.shape[1]}x{ref_img.shape[0]}")
    elif ref_name:
        print(f"  WARNING: reference '{ref_name}' not found. Coordinates were "
              f"calibrated against it, so they will only be correct on that "
              f"photo. Pass --reference-dir.")

    from align_to_reference import best_alignment

    excluded = {os.path.basename(e) for e in exclude}
    pages, dropped = [], []
    for p in page_paths:
        if os.path.basename(p) in excluded:
            print(f"  {os.path.basename(p):22} skipped (--exclude)")
            continue
        img = orient_image(load_image_as_cv2(p), regions_path=regions_path)
        h, w = img.shape[:2]
        if max_dim and max(h, w) > max_dim:
            s = max_dim / max(h, w)
            img = cv2.resize(img, (int(w * s), int(h * s)),
                              interpolation=cv2.INTER_AREA)

        base = os.path.basename(p)
        is_ref = ref_name and base == os.path.basename(ref_name)

        if is_ref or ref_img is None:
            H, inliers = None, None
            note = "reference frame" if is_ref else "no reference - assumed aligned"
        else:
            best = best_alignment(img, ref_img)
            if best is None:
                dropped.append((base, "no plausible transform at any orientation"))
                print(f"  {base:22} DROPPED - no plausible alignment at any "
                      f"of the four orientations")
                continue
            cand, H, inliers, why, turns = best
            if inliers < min_inliers:
                dropped.append((base, f"{inliers} inliers < {min_inliers}"))
                print(f"  {base:22} DROPPED - alignment {inliers} inliers "
                      f"(< {min_inliers}); its boxes would be off-target")
                continue
            img = cand
            spun = f", rotated {turns * 90}deg to match" if turns else ""
            note = f"aligned, {inliers} inliers, {why}{spun}"

        pages.append((base, img, ref_img.shape if ref_img is not None else img.shape, H))
        print(f"  {base:22} {img.shape[1]}x{img.shape[0]}   {note}")

    if dropped:
        print(f"\n  {len(dropped)} photo(s) dropped: "
              + ", ".join(f"{n} ({w})" for n, w in dropped))
        print("  Shooting square-on, filling the frame, on a plain background "
              "recovers most of these. A page lying at a different angle from "
              "the reference is the usual cause.")
    return pages


def generate(page_paths, regions_path, out_dir, count, font_dir,
              printed_share=0.35, seed=42, preview=False, max_dim=2000,
              min_inliers=250, reference_dir=None, exclude=()):
    random.seed(seed)
    np.random.seed(seed)

    regions = load_regions(regions_path)
    usable = {k: v for k, v in regions.items() if k in FIELD_GENERATORS}
    missing = set(regions) - set(usable)
    if missing:
        print(f"Note: no value generator for {sorted(missing)} - those "
              f"regions are left untouched and are not detection targets.")

    hand_fonts = load_fonts(font_dir)
    printed_fonts = load_printed_fonts(font_dir) or hand_fonts

    print(f"Source pages:")
    pages = load_source_pages(page_paths, regions_path, max_dim,
                               min_inliers=min_inliers,
                               reference_dir=reference_dir, exclude=exclude)
    if not pages:
        print("No usable source pages - every photo failed alignment, or none "
              "were found.")
        return

    images_dir = os.path.join(out_dir, "images")
    os.makedirs(images_dir, exist_ok=True)
    if preview:
        os.makedirs(os.path.join(out_dir, "preview"), exist_ok=True)

    print(f"\nFields composited per page: {sorted(usable)}")
    print(f"Generating {count} page(s)...")

    manifest, counts, sizes, offframe = [], {}, {}, {}
    for i in range(count):
        src_name, src, ref_shape, H = random.choice(pages)
        page = src.copy()
        field_boxes, field_heights, field_inframe = boxes_for_page(
            page, usable, ref_shape, H, return_heights=True)
        boxes = []

        for field, region in usable.items():
            box = field_boxes[field]
            if field_inframe.get(field, 1.0) < 0.9:
                # Mostly outside the photograph - see boxes_for_page.
                offframe[field] = offframe.get(field, 0) + 1
                continue
            crop = page[box[1]:box[3], box[0]:box[2]]
            if crop.size == 0:
                continue
            ink = sample_ink_colour(crop)
            # Measure the REAL ink in this box before erasing it: how sharp
            # it is, and how much of the box it covers. The new value is
            # blurred and thickened to match, so it sits in the photograph
            # instead of on top of it.
            crop_gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            target = sharpness(crop_gray)
            # 0.0 means barely any ink here - the field was blank on the
            # source page, so there is nothing to match weight to and
            # write_value falls back to the font's natural stroke.
            target_sw = stroke_width(crop_gray) or None
            target_th = text_height(crop_gray) or None

            erase_value(page, box)

            text = GENERATORS[FIELD_GENERATORS[field]]()
            is_printed = random.random() < printed_share
            drawn_h = write_value(page, box, text,
                         printed_fonts if is_printed else hand_fonts, ink,
                         target_sharpness=target, target_stroke_width=target_sw,
                         target_text_height=target_th, printed=is_printed,
                         field_height=field_heights.get(field))

            boxes.append({
                "field": field,
                "x1": box[0], "y1": box[1], "x2": box[2], "y2": box[3],
                "text": text,
                "render_mode": "printed" if is_printed else "handwritten",
            })
            counts[field] = counts.get(field, 0) + 1
            sizes.setdefault(field, []).append(
                (field_heights.get(field, box[3] - box[1]),
                 target_th or 0, drawn_h or 0))

        page = photo_jitter(page)

        name = f"comp_{i:05d}.png"
        cv2.imwrite(os.path.join(images_dir, name), page)
        manifest.append({"image": name, "source": src_name,
                          "width": page.shape[1], "height": page.shape[0],
                          "boxes": boxes})

        if preview and i < 8:
            cv2.imwrite(os.path.join(out_dir, "preview", f"comp_{i:05d}_boxes.png"),
                         draw_boxes(page, boxes))
        if (i + 1) % 25 == 0:
            print(f"  {i + 1}/{count}")

    with open(os.path.join(out_dir, "boxes.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)

    if offframe:
        print("\n  Fields skipped because the page was partly out of frame:")
        for k in sorted(offframe, key=lambda k: -offframe[k]):
            print(f"    {k:18} {offframe[k]:>6} time(s)")
        print("  Those boxes would have been slivers pinned to the image "
              "edge. The pages are still used for the fields that ARE in "
              "frame; only the missing fields are left out.")

    print(f"\n{count} composite pages, {sum(counts.values())} boxes")
    print(f"  {'field':18} {'n':>6} {'box_h':>6} {'real_h':>7} {'drawn_h':>8} "
          f"{'spread':>9}")
    for k in sorted(counts, key=lambda k: -counts[k]):
        rows = sizes.get(k, [])
        bh = sum(r[0] for r in rows) / max(1, len(rows))
        rh = sum(r[1] for r in rows) / max(1, len(rows))
        drawn = [r[2] for r in rows if r[2]]
        dh = sum(drawn) / max(1, len(drawn))
        spread = f"{min(drawn)}-{max(drawn)}" if drawn else "-"
        print(f"  {k:18} {counts[k]:>6} {bh:6.0f} {rh:7.0f} {dh:8.0f} "
              f"{spread:>9}")
    print("\n  real_h is how tall the writing already in that box measured,")
    print("  drawn_h how tall the new value was rendered. They should be")
    print("  close. A real_h of 0, or one near box_h, means the measurement")
    print("  was rejected and the value fell back to a fraction of the box -")
    print("  usually a blank field or a region that needs recalibrating.")
    print("  spread is the smallest and largest drawn_h for that field. It")
    print("  should be narrow: one field's writing is all about one size on")
    print("  a real page, whatever the value happens to say.")
    print(f"\n  images -> {images_dir}")
    print(f"  boxes  -> {os.path.join(out_dir, 'boxes.json')}")
    if preview:
        print(f"  preview-> {os.path.join(out_dir, 'preview')}   <- LOOK AT THESE")
        print("\nCheck two things in the previews: that the old value is gone "
              "rather than showing through behind the new one, and that the "
              "new value sits at a believable size for its field. Ghosting "
              "or wrong scale would teach the detector artefacts that do not "
              "exist on a real page.")


def main():
    p = argparse.ArgumentParser(
        description="Composite synthetic values onto real Form 137 pages.")
    p.add_argument("--page", action="append", default=[],
                    help="A source photo (repeatable)")
    p.add_argument("--pages-dir",
                    help="Directory of source photos of the SAME template")
    p.add_argument("-r", "--regions", required=True,
                    help="Regions JSON calibrated for these pages")
    p.add_argument("--out", default="real_pages")
    p.add_argument("--count", type=int, default=200)
    p.add_argument("--font-dir", default="fonts")
    p.add_argument("--printed-share", type=float, default=0.35)
    p.add_argument("--max-dim", type=int, default=2000,
                    help="Downscale source pages so the long edge is at most "
                         "this (default: %(default)s). Full 24MP photos are "
                         "slow to composite and larger than any detector needs.")
    p.add_argument("--reference-dir",
                    help="Folder holding the regions file's _reference_image, "
                         "if it is not beside the source photos. Without it, "
                         "non-reference pages cannot be aligned and are dropped.")
    p.add_argument("--min-inliers", type=int, default=250,
                    help="Alignment inliers a source photo needs before its "
                         "boxes are trusted (default: %(default)s). Below this "
                         "the photo is dropped rather than used with boxes "
                         "that sit beside the fields instead of on them. This "
                         "was 400, which dropped a usable photo at 335; the "
                         "homography sanity check is the real guard on box "
                         "placement, and it is strict. Raise it again if a "
                         "recovered photo's previews look off.")
    p.add_argument("--exclude", action="append", default=[],
                    help="Filename to skip, e.g. --exclude IMG_0959.HEIC "
                         "(repeatable). The homography check usually makes "
                         "this unnecessary; use it when you know a photo is "
                         "unsuitable for another reason.")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--preview", action="store_true")
    a = p.parse_args()

    paths = list(a.page)
    if a.pages_dir:
        for pat in ("*.HEIC", "*.heic", "*.jpg", "*.jpeg", "*.png", "*.tiff"):
            paths.extend(glob.glob(os.path.join(a.pages_dir, pat)))
    paths = sorted(set(paths))
    if not paths:
        print("No source pages. Pass --page or --pages-dir.")
        raise SystemExit(1)

    generate(paths, a.regions, a.out, a.count, a.font_dir,
              printed_share=a.printed_share, seed=a.seed, preview=a.preview,
              max_dim=a.max_dim, min_inliers=a.min_inliers,
              reference_dir=a.reference_dir, exclude=a.exclude)


if __name__ == "__main__":
    main()
