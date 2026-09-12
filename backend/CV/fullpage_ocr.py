#!/usr/bin/env python3
"""
Full-Page OCR with Reading Order
==================================
Runs OCR across the WHOLE form (no ROI cropping) and reconstructs the text
in natural reading order - top-to-bottom, left-to-right - so values stay
associated with their labels instead of getting jumbled.

How reading order is preserved:
    Tesseract's image_to_data() returns block/paragraph/line/word numbers
    plus pixel coordinates for every word it finds. Rather than trusting
    Tesseract's own block ordering (which wanders on dense multi-column
    forms like this one), we re-sort words into rows by their vertical
    position, then left-to-right within each row. That keeps "General
    Average" and "82" on the same output line even when they're far apart
    horizontally.

Preprocessing:
    --pipeline lets you switch techniques without editing code, so you can
    compare which works best on these forms:
      raw       - grayscale only
      denoise   - grayscale + denoising
      clahe     - grayscale + denoise + CLAHE contrast enhancement
      otsu      - clahe + Otsu global threshold
      adaptive  - clahe + adaptive threshold (default; best for uneven light)
      sharpen   - clahe + unsharp mask, no threshold (keeps grey detail)

Usage:
    python fullpage_ocr.py images_folder -o output_folder
    python fullpage_ocr.py images_folder -o out --pipeline clahe --psm 6
    python fullpage_ocr.py images_folder -o out --compare   # try all pipelines
"""

import argparse
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytesseract

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from form137_ocr import load_image_as_cv2, find_images, correct_orientation

PIPELINES = ["raw", "denoise", "clahe", "otsu", "adaptive", "sharpen"]


# ---------------------------------------------------------------------------
# Preprocessing
# ---------------------------------------------------------------------------

