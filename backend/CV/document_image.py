"""
Dual-resolution document image (Phase 1C).

The upload is decoded ONCE into a read-only original (full resolution, used
for every recognition crop) plus a reduced-resolution detection copy (used
for page geometry, template identification, feature matching and homography
estimation). The two are linked by an explicit scale matrix.

Before Phase 1C, the Render configuration resized every upload to a 1280px
long edge before anything else, so a general-average field was cropped at
roughly 22x38 px. The detection copy now carries that reduction instead; the
original keeps the detail handwriting recognition needs.

Configuration (environment):
    DOCUCHAIN_DETECTION_LONG_EDGE      detection copy long edge (default 2000)
    DOCUCHAIN_MAX_ORIGINAL_LONG_EDGE   safety cap for absurdly large uploads
                                       (default 9000; ~24 MP phone photos are
                                       5712 px and are not reduced)
"""

import os
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover - HEIC support is checked by callers
    pillow_heif = None

try:
    from CV.geometry import anisotropic_scale_matrix
except ImportError:
    from geometry import anisotropic_scale_matrix


def detection_long_edge() -> int:
    return int(os.getenv("DOCUCHAIN_DETECTION_LONG_EDGE", "2000"))


def max_original_long_edge() -> int:
    return int(os.getenv("DOCUCHAIN_MAX_ORIGINAL_LONG_EDGE", "9000"))


@dataclass
class DocumentImage:
    original: np.ndarray            # BGR, read-only, full resolution (or capped)
    detection: np.ndarray           # BGR, long edge <= detection_long_edge
    S_original_to_detection: np.ndarray   # 3x3, pixel-centre convention
    source_path: str
    decoded_size: tuple             # (w, h) as decoded, before any safety cap
    notes: list = field(default_factory=list)

    @property
    def original_size(self):
        return (self.original.shape[1], self.original.shape[0])

    @property
    def detection_size(self):
        return (self.detection.shape[1], self.detection.shape[0])

    def describe(self) -> dict:
        return {
            "decoded_size": list(self.decoded_size),
            "original_size": list(self.original_size),
            "detection_size": list(self.detection_size),
            "S_original_to_detection": [[round(float(v), 8) for v in r] for r in self.S_original_to_detection],
            "notes": list(self.notes),
        }


def _resize_to_long_edge(img: np.ndarray, long_edge: int):
    h, w = img.shape[:2]
    if max(h, w) <= long_edge:
        return img, 1.0, 1.0
    s = long_edge / float(max(h, w))
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    out = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
    return out, nw / float(w), nh / float(h)


def load_document(path: str, detection_edge: int = None) -> DocumentImage:
    """
    Decode an image file into a DocumentImage. Orientation metadata is handled
    exactly as before (no EXIF transpose here; the regions file's _raw_aspect
    and _fixed_rotation and registration resolve orientation).
    """
    with Image.open(path) as im:
        rgb = im if im.mode == "RGB" else im.convert("RGB")
        arr = np.array(rgb)                       # single writable copy of the pixels
    cv2.cvtColor(arr, cv2.COLOR_RGB2BGR, dst=arr)  # in place, no extra full-size buffer
    decoded = (arr.shape[1], arr.shape[0])
    notes = []

    cap = max_original_long_edge()
    sx_cap = sy_cap = 1.0
    if max(decoded) > cap:
        arr, sx_cap, sy_cap = _resize_to_long_edge(arr, cap)
        notes.append(f"original reduced from {decoded[0]}x{decoded[1]} to safety cap {cap}px long edge")
    arr.setflags(write=False)                     # the original is never modified

    det, sx, sy = _resize_to_long_edge(arr, detection_edge or detection_long_edge())
    if det is arr:
        det = arr                                 # small upload: same pixels, no copy
    S = anisotropic_scale_matrix(sx, sy) if (sx, sy) != (1.0, 1.0) else np.eye(3)
    return DocumentImage(original=arr, detection=det, S_original_to_detection=S,
                         source_path=str(path), decoded_size=decoded, notes=notes)
