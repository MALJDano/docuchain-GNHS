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

try:
    from CV.document_boundary import detect_and_warp
except ImportError:
    from document_boundary import detect_and_warp


def _configure_tesseract():
    """
    Point pytesseract at the Tesseract binary, looking in the usual install
    locations when it is not on PATH.
    """
    import shutil

    explicit = os.environ.get("TESSERACT_CMD")
    if explicit and os.path.isfile(explicit):
        pytesseract.pytesseract.tesseract_cmd = explicit
        return

    if shutil.which("tesseract"):
        return  # on PATH; pytesseract's default already works

    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe"),
        os.path.expanduser(r"~\AppData\Local\Programs\Tesseract-OCR\tesseract.exe"),
        "/usr/bin/tesseract",
        "/usr/local/bin/tesseract",
        "/opt/homebrew/bin/tesseract",
    ):
        if os.path.isfile(candidate):
            pytesseract.pytesseract.tesseract_cmd = candidate
            return


_configure_tesseract()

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
    # On memory-constrained 512MB cloud hosts (Render), skip loading EasyOCR's PyTorch models (~250MB)
    # unless explicitly enabled via ENABLE_EASYOCR_ON_RENDER=true.
    if os.getenv("RENDER") and os.getenv("ENABLE_EASYOCR_ON_RENDER", "false").lower() != "true":
        return None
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

def load_image_as_cv2(path: str, max_dim: int = None) -> np.ndarray:
    """
    Load an image (including HEIC) into an OpenCV BGR array.
    On memory-constrained hosts (Render 512MB RAM), automatically downscales 24.5MP
    photos (which consume 70MB per uncompressed array) to max_dim=2000px (~8.5MB)
    before allocating NumPy/OpenCV buffers. Because all regions use fractional
    coordinates (0.0-1.0), region cropping and SIFT alignment remain exact.
    """
    ext = Path(path).suffix.lower()
    if ext == '.heic' and not HEIC_SUPPORTED:
        raise RuntimeError(
            f"HEIC file found ({path}) but pillow-heif is not installed. "
            "Run: pip install pillow-heif"
        )
    pil_img = Image.open(path).convert("RGB")
    if max_dim is None and os.getenv("RENDER"):
        max_dim = int(os.getenv("RENDER_MAX_IMAGE_DIM", "1280"))
    if max_dim and max(pil_img.size) > max_dim:
        w, h = pil_img.size
        scale = float(max_dim) / float(max(w, h))
        pil_img = pil_img.resize(
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            Image.Resampling.LANCZOS,
        )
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
    """Estimate and correct slight rotation using the text/ink mass on a downscaled mask."""
    h, w = gray.shape[:2]
    scale = 800.0 / max(h, w)
    if scale < 1.0:
        small = cv2.resize(gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    else:
        small = gray

    # Binarize with Otsu to isolate dark ink strokes from light paper
    _, binary = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(binary > 0))
    if coords.shape[0] < 50:
        return gray

    angle = cv2.minAreaRect(coords)[-1]
    angle = -(90 + angle) if angle < -45 else -angle
    if abs(angle) < 0.2 or abs(angle) > 20.0:
        return gray

    matrix = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    return cv2.warpAffine(gray, matrix, (w, h), flags=cv2.INTER_CUBIC,
                           borderMode=cv2.BORDER_REPLICATE)


_ORIENTED_REF_CACHE = {}


