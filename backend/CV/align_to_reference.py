#!/usr/bin/env python3
"""
Automatic Alignment to a Reference Image
==========================================
Solves the "same template, different photo framing" problem that made a
single regions_<year>.json land correctly on the one image it was
calibrated against and wrongly on every other photo of the same form.

HOW IT WORKS:
Instead of nudging region coordinates per image, this warps the TARGET
photo into the REFERENCE photo's coordinate frame using ORB feature
matching + a RANSAC homography. Once warped, the calibrated regions apply
unchanged - no per-image coordinate fiddling.

WHY THIS OVER document_boundary.py:
Boundary detection tries to find the page's 4 corners, which fails on
torn/curled edges and cluttered desks. Feature matching instead matches
the form's PRINTED CONTENT (labels, ruling lines, table borders), which
is identical across every photo of the same template - far more reliable
on these images.

HONEST LIMITS (measured on the 2015 sample set):
    IMG_0958 -> 1126 inliers -> aligned correctly (a previously BLANK
                crop became a correct "82")
    IMG_0959 ->  239 inliers -> marginal
    IMG_0960 ->  149 inliers -> alignment FAILED, crop still wrong
So this is not a universal fix. Low inlier counts mean an unreliable
warp, which is why align_to_reference() returns the inlier count and
callers should treat low values as "needs manual calibration" rather
than trusting the result. Images shot at steep angles, blurred, or
heavily shadowed produce few usable features.

Usage (standalone check before trusting it on a batch):
    python align_to_reference.py target.HEIC --reference ref.HEIC \\
        --regions regions_2015.json -o aligned_preview.png
"""

import os
import cv2
import numpy as np

# Below this many RANSAC inliers the homography is not trustworthy.
# Chosen from the measurements above: 1126 worked, 149 did not.
MIN_INLIERS = 80 if os.getenv("RENDER") else 400
MIN_SIFT_INLIERS = 150
_REF_FEAT_CACHE = {}


