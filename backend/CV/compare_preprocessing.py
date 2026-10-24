#!/usr/bin/env python3
"""
Preprocessing Pipeline Comparison
===================================
Runs the SAME image through several different preprocessing pipelines and
compares the OCR output of each, so you can see empirically which
techniques actually help on your images rather than guessing.

This directly supports the experimentation requirement: "Do not assume
that adding more preprocessing steps automatically improves recognition."

Pipelines tested:
    A. Grayscale only (baseline)
    B. Grayscale + denoise
    C. Grayscale + CLAHE (contrast enhancement)
    D. Grayscale + denoise + CLAHE
    E. Grayscale + denoise + CLAHE + Otsu threshold
    F. Grayscale + denoise + CLAHE + adaptive threshold
    G. Grayscale + CLAHE + adaptive threshold + morphological cleanup
    H. Grayscale + shadow removal (background subtraction) + Otsu
    I. Grayscale + unsharp mask (sharpening) + adaptive threshold
    J. Upscaled 2x + grayscale + CLAHE + adaptive threshold

Usage:
    python compare_preprocessing.py path/to/image.HEIC -o ./preprocess_out
    python compare_preprocessing.py image.HEIC -o ./out --save-images
"""

import argparse
import os
import time
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from PIL import Image

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass


def load_image(path, max_dim=None):
    pil_img = Image.open(path).convert("RGB")
    img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
    if max_dim:
        h, w = img.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / max(h, w)
            img = cv2.resize(img, (int(w * scale), int(h * scale)),
                              interpolation=cv2.INTER_AREA)
    return img


# --- Individual preprocessing operations ---

def op_grayscale(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


def op_denoise(gray, h=10):
    return cv2.fastNlMeansDenoising(gray, h=h)


def op_clahe(gray, clip=2.0, tile=8):
    clahe = cv2.createCLAHE(clipLimit=clip, tileGridSize=(tile, tile))
    return clahe.apply(gray)


def op_otsu(gray):
    _, out = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return out


def op_adaptive(gray, block=31, C=15):
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                  cv2.THRESH_BINARY, block, C)


def op_morph_clean(binary, ksize=2):
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (ksize, ksize))
    out = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
    return cv2.morphologyEx(out, cv2.MORPH_CLOSE, kernel)


def op_shadow_removal(gray):
    """
    Remove uneven lighting/shadows by estimating the background with a
    large morphological dilation + median blur, then dividing it out.
    Very effective on photos of documents where one side is darker.
    """
    dilated = cv2.dilate(gray, np.ones((7, 7), np.uint8))
    bg = cv2.medianBlur(dilated, 21)
    diff = 255 - cv2.absdiff(gray, bg)
    return cv2.normalize(diff, None, 0, 255, cv2.NORM_MINMAX)


def op_unsharp(gray, sigma=1.5, strength=1.5):
    """Sharpen by subtracting a blurred version (unsharp masking)."""
    blurred = cv2.GaussianBlur(gray, (0, 0), sigma)
    return cv2.addWeighted(gray, 1 + strength, blurred, -strength, 0)


def op_upscale(img, factor=2):
    h, w = img.shape[:2]
    return cv2.resize(img, (w * factor, h * factor), interpolation=cv2.INTER_CUBIC)


# --- Pipelines ---

PIPELINES = {
    "A_grayscale_only": lambda img: op_grayscale(img),
    "B_denoise": lambda img: op_denoise(op_grayscale(img)),
    "C_clahe": lambda img: op_clahe(op_grayscale(img)),
    "D_denoise_clahe": lambda img: op_clahe(op_denoise(op_grayscale(img))),
    "E_denoise_clahe_otsu": lambda img: op_otsu(op_clahe(op_denoise(op_grayscale(img)))),
    "F_denoise_clahe_adaptive": lambda img: op_adaptive(op_clahe(op_denoise(op_grayscale(img)))),
    "G_clahe_adaptive_morph": lambda img: op_morph_clean(op_adaptive(op_clahe(op_grayscale(img)))),
    "H_shadow_removal_otsu": lambda img: op_otsu(op_shadow_removal(op_grayscale(img))),
    "I_unsharp_adaptive": lambda img: op_adaptive(op_unsharp(op_grayscale(img))),
    "J_upscale_clahe_adaptive": lambda img: op_adaptive(op_clahe(op_grayscale(op_upscale(img, 2)))),
}


