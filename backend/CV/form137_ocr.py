#!/usr/bin/env python3
"""
Form 137 OCR Extraction Pipeline
=================================

Scope (current implementation):
    - Printed-text ROI extraction + OCR only.
    - Handwriting (TrOCR/HWR) and full table-grid cell detection are NOT
      implemented yet (out of scope for this stage).
    - "General Average" / "Gen. Ave." is treated as a first-class printed
      field since it's typically typed/stamped, not handwritten, and is
      the most important value to get right for this stage.

Pipeline flow:

    Form 137 Image
          |
          v
    Common Preprocessing      (grayscale, deskew)
          |
          v
    ROI Extraction            (regions.json -> crop each named field)
          |
          v
    Printed OCR Pipeline      (denoise -> CLAHE -> threshold -> morph cleanup)
          |
          v
    Tesseract OCR             (image_to_data -> text + confidence)
          |
          v
    JSON Output                (per-image, per-field text + confidence)

Requirements:
    pip install opencv-python pytesseract pillow pillow-heif numpy
"""

import argparse
import glob
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from PIL import Image

from CV.document_boundary import detect_and_warp

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:
    HEIC_SUPPORTED = False

try:
    import easyocr
    EASYOCR_AVAILABLE = True
    _easyocr_reader = None
except ImportError:
    EASYOCR_AVAILABLE = False
    _easyocr_reader = None


def get_easyocr_reader():
    global _easyocr_reader
    if EASYOCR_AVAILABLE and _easyocr_reader is None:
        try:
            _easyocr_reader = easyocr.Reader(['en'], gpu=False)
        except Exception as e:
            print(f"Warning: Failed to initialize EasyOCR: {e}")
            _easyocr_reader = None
    return _easyocr_reader


# Keep exactly as specified - do not add PDF or other formats here.
image_extensions = ['*.png', '*.jpg', '*.jpeg', '*.tiff', '*.heic', '*.HEIC']


# ---------------------------------------------------------------------------
# Image loading
# ---------------------------------------------------------------------------

def load_image_as_cv2(path: str) -> np.ndarray:
    """Load an image (including HEIC) into an OpenCV BGR array."""
    ext = Path(path).suffix.lower()
    if ext == '.heic' and not HEIC_SUPPORTED:
        raise RuntimeError(
            f"HEIC file found ({path}) but pillow-heif is not installed. "
            "Run: pip install pillow-heif"
        )
    pil_img = Image.open(path).convert("RGB")
    return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)


def find_images(input_dir: str) -> list:
    """Find all image files in input_dir matching image_extensions."""
    matches = []
    for pattern in image_extensions:
        matches.extend(glob.glob(os.path.join(input_dir, pattern)))
    seen, unique = set(), []
    for m in matches:
        key = os.path.normcase(os.path.abspath(m))
        if key not in seen:
            seen.add(key)
            unique.append(m)
    return sorted(unique)


# ---------------------------------------------------------------------------
# 1. Common document preprocessing (applied once, to the whole image)
# ---------------------------------------------------------------------------

