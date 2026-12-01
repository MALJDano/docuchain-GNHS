#!/usr/bin/env python3
"""
Phase 7 — Grade Table Extraction
==================================
Extracts per-subject grades from a Form 137 grade table into
    [{"name": "FILIPINO", "grade": "76"}, ...]

APPROACH:
The tables are ruled, so structure comes from the ruling lines rather than
from guessing row heights:

    table crop
      -> isolate horizontal / vertical lines with directional morphology
      -> estimate skew from the horizontal lines, rotate to correct it
      -> re-detect lines, derive row and column boundaries
      -> crop each cell, OCR the subject and grade columns
      -> pair them

WHY DESKEW MATTERS HERE:
These are handheld photos, so a table is typically rotated a degree or
two. Over the width of a table that is enough to shift a row by half its
height - in the 2010 sample the subject names sit visibly lower-left than
their own grades. Slicing into horizontal bands without correcting that
pairs 'FILIPINO' with the grade from the row above, which is worse than
extracting nothing: the output looks structurally valid and is wrong.

SCOPE:
Written against the 2010 template, whose subject names and grades are both
PRINTED - so this uses Tesseract throughout and sidesteps the handwriting
problems seen elsewhere. Other templates have handwritten grades and will
need the HWR path; do not assume these coordinates or column indices
transfer.
"""

import cv2
import numpy as np


def _gray(img):
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img.copy()


def _binary(gray):
    """Invert to white-on-black so morphology treats ink as foreground."""
    return cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV,
        blockSize=25, C=10,
    )


def detect_lines(binary, min_ratio=0.10):
    """
    Isolate horizontal and vertical ruling lines with directional
    morphology: erode with a long thin kernel so only structures of at
    least that length survive, then dilate to restore them.

    min_ratio is the fraction of the crop's width/height a line must span.
    Too high and short internal dividers are lost; too low and rows of
    text merge into false lines.
    """
    h, w = binary.shape[:2]

    h_size = max(10, int(w * min_ratio))
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_size, 1))
    horizontal = cv2.erode(binary, h_kernel)
    horizontal = cv2.dilate(horizontal, h_kernel)

    v_size = max(10, int(h * min_ratio))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_size))
    vertical = cv2.erode(binary, v_kernel)
    vertical = cv2.dilate(vertical, v_kernel)

    return horizontal, vertical


def estimate_skew(horizontal, max_angle=8.0):
    """
    Angle of the table's horizontal rules, via HoughLinesP.

    Returns the median angle in degrees, or 0.0 if no usable lines are
    found. Median rather than mean so one spurious diagonal (these forms
    contain hand-drawn strike-through lines) cannot drag the estimate.
    Angles beyond max_angle are discarded as not-a-ruling-line.
    """
    # minLineLength must stay well below the full table width: page
    # curvature breaks the rules into segments, and requiring a third of
    # the width found zero lines on a real crop (skew silently reported as
    # 0.00 while the table was visibly rotated ~1.8 deg).
    lines = cv2.HoughLinesP(horizontal, 1, np.pi / 180, threshold=80,
                             minLineLength=max(30, horizontal.shape[1] // 8),
                             maxLineGap=20)
    if lines is None:
        return 0.0

    lines = np.reshape(lines, (-1, 4))
    angles = []
    for x1, y1, x2, y2 in lines:
        if x2 == x1:
            continue
        angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(angle) <= max_angle:
            angles.append(angle)

    return float(np.median(angles)) if angles else 0.0


def rotate(img, angle):
    if abs(angle) < 0.1:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w // 2, h // 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC,
                           borderMode=cv2.BORDER_REPLICATE)


def _boundaries(mask, axis, min_gap):
    """
    Collapse a line mask onto one axis and return the centre of each band
    of ink - these are the row or column boundaries.

    Lines are several pixels thick and can be broken, so adjacent hits are
    grouped and merged when closer together than min_gap.
    """
    projection = mask.sum(axis=axis)
    threshold = projection.max() * 0.3 if projection.max() else 0
    if threshold == 0:
        return []

    hits = np.where(projection > threshold)[0]
    if len(hits) == 0:
        return []

    groups, current = [], [hits[0]]
    for value in hits[1:]:
        if value - current[-1] <= 3:
            current.append(value)
        else:
            groups.append(current)
            current = [value]
    groups.append(current)

    centres = [int(np.mean(g)) for g in groups]

    merged = [centres[0]]
    for c in centres[1:]:
        if c - merged[-1] >= min_gap:
            merged.append(c)
    return merged


