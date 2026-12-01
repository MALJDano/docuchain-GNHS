"""
Coordinate transformations for dual-resolution processing (Phase 1C).

Conventions
-----------
* Points are (x, y) in PIXEL-CENTRE coordinates, the convention used by
  OpenCV's warpPerspective/resize: pixel (i, j) has its centre at x=i, y=j.
* All transforms are 3x3 float64 homogeneous matrices mapping points of one
  coordinate system to another. They compose by matrix multiplication:
  (B @ A) applies A first.
* Frames used by the pipeline:
      original      - the decoded upload, full resolution (never modified)
      detection     - reduced-resolution copy used for geometry only
      oriented      - detection after deterministic 90-degree rotations
      frame         - the template frame (registered reference image at its
                      detection resolution) or, when no registration exists,
                      the oriented detection image
  Field boxes from regions_*.json are defined in the frame; recognition crops
  are cut from the ORIGINAL by mapping the box back through the inverse
  transform (rectify_region), so no full-resolution warped page is allocated.
"""

import cv2
import numpy as np


class InvalidRegion(ValueError):
    """A region definition that cannot be mapped to a box."""


def scale_matrix(s: float) -> np.ndarray:
    """Resize by factor s with centre alignment (cv2.resize): x' = (x + 0.5) * s - 0.5."""
    s = float(s)
    return np.array([[s, 0.0, 0.5 * s - 0.5],
                     [0.0, s, 0.5 * s - 0.5],
                     [0.0, 0.0, 1.0]])


def anisotropic_scale_matrix(sx: float, sy: float) -> np.ndarray:
    return np.array([[sx, 0.0, 0.5 * sx - 0.5],
                     [0.0, sy, 0.5 * sy - 0.5],
                     [0.0, 0.0, 1.0]])


def cv2_rotate_matrix(rotate_code: int, w: int, h: int) -> np.ndarray:
    """Matrix for cv2.rotate(img, rotate_code) on an image of width w, height h."""
    if rotate_code == cv2.ROTATE_90_CLOCKWISE:
        return np.array([[0.0, -1.0, h - 1.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    if rotate_code == cv2.ROTATE_180:
        return np.array([[-1.0, 0.0, w - 1.0], [0.0, -1.0, h - 1.0], [0.0, 0.0, 1.0]])
    if rotate_code == cv2.ROTATE_90_COUNTERCLOCKWISE:
        return np.array([[0.0, 1.0, 0.0], [-1.0, 0.0, w - 1.0], [0.0, 0.0, 1.0]])
    raise ValueError(f"unsupported rotate code {rotate_code}")


def rot90_matrix(k: int, w: int, h: int) -> np.ndarray:
    """Matrix for np.rot90(img, k) (counter-clockwise quarter turns) on a w x h image."""
    M = np.eye(3)
    cw, ch = w, h
    for _ in range(k % 4):
        M = cv2_rotate_matrix(cv2.ROTATE_90_COUNTERCLOCKWISE, cw, ch) @ M
        cw, ch = ch, cw
    return M


def apply(H: np.ndarray, pts) -> np.ndarray:
    """Map an (N, 2) array of points through H."""
    p = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    q = np.hstack([p, np.ones((len(p), 1))]) @ np.asarray(H, dtype=np.float64).T
    return q[:, :2] / q[:, 2:3]


def region_box(region: dict, frame_w: int, frame_h: int):
    """
    The region's box in frame pixel coordinates as floats (x1, y1, x2, y2),
    matching extract_region(): fractional boxes are multiplied by the frame
    size and the crop covers pixels x1 .. x2-1.

    Raises InvalidRegion for malformed or out-of-range definitions instead of
    silently clamping them into some other part of the page.
    """
    coords = region.get("coordinates") if isinstance(region, dict) else None
    if not isinstance(coords, (list, tuple)) or len(coords) != 4:
        raise InvalidRegion("region 'coordinates' must be [x1, y1, x2, y2]")
    try:
        x1, y1, x2, y2 = (float(c) for c in coords)
    except (TypeError, ValueError):
        raise InvalidRegion("region coordinates must be numbers")
    if not all(np.isfinite([x1, y1, x2, y2])):
        raise InvalidRegion("region coordinates must be finite")
    if region.get("unit") == "fraction":
        eps = 1e-6
        if min(x1, y1, x2, y2) < -eps or max(x1, y1, x2, y2) > 1 + eps:
            raise InvalidRegion("fractional region coordinates must lie within [0, 1]")
        x1, x2 = x1 * frame_w, x2 * frame_w
        y1, y2 = y1 * frame_h, y2 * frame_h
    else:
        if min(x1, y1) < 0 or x2 > frame_w or y2 > frame_h:
            raise InvalidRegion("pixel region coordinates exceed the frame")
    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)   # same truncation as extract_region
    if x2 - x1 < 1 or y2 - y1 < 1:
        raise InvalidRegion("region has zero or negative size")
    return float(x1), float(y1), float(x2), float(y2)


def expand_box(box, frame_w, frame_h, margin_x: float, margin_y: float):
    """Grow a frame box by a fraction of its own size, clipped to the frame."""
    x1, y1, x2, y2 = box
    bw, bh = x2 - x1, y2 - y1
    return (float(max(0, int(x1 - bw * margin_x))), float(max(0, int(y1 - bh * margin_y))),
            float(min(frame_w, int(x2 + bw * margin_x))), float(min(frame_h, int(y2 + bh * margin_y))))


def box_quad(box) -> np.ndarray:
    """Corner points of a frame box (pixel x1..x2-1 covers [x1-0.5, x2-0.5])."""
    x1, y1, x2, y2 = box
    return np.array([[x1 - 0.5, y1 - 0.5], [x2 - 0.5, y1 - 0.5],
                     [x2 - 0.5, y2 - 0.5], [x1 - 0.5, y2 - 0.5]], dtype=np.float64)


def _polygon_area(poly) -> float:
    p = np.asarray(poly, dtype=np.float64)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))))