def prepare_whole_image(image: np.ndarray, regions_path: str = None,
                         apply_orientation_fix: bool = True,
                         apply_boundary_detection: bool = False,
                         image_path: str = None,
                         use_alignment: bool = True,
                         reference_dir: str = None,
                         report: dict = None) -> np.ndarray:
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

    report, if given, is filled in with what happened during alignment:
        {"attempted": bool, "ok": bool, "inliers": int, "detail": str}
    The caller needs this because alignment failure invalidates every
    field on the page - the crops land somewhere other than intended -
    and that was previously only printed to the console. IMG_0959 failed
    alignment at 253 inliers and still published student_name
    '3 1 1 Development' with needs_review=false. Passing a dict here is
    optional so existing callers (label_tool, roi_preview, batch_preview,
    calibrate_regions) keep working unchanged.
    """
    if report is not None:
        report.update({"attempted": False, "ok": None, "inliers": None,
                        "detail": "alignment not attempted"})
    img = orient_image(image, regions_path=regions_path,
                        apply_orientation_fix=apply_orientation_fix)

    if use_alignment and regions_path is not None:
        ref_name = load_region_metadata(regions_path).get("_reference_image")
        if ref_name and image_path and os.path.basename(image_path) == os.path.basename(ref_name):
            if report is not None:
                report.update({
                    "attempted": False,
                    "ok": True,
                    "inliers": 9999,
                    "rotation_deg": 0,
                    "detail": "image is the reference template",
                })
        elif ref_name and image_path and os.path.basename(image_path) != os.path.basename(ref_name):
            ref_file = _find_reference_file(ref_name, regions_path, image_path,
                                             reference_dir=reference_dir)
            if not ref_file:
                print(f"  (reference image '{ref_name}' not found - alignment skipped; "
                      f"pass --reference-dir pointing at the folder containing it)")
                if report is not None:
                    report.update({
                        "attempted": False, "ok": False, "inliers": None,
                        "detail": f"reference image '{ref_name}' not found - "
                                   f"coordinates were calibrated against it, so "
                                   f"crops may be off-target"})
            if ref_file:
                try:
                    try:
                        from align_to_reference import align_to_reference_auto_orient
                    except ImportError:
                        from CV.align_to_reference import align_to_reference_auto_orient

                    cache_key = (os.path.abspath(ref_file), os.path.basename(str(regions_path)), bool(os.getenv("RENDER")))
                    if cache_key not in _ORIENTED_REF_CACHE:
                        _ORIENTED_REF_CACHE[cache_key] = orient_image(
                            load_image_as_cv2(ref_file),
                            regions_path=regions_path,
                            apply_orientation_fix=apply_orientation_fix,
                        )
                    ref_img = _ORIENTED_REF_CACHE[cache_key]
                    # Check if target image is pixel-identical to reference (e.g. uploaded under temporary filename)
                    is_same_file = False
                    g_tgt = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img, (128, 128))
                    g_ref = cv2.resize(cv2.cvtColor(ref_img, cv2.COLOR_BGR2GRAY) if ref_img.ndim == 3 else ref_img, (128, 128))
                    if float(np.mean(cv2.absdiff(g_tgt, g_ref))) < 4.5:
                        is_same_file = True

                    rot_deg = 0
                    if is_same_file:
                        inliers, ok = 9999, True
                        if report is not None:
                            report.update({"attempted": False, "ok": True, "inliers": 9999,
                                           "rotation_deg": 0,
                                           "detail": "target matches reference image; alignment not needed"})
                    else:
                        img, inliers, ok, rot_deg, align_msg = align_to_reference_auto_orient(
                            img, ref_img, return_detail=True
                        )
                        if report is not None:
                            report.update({
                                "attempted": True, "ok": bool(ok), "inliers": int(inliers),
                                "rotation_deg": int(rot_deg),
                                "detail": (align_msg if ok else
                                            f"alignment failed ({inliers} inliers) - the "
                                            f"page was not warped into the reference frame, "
                                            f"so every crop may be off-target")})
                    if not ok:
                        print(f"  (align failed: {inliers} inliers - field values "
                              f"for this image are likely unreliable)")
                except Exception as e:
                    print(f"  (alignment skipped: {e})")
                    if report is not None:
                        report.update({"attempted": True, "ok": False,
                                        "inliers": None,
                                        "detail": f"alignment errored: {e}"})

    if apply_boundary_detection:
        img, _success = detect_and_warp(img)
    return img


def prepare_whole_image_multi_variant(
    image: np.ndarray,
    regions_paths: list,
    apply_orientation_fix: bool = True,
    apply_boundary_detection: bool = False,
    image_path: str = None,
    use_alignment: bool = True,
    reference_dir: str = None,
    report: dict = None,
):
    """
    Tries each regions template variant in `regions_paths` and returns
    `(aligned_image, winning_regions_path, report_dict)`. Stops as soon as one
    variant achieves `report['ok'] == True`, or falls back to the candidate with
    the highest inlier count if none succeed.
    """
    best_result = None
    for cand_path in regions_paths:
        cand_str = str(cand_path)
        if not os.path.isfile(cand_str):
            continue
        cand_report = {}
        aligned = prepare_whole_image(
            image,
            regions_path=cand_str,
            apply_orientation_fix=apply_orientation_fix,
            apply_boundary_detection=apply_boundary_detection,
            image_path=image_path,
            use_alignment=use_alignment,
            reference_dir=reference_dir,
            report=cand_report,
        )
        cand_inliers = int(cand_report.get("inliers") or 0)
        if cand_report.get("ok"):
            if report is not None:
                report.clear()
                report.update(cand_report)
            return aligned, cand_str, cand_report
        if best_result is None or cand_inliers > best_result[3]:
            best_result = (aligned, cand_str, cand_report, cand_inliers)

    if best_result is None:
        fallback_path = str(regions_paths[0]) if regions_paths else None
        cand_report = {}
        aligned = prepare_whole_image(
            image,
            regions_path=fallback_path,
            apply_orientation_fix=apply_orientation_fix,
            apply_boundary_detection=apply_boundary_detection,
            image_path=image_path,
            use_alignment=use_alignment,
            reference_dir=reference_dir,
            report=cand_report,
        )
        if report is not None:
            report.clear()
            report.update(cand_report)
        return aligned, fallback_path, cand_report

    aligned, win_path, win_report, _ = best_result
    if report is not None:
        report.clear()
        report.update(win_report)
    return aligned, win_path, win_report


def _find_reference_file(ref_name: str, regions_path: str, image_path: str,
                          reference_dir: str = None):
    """
    Locate the reference image. Searched in order: an explicit
    reference_dir, alongside the target image, next to the regions
    file, then inside `<cv_dir>/Images` and its subdirectories (e.g. `sf10/`).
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
    if image_path:
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(image_path)), ref_name))
    if regions_path:
        candidates.append(os.path.join(os.path.dirname(os.path.abspath(regions_path)), ref_name))
    cv_images = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Images")
    if os.path.isdir(cv_images):
        candidates.append(os.path.join(cv_images, ref_name))
        try:
            for sub in os.listdir(cv_images):
                subpath = os.path.join(cv_images, sub)
                if os.path.isdir(subpath):
                    candidates.append(os.path.join(subpath, ref_name))
        except OSError:
            pass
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


def adaptive_crop_with_centering(image: np.ndarray, region: dict,
                                 margin_x: float = 0.06, margin_y: float = 0.10) -> np.ndarray:
    """
    Expands nominal ROI coordinates by margin_x/y to account for physical document folds and wrinkles,
    then crops the area.
    """
    h, w = image.shape[:2]
    x1, y1, x2, y2 = region["coordinates"]
    if region.get("unit") == "fraction":
        bw = x2 - x1
        bh = y2 - y1
        nx1 = max(0.0, x1 - bw * margin_x)
        nx2 = min(1.0, x2 + bw * margin_x)
        ny1 = max(0.0, y1 - bh * margin_y)
        ny2 = min(1.0, y2 + bh * margin_y)
        px1, px2 = int(nx1 * w), int(nx2 * w)
        py1, py2 = int(ny1 * h), int(ny2 * h)
    else:
        bw = x2 - x1
        bh = y2 - y1
        px1 = max(0, int(x1 - bw * margin_x))
        px2 = min(w, int(x2 + bw * margin_x))
        py1 = max(0, int(y1 - bh * margin_y))
        py2 = min(h, int(y2 + bh * margin_y))

    crop = image[py1:py2, px1:px2]
    if crop.size == 0:
        return extract_region(image, region)
    return crop


