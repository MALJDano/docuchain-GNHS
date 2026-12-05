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
import logging
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from PIL import Image

_LOG = logging.getLogger(__name__)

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
    code = osd_rotate_code(image, min_confidence=min_confidence)
    return image if code is None else cv2.rotate(image, code)


def osd_rotate_code(image: np.ndarray, min_confidence: float = 1.5):
    """
    The cv2.rotate code Tesseract OSD recommends for `image`, or None (no
    rotation, low confidence, or OSD unavailable). Split out of
    correct_orientation() so dual-resolution processing can record the
    rotation as an explicit transform (Phase 1C).
    """
    h, w = image.shape[:2]
    max_dim = 2500
    scale = max_dim / max(h, w)
    small = cv2.resize(image, (int(w * scale), int(h * scale))) if scale < 1 else image

    try:
        osd = pytesseract.image_to_osd(small, output_type=pytesseract.Output.DICT)
        rotate_by = osd.get("rotate", 0)
        confidence = osd.get("orientation_conf", 0)
    except (pytesseract.TesseractError, pytesseract.TesseractNotFoundError, OSError):
        # OSD can fail on very sparse/blank or low-confidence images, and is
        # impossible when the Tesseract binary is missing; skip rotation
        # rather than crash. Registration against the reference (which tries
        # all four orientations) still corrects a sideways page.
        return None

    if confidence < min_confidence or rotate_by == 0:
        return None
    return {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180,
            270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(rotate_by)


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
    # Default location of the reference photographs in this repository.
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


# ---------------------------------------------------------------------------
# Dual-resolution geometry (Phase 1C)
# ---------------------------------------------------------------------------
#
# Detection-resolution images are used for orientation and registration; the
# result is ONE transform H_original_to_frame. Recognition crops are cut from
# the original through its inverse (geometry.rectify_region). The legacy
# prepare_whole_image()/extract_region() path is kept for the offline tools
# (label_tool, roi_preview, batch_preview, calibrate_regions) and for
# benchmark comparisons.

_DUAL_REF_CACHE = {}


def orient_with_matrix(image: np.ndarray, regions_path: str = None,
                       apply_orientation_fix: bool = True):
    """
    Same decisions as orient_image(), returning (oriented_image, R) where R
    maps input pixel coordinates to oriented pixel coordinates.
    """
    try:
        from geometry import cv2_rotate_matrix
    except ImportError:
        from CV.geometry import cv2_rotate_matrix
    state = {"img": image, "R": np.eye(3)}

    def _rot(code):
        h, w = state["img"].shape[:2]
        state["R"] = cv2_rotate_matrix(code, w, h) @ state["R"]
        state["img"] = cv2.rotate(state["img"], code)

    if regions_path is not None:
        metadata = load_region_metadata(regions_path)
        raw_aspect = metadata.get("_raw_aspect")
        if raw_aspect in ("portrait", "landscape"):
            h, w = state["img"].shape[:2]
            if (h > w) != (raw_aspect == "portrait"):
                _rot(cv2.ROTATE_90_CLOCKWISE)
        fixed_rotation = metadata.get("_fixed_rotation")
        if fixed_rotation is not None:
            codes = {0: None, 90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180,
                     270: cv2.ROTATE_90_COUNTERCLOCKWISE}
            if fixed_rotation not in codes:
                raise ValueError(f"_fixed_rotation must be 0/90/180/270, got {fixed_rotation}")
            if codes[fixed_rotation] is not None:
                _rot(codes[fixed_rotation])
            return state["img"], state["R"]

    if apply_orientation_fix:
        code = osd_rotate_code(state["img"])
        if code is not None:
            _rot(code)
    return state["img"], state["R"]


def _reference_detection_image(ref_file: str, regions_path: str, apply_orientation_fix: bool,
                                detection_edge: int):
    """Reference image at detection resolution, oriented like its regions file (cached)."""
    try:
        from document_image import load_document
    except ImportError:
        from CV.document_image import load_document
    key = (os.path.abspath(ref_file), os.path.basename(str(regions_path)), detection_edge,
           bool(apply_orientation_fix))
    if key not in _DUAL_REF_CACHE:
        ref_doc = load_document(ref_file, detection_edge=detection_edge)
        oriented, _ = orient_with_matrix(ref_doc.detection, regions_path=regions_path,
                                         apply_orientation_fix=apply_orientation_fix)
        _DUAL_REF_CACHE[key] = np.ascontiguousarray(oriented)
    return _DUAL_REF_CACHE[key]


def register_document(doc, regions_path: str = None, apply_orientation_fix: bool = True,
                      image_path: str = None, reference_dir: str = None) -> dict:
    """
    Orientation + registration on the DETECTION image of a DocumentImage.

    Returns:
        {"H_original_to_frame": 3x3, "frame_size": (w, h),
         "frame": "reference" | "oriented_detection",
         "registered": bool,
         "report": {attempted, ok, inliers, detail} (same keys as prepare_whole_image),
         "H_detection_to_frame": 3x3, "orientation": 3x3}

    Acceptance is unchanged from Phase 0: align_to_reference.estimate_alignment
    applies the same MIN_INLIERS rule as align_to_reference.
    """
    try:
        from geometry import rot90_matrix
    except ImportError:
        from CV.geometry import rot90_matrix
    S = doc.S_original_to_detection
    oriented, R = orient_with_matrix(doc.detection, regions_path=regions_path,
                                     apply_orientation_fix=apply_orientation_fix)
    oriented = np.ascontiguousarray(oriented)
    H_det_to_frame = R
    frame_size = (oriented.shape[1], oriented.shape[0])
    frame = "oriented_detection"
    registered = False
    report = {"attempted": False, "ok": None, "inliers": None, "detail": "alignment not attempted"}

    ref_name = load_region_metadata(regions_path).get("_reference_image") if regions_path else None
    if ref_name and image_path and os.path.basename(image_path) != os.path.basename(ref_name):
        ref_file = _find_reference_file(ref_name, regions_path, image_path, reference_dir=reference_dir)
        if not ref_file:
            report.update({"attempted": False, "ok": False, "inliers": None,
                           "detail": (f"reference image '{ref_name}' not found - coordinates were "
                                      "calibrated against it, so crops may be off-target")})
        else:
            try:
                try:
                    from align_to_reference import estimate_alignment
                except ImportError:
                    from CV.align_to_reference import estimate_alignment
                ref = _reference_detection_image(ref_file, regions_path, apply_orientation_fix,
                                                 max(doc.detection.shape[:2]))
                g_t = cv2.resize(cv2.cvtColor(oriented, cv2.COLOR_BGR2GRAY), (128, 128))
                g_r = cv2.resize(cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY), (128, 128))
                if oriented.shape == ref.shape and float(np.mean(cv2.absdiff(g_t, g_r))) < 4.5:
                    report.update({"attempted": False, "ok": True, "inliers": 9999,
                                   "detail": "target matches reference image; alignment not needed"})
                    registered, frame = True, "reference"
                    frame_size = (ref.shape[1], ref.shape[0])
                else:
                    est = estimate_alignment(oriented, ref)
                    report.update({
                        "attempted": True, "ok": bool(est["ok"]), "inliers": int(est["inliers"]),
                        "detail": (None if est["ok"] else
                                   f"alignment failed ({est['inliers']} inliers) - the page was not "
                                   "warped into the reference frame, so every crop may be off-target")})
                    if est["ok"]:
                        k = est["quarter_turns"]
                        H_det_to_frame = est["H"] @ rot90_matrix(k, oriented.shape[1], oriented.shape[0]) @ R
                        frame_size = (ref.shape[1], ref.shape[0])
                        registered, frame = True, "reference"
                        report["quarter_turns"] = k
            except Exception as e:
                report.update({"attempted": True, "ok": False, "inliers": None,
                               "detail": f"alignment errored: {type(e).__name__}"})

    return {
        "H_original_to_frame": H_det_to_frame @ S,
        "H_detection_to_frame": H_det_to_frame,
        "orientation": R,
        "frame_size": frame_size,
        "frame": frame,
        "registered": registered,
        "report": report,
    }