def find_grid(crop, min_row_height=28, min_col_width=40, deskew=True):
    """
    Return (rows, cols, corrected_image) for a table crop.

    rows/cols are pixel boundaries in the corrected image, so a cell is
    the box between consecutive boundaries.
    """
    gray = _gray(crop)
    binary = _binary(gray)
    horizontal, _ = detect_lines(binary)

    angle = estimate_skew(horizontal) if deskew else 0.0
    if abs(angle) >= 0.1:
        gray = rotate(gray, angle)
        binary = _binary(gray)

    horizontal, vertical = detect_lines(binary)
    rows = _boundaries(horizontal, axis=1, min_gap=min_row_height)
    cols = _boundaries(vertical, axis=0, min_gap=min_col_width)
    return rows, cols, gray, angle


def extract_cells(gray, rows, cols, pad=3):
    """
    Crop every cell defined by the grid.
    Returns {(row_index, col_index): image}, with a small inset so the
    ruling lines themselves are not fed to OCR as characters.
    """
    cells = {}
    for r in range(len(rows) - 1):
        for c in range(len(cols) - 1):
            y1, y2 = rows[r] + pad, rows[r + 1] - pad
            x1, x2 = cols[c] + pad, cols[c + 1] - pad
            if y2 - y1 < 6 or x2 - x1 < 6:
                continue
            cells[(r, c)] = gray[y1:y2, x1:x2]
    return cells



# ---------------------------------------------------------------------------
# DepEd Curriculum Subject Gazetteer
# ---------------------------------------------------------------------------
DEPED_SUBJECT_GAZETTEER = [
    "FILIPINO",
    "ENGLISH",
    "MATHEMATICS",
    "SCIENCE",
    "ARALING PANLIPUNAN",
    "EDUKASYON SA PAGPAPAKATAO",
    "TECHNOLOGY AND LIVELIHOOD EDUCATION",
    "T.L.E.",
    "MAPEH",
    "MUSIC",
    "ARTS",
    "PHYSICAL EDUCATION",
    "HEALTH",
    "VALUES EDUCATION",
    "PEHM",
    "CITIZENSHIP TRAINING",
    "CAT",
]


def clean_subject_name(raw: str) -> str:
    """
    Cleans OCR output for a subject cell:
    Strips leading bullets (*, -, ., etc.), trims edge noise,
    and applies conservative fuzzy matching against DepEd subject gazetteer.
    """
    import re
    if not raw:
        return ""
    name = re.sub(r"^[\*•\-\.\s_~|]+", "", raw.strip())
    name = re.sub(r"[\*•\-\.\s_~|]+$", "", name).strip()
    if len(name) < 2:
        return ""

    up = name.upper()
    try:
        from validators import _levenshtein_distance
    except ImportError:
        def _levenshtein_distance(s1, s2):
            if len(s1) < len(s2):
                return _levenshtein_distance(s2, s1)
            if len(s2) == 0:
                return len(s1)
            prev = range(len(s2) + 1)
            for i, c1 in enumerate(s1):
                curr = [i + 1]
                for j, c2 in enumerate(s2):
                    curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (c1 != c2)))
                prev = curr
            return prev[-1]

    # Check for small typo against standard curriculum subjects
    for standard in DEPED_SUBJECT_GAZETTEER:
        if up == standard:
            return standard
        if len(standard) >= 5 and abs(len(up) - len(standard)) <= 2:
            if _levenshtein_distance(up, standard) <= (1 if len(standard) < 7 else 2):
                suffix_match = re.search(r"\b(I|II|III|IV|1|2|3|4)\b$", up)
                if suffix_match and not standard.endswith(suffix_match.group(1)):
                    return f"{standard} {suffix_match.group(1)}"
                return standard

    return name

def strip_subject_noise(raw: str) -> str:
    """
    The subject exactly as read, minus leading/trailing bullet and rule
    noise. No gazetteer substitution: the source wording is preserved, and
    unfamiliar subjects are kept (there is no fixed subject list).
    """
    import re
    if not raw:
        return ""
    name = re.sub(r"^[\*•\-\.\s_~|]+", "", raw.strip())
    return re.sub(r"[\*•\-\.\s_~|]+$", "", name).strip()


def _subject_reading(raw_name):
    """(name as read, gazetteer suggestion or None). The suggestion is review help only."""
    name = strip_subject_noise(raw_name)
    suggestion = clean_subject_name(raw_name) if name else ""
    if suggestion and suggestion.upper() != name.upper():
        return name, suggestion
    return name, None


def _keep_subject_row(name):
    # at least 2 characters with a letter: keeps short subjects such as "PE"
    return len(name) >= 2 and any(ch.isalpha() for ch in name)


