"""
Synthetic structural references for tests (test support only; not imported by
production code).

Privacy cleanup decision D15 (docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md):
class B documents - every historical Form 137 photo outside the confirmed
class A set, including the five former registration references
Images/IMG_0958/0961/0965/0971/0981 - must not be used for training or
TESTING. Tests that need template classification or registration use the
generated pages in this module instead.

    with SyntheticReferences() as refs:
        page = refs.page("2015")          # the installed 2015 reference
        moved = perturb(page)             # same layout, different pixels
        ...

Inside the context:
  * one generated page per template is written to a private temporary folder
    under the reference stem the registry expects (IMG_0958.png, ...). The
    stem is only a lookup key; the pixels are generated from a seed and
    contain no handwriting, no photo pixels and no personal data;
  * both reference finders (template_selection._find_reference and
    form137_ocr._find_reference_file) search ONLY that folder. Their normal
    fallback to backend/CV/Images is removed, so the result is the same
    whether or not the real photo folders are present;
  * every image load is guarded: opening a file under backend/CV/Images, a
    HEIC/HEIF file or check.png raises ClassBImageAccess, which fails the test;
  * reference caches are cleared on entry and exit, so no reference loaded by
    another test (real or synthetic) leaks in or out.

The layouts are random structures (rules, boxes, short random tokens), one
fixed seed per template. They are deliberately unlike each other so that
classification between them is unambiguous; they are NOT models of the real
Form 137 layouts, and no coordinate in this module was measured on a real
document.
"""

import functools
import importlib
import os
import shutil
import string
import tempfile
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parent
_BLOCKED_DIR = (CV_DIR / "Images").resolve()
_BLOCKED_SUFFIXES = (".heic", ".heif")
_BLOCKED_NAMES = ("check.png",)

# Same ids and stems as template_selection.TEMPLATE_REGISTRY (checked at
# runtime in SyntheticReferences.__enter__).
TEMPLATE_STEMS = {
    "2015": "IMG_0958",
    "2007": "IMG_0961",
    "2010": "IMG_0965",
    "1983": "IMG_0971",
    "2008": "IMG_0981",
}
# Raw (as-loaded) aspect each regions file expects ("_raw_aspect"), so the
# synthetic page goes through the same orientation steps as a real upload.
_RAW_ASPECT = {"2015": "landscape", "2007": "portrait", "2010": "portrait",
               "1983": "portrait", "2008": "portrait"}
_LONG, _SHORT = 2000, 1500


class ClassBImageAccess(AssertionError):
    """A test tried to load a real (class B or unclassified) image."""


def _check_path(path) -> None:
    if path is None:
        return
    p = Path(str(path))
    name = p.name.lower()
    if p.suffix.lower() in _BLOCKED_SUFFIXES or name in _BLOCKED_NAMES:
        raise ClassBImageAccess(f"test attempted to load a real-photo format: {p.name}")
    try:
        resolved = p.resolve()
    except OSError:
        return
    if resolved == _BLOCKED_DIR or _BLOCKED_DIR in resolved.parents:
        raise ClassBImageAccess("test attempted to load an image under backend/CV/Images")


def synthetic_template_page(template: str) -> np.ndarray:
    """
    Deterministic synthetic page for a template id. Dense ink everywhere (so
    every region crop of any regions file is non-blank) and a layout unique to
    the template (so ORB registration distinguishes the templates).
    """
    if template not in TEMPLATE_STEMS:
        raise KeyError(template)
    return _generate_page(template).copy()


