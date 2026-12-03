"""
Template selection policy (Phase 0).
====================================

Decides WHICH region configuration may be applied to a page, and records why.
Replaces the previous behaviour in form137_ocr.detect_document_template_era /
process_image, which:
  - classified by FILENAME first ('IMG_0958' -> 2015),
  - fell back to a 64x64 thumbnail difference that matched a blank synthetic
    page to the 1983 template,
  - defaulted to '2015' when nothing matched, and
  - silently replaced caller-supplied regions with the auto-detected ones.

Policy
------
1. Explicit regions (a non-empty `regions` dict) are always respected as given.
   If they come without a regions file that names a reference image, the page
   cannot be registered, so the document is marked DOC_UNREGISTERED and every
   field requires review.
2. An explicit template (a regions file path) is always respected. It is never
   swapped for another template. Registration against its reference decides
   whether the page actually matches; a failure is reported as
   DOC_TEMPLATE_MISMATCH by the caller.
3. Auto mode classifies from PIXELS ONLY, using the same evidence that
   registration relies on: ORB feature matches + a RANSAC homography that
   passes align_to_reference.homography_sanity. A template is selected only if
   its inlier count reaches MIN_CLASSIFY_INLIERS and no other template comes
   within AMBIGUITY_RATIO of it. Otherwise the result is 'unknown' or
   'ambiguous' - the page is never forced into the closest template.
4. A blank page is rejected before any template logic runs.
5. Filenames and any student-specific content are never classification
   features.

Thresholds are module constants documented with the measurements that chose
them; they are provisional until Phase 2 measures them on a labelled,
held-out set of real photographs.
"""

import os
from pathlib import Path

import cv2
import numpy as np

try:
    from CV import extraction_status as xs
except ImportError:  # running with backend/CV on sys.path
    import extraction_status as xs

CV_DIR = Path(__file__).resolve().parent

# Structural template registry: layout configuration only, no student values.
TEMPLATE_REGISTRY = {
    "2015": {"regions_file": "regions_2015_tight.json", "reference_stem": "IMG_0958"},
    "2007": {"regions_file": "regions_2007.json", "reference_stem": "IMG_0961"},
    "2010": {"regions_file": "regions_2010.json", "reference_stem": "IMG_0965"},
    "1983": {"regions_file": "regions_1983.json", "reference_stem": "IMG_0971"},
    "2008": {"regions_file": "regions_2008.json", "reference_stem": "IMG_0981"},
}

# regions file name -> template id, for reporting which template an explicit
# regions file belongs to. regions_2015.json is kept for backward
# compatibility but its reference image (IMG_0957) is not in the repository.
_REGIONS_FILE_TO_TEMPLATE = {cfg["regions_file"]: era for era, cfg in TEMPLATE_REGISTRY.items()}
_REGIONS_FILE_TO_TEMPLATE["regions_2015.json"] = "2015"

# --- Classification evidence thresholds --------------------------------------
# Measured 2026-12-01 at CLASSIFY_MAX_DIM=1000 / CLASSIFY_FEATURES=3000:
#   - each reference photo against its own template: 2953-3000 inliers
#   - blank, noise, ruled-grid and digits-only synthetic pages: 0 for every template
#   - 10 other real photographs (Images/IMG_18xx, Images/sf10/*): 0-15 for every
#     template, i.e. NONE of them can currently be registered (see report)
# 150 sits far above every non-matching measurement and far below a true match.
CLASSIFY_MAX_DIM = 1000
CLASSIFY_FEATURES = 3000
MIN_CLASSIFY_INLIERS = 150
# Second-best template at >= 50% of the best one's inliers => ambiguous.
AMBIGUITY_RATIO = 0.5

# --- Blank-page thresholds ----------------------------------------------------
# On a 1000px-long-edge grayscale copy, adaptive-threshold ink ratio and the
# number of character-like connected components. A page counts as blank
# when it has (almost) no ink or no character-like component at all. A blank synthetic page
# measures 0.0 / 0; a page carrying only two printed numbers measures > 0 / 4.
BLANK_MAX_INK_RATIO = 0.001
BLANK_MIN_COMPONENTS = 1

# References are cached, and targets are resized, to the same long-edge size
# before matching. homography_sanity rejects transforms implying more than
# ~1.7x scale change, so a full-resolution target (5712px) against a 2000px
# reference was always rejected - every page, even a reference itself.
WORKING_LONG_EDGE = 2000