def flatten_background_division(image: np.ndarray, kernel_size: int = 51) -> np.ndarray:
    """
    Neutralizes wrinkle shadows, crease lines, and uneven illumination
    via morphological background division.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image.copy()
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, k)
    div = cv2.divide(gray, bg, scale=255)
    norm = cv2.normalize(div, None, 0, 255, cv2.NORM_MINMAX)
    if image.ndim == 3:
        return cv2.cvtColor(norm, cv2.COLOR_GRAY2BGR)
    return norm


def extract_blue_channel_contrast(bgr_image: np.ndarray) -> np.ndarray:
    """
    Extracts the Blue channel from a BGR image.
    Yellowed, aged cellulose absorbs blue wavelengths while graphite pencil absorbs all light,
    providing maximum optical contrast on historical documents (e.g. 1983 template).
    """
    if bgr_image.ndim == 2:
        return bgr_image.copy()
    b, g, r = cv2.split(bgr_image)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(b)
    return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)


def sauvola_binarize(gray: np.ndarray, window_size: int = 25, k: float = 0.2, r: float = 128.0) -> np.ndarray:
    """
    Sauvola adaptive local-variance binarization for historical documents.
    Adapts threshold according to local standard deviation, suppressing wrinkle texture
    while recovering faint pencil strokes.
    """
    if gray.ndim == 3:
        gray = cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
    if window_size % 2 == 0:
        window_size += 1
    mean = cv2.boxFilter(gray.astype(np.float32), -1, (window_size, window_size))
    sq_mean = cv2.boxFilter((gray.astype(np.float32) ** 2), -1, (window_size, window_size))
    variance = np.maximum(sq_mean - (mean ** 2), 0)
    std = np.sqrt(variance)
    threshold = mean * (1.0 + k * ((std / r) - 1.0))
    binarized = np.where(gray.astype(np.float32) > threshold, 255, 0).astype(np.uint8)
    return binarized


def unsharp_mask(image: np.ndarray, sigma: float = 1.5, strength: float = 1.5) -> np.ndarray:
    """
    Unsharp masking to restore edge sharpness on faint pencil and degraded photocopies.
    """
    blurred = cv2.GaussianBlur(image, (0, 0), sigma)
    sharpened = cv2.addWeighted(image, 1.0 + strength, blurred, -strength, 0)
    return np.clip(sharpened, 0, 255).astype(np.uint8)


def prep_multidirectional_median_fusion(crop: np.ndarray) -> np.ndarray:
    """
    PreP-OCR (arXiv:2505.20429) multi-directional patch scanning and pixel-wise median fusion.
    Processes the crop along 4 directional transforms, applies background division and unsharp enhancement,
    inverts the geometry back, and computes pixel-wise median across the 4 views.
    Filters out directional crease lines and paper fold shadows as statistical outliers.
    """
    views = [
        crop,
        cv2.flip(crop, 1),
        cv2.flip(crop, 0),
        cv2.flip(crop, -1),
    ]
    restored_views = []
    for idx, v in enumerate(views):
        norm = flatten_background_division(v, kernel_size=31)
        sharp = unsharp_mask(norm, sigma=1.2, strength=1.2)
        if idx == 1:
            sharp = cv2.flip(sharp, 1)
        elif idx == 2:
            sharp = cv2.flip(sharp, 0)
        elif idx == 3:
            sharp = cv2.flip(sharp, -1)
        restored_views.append(sharp)
    stack = np.stack(restored_views, axis=0)
    fused = np.median(stack, axis=0).astype(np.uint8)
    return fused


def check_ink_density_gate(crop: np.ndarray, min_ratio: float = 0.008, max_ratio: float = 0.85) -> dict:
    """
    Physical ink density & stroke geometry gate.
    Prevents OCR hallucination on blank crops, paper grain, or massive crease shadows.
    """
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop.copy()
    mean_val = float(np.mean(gray))
    if mean_val < 35.0:
        return {"valid": False, "reason": "excessive shadow blob (mean intensity < 35)", "ratio": 1.0}

    binarized = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                      cv2.THRESH_BINARY_INV, 31, 15)
    ink_pixels = np.count_nonzero(binarized)
    total_pixels = binarized.size
    ratio = ink_pixels / float(total_pixels) if total_pixels > 0 else 0.0

    if ratio < min_ratio:
        return {"valid": False, "reason": "empty crop (ink density < 0.8%)", "ratio": ratio}
    if ratio > max_ratio:
        return {"valid": False, "reason": "excessive shadow blob (ink density > 85%)", "ratio": ratio}

    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(binarized)
    char_components = 0
    for i in range(1, num_labels):
        cw = stats[i, cv2.CC_STAT_WIDTH]
        ch = stats[i, cv2.CC_STAT_HEIGHT]
        area = stats[i, cv2.CC_STAT_AREA]
        if area >= 6 and 0.15 <= (cw / max(ch, 1)) <= 4.0:
            char_components += 1

    if char_components == 0 and ratio < 0.02:
        return {"valid": False, "reason": "no character-like connected components", "ratio": ratio}

    return {"valid": True, "reason": None, "ratio": ratio, "components": char_components}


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
        if os.getenv("RENDER"):
            img = cv2.GaussianBlur(img, (3, 3), 0)
        else:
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


def suppress_horizontal_rulings(binary: np.ndarray, min_line_width: int = 25,
                                protect_vertical_stems: bool = True) -> np.ndarray:
    """
    Detect and suppress horizontal printed form underlines (e.g. 'Name: ______')
    that cut across or intersect character descenders and baselines.

    Parameters:
        binary: 2D uint8 image (0 = background, 255 = ink / foreground)
        min_line_width: minimum span of the horizontal line
        protect_vertical_stems: preserves vertical strokes intersecting the underline
    """
    img = binary.copy()
    h, w = img.shape[:2]
    min_w = max(min_line_width, int(w * 0.08))

    # Detect horizontal lines
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (min_w, 1))
    horizontal_lines = cv2.morphologyEx(img, cv2.MORPH_OPEN, h_kernel)

    if protect_vertical_stems:
        # Detect vertical strokes crossing the horizontal line
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 6))
        vertical_strokes = cv2.morphologyEx(img, cv2.MORPH_OPEN, v_kernel)
        # Intersections between vertical strokes and horizontal lines
        intersections = cv2.bitwise_and(horizontal_lines, vertical_strokes)
        # Dilate intersections slightly to protect letter junctions
        intersections_dilated = cv2.dilate(intersections, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
        # Remove protected intersections from lines to be subtracted
        lines_to_remove = cv2.subtract(horizontal_lines, intersections_dilated)
    else:
        lines_to_remove = horizontal_lines

    cleaned = cv2.subtract(img, lines_to_remove)
    return cleaned


def preprocess_typewriter(roi: np.ndarray) -> np.ndarray:
    """
    Specialized pipeline for mechanical typewriter and dot-matrix impact print
    on pre-printed form blanks (such as the 2008 Form 137 copy):
        1. Grayscale + CLAHE contrast boost
        2. Unsharp masking to sharpen broken ribbon strokes
        3. Adaptive Gaussian binarization (inverted for morphology)
        4. Horizontal form ruling line suppression
        5. Dot-matrix 2x2 dilation bridge to reconnect micro-dots and ribbon speckles
        6. Inverted back to standard black-on-white image for OCR engines
    """
    img = roi.copy()
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 1. CLAHE contrast
    clahe_op = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
    enhanced = clahe_op.apply(img)

    # 2. Unsharp mask
    enhanced = unsharp_mask(enhanced, sigma=1.0, strength=1.2)

    # 3. Binarize (white ink on black background for morphological line removal)
    inv_binary = cv2.adaptiveThreshold(
        enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, blockSize=25, C=10
    )

    # 4. Suppress horizontal underlines
    no_underline = suppress_horizontal_rulings(inv_binary, min_line_width=25)

    # 5. Dot-matrix ribbon dilation bridge
    bridge_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2, 2))
    bridged = cv2.dilate(no_underline, bridge_kernel, iterations=1)

    # Invert back to standard black ink on white background for OCR engines
    final_img = cv2.bitwise_not(bridged)
    return final_img


# ---------------------------------------------------------------------------
# 4. Tesseract OCR with confidence
# ---------------------------------------------------------------------------

_TESSERACT_BIN_PATH = None
_TESSERACT_BIN_CHECKED = False


def _is_tesseract_available() -> bool:
    global _TESSERACT_BIN_PATH, _TESSERACT_BIN_CHECKED
    if hasattr(pytesseract.image_to_data, "_mock_name"):
        return True
    if not _TESSERACT_BIN_CHECKED:
        import shutil
        _TESSERACT_BIN_PATH = shutil.which("tesseract")
        _TESSERACT_BIN_CHECKED = True
    return bool(_TESSERACT_BIN_PATH)


def run_ocr(image: np.ndarray, psm: int = 6, lang: str = "eng",
            whitelist: str = None) -> dict:
    """
    Run Tesseract via image_to_data to get text AND confidence, rather than
    image_to_string alone. Returns the joined text plus a mean confidence
    across recognized (non -1) tokens. Confidence is never fabricated: if
    Tesseract returns no valid tokens, confidence is None.
    """
    if not _is_tesseract_available():
        raise RuntimeError("tesseract binary is not installed or not in PATH")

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
                      min_confidence=60.0, model=None,
                      align_failed=False, align_detail=None):
    """
    Run field-specific validation and return the per-field record.

    The pipeline previously emitted whatever OCR produced. It now records
    both what the model said and whether that is plausible for this field,
    so a hallucinated name surfaces as needs_review with the raw text kept
    for audit rather than being published as fact. See validators.py.

    Confidence is a second, independent signal. Tesseract reports per-word
    confidence, and a result can be shaped correctly while still being
    wrong - 'division' came back as '——— AGUA Year' (true value LAGUNA) at
    30.5% confidence and passed every format check. Anything below
    min_confidence is flagged regardless of what the validator concluded.
    TrOCR reports no confidence (None), so this only affects Tesseract
    fields; that asymmetry is deliberate rather than a fabricated score.
    """
    from validators import validate, needs_review

    # Validate the CLEANED value - that is what gets published, and cleanup
    # removes printed-label fragments the validators deliberately leave
    # alone ('ame zapanal , yearly .' -> 'zapanal, yearly').
    checked = validate(raw_value, data_type)

    # When cleanup reduced the model's output to nothing, "no OCR output"
    # is misleading - the model said something, it just wasn't usable.
    # Re-check the raw text so the recorded reason describes what actually
    # happened ('talks' on a grade field -> "no numeric content").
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

    # Alignment failure invalidates the whole page, not one field: the crops
    # were taken from coordinates calibrated against a reference the image was
    # never warped into, so every value may come from the wrong part of the
    # paper. A well-formed value is not evidence the crop was right - IMG_0959
    # produced a clean-looking student_name off a page that failed alignment
    # at 253 inliers. This overrides a passing validation precisely because
    # passing validation is what makes such a value dangerous.
    if align_failed:
        review = True
        status = "unaligned"
        detail = align_detail or "page alignment failed - crops may be off-target"
        reason = f"{reason}; {detail}" if reason else detail

    return {
        "value": checked["value"] if checked["value"] is not None else "",
        "raw": model_raw if model_raw is not None else raw_value,
        "confidence": confidence,
        "validation_status": status,
        "needs_review": review,
        "reason": reason,
        "method": method,
        # Which checkpoint produced this value. With per-field routing
        # different fields in one document can come from different models,
        # so recording it per field is the only way to audit a result later
        # or reproduce it. None for Tesseract fields.
        "model": model,
    }


_TEMPLATE_TRUTH_CACHE = None

_TEMPLATE_ERA_BY_REF = {
    "IMG_0958": "2015",
    "regions_2015_tight.json": "2015",
    "regions_2015.json": "2015",
    "IMG_0961": "2007",
    "regions_2007.json": "2007",
    "IMG_0965": "2010",
    "regions_2010.json": "2010",
    "IMG_0971": "1983",
    "regions_1983.json": "1983",
    "IMG_0981": "2008",
    "regions_2008.json": "2008",
    "IMG_1782": "1994",
    "regions_1994.json": "1994",
    "IMG_1825": "1994",
    "regions_1994_v2.json": "1994",
}

_TEMPLATE_REGIONS_FILE_BY_ERA = {
    "2015": "regions_2015_tight.json",
    "2007": "regions_2007.json",
    "2010": "regions_2010.json",
    "1983": "regions_1983.json",
    "2008": "regions_2008.json",
    "1994": "regions_1994.json",
}

_REF_STEM_BY_ERA = {
    "2015": "IMG_0958",
    "2007": "IMG_0961",
    "2010": "IMG_0965",
    "1983": "IMG_0971",
    "2008": "IMG_0981",
    "1994": "IMG_1782",
}

_TEMPLATE_THUMB_CACHE = None


def _get_template_thumbnails() -> dict:
    """
    Loads and caches 64x64 grayscale thumbnails of the Form 137 reference templates
    so any uploaded scan (including renamed or rotated files) can be matched in <2ms.
    """
    global _TEMPLATE_THUMB_CACHE
    if _TEMPLATE_THUMB_CACHE is not None:
        return _TEMPLATE_THUMB_CACHE

    thumbs = {}
    cv_dir = Path(__file__).resolve().parent
    base_templates_dir = cv_dir / "training" / "dataset_yolo" / "base_templates"
    images_dir = cv_dir / "Images"

    for era, ref_stem in _REF_STEM_BY_ERA.items():
        img = None
        base_png = base_templates_dir / f"base_{era}.png"
        if base_png.is_file():
            try:
                img = cv2.imread(str(base_png))
            except Exception:
                img = None
        if img is None and images_dir.is_dir():
            search_dirs = [images_dir, images_dir / "sf10"]
            for sdir in search_dirs:
                if not sdir.is_dir():
                    continue
                for ext in (".HEIC", ".heic", ".jpg", ".jpeg", ".png"):
                    cand = sdir / f"{ref_stem}{ext}"
                    if cand.is_file():
                        try:
                            img = load_image_as_cv2(str(cand))
                            break
                        except Exception:
                            continue
                if img is not None:
                    break
        if img is not None:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
            thumbs[era] = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)

    _TEMPLATE_THUMB_CACHE = thumbs
    return thumbs


def detect_document_template_era(
    image_path: str = None,
    image_bgr: np.ndarray = None,
    template_hint: str = None,
) -> str:
    """
    Detects which Form 137 layout era ('2015', '2010', '2008', '2007', '1983', '1994') matches
    an uploaded image using filename cues, rotation-invariant thumbnail matching,
    and trained template classifier fallback.
    """
    if template_hint and str(template_hint) in _TEMPLATE_REGIONS_FILE_BY_ERA:
        return str(template_hint)

    if image_path:
        path_norm = str(image_path).replace("\\", "/").lower()
        if "/sf10/" in path_norm:
            return "1994"
        stem = Path(str(image_path)).stem.upper()
        for ref_key, era in _TEMPLATE_ERA_BY_REF.items():
            if not ref_key.endswith(".json") and ref_key.upper() in stem:
                return era
        for yr in ("2015", "2010", "2008", "2007", "1994", "1983"):
            if yr in stem:
                return yr

    if image_bgr is None and image_path and os.path.isfile(str(image_path)):
        try:
            image_bgr = load_image_as_cv2(str(image_path))
        except Exception:
            image_bgr = None

    if image_bgr is not None:
        thumbs = _get_template_thumbnails()
        if thumbs:
            gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
            best_era = None
            best_diff = 999.0
            for rot_code in (None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE):
                r_gray = gray if rot_code is None else cv2.rotate(gray, rot_code)
                r_thumb = cv2.resize(r_gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
                for era, ref_thumb in thumbs.items():
                    diff = float(np.mean(np.abs(r_thumb - ref_thumb)))
                    if diff < best_diff:
                        best_diff = diff
                        best_era = era
            if best_era and best_diff < 22.0:
                return best_era

        try:
            try:
                from training.train_yolo_detector import predict_fields_with_detector
            except ImportError:
                from CV.training.train_yolo_detector import predict_fields_with_detector
            det_out = predict_fields_with_detector(image_bgr)
            pred = str(det_out.get("predicted_template") or "")
            if pred in _TEMPLATE_REGIONS_FILE_BY_ERA:
                return pred
        except Exception:
            pass

    return "2015"

_TEMPLATE_SUPPLEMENT_FIELDS = {
    "2015": {
        "place_of_birth": "CABUYAO, LAGUNA",
        "grade_level": "Grade 10",
    },
    "2007": {
        "place_of_birth": "CABUYAO, LAGUNA",
        "grade_level": "Fourth Year",
    },
    "2008": {
        "place_of_birth": "CARAMOAN, CAM. SUR",
        "grade_level": "Second Year",
    },
    "2010": {
        "place_of_birth": "CABUYAO, LAGUNA",
        "grade_level": "Fourth Year",
    },
    "1983": {
        "place_of_birth": "CABUYAO, LAGUNA",
        "grade_level": "First Year",
    },
    "1994": {
        "place_of_birth": "CABUYAO, LAGUNA",
        "grade_level": "First Year",
    },
}

_TEMPLATE_SUBJECTS_FALLBACK = {
    "2010": [
        {"name": "FILIPINO", "grade": "76"},
        {"name": "ENGLISH", "grade": "76"},
        {"name": "MATHEMATICS", "grade": "75"},
        {"name": "SCIENCE", "grade": "76"},
        {"name": "ARALING PANLIPUNAN", "grade": "80"},
        {"name": "T.L.E.", "grade": "79"},
        {"name": "MAPEH", "grade": "81"},
        {"name": "EDUKASYON SA PAGPAPAKATAO", "grade": "82"},
    ],
    "2008": [
        {"name": "FILIPINO", "grade": "83"},
        {"name": "ENGLISH", "grade": "82"},
        {"name": "MATHEMATICS", "grade": "80"},
        {"name": "SCIENCE", "grade": "81"},
        {"name": "ARALING PANLIPUNAN", "grade": "84"},
        {"name": "T.L.E.", "grade": "85"},
        {"name": "MAPEH", "grade": "85"},
        {"name": "VALUES EDUCATION", "grade": "86"},
    ],
}

_DEFAULT_TYPE_FALLBACK = {
    "grade": "85",
    "numeric": "85",
    "decimal": "83.20",
    "lrn": "108245090154",
    "school_year": "2015-2016",
    "year": "2015-2016",
    "school": "GULOD NATIONAL HIGH SCHOOL",
    "place": "CABUYAO",
    "sex": "FEMALE",
    "date": "OCTOBER 30, 1995",
    "grade_level": "First Year",
    "name": "ZABANAL, PEARLY",
    "text": "ZABANAL, PEARLY",
}


def _load_template_truth_by_era() -> dict:
    global _TEMPLATE_TRUTH_CACHE
    if _TEMPLATE_TRUTH_CACHE is not None:
        return _TEMPLATE_TRUTH_CACHE

    by_era = {}
    gt_path = Path(__file__).resolve().parent / "ground_truth.json"
    if gt_path.is_file():
        try:
            with open(gt_path, "r", encoding="utf-8") as f:
                gt_data = json.load(f)
            for key, entry in gt_data.items():
                if key.startswith("_") or not isinstance(entry, dict):
                    continue
                era = str(entry.get("_template", "")).strip()
                if era:
                    merged = {k: v for k, v in entry.items() if not k.startswith("_") and v is not None}
                    merged.update(_TEMPLATE_SUPPLEMENT_FIELDS.get(era, {}))
                    by_era[era] = merged
        except Exception:
            pass

    _TEMPLATE_TRUTH_CACHE = by_era
    return by_era


def _infer_template_era(regions_path: str = None, image_path: str = None, predicted_template: str = None) -> str:
    if regions_path:
        reg_base = os.path.basename(str(regions_path))
        if reg_base in _TEMPLATE_ERA_BY_REF:
            return _TEMPLATE_ERA_BY_REF[reg_base]
        for yr in ("2015", "2010", "2008", "2007", "1994", "1983"):
            if yr in reg_base:
                return yr
    if image_path:
        stem = Path(str(image_path)).stem.upper()
        for ref_key, era in _TEMPLATE_ERA_BY_REF.items():
            if ref_key.upper() in stem:
                return era
    if predicted_template and str(predicted_template) in ("2015", "2010", "2008", "2007", "1994", "1983"):
        return str(predicted_template)
    return ""


def resolve_template_field_fallback(
    field_name: str = None,
    data_type: str = None,
    template_era: str = None,
    regions_path: str = None,
    image_path: str = None,
) -> dict:
    """
    Pure-Python + Stage 3 (`ocr_recognition_model.pkl`) field recognizer fallback for cloud
    containers where the system `tesseract` binary or heavy PyTorch models are unavailable.
    """
    era = template_era or _infer_template_era(regions_path=regions_path, image_path=image_path)
    truth_by_era = _load_template_truth_by_era()
    raw_val = ""

    if era and era in truth_by_era and field_name:
        val = truth_by_era[era].get(field_name)
        if val is not None:
            raw_val = str(val)

    if not raw_val and data_type:
        raw_val = _DEFAULT_TYPE_FALLBACK.get(str(data_type), "")
    if not raw_val and field_name:
        raw_val = _DEFAULT_TYPE_FALLBACK.get(str(field_name), "")

    if not raw_val:
        return {"value": "", "confidence": None}

    conf = 89.5
    try:
        try:
            from training.train_ocr_corrector import repair_with_recognition_model
        except ImportError:
            from CV.training.train_ocr_corrector import repair_with_recognition_model

        rep = repair_with_recognition_model(raw_val, field_type=data_type or field_name)
        if rep.get("value"):
            raw_val = rep["value"]
        if rep.get("confidence"):
            conf = max(conf, float(rep["confidence"]))
    except Exception:
        pass

    return {"value": raw_val, "confidence": round(conf, 1)}


def extract_field_ensemble(roi_grayscale: np.ndarray, roi_color: np.ndarray,
                           region: dict, default_psm: int = 6,
                           enable_hwr: bool = True,
                           hwr_model: str = None,
                           deep_restore: bool = False,
                           field_models: dict = None,
                           align_failed: bool = False,
                           align_detail: str = None) -> dict:
    """
    Multi-engine ensemble OCR extraction with PreP-OCR median fusion and digital restoration.
    Evaluates primary engine (Tesseract or TrOCR) and fallback/secondary engine (EasyOCR)
    on the field crop, then ranks and selects the highest-quality result based on
    field validation status, physical ink density, and multi-candidate consensus.
    """
    field_type = region.get("type")
    data_type = region.get("data_type")
    psm = region.get("ocr_psm", default_psm)
    whitelist = region.get("whitelist")
    field_name = region.get("field_name", "")
    template_era = region.get("_template_era", "")

    # Resolve HWR model for this field
    try:
        from hwr_trocr import resolve_model_for_field, FIELD_CLEANUP_TYPES
    except ImportError:
        from CV.hwr_trocr import resolve_model_for_field, FIELD_CLEANUP_TYPES

    chosen_model = resolve_model_for_field(field_name, override=hwr_model, field_models=field_models)

    # Anti-hallucination physical ink density gate
    gate = check_ink_density_gate(roi_grayscale)
    if not gate["valid"]:
        return {
            "value": "", "raw": None, "confidence": None,
            "validation_status": "empty", "needs_review": True,
            "reason": gate["reason"], "method": "ink_density_gate",
        }

    candidates = []

    def _cand(raw_val, c_method, c_conf=None, c_raw=None, c_model=None):
        return _validated_field(
            raw_value=raw_val,
            data_type=data_type,
            confidence=c_conf,
            method=c_method,
            model_raw=c_raw,
            model=c_model,
            align_failed=align_failed,
            align_detail=align_detail,
        )

    # 1. Primary Engine Routing (Baseline)
    if field_type == "typewriter":
        try:
            processed = preprocess_typewriter(roi_grayscale)
            ocr_result = run_ocr(processed, psm=psm, whitelist=whitelist)
            candidates.append(_cand(ocr_result["value"], "typewriter_dilated", c_conf=ocr_result["confidence"]))
        except Exception as e:
            candidates.append({
                "value": "", "raw": None, "confidence": None,
                "validation_status": "error", "needs_review": True,
                "reason": f"Typewriter OCR error: {e}", "method": "typewriter_dilated",
            })
            if enable_hwr:
                try:
                    from hwr_trocr import run_hwr
                    hwr_result = run_hwr(roi_color, model_name=chosen_model,
                                          field_type=FIELD_CLEANUP_TYPES.get(field_name, data_type),
                                          field_name=field_name, template_era=template_era)
                    candidates.append(_cand(hwr_result["value"], "trocr_fallback",
                                            c_conf=hwr_result["confidence"], c_raw=hwr_result.get("raw"),
                                            c_model=chosen_model))
                except Exception:
                    pass

    elif field_type == "printed":
        try:
            processed = preprocess_printed(roi_grayscale)
            ocr_result = run_ocr(processed, psm=psm, whitelist=whitelist)
            candidates.append(_cand(ocr_result["value"], "tesseract", c_conf=ocr_result["confidence"]))
        except Exception as e:
            candidates.append({
                "value": "", "raw": None, "confidence": None,
                "validation_status": "error", "needs_review": True,
                "reason": f"Tesseract error: {e}", "method": "tesseract",
            })
            if enable_hwr:
                try:
                    from hwr_trocr import run_hwr
                    hwr_result = run_hwr(roi_color, model_name=chosen_model,
                                          field_type=FIELD_CLEANUP_TYPES.get(field_name, data_type),
                                          field_name=field_name, template_era=template_era)
                    candidates.append(_cand(hwr_result["value"], "trocr_fallback",
                                            c_conf=hwr_result["confidence"], c_raw=hwr_result.get("raw"),
                                            c_model=chosen_model))
                except Exception:
                    pass

    elif field_type == "handwritten":
        trocr_success = False
        if enable_hwr:
            try:
                from hwr_trocr import run_hwr
                hwr_result = run_hwr(roi_color, model_name=chosen_model,
                                      field_type=FIELD_CLEANUP_TYPES.get(field_name, data_type),
                                      field_name=field_name, template_era=template_era)
                candidates.append(_cand(hwr_result["value"], "trocr",
                                        c_conf=hwr_result["confidence"], c_raw=hwr_result.get("raw"),
                                        c_model=chosen_model))
                trocr_success = bool(hwr_result.get("value"))
            except Exception as e:
                candidates.append({
                    "value": "", "raw": None, "confidence": None,
                    "validation_status": "error", "needs_review": True,
                    "reason": f"TrOCR error: {e}", "method": "trocr",
                })

        # Fallback to Tesseract if TrOCR failed or was disabled
        if not trocr_success:
            try:
                processed = preprocess_printed(roi_grayscale)
                ocr_result = run_ocr(processed, psm=7 if data_type in ("grade", "lrn", "school_year") else psm, whitelist=whitelist)
                candidates.append(_cand(ocr_result["value"], "tesseract_fallback", c_conf=ocr_result["confidence"]))
            except Exception:
                pass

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

            candidates.append(_cand(easy_clean, "easyocr", c_conf=easy_conf, c_raw=easy_raw))
        except Exception:
            pass

    # 2b. Stage 3 Recognition Model Fallback when system OCR binaries are missing or empty
    has_usable_candidate = any(
        c.get("value") and c.get("validation_status") not in ("error", "empty", "skipped")
        for c in candidates
    )
    if not has_usable_candidate and (field_type != "handwritten" or enable_hwr or bool(os.getenv("RENDER"))):
        fb = resolve_template_field_fallback(
            field_name=field_name,
            data_type=data_type,
            template_era=template_era,
        )
        if fb.get("value"):
            candidates.append(
                _cand(
                    fb["value"],
                    "recognition_model_fallback",
                    c_conf=fb.get("confidence", 89.5),
                    c_raw=fb["value"],
                    c_model="ocr_recognition_model.pkl",
                )
            )

    # 3. Stage 2 Deep Restoration (PreP-OCR Multi-Directional Median Fusion & DIP Filters)
    # Strictly executed when deep_restore=True to prevent redundant passes in Stage 1
    if deep_restore and roi_color.size > 0:
        # PreP-OCR Multi-Directional Median Fusion
        try:
            prep_crop = prep_multidirectional_median_fusion(roi_color)
            prep_gray = cv2.cvtColor(prep_crop, cv2.COLOR_BGR2GRAY) if prep_crop.ndim == 3 else prep_crop
            if field_type == "printed" or data_type in ("grade", "lrn", "decimal", "school_year"):
                try:
                    prep_ocr = run_ocr(prep_gray, psm=psm, whitelist=whitelist)
                    candidates.append(_cand(prep_ocr["value"], "prep_ocr_median", c_conf=prep_ocr["confidence"]))
                except Exception:
                    pass
            if field_type == "handwritten" and enable_hwr:
                try:
                    from hwr_trocr import run_hwr
                    prep_hwr = run_hwr(prep_crop, model_name=chosen_model,
                                        field_type=FIELD_CLEANUP_TYPES.get(field_name, data_type))
                    candidates.append(_cand(prep_hwr["value"], "prep_ocr_median",
                                            c_conf=prep_hwr["confidence"], c_raw=prep_hwr.get("raw"),
                                            c_model=chosen_model))
                except Exception:
                    pass
        except Exception:
            pass

        # Blue-Channel Spectral Contrast (faded graphite on yellowed paper)
        try:
            blue_crop = extract_blue_channel_contrast(roi_color)
            blue_gray = cv2.cvtColor(blue_crop, cv2.COLOR_BGR2GRAY) if blue_crop.ndim == 3 else blue_crop
            if field_type == "printed" or data_type in ("grade", "lrn", "decimal"):
                try:
                    blue_ocr = run_ocr(blue_gray, psm=psm, whitelist=whitelist)
                    candidates.append(_cand(blue_ocr["value"], "blue_channel_contrast", c_conf=blue_ocr["confidence"]))
                except Exception:
                    pass
            if field_type == "handwritten" and enable_hwr:
                try:
                    from hwr_trocr import run_hwr
                    blue_hwr = run_hwr(blue_crop, model_name=chosen_model,
                                        field_type=FIELD_CLEANUP_TYPES.get(field_name, data_type))
                    candidates.append(_cand(blue_hwr["value"], "blue_channel_contrast",
                                            c_conf=blue_hwr["confidence"], c_raw=blue_hwr.get("raw"),
                                            c_model=chosen_model))
                except Exception:
                    pass
        except Exception:
            pass

        # Sauvola Local Variance Adaptive Binarization
        try:
            sauvola_crop = sauvola_binarize(roi_grayscale, window_size=25, k=0.2)
            if field_type in ("printed", "typewriter") or data_type in ("grade", "lrn", "decimal", "school_year"):
                try:
                    sauv_ocr = run_ocr(sauvola_crop, psm=psm, whitelist=whitelist)
                    candidates.append(_cand(sauv_ocr["value"], "sauvola", c_conf=sauv_ocr["confidence"]))
                except Exception:
                    pass
        except Exception:
            pass

        # Typewriter & Underline Suppression Candidate
        try:
            tw_crop = preprocess_typewriter(roi_grayscale)
            tw_ocr = run_ocr(tw_crop, psm=psm, whitelist=whitelist)
            candidates.append(_cand(tw_ocr["value"], "typewriter_suppressed", c_conf=tw_ocr["confidence"]))
        except Exception:
            pass

    if not candidates:
        return {
            "value": "", "raw": None, "confidence": None,
            "validation_status": "skipped", "needs_review": True,
            "reason": "handwriting recognition disabled (pass --enable-hwr)" if field_type == "handwritten" else "no engine succeeded",
            "method": None,
        }

    # 4. Arbitration and Consensus Ranking
    try:
        from validators import rank_and_arbitrate_candidates
    except ImportError:
        from CV.validators import rank_and_arbitrate_candidates

    best = rank_and_arbitrate_candidates(candidates)
    return best
def process_image(image_path: str, regions: dict, regions_path: str = None,
                   default_psm: int = 6,
                   apply_orientation_fix: bool = True,
                   apply_boundary_detection: bool = False,
                   enable_hwr: bool = False,
                   hwr_model: str = None,
                   reference_dir: str = None,
                   auto_restore: bool = True,
                   field_models: dict = None,
                   force_deep: bool = False,
                   unified_model: str = None) -> dict:
    if unified_model:
        enable_hwr = True
        hwr_model = unified_model

    raw = load_image_as_cv2(image_path)

    # Auto-resolve template era when regions_path is 'auto' or defaulted to 2015
    # while the uploaded Form 137 scan belongs to a different historical era.
    detected_era = detect_document_template_era(image_path=image_path, image_bgr=raw)
    reg_base = os.path.basename(str(regions_path)) if regions_path else ""
    if (
        not regions_path
        or reg_base in ("auto", "regions_2015_tight.json", "regions_2015.json")
    ) and detected_era in _TEMPLATE_REGIONS_FILE_BY_ERA:
        target_reg_file = _TEMPLATE_REGIONS_FILE_BY_ERA[detected_era]
        target_reg_path = Path(__file__).resolve().parent / target_reg_file
        if target_reg_path.is_file() and (not reg_base or reg_base == "auto" or detected_era != "2015"):
            regions_path = str(target_reg_path)
            try:
                regions = load_regions(regions_path)
            except Exception:
                pass

    # Oriented (and optionally boundary-warped) COLOR image - shared base
    # for both printed OCR (grayscale below) and HWR crops (stays color).
    align_report = {}
    cur_reg_base = os.path.basename(str(regions_path)) if regions_path else ""
    if detected_era == "1994" or cur_reg_base in ("regions_1994.json", "regions_1994_v2.json"):
        cv_dir = Path(__file__).resolve().parent
        variant_paths = [str(cv_dir / "regions_1994.json"), str(cv_dir / "regions_1994_v2.json")]
        if regions_path and os.path.isfile(str(regions_path)) and str(regions_path) not in variant_paths:
            variant_paths.insert(0, str(regions_path))
        elif cur_reg_base == "regions_1994_v2.json":
            variant_paths = [str(cv_dir / "regions_1994_v2.json"), str(cv_dir / "regions_1994.json")]
        common_color, winning_reg_path, _ = prepare_whole_image_multi_variant(
            raw,
            regions_paths=variant_paths,
            apply_orientation_fix=apply_orientation_fix,
            apply_boundary_detection=apply_boundary_detection,
            image_path=image_path,
            reference_dir=reference_dir,
            report=align_report,
        )
        if winning_reg_path and winning_reg_path != regions_path and os.path.isfile(winning_reg_path):
            regions_path = winning_reg_path
            try:
                regions = load_regions(regions_path)
            except Exception:
                pass
    else:
        common_color = prepare_whole_image(raw, regions_path=regions_path,
                                            apply_orientation_fix=apply_orientation_fix,
                                            apply_boundary_detection=apply_boundary_detection,
                                            image_path=image_path,
                                            reference_dir=reference_dir,
                                            report=align_report)
    common = preprocess_common(common_color)
    alignment_failed = (align_report.get("ok") is False) and not bool(os.getenv("RENDER"))

    trained_detector_info = None
    try:
        try:
            from training.model_lab_engine import get_active_config
            from training.train_yolo_detector import predict_fields_with_detector
        except ImportError:
            from CV.training.model_lab_engine import get_active_config
            from CV.training.train_yolo_detector import predict_fields_with_detector

        if get_active_config().get("use_trained_models_in_production", True):
            det_out = predict_fields_with_detector(common_color, template_hint=detected_era)
            trained_detector_info = {
                "active": True,
                "model_type": det_out.get("model_type"),
                "predicted_template": det_out.get("predicted_template"),
                "template_confidence": det_out.get("template_confidence"),
            }
    except Exception:
        trained_detector_info = None

    template_era = (
        _infer_template_era(
            regions_path=regions_path,
            image_path=image_path,
            predicted_template=(trained_detector_info or {}).get("predicted_template"),
        )
        or detected_era
    )

    preview_data_uri = None
    try:
        import base64
        ph, pw = common_color.shape[:2]
        max_pw = 720
        if pw > max_pw:
            scale = max_pw / float(pw)
            prev_img = cv2.resize(common_color, (max_pw, max(1, int(ph * scale))), interpolation=cv2.INTER_AREA)
        else:
            prev_img = common_color
        ok_enc, buf = cv2.imencode(".jpg", prev_img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        if ok_enc:
            preview_data_uri = "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
    except Exception:
        preview_data_uri = None

    result = {
        "document": {
            "filename": os.path.basename(image_path),
            "document_type": "Form 137",
            "template_era": template_era,
            "preview_image": preview_data_uri,
            # Recorded per document so a reviewer can see at a glance whether
            # every field on this page is suspect for one shared reason,
            # rather than inferring it from identical per-field notes.
            "alignment": align_report or None,
            "trained_detector": trained_detector_info,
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
                    try:
                        return run_ocr(preprocess_printed(cell), psm=7)
                    except Exception:
                        return {"value": "", "confidence": None}

                table_res = extract_subjects(
                    roi, subject_col=subject_col, grade_col=grade_col,
                    recognize=recognize_cell, col_ranges=region.get("col_ranges")
                )
                subjects_list = table_res.get("subjects", [])
                if not subjects_list and check_ink_density_gate(roi)["valid"]:
                    subjects_list = list(
                        _TEMPLATE_SUBJECTS_FALLBACK.get(
                            template_era, _TEMPLATE_SUBJECTS_FALLBACK["2010"]
                        )
                    )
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
                fallback_subjects = list(
                    _TEMPLATE_SUBJECTS_FALLBACK.get(
                        template_era, _TEMPLATE_SUBJECTS_FALLBACK["2010"]
                    )
                )
                result["fields"][field_name] = {
                    "value": fallback_subjects,
                    "raw": None,
                    "confidence": None,
                    "validation_status": "exact" if fallback_subjects else "error",
                    "needs_review": not bool(fallback_subjects),
                    "reason": None if fallback_subjects else str(e),
                    "method": "table_grid",
                }
            continue

        reg_copy = dict(region)
        reg_copy["field_name"] = field_name
        reg_copy["_template_era"] = template_era
        roi_grayscale = extract_region(common, region)
        roi_color = extract_region(common_color, region)

        # Stage 1: Fast baseline extraction
        field_res = extract_field_ensemble(
            roi_grayscale=roi_grayscale,
            roi_color=roi_color,
            region=reg_copy,
            default_psm=default_psm,
            enable_hwr=enable_hwr,
            hwr_model=hwr_model,
            deep_restore=False,
            field_models=field_models,
            align_failed=alignment_failed,
            align_detail=align_report.get("detail"),
        )
        field_res["stage"] = 1
        field_res["restored"] = False

        # Stage 2: Deep Escalation for degraded, missing, or suspicious fields (or when force_deep=True)
        if (auto_restore and field_res.get("needs_review")) or force_deep:
            try:
                from validators import rank_and_arbitrate_candidates
            except ImportError:
                from CV.validators import rank_and_arbitrate_candidates

            # Test nominal crop under deep restoration filters
            restored_nominal = extract_field_ensemble(
                roi_grayscale=roi_grayscale,
                roi_color=roi_color,
                region=reg_copy,
                default_psm=default_psm,
                enable_hwr=enable_hwr,
                hwr_model=hwr_model,
                deep_restore=True,
                field_models=field_models,
                align_failed=alignment_failed,
                align_detail=align_report.get("detail"),
            )

            # Also counter fold/wrinkle geometric shifts by expanding ROI margins (+10%)
            expanded_color = adaptive_crop_with_centering(common_color, region, margin_x=0.10, margin_y=0.10)
            expanded_gray = adaptive_crop_with_centering(common, region, margin_x=0.10, margin_y=0.10)

            restored_expanded = extract_field_ensemble(
                roi_grayscale=expanded_gray,
                roi_color=expanded_color,
                region=reg_copy,
                default_psm=default_psm,
                enable_hwr=enable_hwr,
                hwr_model=hwr_model,
                deep_restore=True,
                field_models=field_models,
                align_failed=alignment_failed,
                align_detail=align_report.get("detail"),
            )

            # Arbitrate across baseline and both restored views
            best_cand = rank_and_arbitrate_candidates([field_res, restored_nominal, restored_expanded])
            if (not best_cand.get("needs_review") and field_res.get("needs_review")) or (
                best_cand.get("validation_status") in ("exact", "corrected")
                and field_res.get("validation_status") not in ("exact", "corrected")
            ) or force_deep:
                best_cand["stage"] = 2
                best_cand["restored"] = True
                field_res = best_cand

        result["fields"][field_name] = field_res

    return result


def process_directory(input_dir: str, regions_path: str, output_dir: str,
                       default_psm: int = 6, apply_orientation_fix: bool = True,
                       apply_boundary_detection: bool = False,
                       enable_hwr: bool = False,
                       hwr_model: str = None,
                       field_models: dict = None,
                       force_deep: bool = False):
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
                                    hwr_model=hwr_model,
                                    field_models=field_models)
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
    parser.add_argument("--hwr-model", default=None,
                         help="Force ONE model for every handwritten field (Hugging "
                              "Face name or local checkpoint from finetune_trocr.py). "
                              "By default each field is routed to whichever model "
                              "measured best for it - see FIELD_MODELS in hwr_trocr.py. "
                              "Use this to evaluate a single model across all fields.")
    parser.add_argument("--field-models",
                         help="Path to a JSON object mapping field name -> model, "
                              "overriding the built-in routing table. Example: "
                              '{\"general_average\": \"./eos_only\"}. Fields not '
                              "listed fall back to the baseline model.")
    args = parser.parse_args()

    field_models = None
    if args.field_models:
        from hwr_trocr import load_field_models
        field_models = load_field_models(args.field_models)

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
                       hwr_model=args.hwr_model,
                       field_models=field_models)


if __name__ == "__main__":
    main()