def _prep_gray(image: np.ndarray, max_dim: int = 1600):
    """Downscale to grayscale for fast feature detection; returns (gray, scale)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    h, w = gray.shape[:2]
    scale = max_dim / max(h, w)
    if scale < 1:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    else:
        scale = 1.0
    return gray, scale


def _match_descriptors_homography(
    kp_t, des_t, kp_r, des_r, s_tgt: float, s_ref: float,
    norm_type: int, ratio: float = 0.75, ransac_thresh: float = 5.0
):
    """Shared Lowe-ratio matcher + RANSAC homography estimator."""
    if des_t is None or des_r is None or len(kp_t) < 10 or len(kp_r) < 10:
        return None, 0

    if norm_type == cv2.NORM_L2 and len(des_t) >= 500 and len(des_r) >= 500:
        matcher = cv2.FlannBasedMatcher({"algorithm": 1, "trees": 5}, {"checks": 50})
        knn = matcher.knnMatch(np.float32(des_t), np.float32(des_r), k=2)
    else:
        matcher = cv2.BFMatcher(norm_type)
        knn = matcher.knnMatch(des_t, des_r, k=2)
    good = [pair[0] for pair in knn if len(pair) == 2 and pair[0].distance < ratio * pair[1].distance]
    if len(good) < 12:
        return None, 0

    src = np.float32([kp_t[m.queryIdx].pt for m in good]).reshape(-1, 1, 2) / s_tgt
    dst = np.float32([kp_r[m.trainIdx].pt for m in good]).reshape(-1, 1, 2) / s_ref

    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, ransac_thresh)
    if H is None:
        return None, 0
    return H, int(mask.sum()) if mask is not None else 0


def _get_ref_features(g_ref: np.ndarray, method_name: str, detector_factory, use_clahe: bool = False):
    """Caches reference keypoints/descriptors across repeated calls on the same reference."""
    fingerprint = round(float(np.mean(g_ref[::16, ::16])), 3) if g_ref.size else 0.0
    key = (g_ref.shape, fingerprint, method_name, use_clahe)
    if key not in _REF_FEAT_CACHE:
        img_in = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(g_ref) if use_clahe else g_ref
        det = detector_factory()
        _REF_FEAT_CACHE[key] = det.detectAndCompute(img_in, None)
    return _REF_FEAT_CACHE[key]


def _compute_alignment_with_method(
    target: np.ndarray,
    reference: np.ndarray,
    max_dim: int = None,
    n_features: int = None,
    ratio: float = 0.75,
    ransac_thresh: float = 5.0,
    seed: int = 42,
    use_fallback: bool = True,
):
    """
    Internal alignment helper returning `(H, inliers, method)` where `method` is
    `'orb'`, `'sift'`, or `'akaze'`.
    """
    if max_dim is None:
        max_dim = 800 if os.getenv("RENDER") else 1600
    if n_features is None:
        n_features = 1500 if os.getenv("RENDER") else 8000

    cv2.setRNGSeed(seed)

    g_tgt, s_tgt = _prep_gray(target, max_dim)
    g_ref, s_ref = _prep_gray(reference, max_dim)

    orb = cv2.ORB_create(nfeatures=n_features)
    kp_t, des_t = orb.detectAndCompute(g_tgt, None)
    kp_r, des_r = _get_ref_features(g_ref, f"orb_{n_features}", lambda: cv2.ORB_create(nfeatures=n_features))
    best_H, best_inliers = _match_descriptors_homography(
        kp_t, des_t, kp_r, des_r, s_tgt, s_ref,
        cv2.NORM_HAMMING, ratio=ratio, ransac_thresh=ransac_thresh,
    )
    best_method = "orb"

    if use_fallback and not os.getenv("RENDER") and best_inliers < MIN_INLIERS:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        c_tgt = clahe.apply(g_tgt)
        for method_name, detector_factory, norm_type in (
            ("sift", lambda: cv2.SIFT_create(nfeatures=15000), cv2.NORM_L2),
            ("akaze", lambda: cv2.AKAZE_create(), cv2.NORM_HAMMING),
        ):
            try:
                det = detector_factory()
                fk_t, fd_t = det.detectAndCompute(c_tgt, None)
                fk_r, fd_r = _get_ref_features(g_ref, method_name, detector_factory, use_clahe=True)
                f_H, f_inliers = _match_descriptors_homography(
                    fk_t, fd_t, fk_r, fd_r, s_tgt, s_ref,
                    norm_type, ratio=0.80, ransac_thresh=8.0,
                )
                if f_H is not None and f_inliers > best_inliers:
                    best_H, best_inliers, best_method = f_H, f_inliers, method_name
                if best_method != "orb" and best_inliers >= MIN_SIFT_INLIERS:
                    break
            except Exception:
                continue

    return best_H, best_inliers, best_method


def compute_alignment(target: np.ndarray, reference: np.ndarray,
                       max_dim: int = None, n_features: int = None,
                       ratio: float = 0.75, ransac_thresh: float = 5.0,
                       seed: int = 42, use_fallback: bool = True):
    """
    Compute the homography mapping target -> reference coordinates.
    Returns (H, inlier_count). H is None if alignment couldn't be computed.

    Tries fast ORB matching first. In local (non-Render) environments, falls back
    to CLAHE-enhanced SIFT/AKAZE when ORB yields fewer than MIN_INLIERS inliers
    on creased, shadowed, or low-contrast scans.
    """
    best_H, best_inliers, _ = _compute_alignment_with_method(
        target,
        reference,
        max_dim=max_dim,
        n_features=n_features,
        ratio=ratio,
        ransac_thresh=ransac_thresh,
        seed=seed,
        use_fallback=use_fallback,
    )
    return best_H, best_inliers


def homography_sanity(H, shape, max_rotation_deg: float = 20.0,
                       scale_range=(0.6, 1.7), max_shear: float = 0.35):
    """
    Decide whether an alignment is believable, not merely well-supported.

    Inlier count alone is not enough. IMG_0959 aligned with 587 inliers -
    comfortably past the threshold - and still produced a transform that
    rotated the page in the frame and squashed every field box into a
    corner. ORB matched plenty of points on a dense printed form; the
    homography fitted to them was simply wrong.

    Photographs of the same template differ by a modest perspective
    change: a few degrees of rotation, a little scale, slight keystone. A
    transform claiming a large rotation, an extreme zoom, heavy shear, or
    corners that fold into a non-convex quadrilateral is not describing
    that, whatever its inlier count.

    Note there is deliberately no folding of angles near 180 degrees. An
    earlier version did `rot = min(rot, abs(180 - rot))` on the theory
    that 179 degrees is a degree of flip - it is not, it is an upside-down
    page, and the fold let one through with every field placed 180 degrees
    out. Orientation is best_alignment's job.

    Returns (ok, reason).
    """
    if H is None:
        return False, "no homography"

    A = H[:2, :2]
    rot = abs(np.degrees(np.arctan2(A[1, 0], A[0, 0])))
    if rot > max_rotation_deg:
        return False, f"implies {rot:.0f}deg rotation"

    det = float(np.linalg.det(A))
    if det <= 0:
        return False, "mirrors the page"
    scale = float(np.sqrt(abs(det)))
    if not (scale_range[0] <= scale <= scale_range[1]):
        return False, f"implies {scale:.2f}x scale"

    c0, c1 = A[:, 0], A[:, 1]
    n0, n1 = np.linalg.norm(c0), np.linalg.norm(c1)
    if n0 < 1e-6 or n1 < 1e-6:
        return False, "degenerate"
    shear = abs(float(np.dot(c0, c1)) / (n0 * n1))
    if shear > max_shear:
        return False, f"shear {shear:.2f}"
    if not (0.6 <= (n0 / n1) <= 1.7):
        return False, f"anisotropic {n0 / n1:.2f}"

    h, w = shape[:2]
    corners = np.float32([[[0, 0]], [[w, 0]], [[w, h]], [[0, h]]])
    moved = cv2.perspectiveTransform(corners, H).reshape(-1, 2)
    area = 0.5 * abs(float(np.dot(moved[:, 0], np.roll(moved[:, 1], 1))
                            - np.dot(moved[:, 1], np.roll(moved[:, 0], 1))))
    if not (0.3 * w * h <= area <= 3.0 * w * h):
        return False, f"maps to {area / (w * h):.2f}x the page area"
    if not cv2.isContourConvex(moved.astype(np.int32)):
        return False, "corners fold over"

    return True, f"rot {rot:.1f}deg, scale {scale:.2f}"


def _best_alignment_with_method(target: np.ndarray, reference: np.ndarray,
                                min_inliers: int = MIN_INLIERS):
    """
    Align a photo to the reference across 90-degree orientations, returning
    `(image, H, inliers, why, quarter_turns, method)` or None.
    """
    tgt_portrait = target.shape[0] > target.shape[1]
    ref_portrait = reference.shape[0] > reference.shape[1]
    turns_order = (1, 3, 0, 2) if (tgt_portrait != ref_portrait) else (0, 2, 1, 3)

    best = None
    for k in turns_order:
        cand = target if k == 0 else np.ascontiguousarray(np.rot90(target, k))
        H, inliers, method = _compute_alignment_with_method(cand, reference, use_fallback=False)
        if H is None:
            continue
        sane, why = homography_sanity(H, cand.shape)
        if not sane:
            continue
        if best is None or inliers > best[2]:
            best = (cand, H, inliers, why, k, method)

    if (best is None or best[2] < min_inliers) and not os.getenv("RENDER"):
        sift_target = min(min_inliers, MIN_SIFT_INLIERS)
        for k in turns_order[:2]:
            cand = target if k == 0 else np.ascontiguousarray(np.rot90(target, k))
            H, inliers, method = _compute_alignment_with_method(cand, reference, use_fallback=True)
            if H is None:
                continue
            sane, why = homography_sanity(H, cand.shape)
            if not sane:
                continue
            if best is None or inliers > best[2]:
                best = (cand, H, inliers, why, k, method)
            if method != "orb" and inliers >= sift_target:
                break

    return best


def best_alignment(target: np.ndarray, reference: np.ndarray,
                   min_inliers: int = MIN_INLIERS):
    """
    Align a photo to the reference, trying all four 90-degree orientations.
    Returns (image, H, inliers, why, quarter_turns) or None.
    """
    res = _best_alignment_with_method(target, reference, min_inliers=min_inliers)
    return res[:5] if res is not None else None


def _run_alignment(target: np.ndarray, reference: np.ndarray,
                   min_inliers: int = MIN_INLIERS, return_mask: bool = False):
    """Shared orientation-aware alignment worker returning (img, inliers, ok, detail, valid, rot_deg)."""
    best = _best_alignment_with_method(target, reference, min_inliers=min_inliers)
    if best is None:
        _, inliers = compute_alignment(target, reference, use_fallback=False)
        return target, int(inliers or 0), False, "no plausible transform at any orientation", None, 0

    cand, H, inliers, why, turns, method = best
    rot_deg = int((turns * 90) % 360)
    eff_min = min_inliers if method == "orb" else min(min_inliers, MIN_SIFT_INLIERS)
    if inliers < eff_min:
        return target, int(inliers), False, f"{inliers} inliers < {eff_min} [{method}]", None, rot_deg

    h, w = reference.shape[:2]
    aligned = cv2.warpPerspective(cand, H, (w, h))
    valid = cv2.warpPerspective(
        np.full(cand.shape[:2], 255, np.uint8), H, (w, h)) if return_mask else None
    detail = f"{why} [{method}]" + (f", rotated {rot_deg}deg to match" if turns else "")

    covered = (float(np.count_nonzero(valid)) / valid.size) if valid is not None else 1.0
    if valid is not None and covered < 0.995:
        detail += f", {100 * (1 - covered):.0f}% of the frame has no image"
    return aligned, int(inliers), True, detail, valid, rot_deg


def estimate_alignment(target: np.ndarray, reference: np.ndarray,
                       min_inliers: int = None) -> dict:
    """
    Same search and SAME acceptance rule as align_to_reference() (via
    _run_alignment), but returns the geometry instead of a warped image
    (Phase 1C dual-resolution processing). Nothing is warped here.

        {"ok": bool, "inliers": int, "H": 3x3 target(rotated)->reference or None,
         "quarter_turns": k (np.rot90 turns applied to target before H),
         "detail": str}

    The transform from the UNROTATED target to the reference is
        H @ geometry.rot90_matrix(k, target_w, target_h).
    """
    if min_inliers is None:
        min_inliers = MIN_INLIERS
    best = _best_alignment_with_method(target, reference, min_inliers=min_inliers)
    if best is None:
        _H, inliers = compute_alignment(target, reference, use_fallback=False)
        return {"ok": False, "inliers": int(inliers or 0), "H": None, "quarter_turns": 0,
                "detail": "no plausible transform at any orientation"}
    _cand, H, inliers, why, turns, method = best
    eff_min = min_inliers if method == "orb" else min(min_inliers, MIN_SIFT_INLIERS)
    if inliers < eff_min:
        return {"ok": False, "inliers": int(inliers), "H": H, "quarter_turns": int(turns),
                "detail": f"{inliers} inliers < {eff_min} [{method}]"}
    detail = f"{why} [{method}]" + (f", rotated {turns * 90}deg to match" if turns else "")
    return {"ok": True, "inliers": int(inliers), "H": H, "quarter_turns": int(turns), "detail": detail}


def align_to_reference(target: np.ndarray, reference: np.ndarray,
                        min_inliers: int = MIN_INLIERS, return_detail: bool = False,
                        return_mask: bool = False):
    """
    Warp target into reference's frame so reference-calibrated regions apply.

    Returns (aligned_image, inlier_count, ok); return_detail adds a human
    readable `detail`, and return_mask adds `valid`, a uint8 mask that is
    255 wherever the aligned image actually has source pixels.

    That mask matters. Warping a photo into the reference's frame leaves
    BLACK wherever the photo had nothing to contribute - which happens
    whenever the page sits smaller in its frame than the reference does.
    A field box landing in that black region crops pure black, and a
    black crop entering a dataset looks like any other row. Callers that
    cut regions out of the aligned image must check coverage against this
    mask rather than assuming every pixel is real.

    When ok is False the ORIGINAL target is returned unchanged - a bad warp
    is worse than no warp, because it silently moves every field somewhere
    wrong. Callers must surface ok=False and NOT crop from the result: an
    unaligned page yields crops of blank paper and table gridlines, which
    look like a recognition failure rather than the alignment failure they
    actually are.
    """
    aligned, inliers, ok, detail, valid, _ = _run_alignment(
        target, reference, min_inliers=min_inliers, return_mask=return_mask
    )
    out = (aligned, inliers, ok)
    if return_detail:
        out = out + (detail,)
    if return_mask:
        out = out + (valid,)
    return out


def align_to_reference_auto_orient(target: np.ndarray, reference: np.ndarray,
                                   min_inliers: int = MIN_INLIERS,
                                   return_detail: bool = False,
                                   return_mask: bool = False):
    """
    Orientation-aware alignment wrapper returning `(aligned_image, inliers, ok, rotation_deg)`
    plus optional `detail` and `valid` mask.
    """
    aligned, inliers, ok, detail, valid, rot_deg = _run_alignment(
        target, reference, min_inliers=min_inliers, return_mask=return_mask
    )
    out = (aligned, inliers, ok, rot_deg)
    if return_detail:
        out = out + (detail,)
    if return_mask:
        out = out + (valid,)
    return out


if __name__ == "__main__":
    import argparse
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from form137_ocr import load_image_as_cv2, orient_image, load_regions
    from roi_preview import draw_regions

    parser = argparse.ArgumentParser(
        description="Align one image to a reference and preview region placement."
    )
    parser.add_argument("target", help="Image to align")
    parser.add_argument("--reference", required=True,
                         help="Reference image the regions file was calibrated against")
    parser.add_argument("--regions", required=True, help="Regions JSON to preview")
    parser.add_argument("-o", "--output", default="aligned_preview.png")
    parser.add_argument("--min-inliers", type=int, default=MIN_INLIERS)
    args = parser.parse_args()

    ref = orient_image(load_image_as_cv2(args.reference), regions_path=args.regions)
    tgt = orient_image(load_image_as_cv2(args.target), regions_path=args.regions)

    aligned, inliers, ok = align_to_reference(tgt, ref, min_inliers=args.min_inliers)
    print(f"Inliers: {inliers}  (threshold {args.min_inliers})")
    print("Alignment:", "OK" if ok else "FAILED - image returned unchanged, "
                                        "calibrate this one manually instead")

    preview = draw_regions(aligned, load_regions(args.regions))
    cv2.imwrite(args.output, preview)
    print(f"Preview saved -> {args.output}")