_REF_CACHE = {}


def _resize_long_edge(image: np.ndarray, long_edge: int = WORKING_LONG_EDGE) -> np.ndarray:
    h, w = image.shape[:2]
    scale = float(long_edge) / float(max(h, w))
    if abs(scale - 1.0) < 1e-3:
        return image
    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    return cv2.resize(image, (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                      interpolation=interp)


def template_for_regions_path(regions_path) -> str:
    """Template id for a known regions file, else None (custom regions)."""
    if not regions_path:
        return None
    return _REGIONS_FILE_TO_TEMPLATE.get(os.path.basename(str(regions_path)))


def regions_path_for_template(template: str) -> str:
    cfg = TEMPLATE_REGISTRY.get(template)
    return str(CV_DIR / cfg["regions_file"]) if cfg else None


def assess_page_content(image_bgr: np.ndarray) -> dict:
    """
    Measure whether the page carries any meaningful ink. These are raw
    measurements (ink ratio, component count), not a quality score.
    """
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
    h, w = gray.shape[:2]
    scale = 1000.0 / max(h, w)
    if scale < 1.0:
        gray = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))),
                          interpolation=cv2.INTER_AREA)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY_INV, 31, 15)
    ratio = float(np.count_nonzero(binary)) / float(binary.size or 1)
    n, _labels, stats, _c = cv2.connectedComponentsWithStats(binary)
    components = 0
    for i in range(1, n):
        cw, ch, area = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT], stats[i, cv2.CC_STAT_AREA]
        if area >= 6 and 0.1 <= (cw / max(ch, 1)) <= 10.0:
            components += 1
    blank = ratio < BLANK_MAX_INK_RATIO or components < BLANK_MIN_COMPONENTS
    return {
        "ink_ratio": round(ratio, 5),
        "character_like_components": int(components),
        "blank": bool(blank),
        "thresholds": {"max_ink_ratio": BLANK_MAX_INK_RATIO, "min_components": BLANK_MIN_COMPONENTS},
    }


def _find_reference(stem: str, reference_dir: str = None):
    dirs = [d for d in (reference_dir, str(CV_DIR / "Images")) if d]
    for d in dirs:
        for ext in (".HEIC", ".heic", ".jpg", ".jpeg", ".png"):
            p = os.path.join(d, stem + ext)
            if os.path.isfile(p):
                return p
    return None


def _load_reference(template: str, reference_dir: str = None):
    """Reference image for a template, oriented as its regions file specifies."""
    key = (template, reference_dir, bool(os.getenv("RENDER")))
    if key in _REF_CACHE:
        return _REF_CACHE[key]
    try:
        from CV.form137_ocr import load_image_as_cv2, orient_image
    except ImportError:
        from form137_ocr import load_image_as_cv2, orient_image
    cfg = TEMPLATE_REGISTRY[template]
    path = _find_reference(cfg["reference_stem"], reference_dir)
    img = None
    if path:
        img = orient_image(_resize_long_edge(load_image_as_cv2(path, max_dim=WORKING_LONG_EDGE)),
                           regions_path=str(CV_DIR / cfg["regions_file"]))
    _REF_CACHE[key] = img
    return img


def _registration_inliers(image_bgr: np.ndarray, reference: np.ndarray) -> int:
    """Best sane-homography inlier count over the four 90-degree orientations."""
    try:
        from CV.align_to_reference import compute_alignment, homography_sanity
    except ImportError:
        from align_to_reference import compute_alignment, homography_sanity
    best = 0
    for k in range(4):
        cand = image_bgr if k == 0 else np.ascontiguousarray(np.rot90(image_bgr, k))
        H, inliers = compute_alignment(cand, reference, max_dim=CLASSIFY_MAX_DIM,
                                       n_features=CLASSIFY_FEATURES)
        if H is not None and homography_sanity(H, cand.shape)[0]:
            best = max(best, int(inliers))
    return best


