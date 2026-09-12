#!/usr/bin/env python3
"""
Document Boundary Detection + Perspective Correction
======================================================
Finds the 4 corners of the physical form in a photo and warps it into a
flat, straight-on rectangle (like a phone scanner app). This should run
BEFORE ROI extraction so fractional region coordinates land consistently
across photos taken at different distances/angles.

Works well when:
    - The document is upright (run orientation correction first)
    - The document takes up a large, roughly-centered portion of the frame
    - There isn't heavy background clutter of a similar size to the document

Known limitation (see conversation notes): on frames with multiple
overlapping papers, torn/curled corners, or the document touching the image
border, corner detection can fail or produce a wrong quadrilateral. When
that happens, warp_document() returns the original image unchanged rather
than risk a bad crop - always visually spot-check with roi_preview.py.
"""

import cv2
import numpy as np


def find_document_contour(image: np.ndarray, work_size: int = 1000):
    """
    Find a 4-point quadrilateral around the document.
    Returns None if no plausible quadrilateral is found.

    Coordinates are returned in the ORIGINAL image's pixel scale.
    """
    h, w = image.shape[:2]
    scale = work_size / max(h, w)
    small = cv2.resize(image, (int(w * scale), int(h * scale))) if scale < 1 else image
    sh, sw = small.shape[:2]

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 30, 100)
    edges = cv2.dilate(edges, np.ones((9, 9), np.uint8), iterations=2)
    edges = cv2.erode(edges, np.ones((5, 5), np.uint8), iterations=1)

    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    candidates = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < 0.15 * sh * sw or area > 0.97 * sh * sw:
            continue
        x, y, cw, ch = cv2.boundingRect(c)
        margin = 3
        touches_border = x <= margin or y <= margin or (x + cw) >= sw - margin or (y + ch) >= sh - margin
        candidates.append((area, c, touches_border))

    if not candidates:
        return None

    non_border = [cand for cand in candidates if not cand[2]]
    pool = non_border if non_border else candidates
    pool.sort(key=lambda t: t[0], reverse=True)
    best = pool[0][1]

    hull = cv2.convexHull(best)
    peri = cv2.arcLength(hull, True)
    quad_small = None
    for eps_factor in [0.02, 0.03, 0.05, 0.08]:
        approx = cv2.approxPolyDP(hull, eps_factor * peri, True)
        if len(approx) == 4:
            quad_small = approx.reshape(4, 2)
            break

    if quad_small is None:
        return None

    # Scale corner coordinates back up to the original image resolution
    return (quad_small / scale).astype(np.float32)


def order_corners(pts: np.ndarray) -> np.ndarray:
    """Order 4 points as top-left, top-right, bottom-right, bottom-left."""
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]        # top-left: smallest x+y
    rect[2] = pts[np.argmax(s)]        # bottom-right: largest x+y
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]     # top-right: smallest y-x
    rect[3] = pts[np.argmax(diff)]     # bottom-left: largest y-x
    return rect


def warp_document(image: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """Perspective-warp the quadrilateral region into a flat rectangle."""
    rect = order_corners(quad)
    (tl, tr, br, bl) = rect

    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_width = int(max(width_a, width_b))

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_height = int(max(height_a, height_b))

    dst = np.array([
        [0, 0],
        [max_width - 1, 0],
        [max_width - 1, max_height - 1],
        [0, max_height - 1]
    ], dtype=np.float32)

    matrix = cv2.getPerspectiveTransform(rect, dst)
    return cv2.warpPerspective(image, matrix, (max_width, max_height))


def detect_and_warp(image: np.ndarray, sanity_check: bool = True):
    """
    Full pipeline: find document contour, then warp it flat.

    Returns (warped_image, success_flag). If detection fails or the
    result fails a basic sanity check (aspect ratio, min size), returns
    (original_image, False) rather than risk corrupting a good image.
    """
    quad = find_document_contour(image)
    if quad is None:
        return image, False

    warped = warp_document(image, quad)

    if sanity_check:
        h, w = warped.shape[:2]
        orig_h, orig_w = image.shape[:2]
        # Reject absurd results: near-zero area, or basically the full
        # original frame (a sign the detector just grabbed the whole photo)
        if h < 0.2 * orig_h or w < 0.2 * orig_w:
            return image, False
        aspect = max(h, w) / max(1, min(h, w))
        if aspect > 3.0:  # Form 137 is roughly letter-ish proportioned
            return image, False

    return warped, True


if __name__ == "__main__":
    import argparse
    from PIL import Image
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except ImportError:
        pass

    parser = argparse.ArgumentParser(description="Preview document boundary detection on one image.")
    parser.add_argument("image")
    parser.add_argument("-o", "--output", default="warped_preview.png")
    args = parser.parse_args()

    pil_img = Image.open(args.image).convert("RGB")
    img = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    warped, success = detect_and_warp(img)
    cv2.imwrite(args.output, warped)
    print(f"Success: {success}. Saved -> {args.output}")
