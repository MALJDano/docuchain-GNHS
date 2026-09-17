#!/usr/bin/env python3
"""
Phase 4 — Multi-Candidate Preprocessing
=========================================
Generates several preprocessed versions of a crop, runs OCR on each, and
lets field-specific validation pick the winner.

WHY:
The 1983 and 2008 documents fail on crops that are perfectly readable by
eye - faded pencil on yellowed paper, and a light photocopy. Tesseract
returns 'M12,' for a crop that plainly reads '1983-84'. A single fixed
preprocessing pipeline has to be a compromise across every document; one
tuned for a clean 2015 scan is wrong for a 1983 original.

Rather than tune coordinates further (five rounds of that produced
oscillating results), this tries several reasonable enhancements and uses
the validator as the judge. A candidate whose output passes field
validation outranks one that produces garbage, so selection is grounded in
"is this a plausible school year" rather than "did more pixels survive".

SELECTION RULE (in order):
    1. validation status - exact > corrected > suspicious > invalid/empty
    2. OCR confidence, where the engine reports it (Tesseract only)
    3. candidate order, as a stable tie-break

This never invents a value. If every candidate fails validation, the field
is still flagged for review - the point is to recover values that a
different enhancement would have read correctly, not to keep guessing
until something looks acceptable.

Usage (standalone, to inspect what each candidate produces):
    python multi_candidate.py crop.png --data-type school_year --engine tesseract
    python multi_candidate.py crop.png --data-type grade --engine trocr --save-dir cands
"""

import cv2
import numpy as np

# Rank of validation statuses - higher is better.
_STATUS_RANK = {
    "exact": 4,
    "corrected": 3,
    "suspicious": 1,
    "low_confidence": 1,
    "invalid": 0,
    "empty": 0,
    "error": 0,
}


def _to_gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img.copy()


def _to_bgr(img):
    return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR) if img.ndim == 2 else img


def generate_candidates(crop: np.ndarray, upscale_to: int = 96) -> list:
    """
    Produce a list of (name, image) preprocessing candidates.

    Deliberately a small, varied set rather than every combination -
    more candidates means more chances for a wrong-but-plausible value to
    win. Each targets a different degradation:

        original      unchanged, the control
        denoised      sensor/paper grain
        clahe         uneven lighting and faded ink (the 1983 case)
        otsu          clean bimodal scans
        adaptive      shadow gradients across the page
        sharpened     soft focus / photocopy blur (the 2008 case)
        morph_close   broken strokes in faded pencil
    """
    gray = _to_gray(crop)

    # Small crops lose too much detail in any thresholding step, so
    # upscale first - the same reasoning as in hwr_trocr.preprocess.
    h = gray.shape[0]
    if h < upscale_to:
        scale = upscale_to / h
        gray = cv2.resize(gray, None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_CUBIC)

    candidates = [("original", gray)]

    den = cv2.bilateralFilter(gray, d=7, sigmaColor=50, sigmaSpace=50)
    candidates.append(("denoised", den))

    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(den)
    candidates.append(("clahe", clahe))

    _, otsu = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    candidates.append(("otsu", otsu))

    adaptive = cv2.adaptiveThreshold(
        clahe, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY,
        blockSize=31, C=12,
    )
    candidates.append(("adaptive", adaptive))

    blur = cv2.GaussianBlur(clahe, (0, 0), sigmaX=3)
    candidates.append(("sharpened", cv2.addWeighted(clahe, 1.7, blur, -0.7, 0)))

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    candidates.append(("morph_close", cv2.morphologyEx(otsu, cv2.MORPH_CLOSE, kernel)))

    return candidates


def _rank(entry):
    """Sort key: validation status, then confidence, then candidate order."""
    conf = entry["confidence"] if entry["confidence"] is not None else -1
    return (_STATUS_RANK.get(entry["status"], 0), conf, -entry["order"])


def best_candidate(crop: np.ndarray, data_type: str, recognize,
                    save_dir: str = None, stem: str = "crop") -> dict:
    """
    Run `recognize` on every candidate and return the best-validated result.

    recognize(image) -> {"value": str, "confidence": float|None}
    Passed in rather than imported so this works with either engine and
    stays testable without loading a model.

    Returns the winning entry plus the full list, so a caller can record
    which enhancement won - useful for spotting that (say) CLAHE
    consistently wins on 1983 documents.
    """
    from validators import validate

    results = []
    for order, (name, img) in enumerate(generate_candidates(crop)):
        if save_dir:
            import os
            os.makedirs(save_dir, exist_ok=True)
            cv2.imwrite(os.path.join(save_dir, f"{stem}__{name}.png"), img)
        try:
            out = recognize(_to_bgr(img))
            raw = out.get("value") or ""
            conf = out.get("confidence")
        except Exception as e:
            results.append({"candidate": name, "order": order, "raw": "",
                             "value": None, "status": "error", "reason": str(e),
                             "confidence": None})
            continue

        checked = validate(raw, data_type)
        results.append({
            "candidate": name, "order": order, "raw": raw,
            "value": checked["value"], "status": checked["status"],
            "reason": checked["reason"], "confidence": conf,
        })

    if not results:
        return {"winner": None, "candidates": []}

    winner = max(results, key=_rank)
    return {"winner": winner, "candidates": results}


if __name__ == "__main__":
    import argparse
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    parser = argparse.ArgumentParser(
        description="Try several preprocessing candidates on one crop and "
                    "report which produces a valid result."
    )
    parser.add_argument("crop", help="Path to a cropped field image")
    parser.add_argument("--data-type", required=True,
                         help="grade / school_year / lrn / name / school")
    parser.add_argument("--engine", default="tesseract",
                         choices=["tesseract", "trocr"])
    parser.add_argument("--psm", type=int, default=7)
    parser.add_argument("--save-dir", default=None,
                         help="Write each candidate image here for inspection")
    args = parser.parse_args()

    img = cv2.imread(args.crop)
    if img is None:
        print(f"Could not read {args.crop}")
        sys.exit(1)

    if args.engine == "tesseract":
        from form137_ocr import run_ocr

        def recognize(image):
            return run_ocr(_to_gray(image), psm=args.psm)
    else:
        from hwr_trocr import run_hwr, FIELD_CLEANUP_TYPES
        cleanup = {"grade": "numeric", "lrn": "numeric",
                    "school_year": "year", "name": "text",
                    "school": "text"}.get(args.data_type)

        def recognize(image):
            return run_hwr(image, field_type=cleanup)

    stem = os.path.splitext(os.path.basename(args.crop))[0]
    out = best_candidate(img, args.data_type, recognize,
                          save_dir=args.save_dir, stem=stem)

    print(f"{'candidate':14} {'raw':30} {'value':16} {'status':14} conf")
    print("-" * 82)
    for r in out["candidates"]:
        conf = f"{r['confidence']:.1f}" if r["confidence"] is not None else "-"
        print(f"{r['candidate']:14} {str(r['raw'])[:29]:30} "
              f"{str(r['value'])[:15]:16} {r['status']:14} {conf}")

    w = out["winner"]
    print("-" * 82)
    if w and w["status"] in ("exact", "corrected"):
        print(f"WINNER: {w['candidate']} -> {w['value']!r} ({w['status']})")
    else:
        print(f"No candidate passed validation. Best was "
              f"{w['candidate']} ({w['status']}) - field should stay flagged.")
