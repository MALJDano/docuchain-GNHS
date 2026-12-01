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


def compute_alignment(target: np.ndarray, reference: np.ndarray,
                       max_dim: int = None, n_features: int = None,
                       ratio: float = 0.75, ransac_thresh: float = 5.0,
                       seed: int = 42):
    """
    Compute the homography mapping target -> reference coordinates.
    Returns (H, inlier_count). H is None if alignment couldn't be computed.

    The RNG is seeded because findHomography's RANSAC samples randomly:
    without a fixed seed, the same image pair yields slightly different
    homographies (and inlier counts) on every run, which shifts crops
    between otherwise identical runs and makes results irreproducible.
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
    kp_r, des_r = orb.detectAndCompute(g_ref, None)
    if des_t is None or des_r is None or len(kp_t) < 10 or len(kp_r) < 10:
        return None, 0

    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    knn = matcher.knnMatch(des_t, des_r, k=2)
    good = [m for m, n in knn if m.distance < ratio * n.distance]
    if len(good) < 12:
        return None, 0

    # Scale keypoints back up to full-resolution coordinates
    src = np.float32([kp_t[m.queryIdx].pt for m in good]).reshape(-1, 1, 2) / s_tgt
    dst = np.float32([kp_r[m.trainIdx].pt for m in good]).reshape(-1, 1, 2) / s_ref

    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, ransac_thresh)
    if H is None:
        return None, 0
    return H, int(mask.sum()) if mask is not None else 0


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


def best_alignment(target: np.ndarray, reference: np.ndarray):
    """
    Align a photo to the reference, trying all four 90-degree orientations.

    A page photographed in landscape when the reference is portrait does
    align - ORB finds the features perfectly well - but the homography it
    produces encodes a 90-degree rotation, which homography_sanity
    rejects as implausible, so the photo is thrown away. That is the right
    call for a transform that is genuinely wrong and the wrong call for a
    page that is merely sideways.

    Rotating the image and re-aligning recovers it properly: the page ends
    up upright in its own frame, the homography is a small correction, and
    the regions land where they should. Source photos are scarce enough
    that discarding one over its orientation is a waste - and a sideways
    crop is not obviously broken in a dataset listing, it just quietly
    reads as nonsense.

    Returns (image, H, inliers, why, quarter_turns) or None. The image is
    the rotated-upright version; it is NOT warped.
    """
    best = None
    for k in (0, 1, 2, 3):
        cand = target if k == 0 else np.ascontiguousarray(np.rot90(target, k))
        H, inliers = compute_alignment(cand, reference)
        if H is None:
            continue
        sane, why = homography_sanity(H, cand.shape)
        if not sane:
            continue
        if best is None or inliers > best[2]:
            best = (cand, H, inliers, why, k)
    return best


def estimate_alignment(target: np.ndarray, reference: np.ndarray,
                       min_inliers: int = None) -> dict:
    """
    Same algorithm and SAME acceptance rule as align_to_reference(), but
    returns the geometry instead of a warped image (Phase 1C dual-resolution
    processing). Nothing is warped here.

        {"ok": bool, "inliers": int, "H": 3x3 target(rotated)->reference or None,
         "quarter_turns": k (np.rot90 turns applied to target before H),
         "detail": str}

    The transform from the UNROTATED target to the reference is
        H @ geometry.rot90_matrix(k, target_w, target_h).
    """
    if min_inliers is None:
        min_inliers = MIN_INLIERS
    best = best_alignment(target, reference)
    if best is None:
        _H, inliers = compute_alignment(target, reference)
        return {"ok": False, "inliers": int(inliers or 0), "H": None, "quarter_turns": 0,
                "detail": "no plausible transform at any orientation"}
    _cand, H, inliers, why, turns = best
    if inliers < min_inliers:
        return {"ok": False, "inliers": int(inliers), "H": H, "quarter_turns": int(turns),
                "detail": f"{inliers} inliers < {min_inliers}"}
    detail = why + (f", rotated {turns * 90}deg to match" if turns else "")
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
    def pack(img, inliers, ok, detail, valid):
        out = (img, inliers, ok)
        if return_detail:
            out = out + (detail,)
        if return_mask:
            out = out + (valid,)
        return out

    best = best_alignment(target, reference)
    if best is None:
        H, inliers = compute_alignment(target, reference)
        return pack(target, inliers if inliers else 0, False,
                    "no plausible transform at any orientation", None)

    cand, H, inliers, why, turns = best
    if inliers < min_inliers:
        return pack(target, inliers, False,
                    f"{inliers} inliers < {min_inliers}", None)

    h, w = reference.shape[:2]
    aligned = cv2.warpPerspective(cand, H, (w, h))
    valid = cv2.warpPerspective(
        np.full(cand.shape[:2], 255, np.uint8), H, (w, h)) if return_mask else None
    detail = why + (f", rotated {turns * 90}deg to match" if turns else "")

    covered = (float(np.count_nonzero(valid)) / valid.size) if valid is not None else 1.0
    if valid is not None and covered < 0.995:
        detail += f", {100 * (1 - covered):.0f}% of the frame has no image"
    return pack(aligned, inliers, True, detail, valid)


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