@functools.lru_cache(maxsize=None)
def _generate_page(template: str) -> np.ndarray:
    rng = np.random.RandomState(1000 + int(template))
    if _RAW_ASPECT[template] == "landscape":
        h, w = _SHORT, _LONG
    else:
        h, w = _LONG, _SHORT
    img = np.full((h, w, 3), 246, np.uint8)

    # Ruled structure: irregular, template-specific rows and columns.
    for _ in range(rng.randint(14, 22)):
        y = int(rng.randint(40, h - 40))
        x0, x1 = sorted(rng.randint(20, w - 20, size=2))
        cv2.line(img, (int(x0), y), (int(x1), y), (30, 30, 30), int(rng.randint(1, 4)))
    for _ in range(rng.randint(10, 18)):
        x = int(rng.randint(40, w - 40))
        y0, y1 = sorted(rng.randint(20, h - 20, size=2))
        cv2.line(img, (x, int(y0)), (x, int(y1)), (30, 30, 30), int(rng.randint(1, 4)))
    # Boxes and marks.
    for _ in range(60):
        x, y = int(rng.randint(0, w - 120)), int(rng.randint(0, h - 80))
        bw, bh = int(rng.randint(20, 120)), int(rng.randint(15, 80))
        if rng.rand() < 0.5:
            cv2.rectangle(img, (x, y), (x + bw, y + bh), (40, 40, 40), int(rng.randint(1, 3)))
        else:
            cv2.circle(img, (x + bw // 2, y + bh // 2), int(min(bw, bh) // 2), (50, 50, 50), 2)
    # Short random tokens on a jittered grid: ink in every part of the page.
    alphabet = string.ascii_uppercase + string.digits
    fonts = (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_COMPLEX,
             cv2.FONT_HERSHEY_TRIPLEX)
    step = 70
    for gy in range(30, h - 10, step):
        for gx in range(10, w - 60, step + 30):
            if rng.rand() < 0.15:
                continue
            token = "".join(rng.choice(list(alphabet), size=rng.randint(2, 5)))
            cv2.putText(img, token,
                        (gx + int(rng.randint(0, 25)), gy + int(rng.randint(0, 25))),
                        fonts[int(rng.randint(len(fonts)))], float(rng.uniform(0.6, 1.2)),
                        (20, 20, 20), int(rng.randint(1, 3)), cv2.LINE_AA)
    cv2.putText(img, f"SYNTHETIC TEMPLATE {template}", (40, 40), cv2.FONT_HERSHEY_SIMPLEX,
                1.0, (0, 0, 0), 2, cv2.LINE_AA)
    img.setflags(write=False)
    return img


def perturb(page: np.ndarray, angle: float = 1.5, scale: float = 0.96,
            shift=(18, -12), noise_sigma: float = 3.0, seed: int = 7) -> np.ndarray:
    """A re-photographed-like copy: small rotation, scale, shift and sensor noise."""
    h, w = page.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, scale)
    M[:, 2] += shift
    out = cv2.warpAffine(page, M, (w, h), flags=cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_CONSTANT, borderValue=(246, 246, 246))
    noise = np.random.RandomState(seed).normal(0, noise_sigma, out.shape)
    return np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def _modules(*names):
    found = []
    for name in names:
        try:
            found.append(importlib.import_module(name))
        except ImportError:
            continue
    return found


class SyntheticReferences:
    """Context manager installing synthetic references (see module docstring)."""

    def __init__(self, templates=None):
        self.templates = tuple(templates) if templates else tuple(TEMPLATE_STEMS)
        self.dir = None
        self._patches = []
        self._cache_owners = []
        # Evidence for assertions: every reference lookup made through the
        # patched finders as (requested name, returned path or None), and
        # every image path loaded through the guarded loaders.
        self.lookups = []
        self.loaded = []

    # -- public ---------------------------------------------------------------
    def page(self, template: str) -> np.ndarray:
        return synthetic_template_page(template)

    def reference_path(self, template: str) -> str:
        return os.path.join(self.dir, TEMPLATE_STEMS[template] + ".png")

    # -- context --------------------------------------------------------------
    def __enter__(self):
        ts_mods = _modules("template_selection", "CV.template_selection")
        ocr_mods = _modules("form137_ocr", "CV.form137_ocr")
        doc_mods = _modules("document_image", "CV.document_image")
        if not ts_mods or not ocr_mods:
            raise RuntimeError("template_selection / form137_ocr not importable")
        for mod in ts_mods:
            registry = {k: v["reference_stem"] for k, v in mod.TEMPLATE_REGISTRY.items()}
            if registry != TEMPLATE_STEMS:
                raise RuntimeError("TEMPLATE_STEMS is out of date with TEMPLATE_REGISTRY")

        self.dir = tempfile.mkdtemp(prefix="synthetic_refs_")
        installed = {}
        for template in self.templates:
            path = self.reference_path(template)
            cv2.imwrite(path, self.page(template))
            installed[TEMPLATE_STEMS[template]] = path

        def find_reference(stem, reference_dir=None):
            found = installed.get(stem)
            self.lookups.append((str(stem), found))
            return found

        def find_reference_file(ref_name, regions_path=None, image_path=None, reference_dir=None):
            found = installed.get(Path(str(ref_name)).stem)
            self.lookups.append((str(ref_name), found))
            return found

        for mod in ts_mods:
            self._patches.append(patch.object(mod, "_find_reference", find_reference))
        for mod in ocr_mods:
            self._patches.append(patch.object(mod, "_find_reference_file", find_reference_file))
            original = mod.load_image_as_cv2

            def guarded_load(path, *a, _orig=original, **kw):
                _check_path(path)
                self.loaded.append(str(path))
                return _orig(path, *a, **kw)
            self._patches.append(patch.object(mod, "load_image_as_cv2", guarded_load))
        for mod in doc_mods:
            if hasattr(mod, "load_document"):
                original = mod.load_document

                def guarded_doc(path, *a, _orig=original, **kw):
                    _check_path(path)
                    self.loaded.append(str(path))
                    return _orig(path, *a, **kw)
                self._patches.append(patch.object(mod, "load_document", guarded_doc))

        self._cache_owners = ts_mods + ocr_mods
        self._clear_caches()
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        self._patches = []
        self._clear_caches()
        if self.dir:
            shutil.rmtree(self.dir, ignore_errors=True)
            self.dir = None
        return False

    def _clear_caches(self):
        for mod in self._cache_owners:
            for name in ("_REF_CACHE", "_ORIENTED_REF_CACHE", "_DUAL_REF_CACHE"):
                cache = getattr(mod, name, None)
                if isinstance(cache, dict):
                    cache.clear()