def score_text(text):
    """
    Crude quality heuristic for comparing OCR outputs without ground truth:
    counts alphanumeric characters and 'word-like' tokens (3+ letters/digits).
    More real words generally means better recognition. This is a ROUGH
    signal for ranking pipelines, NOT an accuracy measurement - use
    hwr_accuracy.py / ocr_accuracy.py against real ground truth for that.
    """
    alnum = sum(c.isalnum() for c in text)
    tokens = [t for t in text.split() if len(t) >= 3 and any(c.isalnum() for c in t)]
    return alnum, len(tokens)


def main():
    parser = argparse.ArgumentParser(
        description="Compare preprocessing pipelines by their OCR output."
    )
    parser.add_argument("image", help="Path to an image")
    parser.add_argument("-o", "--output-dir", default="./preprocess_out")
    parser.add_argument("--psm", type=int, default=6,
                         help="Tesseract page segmentation mode (default: 6)")
    parser.add_argument("--save-images", action="store_true",
                         help="Save each pipeline's processed image for visual inspection")
    parser.add_argument("--full-text", action="store_true",
                         help="Print full OCR text per pipeline instead of a preview")
    parser.add_argument("--max-dim", type=int, default=2500,
                         help="Downscale so the long edge is at most this many pixels "
                              "(default: %(default)s). Full-resolution phone photos "
                              "(24MP) are very slow to OCR and rarely more accurate - "
                              "Tesseract works best around 1500-3000px for a full page. "
                              "Set to 0 to disable downscaling.")
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    stem = Path(args.image).stem
    img = load_image(args.image, max_dim=args.max_dim if args.max_dim > 0 else None)
    print(f"Loaded {args.image}  working shape={img.shape}\n")

    results = []
    for name, pipeline in PIPELINES.items():
        t0 = time.time()
        try:
            processed = pipeline(img)
        except Exception as e:
            print(f"{name}: FAILED ({e})")
            continue
        prep_time = time.time() - t0

        t1 = time.time()
        text = pytesseract.image_to_string(processed, config=f"--oem 3 --psm {args.psm}")
        ocr_time = time.time() - t1

        alnum, tokens = score_text(text)
        results.append({
            "name": name, "alnum": alnum, "tokens": tokens,
            "prep_time": prep_time, "ocr_time": ocr_time, "text": text,
        })

        if args.save_images:
            cv2.imwrite(os.path.join(args.output_dir, f"{stem}__{name}.png"), processed)

        # Save the text output for every pipeline so you can diff them
        with open(os.path.join(args.output_dir, f"{stem}__{name}.txt"), "w",
                   encoding="utf-8") as f:
            f.write(text)

    results.sort(key=lambda r: r["tokens"], reverse=True)

    print(f"{'Pipeline':<30} {'Alnum':>7} {'Words':>7} {'Prep(s)':>9} {'OCR(s)':>8}")
    print("-" * 68)
    for r in results:
        print(f"{r['name']:<30} {r['alnum']:>7} {r['tokens']:>7} "
              f"{r['prep_time']:>9.2f} {r['ocr_time']:>8.2f}")

    print(f"\nAll text outputs saved to: {args.output_dir}")
    print("Ranked by word-like token count (a rough proxy for readability -")
    print("always eyeball the actual .txt outputs before trusting the ranking).")

    if results:
        best = results[0]
        print(f"\n--- Best by heuristic: {best['name']} ---")
        preview = best["text"] if args.full_text else best["text"][:600]
        print(preview)


if __name__ == "__main__":
    main()