def to_grayscale(image: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def correct_orientation(image: np.ndarray, min_confidence: float = 1.5) -> np.ndarray:
    """
    Detect and correct large-angle rotation (0/90/180/270) using Tesseract's
    own orientation detection (OSD), which is a printed-text technique and
    therefore in-scope even before HWR is added.

    OSD is run on a resized copy (2500px on the long edge) rather than full
    resolution for speed; below ~2000px OSD becomes unreliable on this kind
    of image and can misfire on already-upright pages, so don't reduce this
    further without re-testing. The rotation is applied to the full-res image.

    min_confidence guards against acting on a low-confidence guess. Below
    this threshold, orientation is left unchanged rather than risk rotating
    an already-correct image.

    NOTE: this step exists because the current photo batch has inconsistent
    orientation (some upright, some rotated 90 deg). Once image capture is
    standardized to a uniform orientation, this step becomes unnecessary
    overhead - it can be safely disabled by passing apply_orientation_fix=False
    to preprocess_common(), or deleted entirely at that point.
    """
    h, w = image.shape[:2]
    max_dim = 2500
    scale = max_dim / max(h, w)
    small = cv2.resize(image, (int(w * scale), int(h * scale))) if scale < 1 else image

    try:
        osd = pytesseract.image_to_osd(small, output_type=pytesseract.Output.DICT)
        rotate_by = osd.get("rotate", 0)
        confidence = osd.get("orientation_conf", 0)
    except pytesseract.TesseractError:
        # OSD can fail on very sparse/blank or low-confidence images; skip
        # rotation rather than crash the whole batch on one bad image.
        return image

    if confidence < min_confidence or rotate_by == 0:
        return image
    elif rotate_by == 90:
        return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    elif rotate_by == 180:
        return cv2.rotate(image, cv2.ROTATE_180)
    elif rotate_by == 270:
        return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return image


def deskew(gray: np.ndarray) -> np.ndarray:
    """Estimate and correct slight rotation using the text/ink mass."""
    coords = np.column_stack(np.where(gray < 255))
    if coords.size == 0:
        return gray
    angle = cv2.minAreaRect(coords)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.1:
        return gray
    h, w = gray.shape[:2]
    matrix = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    return cv2.warpAffine(gray, matrix, (w, h), flags=cv2.INTER_CUBIC,
                           borderMode=cv2.BORDER_REPLICATE)


def prepare_whole_image(image: np.ndarray, regions_path: str = None,
                         apply_orientation_fix: bool = True,
                         apply_boundary_detection: bool = False,
                         image_path: str = None,
                         use_alignment: bool = True,
                         reference_dir: str = None) -> np.ndarray:
    """
    Whole-image prep, color, before any grayscale conversion: orientation
    fix -> (optional) align to reference -> (optional) boundary warp.
    This is the shared base for BOTH the printed-OCR grayscale pipeline
    and the color crops used for handwriting recognition.

    Alignment mirrors what label_tool.py does: if the regions file names a
    "_reference_image" (the photo its coordinates were calibrated on),
    every OTHER photo is warped into that frame so the same coordinates
    apply. Without this the main pipeline and label_tool disagreed - the
    same field read '82' via label_tool's crop but '2' via this pipeline,
    purely because one aligned and the other didn't.

    image_path is needed to tell whether this image IS the reference
    (warping the reference to itself adds RANSAC noise for no benefit).
    """
    img = orient_image(image, regions_path=regions_path,
                        apply_orientation_fix=apply_orientation_fix)

    if use_alignment and regions_path is not None:
        ref_name = load_region_metadata(regions_path).get("_reference_image")
        if ref_name and image_path and os.path.basename(image_path) != os.path.basename(ref_name):
            ref_file = _find_reference_file(ref_name, regions_path, image_path,
                                             reference_dir=reference_dir)
            if not ref_file:
                print(f"  (reference image '{ref_name}' not found - alignment skipped; "
                      f"pass --reference-dir pointing at the folder containing it)")
            if ref_file:
                try:
                    from align_to_reference import align_to_reference
                    ref_img = orient_image(load_image_as_cv2(ref_file),
                                            regions_path=regions_path,
                                            apply_orientation_fix=apply_orientation_fix)
                    img, inliers, ok = align_to_reference(img, ref_img)
                    if not ok:
                        print(f"  (align failed: {inliers} inliers - field values "
                              f"for this image are likely unreliable)")
                except Exception as e:
                    print(f"  (alignment skipped: {e})")

    if apply_boundary_detection:
        img, _success = detect_and_warp(img)
    return img


def _find_reference_file(ref_name: str, regions_path: str, image_path: str,
                          reference_dir: str = None):
    """
    Locate the reference image. Searched in order: an explicit
    reference_dir, alongside the target image, then next to the regions
    file. reference_dir exists so you can process a curated folder of
    images (one per template, say) while the reference photos stay in
    their original template folders - without it, alignment silently
    skips and every non-reference image crops wrongly.
    """
    candidates = [ref_name]
    if reference_dir:
        candidates.append(os.path.join(reference_dir, ref_name))
        # also allow <reference_dir>/<template>/<ref_name> layouts
        try:
            for sub in os.listdir(reference_dir):
                subpath = os.path.join(reference_dir, sub)
                if os.path.isdir(subpath):
                    candidates.append(os.path.join(subpath, ref_name))
        except OSError:
            pass
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(image_path)), ref_name))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(regions_path)), ref_name))
    return next((c for c in candidates if os.path.isfile(c)), None)