def extract_subjects_open_grid(crop, recognize, col_ranges=None, min_row_height=20,
                               recognize_grade=None):
    """
    Open-grid table extraction for semi-ruled and open-column Form 137 grade tables
    (e.g. 2008 Secondary Permanent Record and 1983 historical forms) where vertical
    ruling lines are absent.

    Uses vertical density gutters to segment columns and horizontal projection
    peaks to segment subject rows.
    """
    import re
    gray = _gray(crop)
    h, w = gray.shape[:2]

    # 1. Binarize
    binary = _binary(gray)

    # 2. Deskew based on horizontal lines if present
    horizontal, _ = detect_lines(binary, min_ratio=0.08)
    angle = estimate_skew(horizontal)
    if abs(angle) >= 0.1:
        gray = rotate(gray, angle)
        binary = rotate(binary, angle)
        h, w = gray.shape[:2]
    # Cells are cut from the colour crop when there is one, so colour
    # (e.g. red entries) reaches recognition; structure comes from `gray`.
    source = rotate(crop, angle) if crop.ndim == 3 else gray
    recognize_grade = recognize_grade or recognize

    # 3. Derive column boundaries
    if col_ranges and len(col_ranges) >= 2:
        subj_x1 = int(w * col_ranges[0][0])
        subj_x2 = int(w * col_ranges[0][1])
        grade_x1 = int(w * col_ranges[1][0])
        grade_x2 = int(w * col_ranges[1][1])
    else:
        # Default whitespace gutters: Subject: 0.00-0.42, Final Rating: 0.42-0.75
        subj_x1, subj_x2 = 0, int(w * 0.42)
        grade_x1, grade_x2 = int(w * 0.42), int(w * 0.75)

    # 4. Derive row boundaries from horizontal density profile (ignoring header top 16%)
    header_offset = int(h * 0.16)
    body_binary = binary[header_offset:int(h * 0.96), :grade_x2]
    h_proj = body_binary.sum(axis=1)

    min_dist = max(18, min_row_height)
    peaks = []
    for y in range(min_dist, len(h_proj) - min_dist):
        val = h_proj[y]
        if val > 1500 and val == max(h_proj[max(0, y - min_dist // 2) : min(len(h_proj), y + min_dist // 2 + 1)]):
            if not peaks or (y - peaks[-1]) >= min_dist:
                peaks.append(y)

    subjects = []
    for peak_y in peaks:
        center_y = header_offset + peak_y
        row_y1 = max(0, center_y - min_dist // 2)
        row_y2 = min(h, center_y + min_dist // 2)

        subj_cell = source[row_y1:row_y2, subj_x1:subj_x2]
        grade_cell = source[row_y1:row_y2, grade_x1:grade_x2]

        subj_res = recognize(subj_cell)
        raw_name = (subj_res.get("value") or "").strip()
        name, suggestion = _subject_reading(raw_name)

        if not _keep_subject_row(name):
            continue

        grade_res = recognize_grade(grade_cell)
        grade_str = (grade_res.get("value") or "").strip()
        try:
            from validators import validate_grade
            val_res = validate_grade(grade_str)
            grade_val = val_res.get("value")
        except Exception:
            digits = "".join(ch for ch in grade_str if ch.isdigit() or ch == ".")
            grade_val = digits or None

        subjects.append(_row(name, grade_val, subj_res, grade_res, suggestion))

    return {
        "subjects": subjects,
        "rows": len(peaks),
        "cols": 2,
        "skew": angle,
        "error": None if subjects else "no subject rows extracted in open-grid mode",
        "method": "open_grid_projection",
    }


def _row(name, grade, subj_res, grade_res, subject_suggestion=None):
    """
    One table row; per-cell evidence is attached when the recognizer supplies
    it. `name` is the subject as read; a gazetteer match is only offered as
    `subject_suggestion` for the reviewer and never replaces it.
    """
    row = {"name": name, "grade": grade}
    if subject_suggestion:
        row["subject_suggestion"] = subject_suggestion
        row["needs_review"] = True
    evidence = {k: r.get("evidence") for k, r in (("subject", subj_res), ("grade", grade_res))
                if isinstance(r, dict) and r.get("evidence") is not None}
    if evidence:
        row["evidence"] = evidence
    return row


def extract_subjects(crop, subject_col, grade_col, recognize,
                      min_row_height=28, debug_dir=None, col_ranges=None,
                      recognize_grade=None):
    """
    Extract [{"name", "grade"}] by OCRing two columns of the detected grid.

    subject_col / grade_col are column indices into the detected grid, not
    pixel positions - they depend on how many vertical rules the template
    has, so they must be determined per template by inspecting the grid
    (use --debug to dump the detected cells).

    recognize(image) -> {"value": str, "confidence": float|None[, "evidence": dict]}
    recognize_grade: optional separate recognizer for grade cells (e.g. a
        handwriting route); defaults to `recognize`. Cells are colour when
        `crop` is colour.

    Rows where the subject cell is empty are skipped. A row with a subject
    but no readable grade is kept with grade None rather than dropped, so
    the caller can see the subject exists but its mark needs review.
    """
    rows, cols, gray, angle = find_grid(crop, min_row_height=min_row_height)

    if len(rows) < 2 or len(cols) < 2 or col_ranges is not None:
        open_res = extract_subjects_open_grid(crop, recognize, col_ranges=col_ranges,
                                              min_row_height=min_row_height,
                                              recognize_grade=recognize_grade)
        if open_res.get("subjects") or len(cols) < 2 or len(rows) < 2:
            return open_res

    if subject_col >= len(cols) - 1 or grade_col >= len(cols) - 1:
        return {"subjects": [], "rows": len(rows), "cols": len(cols),
                "skew": angle,
                "error": f"column index out of range (grid has "
                         f"{len(cols) - 1} columns)"}

    recognize_grade = recognize_grade or recognize
    source = rotate(crop, angle) if crop.ndim == 3 else gray
    cells = extract_cells(source, rows, cols)

    if debug_dir:
        import os
        os.makedirs(debug_dir, exist_ok=True)
        for (r, c), img in cells.items():
            cv2.imwrite(os.path.join(debug_dir, f"cell_r{r:02d}_c{c:02d}.png"), img)

    subjects = []
    for r in range(len(rows) - 1):
        subject_cell = cells.get((r, subject_col))
        if subject_cell is None:
            continue
        subj_res = recognize(subject_cell)
        raw_name = (subj_res.get("value") or "").strip()
        name, suggestion = _subject_reading(raw_name)
        if not _keep_subject_row(name):
            continue

        grade_cell = cells.get((r, grade_col))
        grade_res = recognize_grade(grade_cell) if grade_cell is not None else {}
        grade = (grade_res.get("value") or "").strip()
        try:
            from validators import validate_grade
            val_res = validate_grade(grade)
            grade_val = val_res.get("value")
        except Exception:
            digits = "".join(ch for ch in grade if ch.isdigit() or ch == ".")
            grade_val = digits or None

        subjects.append(_row(name, grade_val, subj_res, grade_res, suggestion))

    return {"subjects": subjects, "rows": len(rows), "cols": len(cols),
            "skew": angle, "error": None}


if __name__ == "__main__":
    import argparse
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

    parser = argparse.ArgumentParser(
        description="Detect a grade table's grid and extract subject/grade pairs."
    )
    parser.add_argument("crop", help="Image of the table region")
    parser.add_argument("--subject-col", type=int, default=1)
    parser.add_argument("--grade-col", type=int, default=6)
    parser.add_argument("--psm", type=int, default=7)
    parser.add_argument("--debug-dir", default=None,
                         help="Dump every detected cell here, to work out "
                              "the right column indices for a template")
    parser.add_argument("--grid-only", action="store_true",
                         help="Only report the detected grid, skip OCR")
    args = parser.parse_args()

    img = cv2.imread(args.crop)
    if img is None:
        print(f"Could not read {args.crop}")
        sys.exit(1)

    rows, cols, gray, angle = find_grid(img)
    print(f"skew corrected: {angle:.2f} deg")
    print(f"detected {len(rows)} row boundaries -> {max(0, len(rows) - 1)} rows")
    print(f"detected {len(cols)} column boundaries -> {max(0, len(cols) - 1)} columns")

    overlay = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for y in rows:
        cv2.line(overlay, (0, y), (overlay.shape[1], y), (0, 0, 255), 2)
    for x in cols:
        cv2.line(overlay, (x, 0), (x, overlay.shape[0]), (0, 200, 0), 2)
    out = os.path.splitext(args.crop)[0] + "_grid.png"
    cv2.imwrite(out, overlay)
    print(f"grid overlay -> {out}")

    if args.grid_only:
        sys.exit(0)

    from form137_ocr import run_ocr, preprocess_printed

    def recognize(cell):
        # Cells are small and low-contrast; passing them to Tesseract raw
        # produced garbage, while the standard printed-field preprocessing
        # recovered readable text.
        return run_ocr(preprocess_printed(cell), psm=args.psm)

    result = extract_subjects(img, args.subject_col, args.grade_col,
                               recognize, debug_dir=args.debug_dir)
    if result["error"]:
        print(f"ERROR: {result['error']}")
    else:
        print(f"\n{'subject':34} grade")
        print("-" * 44)
        for s in result["subjects"]:
            print(f"{s['name'][:33]:34} {s['grade']}")