def quad_coverage(quad_src, src_w, src_h) -> float:
    """Fraction of a (convex) quad in source coordinates that lies inside the source image."""
    area = _polygon_area(quad_src)
    if area <= 0:
        return 0.0
    img = np.array([[-0.5, -0.5], [src_w - 0.5, -0.5], [src_w - 0.5, src_h - 0.5], [-0.5, src_h - 0.5]],
                   dtype=np.float32)
    inter, _ = cv2.intersectConvexConvex(np.asarray(quad_src, dtype=np.float32), img)
    return float(max(0.0, min(1.0, inter / area)))


def rectify_region(source: np.ndarray, H_source_to_frame: np.ndarray, box, max_side: int = 6000,
                   border_value=(245, 245, 245)):
    """
    Cut the frame box out of `source` (normally the ORIGINAL image) at the
    source's native pixel density, rectified into an axis-aligned crop.

    Only the output crop is allocated: warpPerspective samples the source
    directly, so no full-resolution warped page is created. Pixels mapping
    outside the source are filled with a neutral paper-like value and the
    shortfall is reported as `coverage` (never silently treated as content).

    Returns (crop, meta).
    """
    H = np.asarray(H_source_to_frame, dtype=np.float64)
    src_h, src_w = source.shape[:2]
    x1, y1, x2, y2 = box
    corners_frame = box_quad(box)
    quad_src = apply(np.linalg.inv(H), corners_frame)

    # Output size = the box's size measured in source pixels (native density).
    e = lambda a, b: float(np.hypot(*(quad_src[a] - quad_src[b])))
    out_w = int(round(max(e(0, 1), e(3, 2))))
    out_h = int(round(max(e(0, 3), e(1, 2))))
    out_w, out_h = max(1, min(out_w, max_side)), max(1, min(out_h, max_side))

    # Frame box -> output pixel grid (pixel-centre convention):
    #   output centre i  <->  frame x = x1 - 0.5 + (i + 0.5) * kx
    kx, ky = (x2 - x1) / out_w, (y2 - y1) / out_h
    A = np.array([[1.0 / kx, 0.0, (0.5 - x1) / kx - 0.5],
                  [0.0, 1.0 / ky, (0.5 - y1) / ky - 0.5],
                  [0.0, 0.0, 1.0]])
    M = A @ H
    crop = cv2.warpPerspective(source, M, (out_w, out_h), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT,
                               borderValue=border_value if source.ndim == 3 else border_value[0])
    meta = {
        "source": "original",
        "box_frame": [x1, y1, x2, y2],
        "quad_source": [[round(float(x), 2), round(float(y), 2)] for x, y in quad_src],
        "output_size": [out_w, out_h],
        "source_size": [src_w, src_h],
        "pixels_per_frame_pixel": [round(1.0 / kx, 4), round(1.0 / ky, 4)],
        "coverage": round(quad_coverage(quad_src, src_w, src_h), 4),
        "matrix_source_to_crop": [[round(float(v), 8) for v in row] for row in M],
    }
    return crop, meta