def _frame_preview(doc, geom: dict, max_width: int = 720):
    """Small preview of the page in the frame (from the detection image, cheap)."""
    try:
        fw, fh = geom["frame_size"]
        s = min(1.0, max_width / float(fw))
        P = np.array([[s, 0, 0], [0, s, 0], [0, 0, 1.0]]) @ geom["H_detection_to_frame"]
        prev = cv2.warpPerspective(doc.detection, P, (max(1, int(fw * s)), max(1, int(fh * s))),
                                   borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))
        return _preview_data_uri(prev)
    except Exception:
        return None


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
    lines_to_remove = ruling_line_mask(img, horizontal=True, vertical=False,
                                       min_line_width=min_line_width,
                                       min_width_frac=0.08,
                                       protect_crossing_strokes=protect_vertical_stems)
    return cv2.subtract(img, lines_to_remove)


def _line_mask(binary: np.ndarray, length: int, horizontal: bool,
               protect: bool, stem_length: int) -> np.ndarray:
    """
    Pixels of straight runs at least `length` long in one direction, minus
    the junctions where a stroke crosses them in the other direction.
    A crossing stroke is any perpendicular run of >= stem_length pixels;
    the junction is dilated by 1 px so the stroke stays connected.
    """
    kernel = (length, 1) if horizontal else (1, length)
    lines = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, kernel))
    if not protect:
        return lines
    stem_kernel = (1, stem_length) if horizontal else (stem_length, 1)
    strokes = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
                               cv2.getStructuringElement(cv2.MORPH_RECT, stem_kernel))
    junctions = cv2.dilate(cv2.bitwise_and(lines, strokes),
                           cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    return cv2.subtract(lines, junctions)


def ruling_line_mask(binary: np.ndarray, horizontal: bool = True, vertical: bool = False,
                     min_line_width: int = 25, min_line_height: int = 25,
                     min_width_frac: float = 0.08, min_height_frac: float = 0.08,
                     protect_crossing_strokes: bool = True,
                     stem_length: int = 6, vertical_edge_band: float = None) -> np.ndarray:
    """
    Mask (255) of printed ruling-line pixels to suppress in a binary image
    (255 = ink). Generalises the original underline suppression to both
    directions.

    horizontal / vertical: which rulings to look for. A horizontal ruling must
        span max(min_line_width, min_width_frac * width) pixels; a vertical one
        max(min_line_height, min_height_frac * height).
    protect_crossing_strokes: keep the pixels where a handwriting/print stroke
        crosses the line (see _line_mask), so strokes are not cut in two.
    stem_length: minimum perpendicular run counted as a crossing stroke. It
        must exceed the line's own thickness, otherwise the whole line counts
        as "crossing" itself and nothing is removed.
    vertical_edge_band: if set (fraction of width), vertical rulings are only
        looked for within this band at the left and right edges - where a
        cell's own borders are - so a tall handwritten '1' or '7' in the
        middle of a cell can never be taken for a ruling.
    """
    h, w = binary.shape[:2]
    mask = np.zeros_like(binary)
    if horizontal:
        length = max(min_line_width, int(w * min_width_frac))
        mask = cv2.bitwise_or(mask, _line_mask(binary, length, True,
                                               protect_crossing_strokes, stem_length))
    if vertical:
        length = max(min_line_height, int(h * min_height_frac))
        v = _line_mask(binary, length, False, protect_crossing_strokes, stem_length)
        if vertical_edge_band is not None:
            band = max(1, int(round(w * vertical_edge_band)))
            if 2 * band < w:
                v[:, band:w - band] = 0
        mask = cv2.bitwise_or(mask, v)
    return mask


def _median_run_length(mask: np.ndarray, axis: int) -> int:
    """Median length of the ink runs of `mask` along `axis` (0 = down columns)."""
    m = (mask > 0).astype(np.int8)
    if axis == 1:
        m = m.T
    runs = []
    for col in m.T:
        d = np.diff(np.concatenate(([0], col, [0])))
        starts, ends = np.where(d == 1)[0], np.where(d == -1)[0]
        runs.extend((ends - starts).tolist())
    return int(np.median(runs)) if runs else 0


def red_hue_mask(bgr: np.ndarray, min_saturation: int = 80, min_value: int = 50) -> np.ndarray:
    """255 where a pixel is red-hued (red ink, red annotations)."""
    if bgr.ndim != 3:
        return np.zeros(bgr.shape[:2], dtype=np.uint8)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    red = ((hue <= 10) | (hue >= 170)) & (sat >= min_saturation) & (val >= min_value)
    return red.astype(np.uint8) * 255


def clean_cell_rulings(cell: np.ndarray, horizontal: bool = True, vertical: bool = True,
                       min_width_frac: float = 0.6, min_height_frac: float = 0.7,
                       vertical_edge_band: float = 0.15,
                       preserve_red: bool = True):
    """
    Return (cleaned_copy, report) for a table-cell crop: printed ruling lines
    that the cell crop caught are painted over with the paper colour. The
    input crop is never modified.

    Controls, all conservative so content survives:
      - a horizontal ruling must span >= 60% of the cell width, a vertical one
        >= 70% of the cell height and lie in the outer 15% of the width
        (cell borders), so handwriting strokes, a minus sign or a decimal
        point never qualify on length alone;
      - strokes crossing or touching a ruling keep their junction pixels
        (stem length scales with the measured line thickness);
      - red-hued pixels are never removed (preserve_red): red entries and
        annotations are content until their meaning is confirmed.

    report: {"applied", "removed_px", "horizontal_px", "vertical_px",
             "red_protected_px", "line_thickness_px"}.
    """
    report = {"applied": False, "removed_px": 0, "horizontal_px": 0, "vertical_px": 0,
              "red_protected_px": 0, "line_thickness_px": None}
    if cell is None or cell.size == 0 or min(cell.shape[:2]) < 8:
        return (cell.copy() if cell is not None else cell), report
    colour = cell if cell.ndim == 3 else cv2.cvtColor(cell, cv2.COLOR_GRAY2BGR)
    gray = cv2.cvtColor(colour, cv2.COLOR_BGR2GRAY)
    block = min(25, (min(gray.shape[:2]) // 2) * 2 - 1)
    if block < 3:
        return cell.copy(), report
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY_INV, block, 10)

    # Measure line thickness from unprotected long runs, then protect strokes
    # whose perpendicular extent exceeds it.
    raw_h = ruling_line_mask(binary, horizontal=horizontal, vertical=False, min_line_width=8,
                             min_width_frac=min_width_frac, protect_crossing_strokes=False)
    raw_v = ruling_line_mask(binary, horizontal=False, vertical=vertical, min_line_height=8,
                             min_height_frac=min_height_frac, protect_crossing_strokes=False,
                             vertical_edge_band=vertical_edge_band)
    thickness = max(_median_run_length(raw_h, axis=0), _median_run_length(raw_v, axis=1))
    stem = max(6, 2 * thickness + 1)
    report["line_thickness_px"] = thickness or None

    h_mask = ruling_line_mask(binary, horizontal=horizontal, vertical=False, min_line_width=8,
                              min_width_frac=min_width_frac, stem_length=stem)
    v_mask = ruling_line_mask(binary, horizontal=False, vertical=vertical, min_line_height=8,
                              min_height_frac=min_height_frac, stem_length=stem,
                              vertical_edge_band=vertical_edge_band)
    remove = cv2.bitwise_or(h_mask, v_mask)
    if preserve_red:
        red = cv2.dilate(red_hue_mask(colour), cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
        report["red_protected_px"] = int(np.count_nonzero(cv2.bitwise_and(remove, red)))
        remove = cv2.subtract(remove, red)

    n = int(np.count_nonzero(remove))
    cleaned = cell.copy()
    if n:
        paper = binary == 0
        if cleaned.ndim == 3:
            bg = np.median(colour[paper], axis=0) if paper.any() else np.array([255, 255, 255])
            cleaned[remove > 0] = bg.astype(cleaned.dtype)
        else:
            bg = np.median(gray[paper]) if paper.any() else 255
            cleaned[remove > 0] = np.uint8(bg)
    report.update({"applied": n > 0, "removed_px": n,
                   "horizontal_px": int(np.count_nonzero(cv2.bitwise_and(remove, h_mask))),
                   "vertical_px": int(np.count_nonzero(cv2.bitwise_and(remove, v_mask)))})
    return cleaned, report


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
    """
    True when a Tesseract binary can be executed: either on PATH, or at the
    explicit location _configure_tesseract() found (TESSERACT_CMD or a
    standard install directory). Previously only PATH was checked, so a
    correctly configured Windows install was reported as missing.
    """
    global _TESSERACT_BIN_PATH, _TESSERACT_BIN_CHECKED
    if hasattr(pytesseract.image_to_data, "_mock_name"):
        return True
    if not _TESSERACT_BIN_CHECKED:
        import shutil
        configured = pytesseract.pytesseract.tesseract_cmd
        if configured and os.path.isfile(configured):
            _TESSERACT_BIN_PATH = configured
        else:
            _TESSERACT_BIN_PATH = shutil.which(configured or "tesseract") or shutil.which("tesseract")
        _TESSERACT_BIN_CHECKED = True
    return bool(_TESSERACT_BIN_PATH)


class EngineUnavailable(RuntimeError):
    """A recognition engine cannot run in this environment (not a read failure)."""


def run_ocr(image: np.ndarray, psm: int = 6, lang: str = "eng",
            whitelist: str = None) -> dict:
    """
    Run Tesseract via image_to_data to get text AND confidence, rather than
    image_to_string alone. Returns the joined text plus a mean confidence
    across recognized (non -1) tokens. Confidence is never fabricated: if
    Tesseract returns no valid tokens, confidence is None.
    """
    if not _is_tesseract_available():
        raise EngineUnavailable("tesseract binary is not installed or not in PATH")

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
                      align_failed=False, align_detail=None,
                      confidence_source=None):
    """
    Run field-specific validation and return the per-field record.

    The pipeline previously emitted whatever OCR produced. It now records
    both what the model said and whether that is plausible for this field,
    so a hallucinated name surfaces as needs_review with the raw text kept
    for audit rather than being published as fact. See validators.py.

    Confidence is a second, independent signal and is only ever an ENGINE's
    own score (Tesseract mean word confidence, EasyOCR mean confidence).
    Anything below min_confidence is flagged regardless of what the
    validator concluded. When the engine reports no confidence (TrOCR), the
    field is flagged too: an unscored value has not been shown to be
    reliable, and no number is invented to fill the gap.

    Semantic corrections proposed by a validator are stored separately in
    `suggested_value`; the value itself is left empty and review is required.
    """
    from validators import validate, needs_review

    try:
        from extraction_status import EXTRACTED, NEEDS_REVIEW, UNREADABLE, UNVERIFIED
    except ImportError:
        from CV.extraction_status import EXTRACTED, NEEDS_REVIEW, UNREADABLE, UNVERIFIED

    # Validate the CLEANED value - that is what gets published, and cleanup
    # removes printed-label fragments the validators deliberately leave
    # alone ('ame SYNTHETIC , STUDENT .' -> 'SYNTHETIC, STUDENT').
    checked = validate(raw_value, data_type)

    # When cleanup reduced the model's output to nothing, "no OCR output"
    # is misleading - the model said something, it just wasn't usable.
    # Re-check the raw text so the recorded reason describes what actually
    # happened ('talks' on a grade field -> "no numeric content").
    if (checked["status"] == "empty" and model_raw and model_raw.strip()
            and model_raw.strip() != (raw_value or "").strip()):
        checked = validate(model_raw, data_type)

    status = checked["status"]
    content_status = status  # the validator's verdict on the text itself
    reason = checked["reason"]
    review = needs_review(status)
    value = checked["value"] if checked["value"] is not None else ""

    if not review and value and confidence is None:
        review = True
        detail = "recognition engine reported no confidence score"
        reason = f"{reason}; {detail}" if reason else detail
    elif not review and confidence is not None and confidence < min_confidence:
        review = True
        status = "low_confidence"
        detail = f"OCR confidence {confidence:.1f}% below {min_confidence:.0f}%"
        reason = f"{reason}; {detail}" if reason else detail

    # Registration failure invalidates the whole page, not one field: the
    # crops were taken from coordinates calibrated against a reference the
    # image was never warped into, so every value may come from the wrong
    # part of the paper. A well-formed value is not evidence the crop was
    # right. This overrides a passing validation precisely because passing
    # validation is what makes such a value dangerous.
    if align_failed:
        review = True
        status = "unaligned"
        detail = align_detail or "page alignment failed - crops may be off-target"
        reason = f"{reason}; {detail}" if reason else detail

    raw_text = model_raw if model_raw is not None else raw_value
    if value and not review:
        extraction = EXTRACTED
    elif value or checked.get("suggestion") or (raw_text and str(raw_text).strip()):
        extraction = NEEDS_REVIEW
    else:
        extraction = UNREADABLE

    return {
        "value": value,
        "raw": raw_text,
        "confidence": confidence,
        "confidence_source": confidence_source if confidence is not None else None,
        "validation_status": status,
        # validation_status can be overwritten by page-level or confidence
        # flags ('unaligned', 'low_confidence'); this keeps what the field
        # validator itself concluded about the text, for the Stage 2 decision.
        "content_validation_status": content_status,
        "needs_review": review,
        "reason": reason,
        "method": method,
        # Which checkpoint produced this value. With per-field routing
        # different fields in one document can come from different models,
        # so recording it per field is the only way to audit a result later
        # or reproduce it. None for Tesseract fields.
        "model": model,
        "suggested_value": checked.get("suggestion"),
        "extraction_status": extraction,
        "verification_status": UNVERIFIED,
    }


# ---------------------------------------------------------------------------
# Template registry (structure only)
# ---------------------------------------------------------------------------
#
# Templates define WHERE fields are and WHAT type they are. They never supply
# field VALUES. The previous ground-truth fallback (resolve_template_field_
# fallback and its _TEMPLATE_SUPPLEMENT_FIELDS / _TEMPLATE_SUBJECTS_FALLBACK /
# _DEFAULT_TYPE_FALLBACK tables) copied real students' names, LRNs and grades
# into extraction output whenever OCR failed, marked them 'exact' at 89.5-100
# confidence, and was removed in Phase 0. See docs/PHASE_0_IMPLEMENTATION_REPORT.md.

try:
    from CV.template_selection import TEMPLATE_REGISTRY as _TEMPLATE_REGISTRY
except ImportError:
    from template_selection import TEMPLATE_REGISTRY as _TEMPLATE_REGISTRY

# Kept for callers that map a template id to its regions file.
_TEMPLATE_REGIONS_FILE_BY_ERA = {era: cfg["regions_file"] for era, cfg in _TEMPLATE_REGISTRY.items()}


def detect_document_template_era(
    image_path: str = None,
    image_bgr: np.ndarray = None,
    template_hint: str = None,
):
    """
    Pixel-only template classification (see template_selection.py).

    Returns the template id ('2015', '2010', '2008', '2007', '1983') when the
    page registers unambiguously to one reference, otherwise None. It no
    longer reads the filename, no longer uses the thumbnail heuristic that
    matched blank pages, and no longer defaults to '2015'.

    template_hint is returned unchanged when it names a supported template:
    an explicit caller choice is respected rather than re-classified.
    """
    if template_hint and str(template_hint) in _TEMPLATE_REGIONS_FILE_BY_ERA:
        return str(template_hint)
    if image_bgr is None and image_path and os.path.isfile(str(image_path)):
        image_bgr = load_image_as_cv2(str(image_path))
    if image_bgr is None:
        return None
    try:
        from CV.template_selection import classify_template
    except ImportError:
        from template_selection import classify_template
    result = classify_template(image_bgr)
    return result["template"] if result["status"] == "matched" else None


def _engine_note(report: list, engine: str, status: str, detail: str = None):
    report.append({"engine": engine, "status": status, "detail": detail})


def preprocess_ruled_row(roi: np.ndarray, min_height: int = 64) -> np.ndarray:
    """
    Opt-in preprocessing for SHORT ruled rows (regions with "remove_ruling_lines": true,
    currently only regions_1994_reconstructed.json). Rows of 3.5-4.5 mm are ~28-41 px
    at 200-300 dpi and are crossed by the printed ruling lines, which Tesseract reads
    as noise or treats as the whole field. Steps: upscale to >= min_height px, adaptive
    binarisation, subtract long horizontal/vertical strokes (the printed rules), pad.
    Regions without the key never reach this function.
    """
    img = roi.copy()
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    scale = max(1.0, min_height / float(max(1, img.shape[0])))
    if scale > 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    ink = cv2.adaptiveThreshold(img, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, img.shape[1] // 3), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, int(img.shape[0] * 0.8))))
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, hk) | cv2.morphologyEx(ink, cv2.MORPH_OPEN, vk)
    clean = 255 - cv2.subtract(ink, rules)
    return cv2.copyMakeBorder(clean, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)


def extract_field_ensemble(roi_grayscale: np.ndarray, roi_color: np.ndarray,
                           region: dict, default_psm: int = 6,
                           enable_hwr: bool = True,
                           hwr_model: str = None,
                           deep_restore: bool = False,
                           field_models: dict = None,
                           align_failed: bool = False,
                           align_detail: str = None,
                           default_model: str = None) -> dict:
    """
    Multi-engine ensemble OCR extraction with PreP-OCR median fusion and digital restoration.
    Evaluates primary engine (Tesseract or TrOCR) and fallback/secondary engine (EasyOCR)
    on the field crop, then ranks and selects the highest-quality result based on
    field validation status, physical ink density, and multi-candidate consensus.

    Integrity rules (Phase 0):
      - Every value comes from an engine reading THIS crop. There is no
        template/ground-truth fallback.
      - Which engines ran, were unavailable, or errored is recorded in
        `engines`. If no engine could run, the field is ENGINE_UNAVAILABLE -
        distinct from UNREADABLE (engines ran but read nothing usable).
    """
    try:
        from extraction_status import (BLANK, ENGINE_UNAVAILABLE, UNREADABLE,
                                       empty_field)
    except ImportError:
        from CV.extraction_status import (BLANK, ENGINE_UNAVAILABLE, UNREADABLE,
                                          empty_field)

    # Content type (how the text was written) decides the engine. It is the
    # region's "content" when declared, else its legacy "type" - existing
    # regions files declare content in "type" for non-table fields.
    field_type = region_content_type(region)
    data_type = region.get("data_type")
    psm = region.get("ocr_psm", default_psm)
    whitelist = region.get("whitelist")
    field_name = region.get("field_name", "")

    # Resolve HWR model for this field
    try:
        from hwr_trocr import resolve_model_selection, FIELD_CLEANUP_TYPES
    except ImportError:
        from CV.hwr_trocr import resolve_model_selection, FIELD_CLEANUP_TYPES

    chosen_model, model_source = resolve_model_selection(
        field_name, override=hwr_model, field_models=field_models, default_model=default_model)
    hwr_cleanup = region.get("hwr_cleanup") or FIELD_CLEANUP_TYPES.get(field_name, data_type)

    # Anti-hallucination physical ink density gate
    gate = check_ink_density_gate(roi_grayscale)
    if not gate["valid"]:
        status = BLANK if gate.get("ratio", 0.0) < 0.85 and "shadow" not in str(gate["reason"]) else UNREADABLE
        rec = empty_field(status, gate["reason"], method="ink_density_gate")
        rec["engines"] = []
        rec["recognition_calls"] = 0
        return rec

    candidates = []
    engines = []

    def _cand(raw_val, c_method, c_conf=None, c_raw=None, c_model=None, c_source=None):
        rec = _validated_field(
            raw_value=raw_val,
            data_type=data_type,
            confidence=c_conf,
            method=c_method,
            model_raw=c_raw,
            model=c_model,
            align_failed=align_failed,
            align_detail=align_detail,
            confidence_source=c_source,
        )
        # Phase 1C integrity guard. The synthetic benchmark measured Tesseract
        # (a printed-text engine) misreading handwriting at 66-79% confidence -
        # e.g. a general average and a 12-digit LRN - and those readings passed
        # format validation and the 60% floor, so they were published. No
        # engine has measured accuracy on handwriting yet, so a handwritten
        # field's reading is provisional evidence only: never auto-accepted.
        if field_type == "handwritten" and rec.get("value") and not rec.get("needs_review"):
            rec["needs_review"] = True
            note = ("handwritten field: no recognition engine has measured accuracy on "
                    "handwriting yet, so the reading requires review")
            rec["reason"] = f"{rec['reason']}; {note}" if rec.get("reason") else note
            rec["extraction_status"] = "needs_review"
        return rec

    def _tesseract(img, method, use_psm=None):
        """Run Tesseract, recording availability; returns True if it ran."""
        try:
            res = run_ocr(img, psm=use_psm if use_psm is not None else psm, whitelist=whitelist)
        except EngineUnavailable as e:
            _engine_note(engines, "tesseract", "unavailable", str(e))
            return False
        except Exception as e:
            _engine_note(engines, "tesseract", "error", f"{method}: {e}")
            return False
        _engine_note(engines, "tesseract", "ran", method)
        candidates.append(_cand(res["value"], method, c_conf=res["confidence"],
                                c_source="tesseract_mean_word_confidence"))
        return True

    def _trocr(img, method, cleanup=hwr_cleanup):
        """Run handwriting recognition, recording availability."""
        try:
            from hwr_trocr import run_hwr
        except ImportError:
            from CV.hwr_trocr import run_hwr
        try:
            res = run_hwr(img, model_name=chosen_model, field_type=cleanup, field_name=field_name)
        except Exception as e:
            _engine_note(engines, "hwr", "error", f"{method}: {e}")
            return False
        engine = res.get("engine", "trocr")
        if res.get("engine_status") == "unavailable":
            _engine_note(engines, engine, "unavailable", res.get("error"))
            return False
        _engine_note(engines, engine, "ran", method)
        candidates.append(_cand(res["value"], method if engine == "trocr" else f"{method}:{engine}",
                                c_conf=res.get("confidence"), c_raw=res.get("raw"),
                                c_model=chosen_model if engine == "trocr" else None,
                                c_source=res.get("confidence_source")))
        return bool(res.get("value"))

    # 1. Primary Engine Routing (Baseline)
    ruled = bool(region.get("remove_ruling_lines"))
    _tess_prep = (lambda g: preprocess_ruled_row(g)) if ruled else preprocess_printed

    if field_type == "typewriter":
        if not _tesseract(preprocess_typewriter(roi_grayscale), "typewriter_dilated") and enable_hwr:
            _trocr(roi_color, "trocr_fallback")
    elif field_type == "printed":
        if not _tesseract(_tess_prep(roi_grayscale), "tesseract_ruled" if ruled else "tesseract") and enable_hwr:
            _trocr(roi_color, "trocr_fallback")
    elif field_type == "handwritten":
        read_ok = _trocr(roi_color, "trocr") if enable_hwr else False
        if not enable_hwr:
            _engine_note(engines, "trocr", "disabled", "handwriting recognition disabled by caller")
        if not read_ok:
            _tesseract(_tess_prep(roi_grayscale), "tesseract_fallback_ruled" if ruled else "tesseract_fallback",
                       use_psm=7 if data_type in ("grade", "lrn", "school_year") else psm)

    # 2. Secondary Engine: EasyOCR
    reader = get_easyocr_reader()
    if reader is None:
        _engine_note(engines, "easyocr", "unavailable", "easyocr not installed or disabled on this host")
    else:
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

            _engine_note(engines, "easyocr", "ran", "easyocr")
            candidates.append(_cand(easy_clean, "easyocr", c_conf=easy_conf, c_raw=easy_raw,
                                    c_source="easyocr_mean_confidence"))
        except Exception as e:
            _engine_note(engines, "easyocr", "error", str(e))

    # 3. Stage 2 Deep Restoration (PreP-OCR Multi-Directional Median Fusion & DIP Filters)
    # Strictly executed when deep_restore=True to prevent redundant passes in Stage 1
    if deep_restore and roi_color.size > 0:
        try:
            prep_crop = prep_multidirectional_median_fusion(roi_color)
            prep_gray = cv2.cvtColor(prep_crop, cv2.COLOR_BGR2GRAY) if prep_crop.ndim == 3 else prep_crop
            if field_type == "printed" or data_type in ("grade", "lrn", "decimal", "school_year"):
                _tesseract(prep_gray, "prep_ocr_median")
            if field_type == "handwritten" and enable_hwr:
                _trocr(prep_crop, "prep_ocr_median")
        except Exception as e:
            _engine_note(engines, "restoration", "error", f"median fusion: {e}")

        try:
            blue_crop = extract_blue_channel_contrast(roi_color)
            blue_gray = cv2.cvtColor(blue_crop, cv2.COLOR_BGR2GRAY) if blue_crop.ndim == 3 else blue_crop
            if field_type == "printed" or data_type in ("grade", "lrn", "decimal"):
                _tesseract(blue_gray, "blue_channel_contrast")
            if field_type == "handwritten" and enable_hwr:
                _trocr(blue_crop, "blue_channel_contrast")
        except Exception as e:
            _engine_note(engines, "restoration", "error", f"blue channel: {e}")

        try:
            sauvola_crop = sauvola_binarize(roi_grayscale, window_size=25, k=0.2)
            if field_type in ("printed", "typewriter") or data_type in ("grade", "lrn", "decimal", "school_year"):
                _tesseract(sauvola_crop, "sauvola")
        except Exception as e:
            _engine_note(engines, "restoration", "error", f"sauvola: {e}")

        try:
            _tesseract(preprocess_typewriter(roi_grayscale), "typewriter_suppressed")
        except Exception as e:
            _engine_note(engines, "restoration", "error", f"typewriter: {e}")

    if not candidates:
        ran = [e for e in engines if e["status"] == "ran"]
        if not ran:
            disabled = any(e["status"] == "disabled" for e in engines)
            reason = ("no recognition engine available for this field: "
                      + "; ".join(f"{e['engine']} {e['status']}" + (f" ({e['detail']})" if e.get("detail") else "")
                                  for e in engines))
            if field_type == "handwritten" and disabled:
                reason = "handwriting recognition disabled (pass --enable-hwr); " + reason
            rec = empty_field(ENGINE_UNAVAILABLE, reason)
        else:
            rec = empty_field(UNREADABLE, "engines ran but produced no candidate")
        rec["engines"] = engines
        rec["recognition_calls"] = _count_recognition_calls(engines)
        return rec

    # 4. Arbitration and Consensus Ranking (orders real candidates only)
    try:
        from validators import rank_and_arbitrate_candidates
    except ImportError:
        from CV.validators import rank_and_arbitrate_candidates

    best = rank_and_arbitrate_candidates(candidates)
    best["engines"] = engines
    best["recognition_calls"] = _count_recognition_calls(engines)
    if any(e["engine"] == "trocr" and e["status"] == "ran" for e in engines):
        best["model_routing"] = {"model": chosen_model, "source": model_source}
    _finalize_extraction_status(best)
    return best


def _count_recognition_calls(engines: list) -> int:
    """Engine invocations that were attempted (ran or errored) for one ensemble pass."""
    return sum(1 for e in engines if e.get("status") in ("ran", "error"))


def region_content_type(region: dict, role: str = None) -> str:
    """
    How a region's text was produced: 'printed' | 'handwritten' | 'typewriter'.

    Structure and content are separate. region["type"] is structural for
    tables ('table'); for every other region the legacy files use "type" for
    the content as well, so it remains the fallback.

      - region["cell_content"][role]  (tables: per column role, e.g. 'grade')
      - region["content"]             (explicit, any region)
      - region["type"]                (legacy non-table regions)
      - 'printed'                     (tables without a declaration - the
                                       behaviour before content was declarable)
    """
    if role is not None:
        per_role = (region.get("cell_content") or {}).get(role)
        if per_role:
            return per_role
    if region.get("content"):
        return region["content"]
    rtype = region.get("type")
    if rtype == "table" or rtype is None:
        return "printed"
    return rtype


def _finalize_extraction_status(rec: dict) -> dict:
    """
    Re-derive extraction_status after any step that can raise needs_review
    (arbitration disagreement, Stage 2 restoration, registration failure).
    Never assigns VERIFIED.
    """
    try:
        from extraction_status import EXTRACTED, NEEDS_REVIEW, UNREADABLE, UNVERIFIED
    except ImportError:
        from CV.extraction_status import EXTRACTED, NEEDS_REVIEW, UNREADABLE, UNVERIFIED

    current = rec.get("extraction_status")
    has_evidence = bool(rec.get("value")) or bool(rec.get("suggested_value")) or bool(
        rec.get("raw") and str(rec.get("raw")).strip())
    if current in (EXTRACTED, NEEDS_REVIEW, UNREADABLE, None):
        if rec.get("value") and not rec.get("needs_review"):
            rec["extraction_status"] = EXTRACTED
        elif has_evidence:
            rec["extraction_status"] = NEEDS_REVIEW
        else:
            rec["extraction_status"] = UNREADABLE
    rec["verification_status"] = UNVERIFIED
    return rec


def _preview_data_uri(image: np.ndarray):
    try:
        import base64
        ph, pw = image.shape[:2]
        max_pw = 720
        if pw > max_pw:
            scale = max_pw / float(pw)
            prev_img = cv2.resize(image, (max_pw, max(1, int(ph * scale))), interpolation=cv2.INTER_AREA)
        else:
            prev_img = image
        ok_enc, buf = cv2.imencode(".jpg", prev_img, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        if ok_enc:
            return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
    except Exception:
        pass
    return None


# Fraction of a field's quad that must lie inside the photographed image.
# Below COVERAGE_MIN_READ the field is not read at all (most of it is not on
# the photo); below COVERAGE_FULL it is read but flagged for review.
COVERAGE_MIN_READ = 0.5
COVERAGE_FULL = 0.995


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
                   unified_model: str = None,
                   debug_crops: dict = None,
                   hwr_default_model: str = None) -> dict:
    """
    Extract one Form 137 page.

    Model selection (hwr_trocr.resolve_model_selection): `hwr_model` /
    `unified_model` is an intentional override for every field;
    `hwr_default_model` is the ordinary default and leaves per-field routing
    (`field_models` or hwr_trocr.FIELD_MODELS) in force.

    Stage 2 (restoration retry) runs only on a recognition failure of the
    first reading - see _stage2_trigger - or when force_deep is set. Review
    flags alone do not trigger it. Each field records the call counts, times
    and retry outcome under "recognition"; document["recognition_summary"]
    totals them.

    Template policy (template_selection.select_template):
      - non-empty `regions`  -> used exactly as given (never replaced)
      - `regions_path` given -> that template is used (never swapped)
      - neither, or regions_path == 'auto' -> pixel-only classification;
        an unknown/ambiguous/blank page is returned WITHOUT reading fields.

    Dual-resolution processing (Phase 1C): the upload is decoded once
    (document_image.load_document). Template selection, orientation and
    registration run on the reduced-resolution DETECTION image; the result is
    one transform from ORIGINAL pixels to the template frame
    (document["geometry"]). Every recognition crop is rectified directly from
    the original image (geometry.rectify_region) - no full-resolution warped
    page is allocated and handwriting keeps its native resolution. Each field
    records its crop geometry under "crop".

    debug_crops: research/benchmark hook only. When a dict is passed, the
    nominal colour crop of every field is stored in it. Production passes None.

    The returned document carries `status` (extraction_status.DOCUMENT_STATUSES)
    and `template_selection` explaining the decision. Every field carries
    `extraction_status` and `verification_status` ('unverified').
    """
    try:
        from template_selection import select_template, template_for_regions_path
        import extraction_status as xs
        from document_image import load_document
        from geometry import InvalidRegion, expand_box, region_box, rectify_region
    except ImportError:
        from CV.template_selection import select_template, template_for_regions_path
        from CV import extraction_status as xs
        from CV.document_image import load_document
        from CV.geometry import InvalidRegion, expand_box, region_box, rectify_region

    if unified_model:
        enable_hwr = True
        hwr_model = unified_model

    regions = dict(regions or {})
    doc = load_document(image_path)
    selection = select_template(doc.detection, regions=regions, regions_path=regions_path,
                                reference_dir=reference_dir)

    document = {
        "filename": os.path.basename(image_path),
        "document_type": "Form 137",
        "status": selection["document_status"],
        "template_era": selection["template"],
        "template_selection": {
            k: selection.get(k) for k in ("mode", "status", "template", "reason", "classification")
        },
        "regions_file": os.path.basename(selection["regions_path"]) if selection.get("regions_path") else None,
        # Raw page measurements (not a calibrated quality score).
        "page_content": selection["page"],
        "preview_image": None,
        "alignment": None,
        "geometry": {"image": doc.describe()},
        # The trained detector is not used in production: it was evaluated
        # only on augmentations of the five reference photos (Phase 0 report).
        "trained_detector": {"active": False,
                             "reason": "not validated on real held-out documents; disabled in production"},
    }
    result = {"document": document, "fields": {}}

    # Blank / unknown / ambiguous: nothing may be read from this page.
    if selection["status"] != "ok":
        if not regions and selection.get("regions_path"):
            regions = load_regions(selection["regions_path"])
        document["preview_image"] = _preview_data_uri(doc.detection)
        status_for_fields = {
            "blank": xs.BLANK,
        }.get(selection["status"], xs.UNKNOWN_TEMPLATE)
        for field_name in regions:
            result["fields"][field_name] = xs.empty_field(status_for_fields, selection["reason"])
        return result

    regions_path = selection.get("regions_path")
    if not regions:
        regions = load_regions(regions_path)
    template_era = selection["template"] or template_for_regions_path(regions_path)

    geom = register_document(doc, regions_path=regions_path,
                             apply_orientation_fix=apply_orientation_fix,
                             image_path=image_path, reference_dir=reference_dir)
    align_report = geom["report"]
    H = geom["H_original_to_frame"]
    frame_w, frame_h = geom["frame_size"]
    document["alignment"] = align_report or None
    document["preview_image"] = _frame_preview(doc, geom)
    document["geometry"].update({
        "frame": geom["frame"],
        "frame_size": [int(frame_w), int(frame_h)],
        "registered": geom["registered"],
        "H_original_to_frame": [[round(float(v), 10) for v in row] for row in H],
        "boundary_detection": ("requested but not applied in the dual-resolution path"
                               if apply_boundary_detection else "not requested"),
    })

    # Registration decides whether template coordinates may be trusted. The
    # previous code ignored alignment failure on Render (RENDER env var); a
    # failed registration now flags every field on every host.
    registered = geom["registered"]
    if not registered:
        if align_report.get("attempted"):
            document["status"] = xs.DOC_TEMPLATE_MISMATCH
            align_detail = align_report.get("detail") or "page did not register to the selected template"
        else:
            document["status"] = xs.DOC_UNREGISTERED
            align_detail = ((align_report.get("detail") if align_report.get("ok") is False else None)
                            or "page was not registered to a reference image (no _reference_image for "
                               "these regions) - crop positions are unverified")
    else:
        align_detail = None
    alignment_failed = not registered

    def _crop(box):
        crop, meta = rectify_region(doc.original, H, box)
        meta["frame"] = geom["frame"]
        return crop, meta

    rec_summary = _new_recognition_summary()
    document["recognition_summary"] = rec_summary

    for field_name, region in regions.items():
        field_type = region.get("type")
        try:
            try:
                box = region_box(region, frame_w, frame_h)
                if region.get("crop_pad"):        # opt-in (1994-95 reconstructed template only)
                    pad_x, pad_y = region["crop_pad"]
                    box = expand_box(box, frame_w, frame_h, float(pad_x), float(pad_y))
            except InvalidRegion as bad:
                result["fields"][field_name] = xs.empty_field(
                    xs.EXTRACTION_FAILED, f"invalid region definition: {bad}")
                continue

            roi_color, crop_meta = _crop(box)
            if debug_crops is not None:
                debug_crops[field_name] = roi_color
            coverage = crop_meta["coverage"]
            if coverage < COVERAGE_MIN_READ:
                rec = xs.empty_field(
                    xs.EXTRACTION_FAILED,
                    f"field region lies mostly outside the photographed image (coverage {coverage:.0%})")
                rec["crop"] = crop_meta
                result["fields"][field_name] = rec
                continue

            if field_type == "table":
                t0 = time.perf_counter()
                rec = _extract_table_field(roi_color, region, registered, align_detail,
                                           enable_hwr=enable_hwr, hwr_model=hwr_model,
                                           field_models=field_models,
                                           hwr_default_model=hwr_default_model)
                rec["recognition"]["initial_s"] = round(time.perf_counter() - t0, 3)
                rec["crop"] = crop_meta
                _add_recognition_stats(rec_summary, rec["recognition"])
                result["fields"][field_name] = rec
                continue

            roi_grayscale = cv2.cvtColor(roi_color, cv2.COLOR_BGR2GRAY)
            reg_copy = dict(region)
            reg_copy["field_name"] = field_name
            reg_copy["_template_era"] = template_era
            ensemble_kw = dict(default_psm=default_psm, enable_hwr=enable_hwr, hwr_model=hwr_model,
                               field_models=field_models, align_failed=alignment_failed,
                               align_detail=align_detail, default_model=hwr_default_model)

            # Stage 1: Fast baseline extraction
            t0 = time.perf_counter()
            field_res = extract_field_ensemble(
                roi_grayscale=roi_grayscale,
                roi_color=roi_color,
                region=reg_copy,
                deep_restore=False,
                **ensemble_kw,
            )
            recognition = {
                "initial_calls": field_res.pop("recognition_calls", 0),
                "initial_s": round(time.perf_counter() - t0, 3),
                "retry_calls": 0, "retry_s": 0.0,
                "retry_triggered": False, "retry_reason": None, "retry_outcome": "not_run",
            }
            field_res["stage"] = 1
            field_res["restored"] = False

            # Stage 2: restoration retry. Triggered by a recognition FAILURE
            # of the first reading (no usable value, failed validation, low
            # engine confidence) or force_deep - not by review flags alone:
            # every handwritten value is flagged for review, and a retry can
            # only replace a reading that failed (adoption rule below).
            if force_deep:
                escalate, why = (field_res.get("extraction_status") != xs.ENGINE_UNAVAILABLE,
                                 "force_deep requested")
            elif auto_restore:
                escalate, why = _stage2_trigger(field_res, registered)
            else:
                escalate, why = False, "auto_restore disabled"
            recognition["retry_triggered"], recognition["retry_reason"] = bool(escalate), why
            if escalate:
                try:
                    from validators import rank_and_arbitrate_candidates
                except ImportError:
                    from CV.validators import rank_and_arbitrate_candidates

                t1 = time.perf_counter()
                restored_nominal = extract_field_ensemble(
                    roi_grayscale=roi_grayscale, roi_color=roi_color, region=reg_copy,
                    deep_restore=True, **ensemble_kw,
                )
                # Counter fold/wrinkle geometric shifts by expanding the box (+10%),
                # still rectified from the original image.
                expanded_color, _ = _crop(expand_box(box, frame_w, frame_h, 0.10, 0.10))
                expanded_gray = cv2.cvtColor(expanded_color, cv2.COLOR_BGR2GRAY)
                restored_expanded = extract_field_ensemble(
                    roi_grayscale=expanded_gray, roi_color=expanded_color, region=reg_copy,
                    deep_restore=True, **ensemble_kw,
                )
                recognition["retry_calls"] = (restored_nominal.pop("recognition_calls", 0)
                                              + restored_expanded.pop("recognition_calls", 0))
                recognition["retry_s"] = round(time.perf_counter() - t1, 3)
                initial_value = field_res.get("value")

                best_cand = rank_and_arbitrate_candidates([field_res, restored_nominal, restored_expanded])
                if (not best_cand.get("needs_review") and field_res.get("needs_review")) or (
                    best_cand.get("validation_status") in ("exact", "normalized")
                    and field_res.get("validation_status") not in ("exact", "normalized")
                ) or force_deep:
                    best_cand["stage"] = 2
                    best_cand["restored"] = True
                    # A value obtained only after restoration filters or from an
                    # enlarged crop (which can take in a neighbouring field) is
                    # a provisional reading, not an accepted one.
                    if best_cand.get("value"):
                        best_cand["needs_review"] = True
                        note = "read from a restoration-filtered or expanded crop"
                        best_cand["reason"] = f"{best_cand['reason']}; {note}" if best_cand.get("reason") else note
                    best_cand["engines"] = field_res.get("engines", []) + restored_nominal.get("engines", []) \
                        + restored_expanded.get("engines", [])
                    field_res = best_cand
                    recognition["retry_outcome"] = "adopted"
                else:
                    recognition["retry_outcome"] = "kept_initial"
                recognition["retry_value_changed"] = field_res.get("value") != initial_value
                _finalize_extraction_status(field_res)
            field_res["recognition"] = recognition
            _add_recognition_stats(rec_summary, recognition)

            if coverage < COVERAGE_FULL:
                field_res["needs_review"] = True
                note = f"part of the field region is outside the photographed image (coverage {coverage:.0%})"
                field_res["reason"] = f"{field_res['reason']}; {note}" if field_res.get("reason") else note
                _finalize_extraction_status(field_res)
            field_res["crop"] = crop_meta
        except Exception as e:
            # Field names are not sensitive; values are never logged.
            _LOG.exception("field extraction failed: %s", field_name)
            field_res = xs.empty_field(xs.EXTRACTION_FAILED, f"extraction error: {type(e).__name__}")

        result["fields"][field_name] = field_res

    return result


def _new_recognition_summary() -> dict:
    return {"fields": 0, "initial_calls": 0, "retry_calls": 0,
            "retries_triggered": 0, "retries_adopted": 0,
            "initial_s": 0.0, "retry_s": 0.0}


def _add_recognition_stats(summary: dict, rec: dict) -> None:
    summary["fields"] += 1
    summary["initial_calls"] += int(rec.get("initial_calls") or 0)
    summary["retry_calls"] += int(rec.get("retry_calls") or 0)
    summary["retries_triggered"] += 1 if rec.get("retry_triggered") else 0
    summary["retries_adopted"] += 1 if rec.get("retry_outcome") == "adopted" else 0
    summary["initial_s"] = round(summary["initial_s"] + float(rec.get("initial_s") or 0.0), 3)
    summary["retry_s"] = round(summary["retry_s"] + float(rec.get("retry_s") or 0.0), 3)


def _stage2_trigger(rec: dict, registered: bool):
    """
    Decide whether a Stage 1 reading justifies the Stage 2 restoration retry.
    Returns (retry: bool, reason: str).

    Retry when the first reading FAILED:
      - engines ran but produced no usable value (empty, or the validator
        could only propose a correction);
      - the field validator rejected or doubted the text (content validation
        status other than exact / normalized / unvalidated);
      - the engine's own confidence was below the floor ('low_confidence').
    No retry when:
      - no engine could run, or the ink gate found nothing to read;
      - the page is not registered: every reading is then 'unaligned', and
        the adoption rule can never accept a retry result;
      - the reading passed validation, or the field has no validator. Such a
        field may still need review (handwriting, missing confidence) - the
        review flag is kept - but a retry cannot replace a reading that
        passed validation, so it would only add cost.
    """
    try:
        from extraction_status import ENGINE_UNAVAILABLE
    except ImportError:
        from CV.extraction_status import ENGINE_UNAVAILABLE
    if rec.get("extraction_status") == ENGINE_UNAVAILABLE:
        return False, "no recognition engine available"
    if rec.get("method") == "ink_density_gate":
        return False, "ink gate: no readable ink in the crop"
    if not registered:
        return False, "page not registered: a retry reading could not be adopted"
    content = rec.get("content_validation_status", rec.get("validation_status"))
    if content not in ("exact", "normalized", "unvalidated", "empty", None):
        return True, f"first reading failed validation ({content})"
    if not rec.get("value"):
        return True, "first reading produced no usable value"
    if rec.get("validation_status") == "low_confidence":
        return True, "engine confidence below the acceptance floor"
    if content == "unvalidated":
        return False, "no validator for this field; review flag kept, no retry"
    return False, "first reading passed validation"


def _extract_table_field(roi: np.ndarray, region: dict, registered: bool,
                         align_detail: str = None, enable_hwr: bool = False,
                         hwr_model: str = None, field_models: dict = None,
                         hwr_default_model: str = None) -> dict:
    """
    Grade-table extraction (one subject/grade column pair).
    `roi` is the table region rectified from the original image. There is no
    fallback: an unreadable table returns an empty list.

    Structure vs content: region["type"] == "table" is the structure. The
    cells' content type comes from region_content_type(region, role) with
    role 'subject' or 'grade' - region["cell_content"] = {"subject": ...,
    "grade": ...}, else region["content"], else 'printed' (the behaviour of
    every existing regions file).

    Per cell:
      1. clean_cell_rulings -> a separate cleaned copy (the crop itself is
         kept unchanged); disable with region["suppress_rulings"] = false;
      2. ink-density gate on the cleaned copy -> blank cells are not read;
      3. handwritten cells -> the same engine route as handwritten fields
         (extract_field_ensemble: TrOCR, Tesseract fallback, grade
         validation, the handwritten review guard); printed / typewriter
         cells -> EasyOCR then Tesseract psm 7, as before.
    Each row keeps per-cell evidence and its own needs_review flag; the
    table as a whole still requires review.
    """
    try:
        import extraction_status as xs
    except ImportError:
        from CV import extraction_status as xs
    try:
        from table_extract import extract_subjects
    except ImportError:
        from CV.table_extract import extract_subjects

    reader = get_easyocr_reader()
    suppress = region.get("suppress_rulings", True)
    calls = {"n": 0}

    def recognize_printed(cell, engines):
        if reader is not None:
            try:
                calls["n"] += 1
                res = reader.readtext(cell, detail=1)
                _engine_note(engines, "easyocr", "ran", "table_cell")
                words = [r[1] for r in res if r[2] > 0.2]
                confs = [r[2] * 100 for r in res if r[2] > 0.2]
                if words:
                    return {"value": " ".join(words),
                            "confidence": round(sum(confs) / len(confs), 1), "method": "easyocr"}
            except Exception as e:
                _engine_note(engines, "easyocr", "error", str(e))
        try:
            calls["n"] += 1
            res = run_ocr(preprocess_printed(cell), psm=7)
            _engine_note(engines, "tesseract", "ran", "table_cell")
            res["method"] = "tesseract"
            return res
        except EngineUnavailable as e:
            calls["n"] -= 1
            _engine_note(engines, "tesseract", "unavailable", str(e))
        except Exception as e:
            _engine_note(engines, "tesseract", "error", str(e))
        return {"value": "", "confidence": None, "method": None}

    def recognize_cell(cell, role):
        content = region_content_type(region, role)
        if suppress:
            cleaned, lines = clean_cell_rulings(cell)
        else:
            cleaned, lines = cell.copy(), {"applied": False, "removed_px": 0}
        colour = cleaned if cleaned.ndim == 3 else cv2.cvtColor(cleaned, cv2.COLOR_GRAY2BGR)
        gray = cv2.cvtColor(colour, cv2.COLOR_BGR2GRAY)
        evidence = {"role": role, "content": content,
                    "variant": "ruling_suppressed" if lines.get("applied") else "original",
                    "line_suppression": lines}

        gate = check_ink_density_gate(gray)
        if not gate["valid"]:
            evidence.update({"method": "ink_density_gate", "status": "blank",
                             "reason": gate["reason"], "needs_review": False, "engines": []})
            return {"value": "", "confidence": None, "evidence": evidence}

        if content == "handwritten":
            cell_region = {
                "type": "handwritten", "content": "handwritten",
                "field_name": f"table_{role}",
                "data_type": "grade" if role == "grade" else region.get("subject_data_type"),
                "hwr_cleanup": "numeric" if role == "grade" else "text",
                "ocr_psm": 7,
            }
            rec = extract_field_ensemble(
                roi_grayscale=gray, roi_color=colour, region=cell_region,
                enable_hwr=enable_hwr, hwr_model=hwr_model, deep_restore=False,
                field_models=field_models, align_failed=not registered,
                align_detail=align_detail, default_model=hwr_default_model)
            calls["n"] += rec.get("recognition_calls", 0)
            evidence.update({k: rec.get(k) for k in (
                "method", "raw", "confidence", "validation_status", "needs_review",
                "reason", "model", "suggested_value", "engines", "extraction_status")})
            return {"value": rec.get("value") or "", "confidence": rec.get("confidence"),
                    "evidence": evidence}

        engines = []
        res = recognize_printed(cleaned, engines)
        evidence.update({"method": res.get("method"), "raw": res.get("value"),
                         "confidence": res.get("confidence"), "engines": engines,
                         "needs_review": None})
        return {"value": res.get("value") or "", "confidence": res.get("confidence"),
                "evidence": evidence}

    table_res = extract_subjects(
        roi, subject_col=region.get("subject_col", 1), grade_col=region.get("grade_col", 6),
        recognize=lambda c: recognize_cell(c, "subject"),
        recognize_grade=lambda c: recognize_cell(c, "grade"),
        col_ranges=region.get("col_ranges"),
    )
    subjects_list = table_res.get("subjects", [])
    for row in subjects_list:
        ev = row.get("evidence") or {}
        row["needs_review"] = (row.get("grade") is None or bool(row.get("subject_suggestion")) or any(
            (e or {}).get("content") == "handwritten" or (e or {}).get("needs_review")
            for e in ev.values()))
    if subjects_list:
        status = xs.NEEDS_REVIEW
        reason = "table cells are not individually verified; every row requires review"
    elif check_ink_density_gate(roi)["valid"]:
        status = xs.UNREADABLE
        reason = table_res.get("error") or "table area contains ink but no rows were read"
    else:
        status = xs.BLANK
        reason = "table area is empty"
    if not registered and align_detail:
        reason = f"{reason}; {align_detail}"
    rec = xs.empty_field(status, reason, method="table_grid")
    rec.update({
        "value": subjects_list,
        "raw": {k: v for k, v in table_res.items() if k != "subjects"},
        "validation_status": "unvalidated" if subjects_list else rec["validation_status"],
        "cell_content": {"subject": region_content_type(region, "subject"),
                         "grade": region_content_type(region, "grade")},
        # Which printed column each extracted value came from. `semantic` is
        # only set when the template declares it (e.g. grade_semantic:
        # "final_rating"); otherwise the meaning of "grade" is unknown and
        # the record keeps the reading unassigned (pre-H4 correction F2).
        "columns": {"subject": {"index": region.get("subject_col", 1), "semantic": "subject",
                                "label": region.get("subject_label")},
                    "grade": {"index": region.get("grade_col", 6), "semantic": region.get("grade_semantic"),
                              "label": region.get("grade_label")}},
        "recognition": {"initial_calls": calls["n"], "initial_s": 0.0,
                        "retry_calls": 0, "retry_s": 0.0, "retry_triggered": False,
                        "retry_reason": "table cells are read once", "retry_outcome": "not_run"},
    })
    return rec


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

            # Report statuses only - extracted values are student data and
            # must not appear in console/debug output (agents.md section 13).
            counts = {}
            for fld in result["fields"].values():
                st = fld.get("extraction_status")
                counts[st] = counts.get(st, 0) + 1
            print(f"  document status: {result['document'].get('status')}; field statuses: {counts}")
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
