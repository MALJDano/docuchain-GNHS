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

import cv2
import numpy as np

# Below this many RANSAC inliers the homography is not trustworthy.
# Chosen from the measurements above: 1126 worked, 149 did not.
MIN_INLIERS = 400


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
                       max_dim: int = 1600, n_features: int = 8000,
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


def align_to_reference(target: np.ndarray, reference: np.ndarray,
                        min_inliers: int = MIN_INLIERS):
    """
    Warp target into reference's frame so reference-calibrated regions apply.

    Returns (aligned_image, inlier_count, ok). When ok is False the ORIGINAL
    target is returned unchanged - a bad warp is worse than no warp, because
    it silently moves every field somewhere wrong. Callers should surface
    ok=False so the image can be calibrated manually instead.
    """
    H, inliers = compute_alignment(target, reference)
    if H is None or inliers < min_inliers:
        return target, inliers, False

    h, w = reference.shape[:2]
    aligned = cv2.warpPerspective(target, H, (w, h))
    return aligned, inliers, True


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