def classify_template(image_bgr: np.ndarray, reference_dir: str = None) -> dict:
    """
    Pixel-only template classification. Returns
        {"status": "matched"|"unknown"|"ambiguous", "template": id or None,
         "evidence": {template: inliers}, "missing_references": [...], "reason": str}
    'confidence' is intentionally not reported as a percentage: the evidence
    is the raw inlier count, which has not been calibrated into a probability.
    """
    evidence, missing = {}, []
    image_bgr = _resize_long_edge(image_bgr)
    for template in TEMPLATE_REGISTRY:
        ref = _load_reference(template, reference_dir)
        if ref is None:
            missing.append(template)
            continue
        evidence[template] = _registration_inliers(image_bgr, ref)

    ranked = sorted(evidence.items(), key=lambda kv: -kv[1])
    base = {"evidence": evidence, "missing_references": missing,
            "thresholds": {"min_inliers": MIN_CLASSIFY_INLIERS, "ambiguity_ratio": AMBIGUITY_RATIO}}
    if not ranked:
        # No reference is installed for any template (privacy cleanup D1/D2:
        # the reference photos were real student records; no verified blank
        # structural reference exists yet). Same status as any unidentified
        # page - nothing is read - but the reason says why.
        return {**base, "status": "unknown", "template": None,
                "references_available": False,
                "reason": ("no verified structural reference is installed for any supported "
                           "template, so automatic template identification and registration "
                           "are unavailable; enter the record manually")}
    if ranked[0][1] < MIN_CLASSIFY_INLIERS:
        best = ranked[0] if ranked else (None, 0)
        return {**base, "status": "unknown", "template": None,
                "reason": (f"no supported template registered: best was {best[0]} with "
                           f"{best[1]} inliers (< {MIN_CLASSIFY_INLIERS} required)")}
    if len(ranked) > 1 and ranked[1][1] >= AMBIGUITY_RATIO * ranked[0][1]:
        return {**base, "status": "ambiguous", "template": None,
                "reason": (f"templates {ranked[0][0]} ({ranked[0][1]}) and {ranked[1][0]} "
                           f"({ranked[1][1]}) matched comparably")}
    return {**base, "status": "matched", "template": ranked[0][0],
            "reason": f"registered to template {ranked[0][0]} with {ranked[0][1]} inliers"}


def select_template(image_bgr: np.ndarray, regions: dict = None, regions_path: str = None,
                    reference_dir: str = None) -> dict:
    """
    Apply the selection policy. Returns a dict with:
        mode           explicit_regions | explicit_template | auto
        status         ok | blank | unknown | ambiguous
        document_status  one of extraction_status.DOCUMENT_STATUSES (provisional;
                         registration may still downgrade it to template_mismatch)
        template       template id or None
        regions_path   regions file to use (None for explicit regions without a path)
        reason         human-readable explanation
        page           assess_page_content() measurements
        classification classify_template() output (auto mode only)
    """
    page = assess_page_content(image_bgr)
    is_auto = (not regions) and (not regions_path or os.path.basename(str(regions_path)) == "auto")

    if regions:
        mode = "explicit_regions"
        template = template_for_regions_path(regions_path)
        reason = ("caller-supplied regions respected as given"
                  + (f" (regions file for template {template})" if template else ""))
    elif not is_auto:
        mode = "explicit_template"
        template = template_for_regions_path(regions_path)
        reason = f"caller-selected regions file {os.path.basename(str(regions_path))} respected"
    else:
        mode = "auto"
        template = None
        reason = None

    out = {"mode": mode, "template": template,
           "regions_path": None if is_auto else regions_path,
           "page": page, "classification": None}

    if page["blank"]:
        return {**out, "status": "blank", "document_status": xs.DOC_BLANK,
                "reason": "page is blank (no meaningful ink detected)"}

    if mode != "auto":
        return {**out, "status": "ok", "document_status": xs.DOC_PROCESSED, "reason": reason}

    cls = classify_template(image_bgr, reference_dir=reference_dir)
    out["classification"] = cls
    if cls["status"] == "matched":
        return {**out, "status": "ok", "document_status": xs.DOC_PROCESSED,
                "template": cls["template"],
                "regions_path": regions_path_for_template(cls["template"]),
                "reason": cls["reason"]}
    doc_status = xs.DOC_AMBIGUOUS_TEMPLATE if cls["status"] == "ambiguous" else xs.DOC_UNKNOWN_TEMPLATE
    return {**out, "status": cls["status"], "document_status": doc_status, "reason": cls["reason"]}