def preprocess_common(image: np.ndarray, apply_deskew: bool = True) -> np.ndarray:
    """
    Grayscale + fine deskew, applied to an already-oriented color image
    (see prepare_whole_image). Kept as a separate step since printed OCR
    wants grayscale but HWR crops want to stay in color.
    """
    gray = to_grayscale(image)
    if apply_deskew:
        gray = deskew(gray)
    return gray


# ---------------------------------------------------------------------------
# 2. ROI extraction
# ---------------------------------------------------------------------------

def load_regions(regions_path: str) -> dict:
    """
    Load named field regions from JSON (metadata keys starting with "_",
    like "_fixed_rotation", are excluded here - use load_region_metadata
    for those). This keeps every consumer that does `for name, region in
    regions.items()` safe without needing to special-case metadata keys.

    Two coordinate formats are supported per region:

    A) [x1, y1, x2, y2] pixel box:
        "lrn": {"coordinates": [300, 250, 750, 300], "type": "printed"}

    B) Fractional box (recommended for handheld/varying-resolution photos):
        "general_average": {
            "coordinates": [0.62, 0.30, 0.95, 0.34],
            "type": "printed",
            "unit": "fraction",
            "ocr_psm": 7
        }

    Optional per-region keys:
        "ocr_psm"   -> Tesseract page segmentation mode override
        "whitelist" -> character whitelist (e.g. "0123456789." for grades)
    """
    with open(regions_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {k: v for k, v in data.items() if not k.startswith("_")}


def load_region_metadata(regions_path: str) -> dict:
    """
    Load metadata keys (starting with "_") from a regions JSON file.
    Currently used for "_fixed_rotation" - see orient_image().
    """
    with open(regions_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {k: v for k, v in data.items() if k.startswith("_")}


def orient_image(image: np.ndarray, regions_path: str = None,
                  apply_orientation_fix: bool = True) -> np.ndarray:
    """
    Unified entry point for orientation correction, used by every script
    that needs a consistently-oriented image (form137_ocr.py, label_tool.py,
    roi_preview.py, batch_preview.py, calibrate_regions.py).

    If regions_path is given and that regions file has a "_fixed_rotation"
    key (0/90/180/270), that EXACT rotation is applied directly - no
    guessing involved. This is what per-template regions files
    (regions_2007.json etc.) use, because Tesseract's automatic OSD
    orientation guess was found to differ between Tesseract installs/
    versions on ambiguous images, causing the same regions file to land
    correctly on one machine and incorrectly on another. Fixed rotation
    removes that machine-dependent variance entirely.

    Falls back to automatic OSD-based correct_orientation() only when no
    regions_path is given, or that file has no "_fixed_rotation" key.
    """
    if regions_path is not None:
        metadata = load_region_metadata(regions_path)

        # EXIF-independent aspect normalization.
        # HEIC files carry an EXIF orientation tag. Some pillow-heif
        # versions apply it on load and some don't, so the SAME file loads
        # portrait on one machine and landscape on another - which silently
        # invalidates every calibrated coordinate. "_raw_aspect" records
        # what the load SHOULD produce; if it doesn't match, rotate once so
        # both machines agree before "_fixed_rotation" is applied on top.
        raw_aspect = metadata.get("_raw_aspect")
        if raw_aspect in ("portrait", "landscape"):
            h, w = image.shape[:2]
            is_portrait = h > w
            want_portrait = (raw_aspect == "portrait")
            if is_portrait != want_portrait:
                image = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)

        fixed_rotation = metadata.get("_fixed_rotation")
        if fixed_rotation is not None:
            if fixed_rotation == 0:
                return image
            elif fixed_rotation == 90:
                return cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
            elif fixed_rotation == 180:
                return cv2.rotate(image, cv2.ROTATE_180)
            elif fixed_rotation == 270:
                return cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
            else:
                raise ValueError(f"_fixed_rotation must be 0/90/180/270, got {fixed_rotation}")

    if apply_orientation_fix:
        return correct_orientation(image)
    return image


def extract_region(image: np.ndarray, region: dict) -> np.ndarray:
    """Crop image to a region's [x1, y1, x2, y2] box (pixel or fractional)."""
    h, w = image.shape[:2]
    x1, y1, x2, y2 = region["coordinates"]

    if region.get("unit") == "fraction":
        x1, x2 = int(x1 * w), int(x2 * w)
        y1, y2 = int(y1 * h), int(y2 * h)

    x1 = max(0, min(int(x1), w - 1))
    y1 = max(0, min(int(y1), h - 1))
    x2 = max(x1 + 1, min(int(x2), w))
    y2 = max(y1 + 1, min(int(y2), h))

    return image[y1:y2, x1:x2]


# ---------------------------------------------------------------------------
# 3. Printed-text preprocessing pipeline
# ---------------------------------------------------------------------------

def preprocess_printed(
    roi: np.ndarray,
    denoise: bool = True,
    clahe: bool = True,
    threshold_method: str = "adaptive",  # "adaptive" | "otsu" | "none"
    morph_cleanup: bool = True,
) -> np.ndarray:
    """
    Printed-field pipeline:
        Grayscale (assumed already applied upstream via preprocess_common)
          -> Denoising
          -> CLAHE (contrast enhancement)
          -> Thresholding
          -> Morphological cleanup

    Each stage is toggleable so pipelines A-E from the experimentation
    plan can be reproduced by flipping these flags.
    """
    img = roi.copy()
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    if denoise:
        img = cv2.fastNlMeansDenoising(img, h=10)

    if clahe:
        clahe_op = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        img = clahe_op.apply(img)

    if threshold_method == "adaptive":
        img = cv2.adaptiveThreshold(
            img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, blockSize=31, C=15,
        )
    elif threshold_method == "otsu":
        _, img = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # "none" -> leave as grayscale/CLAHE output

    if morph_cleanup and threshold_method != "none":
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        img = cv2.morphologyEx(img, cv2.MORPH_OPEN, kernel)
        img = cv2.morphologyEx(img, cv2.MORPH_CLOSE, kernel)

    return img


# ---------------------------------------------------------------------------
# 4. Tesseract OCR with confidence
# ---------------------------------------------------------------------------

def run_ocr(image: np.ndarray, psm: int = 6, lang: str = "eng",
            whitelist: str = None) -> dict:
    """
    Run Tesseract via image_to_data to get text AND confidence, rather than
    image_to_string alone. Returns the joined text plus a mean confidence
    across recognized (non -1) tokens. Confidence is never fabricated: if
    Tesseract returns no valid tokens, confidence is None.
    """
    config = f"--oem 3 --psm {psm}"
    if whitelist:
        config += f" -c tessedit_char_whitelist={whitelist}"

    data = pytesseract.image_to_data(
        image, lang=lang, config=config, output_type=pytesseract.Output.DICT
    )

    words, confidences = [], []
    for text, conf in zip(data["text"], data["conf"]):
        text = text.strip()
        conf = float(conf)
        if text and conf >= 0:
            words.append(text)
            confidences.append(conf)

    joined_text = " ".join(words).strip()
    mean_conf = round(sum(confidences) / len(confidences), 1) if confidences else None

    return {"value": joined_text, "confidence": mean_conf}


# ---------------------------------------------------------------------------
# 5. Per-image processing (printed ROIs only, per current scope)
# ---------------------------------------------------------------------------


def _validated_field(raw_value, data_type, confidence, method, model_raw=None,
                      min_confidence=60.0):
    """
    Run field-specific validation and return the per-field record.
    """
    try:
        from validators import validate, needs_review
    except ImportError:
        from CV.validators import validate, needs_review

    checked = validate(raw_value, data_type)

    if (checked["status"] == "empty" and model_raw and model_raw.strip()
            and model_raw.strip() != (raw_value or "").strip()):
        checked = validate(model_raw, data_type)

    status = checked["status"]
    reason = checked["reason"]
    review = needs_review(status)

    if (not review and confidence is not None and confidence < min_confidence):
        review = True
        status = "low_confidence"
        detail = f"OCR confidence {confidence:.1f}% below {min_confidence:.0f}%"
        reason = f"{reason}; {detail}" if reason else detail

    return {
        "value": checked["value"] if checked["value"] is not None else "",
        "raw": model_raw if model_raw is not None else raw_value,
        "confidence": confidence,
        "validation_status": status,
        "needs_review": review,
        "reason": reason,
        "method": method,
    }


def extract_field_ensemble(roi_grayscale: np.ndarray, roi_color: np.ndarray,
                           region: dict, default_psm: int = 6,
                           enable_hwr: bool = True,
                           hwr_model: str = "microsoft/trocr-base-handwritten") -> dict:
    """
    Multi-engine ensemble OCR extraction. Evaluates primary engine (Tesseract or TrOCR)
    and fallback/secondary engine (EasyOCR) on the field crop, then ranks and selects
    the highest-quality result based on field validation status and confidence.
    """
    field_type = region.get("type")
    data_type = region.get("data_type")
    psm = region.get("ocr_psm", default_psm)
    whitelist = region.get("whitelist")

    candidates = []

    # 1. Primary Engine Routing
    if field_type == "printed":
        try:
            processed = preprocess_printed(roi_grayscale)
            ocr_result = run_ocr(processed, psm=psm, whitelist=whitelist)
            candidates.append(_validated_field(
                raw_value=ocr_result["value"],
                data_type=data_type,
                confidence=ocr_result["confidence"],
                method="tesseract",
            ))
        except Exception as e:
            candidates.append({
                "value": "", "raw": None, "confidence": None,
                "validation_status": "error", "needs_review": True,
                "reason": f"Tesseract error: {e}", "method": "tesseract",
            })
    elif field_type == "handwritten" and enable_hwr:
        try:
            try:
                from hwr_trocr import run_hwr, FIELD_CLEANUP_TYPES
            except ImportError:
                from CV.hwr_trocr import run_hwr, FIELD_CLEANUP_TYPES

            hwr_result = run_hwr(roi_color, model_name=hwr_model,
                                  field_type=FIELD_CLEANUP_TYPES.get(region.get("field_name", ""), data_type))
            candidates.append(_validated_field(
                raw_value=hwr_result["value"],
                data_type=data_type,
                confidence=hwr_result["confidence"],
                method="trocr",
                model_raw=hwr_result.get("raw"),
            ))
        except Exception as e:
            candidates.append({
                "value": "", "raw": None, "confidence": None,
                "validation_status": "error", "needs_review": True,
                "reason": f"TrOCR error: {e}", "method": "trocr",
            })

    # 2. Secondary Engine: EasyOCR Fallback
    reader = get_easyocr_reader()
    if reader is not None:
        try:
            try:
                from hwr_trocr import clean_output
            except ImportError:
                from CV.hwr_trocr import clean_output

            easy_res_list = reader.readtext(roi_color, detail=1)
            easy_words = [item[1] for item in easy_res_list if item[2] > 0.2]
            easy_confs = [item[2] * 100 for item in easy_res_list if item[2] > 0.2]
            easy_raw = " ".join(easy_words)

            cleanup_type = "numeric" if data_type in ("grade", "lrn", "decimal") else ("year" if data_type == "school_year" else "text")
            easy_clean = clean_output(easy_raw, field_type=cleanup_type)
            easy_conf = round(sum(easy_confs) / len(easy_confs), 1) if easy_confs else None

            candidates.append(_validated_field(
                raw_value=easy_clean,
                data_type=data_type,
                confidence=easy_conf,
                method="easyocr",
                model_raw=easy_raw,
            ))
        except Exception as e:
            pass

    if not candidates:
        return {
            "value": "", "raw": None, "confidence": None,
            "validation_status": "skipped", "needs_review": True,
            "reason": "handwriting recognition disabled (pass --enable-hwr)" if field_type == "handwritten" else "no engine succeeded",
            "method": None,
        }

    # 3. Candidate Selection Ranking
    status_rank = {
        "exact": 5, "corrected": 4, "suspicious": 3,
        "low_confidence": 2, "invalid": 1, "empty": 0, "error": -1, "skipped": -1
    }

    best = candidates[0]
    for cand in candidates[1:]:
        if best["needs_review"] and not cand["needs_review"]:
            best = cand
        elif best["needs_review"] and cand["needs_review"]:
            if status_rank.get(cand["validation_status"], -1) > status_rank.get(best["validation_status"], -1):
                best = cand
        elif not best["needs_review"] and not cand["needs_review"]:
            if status_rank.get(cand["validation_status"], -1) > status_rank.get(best["validation_status"], -1):
                best = cand
            elif ((cand.get("confidence") or 0) > (best.get("confidence") or 0) and
                  status_rank.get(cand["validation_status"], -1) == status_rank.get(best["validation_status"], -1)):
                best = cand

    return best


def process_image(image_path: str, regions: dict, regions_path: str = None,
                   default_psm: int = 6,
                   apply_orientation_fix: bool = True,
                   apply_boundary_detection: bool = False,
                   enable_hwr: bool = False,
                   hwr_model: str = "microsoft/trocr-base-handwritten",
                   reference_dir: str = None) -> dict:
    raw = load_image_as_cv2(image_path)
    common_color = prepare_whole_image(raw, regions_path=regions_path,
                                        apply_orientation_fix=apply_orientation_fix,
                                        apply_boundary_detection=apply_boundary_detection,
                                        image_path=image_path,
                                        reference_dir=reference_dir)
    common = preprocess_common(common_color)

    result = {
        "document": {
            "filename": os.path.basename(image_path),
            "document_type": "Form 137",
        },
        "fields": {},
    }

    for field_name, region in regions.items():
        field_type = region.get("type")
        if field_type == "table":
            try:
                try:
                    from table_extract import extract_subjects
                except ImportError:
                    from CV.table_extract import extract_subjects

                roi = extract_region(common_color, region)
                subject_col = region.get("subject_col", 1)
                grade_col = region.get("grade_col", 6)

                reader = get_easyocr_reader()

                def recognize_cell(cell):
                    if reader is not None:
                        try:
                            res = reader.readtext(cell, detail=0)
                            if res:
                                return {"value": " ".join(res), "confidence": 1.0}
                        except Exception:
                            pass
                    return run_ocr(preprocess_printed(cell), psm=7)

                table_res = extract_subjects(
                    roi, subject_col=subject_col, grade_col=grade_col, recognize=recognize_cell
                )
                subjects_list = table_res.get("subjects", [])
                result["fields"][field_name] = {
                    "value": subjects_list,
                    "raw": table_res,
                    "confidence": None,
                    "validation_status": "exact" if subjects_list else "empty",
                    "needs_review": not bool(subjects_list),
                    "reason": table_res.get("error"),
                    "method": "table_grid",
                }
            except Exception as e:
                result["fields"][field_name] = {
                    "value": [],
                    "raw": None,
                    "confidence": None,
                    "validation_status": "error",
                    "needs_review": True,
                    "reason": str(e),
                    "method": "table_grid",
                }
            continue

        reg_copy = dict(region)
        reg_copy["field_name"] = field_name
        roi_grayscale = extract_region(common, region)
        roi_color = extract_region(common_color, region)

        result["fields"][field_name] = extract_field_ensemble(
            roi_grayscale=roi_grayscale,
            roi_color=roi_color,
            region=reg_copy,
            default_psm=default_psm,
            enable_hwr=enable_hwr,
            hwr_model=hwr_model,
        )

    return result


def process_directory(input_dir: str, regions_path: str, output_dir: str,
                       default_psm: int = 6, apply_orientation_fix: bool = True,
                       apply_boundary_detection: bool = False,
                       enable_hwr: bool = False,
                       hwr_model: str = "microsoft/trocr-base-handwritten"):
    regions = load_regions(regions_path)
    image_paths = find_images(input_dir)

    if not image_paths:
        print(f"No matching images found in: {input_dir}")
        return

    os.makedirs(output_dir, exist_ok=True)
    print(f"Found {len(image_paths)} image(s). Loaded {len(regions)} region(s).\n")

    for path in image_paths:
        name = Path(path).stem
        print(f"--- Processing: {os.path.basename(path)} ---")
        try:
            result = process_image(path, regions, regions_path=regions_path,
                                    default_psm=default_psm,
                                    apply_orientation_fix=apply_orientation_fix,
                                    apply_boundary_detection=apply_boundary_detection,
                                    enable_hwr=enable_hwr,
                                    hwr_model=hwr_model)
            out_path = os.path.join(output_dir, f"{name}.json")
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)

            gen_avg = result["fields"].get("general_average")
            if gen_avg:
                print(f"  General Average: '{gen_avg['value']}' "
                      f"(confidence: {gen_avg['confidence']}, status: {gen_avg['status']})")
            print(f"  Saved -> {out_path}")
        except Exception as e:
            print(f"  ERROR processing {path}: {e}")

    print("\nDone.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Form 137 printed-field OCR extraction (ROI-based)."
    )
    parser.add_argument("input_dir", help="Directory containing Form 137 images")
    parser.add_argument("-r", "--regions", required=True,
                         help="Path to regions.json defining fields to extract")
    parser.add_argument("-o", "--output-dir", required=True,
                         help="Directory to save per-image JSON output")
    parser.add_argument("--psm", type=int, default=6,
                         help="Default Tesseract PSM if a region doesn't override it")
    parser.add_argument("--no-orientation-fix", action="store_true",
                         help="Disable automatic 0/90/180/270 rotation correction. "
                              "Use this once your capture process produces uniformly "
                              "oriented images - it's unnecessary overhead at that point.")
    parser.add_argument("--boundary-detection", action="store_true",
                         help="Enable document boundary detection + perspective warp "
                              "before ROI cropping. Off by default - verify with "
                              "roi_preview.py first, it can fail on cluttered photos.")
    parser.add_argument("--enable-hwr", action="store_true",
                         help="Enable TrOCR handwriting recognition for 'handwritten' "
                              "type regions. Requires: pip install torch transformers. "
                              "First run downloads ~1.3GB model weights from Hugging Face "
                              "- needs normal internet access.")
    parser.add_argument("--hwr-model", default="microsoft/trocr-base-handwritten",
                         help="Model name (Hugging Face) or local path to a fine-tuned "
                              "checkpoint from finetune_trocr.py (default: %(default)s)")
    args = parser.parse_args()

    if not os.path.isdir(args.input_dir):
        print(f"Error: '{args.input_dir}' is not a valid directory.")
        sys.exit(1)
    if not os.path.isfile(args.regions):
        print(f"Error: regions file '{args.regions}' not found.")
        sys.exit(1)
    if not HEIC_SUPPORTED:
        print("Note: pillow-heif not installed, .HEIC files will fail to load.")
        print("Install with: pip install pillow-heif\n")

    process_directory(args.input_dir, args.regions, args.output_dir,
                       default_psm=args.psm,
                       apply_orientation_fix=not args.no_orientation_fix,
                       apply_boundary_detection=args.boundary_detection,
                       enable_hwr=args.enable_hwr,
                       hwr_model=args.hwr_model)


if __name__ == "__main__":
    main()