def upscale_if_small(gray: np.ndarray, min_height: int = 2000) -> np.ndarray:
    """
    Tesseract needs roughly 300+ DPI equivalent to read small text reliably.
    Photos of a full page put each text line at very few pixels tall, so
    upscale short images before OCR. (Downscaling huge phone photos is
    handled separately - see preprocess().)
    """
    h = gray.shape[0]
    if h >= min_height:
        return gray
    scale = min_height / h
    return cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def preprocess(image: np.ndarray, pipeline: str = "adaptive",
               max_dim: int = 3500) -> np.ndarray:
    """Apply the named preprocessing pipeline, returning a grayscale/binary image."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image.copy()

    # Very large phone photos slow Tesseract down a lot without helping
    # accuracy, so cap the long edge.
    h, w = gray.shape[:2]
    if max(h, w) > max_dim:
        scale = max_dim / max(h, w)
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    gray = upscale_if_small(gray)

    if pipeline == "raw":
        return gray

    # Denoising: bilateral keeps edges (character strokes) sharper than a
    # plain blur would, which matters for thin handwriting.
    den = cv2.bilateralFilter(gray, d=7, sigmaColor=50, sigmaSpace=50)
    if pipeline == "denoise":
        return den

    # CLAHE: local contrast enhancement. These are photos with shadows and
    # uneven lighting across a curled page, so global contrast doesn't help.
    clahe_op = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enh = clahe_op.apply(den)
    if pipeline == "clahe":
        return enh

    if pipeline == "sharpen":
        blur = cv2.GaussianBlur(enh, (0, 0), sigmaX=3)
        return cv2.addWeighted(enh, 1.6, blur, -0.6, 0)

    if pipeline == "otsu":
        _, th = cv2.threshold(enh, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        return th

    # adaptive (default): handles shadow gradients across the page far
    # better than a single global threshold.
    th = cv2.adaptiveThreshold(
        enh, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY,
        blockSize=35, C=15,
    )
    # Light morphological open removes speckle left by thresholding paper
    # texture, without eating thin strokes.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    return cv2.morphologyEx(th, cv2.MORPH_OPEN, kernel)


# ---------------------------------------------------------------------------
# Reading-order reconstruction
# ---------------------------------------------------------------------------

def words_from_tesseract(image: np.ndarray, psm: int = 6, lang: str = "eng",
                          min_conf: float = 30.0) -> list:
    """Run Tesseract and return surviving words with position + confidence."""
    data = pytesseract.image_to_data(
        image, lang=lang, config=f"--oem 3 --psm {psm}",
        output_type=pytesseract.Output.DICT,
    )
    words = []
    for i, text in enumerate(data["text"]):
        text = text.strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            continue
        if conf < min_conf:
            continue
        words.append({
            "text": text,
            "conf": conf,
            "left": data["left"][i],
            "top": data["top"][i],
            "width": data["width"][i],
            "height": data["height"][i],
        })
    return words


def group_into_reading_order(words: list, row_tolerance_ratio: float = 0.6) -> list:
    """
    Group words into visual rows by vertical overlap, then sort each row
    left-to-right. Returns a list of rows; each row is a list of words.

    row_tolerance_ratio is relative to median word height, so it adapts to
    the image's resolution instead of being a hard pixel value.
    """
    if not words:
        return []

    heights = [w["height"] for w in words if w["height"] > 0]
    median_h = float(np.median(heights)) if heights else 10.0
    tolerance = max(4.0, median_h * row_tolerance_ratio)

    # Sort by vertical centre, then greedily start a new row whenever the
    # next word's centre drops more than `tolerance` below the current row.
    for w in words:
        w["cy"] = w["top"] + w["height"] / 2.0
    words = sorted(words, key=lambda w: w["cy"])

    rows, current, current_cy = [], [], None
    for w in words:
        if current_cy is None or abs(w["cy"] - current_cy) <= tolerance:
            current.append(w)
            # Running mean keeps the row anchor stable on slightly tilted scans
            current_cy = sum(x["cy"] for x in current) / len(current)
        else:
            rows.append(sorted(current, key=lambda x: x["left"]))
            current, current_cy = [w], w["cy"]
    if current:
        rows.append(sorted(current, key=lambda x: x["left"]))

    return rows


def rows_to_text(rows: list, column_gap_ratio: float = 2.5) -> str:
    """
    Render rows as text. A wide horizontal gap between consecutive words
    becomes a tab, which keeps a label and its far-right value visibly
    separated instead of reading as one run-on phrase.
    """
    if not rows:
        return ""

    widths = [w["width"] / max(len(w["text"]), 1) for r in rows for w in r]
    median_char_w = float(np.median(widths)) if widths else 8.0
    gap_threshold = median_char_w * column_gap_ratio

    lines = []
    for row in rows:
        parts, prev_right = [], None
        for w in row:
            if prev_right is not None and (w["left"] - prev_right) > gap_threshold:
                parts.append("\t")
            parts.append(w["text"])
            prev_right = w["left"] + w["width"]
        line = " ".join(parts).replace(" \t ", "\t").replace(" \t", "\t").replace("\t ", "\t")
        lines.append(line)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Per-image processing
# ---------------------------------------------------------------------------

def process_image(path: str, pipeline: str = "adaptive", psm: int = 6,
                   min_conf: float = 30.0, fix_orientation: bool = True) -> dict:
    raw = load_image_as_cv2(path)
    if fix_orientation:
        raw = correct_orientation(raw)

    processed = preprocess(raw, pipeline=pipeline)
    words = words_from_tesseract(processed, psm=psm, min_conf=min_conf)
    rows = group_into_reading_order(words)
    text = rows_to_text(rows)

    confs = [w["conf"] for w in words]
    return {
        "text": text,
        "word_count": len(words),
        "mean_conf": round(float(np.mean(confs)), 1) if confs else None,
        "processed_image": processed,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Whole-page OCR preserving top-to-bottom, left-to-right reading order."
    )
    parser.add_argument("input_dir", help="Folder of form images")
    parser.add_argument("-o", "--output-dir", required=True, help="Where to write .txt output")
    parser.add_argument("--pipeline", default="adaptive", choices=PIPELINES,
                         help="Preprocessing pipeline (default: %(default)s)")
    parser.add_argument("--compare", action="store_true",
                         help="Run every pipeline on every image and report which "
                              "gives the most words / highest confidence")
    parser.add_argument("--psm", type=int, default=6,
                         help="Tesseract page segmentation mode. 6=uniform block, "
                              "4=columns, 11=sparse text (default: %(default)s)")
    parser.add_argument("--min-conf", type=float, default=30.0,
                         help="Drop words below this confidence (default: %(default)s)")
    parser.add_argument("--save-processed", action="store_true",
                         help="Also save the preprocessed image for inspection")
    parser.add_argument("--no-orientation-fix", action="store_true")
    args = parser.parse_args()

    if not os.path.isdir(args.input_dir):
        print(f"Error: '{args.input_dir}' is not a valid directory.")
        sys.exit(1)

    images = find_images(args.input_dir)
    if not images:
        print(f"No images found in: {args.input_dir}")
        sys.exit(1)

    os.makedirs(args.output_dir, exist_ok=True)
    pipelines = PIPELINES if args.compare else [args.pipeline]
    fix_orientation = not args.no_orientation_fix

    print(f"Found {len(images)} image(s). Pipeline(s): {', '.join(pipelines)}\n")

    for path in images:
        stem = Path(path).stem
        print(f"--- {os.path.basename(path)} ---")
        results = {}
        for pipe in pipelines:
            try:
                result = process_image(path, pipeline=pipe, psm=args.psm,
                                        min_conf=args.min_conf,
                                        fix_orientation=fix_orientation)
            except Exception as e:
                print(f"  {pipe}: ERROR {e}")
                continue
            results[pipe] = result
            print(f"  {pipe:<9} words={result['word_count']:<5} mean_conf={result['mean_conf']}")

            suffix = f"_{pipe}" if args.compare else ""
            out_path = os.path.join(args.output_dir, f"{stem}{suffix}.txt")
            with open(out_path, "w", encoding="utf-8") as f:
                f.write(result["text"])

            if args.save_processed:
                cv2.imwrite(
                    os.path.join(args.output_dir, f"{stem}{suffix}_processed.png"),
                    result["processed_image"],
                )

        if args.compare and results:
            best = max(results.items(),
                        key=lambda kv: (kv[1]["word_count"], kv[1]["mean_conf"] or 0))
            print(f"  -> most words: {best[0]}")
        print()

    print(f"Done. Text written to: {args.output_dir}")
    if args.compare:
        print("Compare the *_<pipeline>.txt files to see which reads best on YOUR forms - "
              "word count alone isn't quality, check the actual text.")


if __name__ == "__main__":
    main()
