#!/usr/bin/env python3
"""
Phase 1C regression tests: dual-resolution geometry and original-resolution crops.

All fixtures are synthetic (research/synthetic_forms.py): an invented printed
layout with fictitious values, "photographed" with known perspective,
rotation, scale, lighting and noise. Because every page is generated, the
true position of every field in the photo is known exactly
(truth H_ref_to_photo), so crop placement can be checked numerically.

OCR engines are mocked out in the end-to-end tests: these tests measure
geometry, not recognition accuracy.
"""

import hashlib
import json
import os
import shutil
import sys
import tempfile
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

CV_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CV_DIR))

import cv2
import numpy as np

import form137_ocr
import geometry as G
from document_image import load_document
from research import synthetic_forms as sf


def _blob(w, h, x, y, sigma=3.0):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    return np.exp(-((xx - x) ** 2 + (yy - y) ** 2) / (2 * sigma ** 2))


def _centroid(img):
    img = img.astype(np.float64)
    yy, xx = np.mgrid[0:img.shape[0], 0:img.shape[1]]
    s = img.sum()
    return float((xx * img).sum() / s), float((yy * img).sum() / s)


class TestTransforms(unittest.TestCase):
    def test_scale_matrix_matches_cv2_resize_both_directions(self):
        for (w, h, s) in ((400, 300, 0.25), (400, 300, 0.5), (120, 90, 3.0)):
            src = _blob(w, h, w * 0.37, h * 0.61, sigma=max(2.0, 6.0 / s))
            dst = cv2.resize(src, (int(w * s), int(h * s)), interpolation=cv2.INTER_LINEAR)
            expected = G.apply(G.scale_matrix(s), [_centroid(src)])[0]
            got = _centroid(dst)
            self.assertLess(np.hypot(*(expected - got)), 0.15, (w, h, s))
            # inverse mapping (detection -> original)
            back = G.apply(np.linalg.inv(G.scale_matrix(s)), [got])[0]
            self.assertLess(np.hypot(*(back - _centroid(src))), 0.15 / min(s, 1.0) + 0.15)

    def test_rotation_matrices_match_opencv_and_numpy(self):
        w, h = 7, 5
        idx = np.arange(w * h, dtype=np.int32).reshape(h, w)
        pts = [(0, 0), (6, 0), (3, 2), (6, 4), (0, 4)]
        for code in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE):
            rot = cv2.rotate(idx, code)
            M = G.cv2_rotate_matrix(code, w, h)
            for x, y in pts:
                nx, ny = np.round(G.apply(M, [(x, y)])[0]).astype(int)
                self.assertEqual(rot[ny, nx], idx[y, x], (code, x, y))
        for k in range(4):
            rot = np.rot90(idx, k)
            M = G.rot90_matrix(k, w, h)
            for x, y in pts:
                nx, ny = np.round(G.apply(M, [(x, y)])[0]).astype(int)
                self.assertEqual(rot[ny, nx], idx[y, x], (k, x, y))

    def test_region_box_validation(self):
        ok = G.region_box({"coordinates": [0.1, 0.2, 0.3, 0.4], "unit": "fraction"}, 1000, 500)
        self.assertEqual(ok, (100.0, 100.0, 300.0, 200.0))
        bad = [
            {"coordinates": [0.3, 0.2, 0.1, 0.4], "unit": "fraction"},     # x2 < x1
            {"coordinates": [0.1, 0.2, 1.3, 0.4], "unit": "fraction"},     # outside [0, 1]
            {"coordinates": [0.1, 0.2, float("nan"), 0.4], "unit": "fraction"},
            {"coordinates": [0.1, 0.2, 0.3], "unit": "fraction"},
            {"coordinates": "0.1,0.2,0.3,0.4", "unit": "fraction"},
            {"coordinates": [10, 10, 2000, 50]},                           # pixel box exceeds frame
            {},
        ]
        for region in bad:
            with self.assertRaises(G.InvalidRegion, msg=str(region)):
                G.region_box(region, 1000, 500)

    def test_rectify_identity_equals_plain_crop(self):
        rng = np.random.RandomState(0)
        src = rng.randint(0, 255, (300, 400, 3), dtype=np.uint8)
        box = G.region_box({"coordinates": [0.1, 0.2, 0.6, 0.7], "unit": "fraction"}, 400, 300)
        crop, meta = G.rectify_region(src, np.eye(3), box)
        legacy = form137_ocr.extract_region(src, {"coordinates": [0.1, 0.2, 0.6, 0.7], "unit": "fraction"})
        self.assertEqual(crop.shape, legacy.shape)
        self.assertTrue(np.array_equal(crop, legacy))
        self.assertEqual(meta["coverage"], 1.0)

    def test_rectify_from_higher_resolution_source(self):
        frame = cv2.GaussianBlur(np.random.RandomState(1).randint(0, 255, (300, 400), np.uint8), (0, 0), 2)
        frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
        k = 3.0
        original = cv2.resize(frame, (1200, 900), interpolation=cv2.INTER_CUBIC)
        H = G.scale_matrix(1.0 / k)                       # original -> frame
        box = (100.0, 60.0, 220.0, 120.0)
        crop, meta = G.rectify_region(original, H, box)
        self.assertEqual(meta["output_size"], [360, 180])  # native density: 3x the frame box
        x1, y1, x2, y2 = (int(v * k) for v in box)
        ref = original[y1:y2, x1:x2]
        diff = np.abs(crop.astype(int) - ref.astype(int)).mean()
        self.assertLess(diff, 2.0)

    def test_rectify_perspective(self):
        frame = np.full((600, 800, 3), 240, np.uint8)
        cv2.putText(frame, "CELL 42", (320, 330), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (20, 20, 20), 3)
        cv2.putText(frame, "OTHER 77", (320, 430), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (20, 20, 20), 3)
        src_q = np.float32([[0, 0], [799, 0], [799, 599], [0, 599]])
        dst_q = np.float32([[80, 40], [2300, 120], [2200, 1750], [30, 1680]])
        H_frame_to_photo = cv2.getPerspectiveTransform(src_q, dst_q).astype(np.float64)
        photo = cv2.warpPerspective(frame, H_frame_to_photo, (2400, 1800), borderValue=(60, 60, 60))
        box = (300.0, 280.0, 560.0, 350.0)
        crop, meta = G.rectify_region(photo, np.linalg.inv(H_frame_to_photo), box)
        truth = cv2.cvtColor(frame[280:350, 300:560], cv2.COLOR_BGR2GRAY)
        g = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), truth.shape[::-1], interpolation=cv2.INTER_AREA)
        ncc = cv2.matchTemplate(g, truth, cv2.TM_CCOEFF_NORMED)[0, 0]
        below = cv2.cvtColor(frame[380:450, 300:560], cv2.COLOR_BGR2GRAY)
        ncc_below = cv2.matchTemplate(g, below, cv2.TM_CCOEFF_NORMED)[0, 0]
        self.assertGreater(ncc, 0.9)
        self.assertGreater(ncc, ncc_below + 0.3)
        self.assertGreater(meta["output_size"][0], 260 * 2.5)   # native photo density, not frame density

    def test_coverage_near_and_beyond_edges(self):
        src = np.full((100, 200, 3), 200, np.uint8)
        _, inside = G.rectify_region(src, np.eye(3), (10.0, 10.0, 50.0, 50.0))
        self.assertEqual(inside["coverage"], 1.0)
        H = np.array([[1, 0, 100.0], [0, 1, 0], [0, 0, 1]])      # frame = source shifted right by 100
        crop, half = G.rectify_region(src, H, (200.0, 10.0, 300.0, 50.0))   # source x 100..200
        self.assertAlmostEqual(half["coverage"], 1.0, places=2)
        crop, part = G.rectify_region(src, H, (250.0, 10.0, 350.0, 50.0))   # source x 150..250
        self.assertAlmostEqual(part["coverage"], 0.5, delta=0.02)
        crop, none = G.rectify_region(src, H, (400.0, 10.0, 450.0, 50.0))
        self.assertEqual(none["coverage"], 0.0)

    def test_rectify_does_not_allocate_full_page(self):
        src = np.full((4500, 6000, 3), 230, np.uint8)
        H = G.scale_matrix(0.35)
        tracemalloc.start()
        crop, meta = G.rectify_region(src, H, (500.0, 400.0, 800.0, 450.0))
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        self.assertLess(peak, 0.05 * src.nbytes, f"peak {peak} bytes")
        self.assertEqual(crop.shape[:2], (int(round(50 / 0.35)), int(round(300 / 0.35))))


class TestHandwrittenAcceptanceGuard(unittest.TestCase):
    """A confident printed-engine reading of a handwritten field is never auto-accepted."""

    def _crop(self):
        crop = np.full((120, 300, 3), 245, np.uint8)
        cv2.putText(crop, "82", (90, 85), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (30, 30, 30), 4)
        return crop

    def _run(self, field_type):
        crop = self._crop()
        region = {"type": field_type, "data_type": "grade", "field_name": "general_average"}
        with patch.object(form137_ocr, "_is_tesseract_available", return_value=True), \
                patch.object(form137_ocr, "run_ocr", return_value={"value": "82", "confidence": 95.0}), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None):
            return form137_ocr.extract_field_ensemble(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), crop,
                                                      region, enable_hwr=False)

    def test_handwritten_reading_is_provisional(self):
        rec = self._run("handwritten")
        self.assertEqual(rec["value"], "82")          # evidence kept
        self.assertTrue(rec["needs_review"])
        self.assertEqual(rec["extraction_status"], "needs_review")
        self.assertIn("handwritten field", rec["reason"])

    def test_printed_reading_can_be_accepted(self):
        rec = self._run("printed")
        self.assertFalse(rec["needs_review"])
        self.assertEqual(rec["extraction_status"], "extracted")


class TestDocumentImage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dualres_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_original_is_exact_read_only_and_detection_is_bounded(self):
        rng = np.random.RandomState(3)
        img = rng.randint(0, 255, (3000, 4000, 3), dtype=np.uint8)
        p = os.path.join(self.tmp, "x.png")
        cv2.imwrite(p, img)
        doc = load_document(p, detection_edge=2000)
        self.assertTrue(np.array_equal(doc.original, img))
        self.assertFalse(doc.original.flags.writeable)
        self.assertEqual(max(doc.detection.shape[:2]), 2000)
        # S maps original pixel centres onto detection pixel centres
        pt = G.apply(doc.S_original_to_detection, [(3999, 2999), (0, 0)])
        self.assertAlmostEqual(pt[0][0], 1999.25, places=2)
        self.assertAlmostEqual(pt[1][0], -0.25, places=2)

    def test_small_upload_is_not_copied(self):
        img = np.full((600, 800, 3), 100, np.uint8)
        p = os.path.join(self.tmp, "small.png")
        cv2.imwrite(p, img)
        doc = load_document(p, detection_edge=2000)
        self.assertIs(doc.detection, doc.original)
        self.assertTrue(np.allclose(doc.S_original_to_detection, np.eye(3)))

    def test_safety_cap(self):
        img = np.full((500, 12000, 3), 100, np.uint8)
        p = os.path.join(self.tmp, "wide.png")
        cv2.imwrite(p, img)
        with patch.dict(os.environ, {"DOCUCHAIN_MAX_ORIGINAL_LONG_EDGE": "9000"}):
            doc = load_document(p)
        self.assertEqual(doc.original.shape[1], 9000)
        self.assertEqual(doc.decoded_size, (12000, 500))
        self.assertTrue(doc.notes)


class _SyntheticDataset:
    """One shared synthetic dataset for the end-to-end tests (built once)."""
    _dir = None

    @classmethod
    def get(cls):
        if cls._dir is None:
            cls._dir = tempfile.mkdtemp(prefix="dualres_ds_")
            variants = [
                {"scale": 2.4},                                  # 000 landscape
                {"scale": 2.4, "quarter_turns": 1},              # 001 sideways photo
                {"scale": 1.6, "tilt": 0.04},                    # 002 lower resolution
                {"scale": 3.2, "illumination": 0.35},            # 003 higher resolution
            ]
            sf.build_dataset(cls._dir, n_pages=4, seed=77, capture_variants=variants, reference_scale=2.4)
            # A region at the page corner, for edge/coverage tests.
            rp = Path(cls._dir) / "regions.json"
            regions = json.loads(rp.read_text())
            regions["corner_mark"] = {"coordinates": [0.0, 0.0, 0.06, 0.06], "unit": "fraction",
                                      "type": "printed", "data_type": "grade"}
            rp.write_text(json.dumps(regions, indent=2))
        return Path(cls._dir)

    @classmethod
    def cleanup(cls):
        if cls._dir:
            shutil.rmtree(cls._dir, ignore_errors=True)
            cls._dir = None


def tearDownModule():
    _SyntheticDataset.cleanup()


def _no_ocr():
    """Mock every recognition engine: these tests measure geometry only."""
    empty = {"value": "", "raw": None, "confidence": None, "engine": "trocr",
             "engine_status": "unavailable", "error": "mocked", "confidence_source": None}
    import hwr_trocr
    return [patch.object(form137_ocr, "run_ocr", return_value={"value": "", "confidence": None}),
            patch.object(form137_ocr, "_is_tesseract_available", return_value=True),
            patch.object(form137_ocr, "get_easyocr_reader", return_value=None),
            patch.object(hwr_trocr, "run_hwr", return_value=empty)]


class TestEndToEndCrops(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = _SyntheticDataset.get()
        cls.regions_path = str(cls.ds / "regions.json")
        cls.regions = form137_ocr.load_regions(cls.regions_path)

    def run_page(self, pid, env=None):
        crops = {}
        patches = _no_ocr()
        for p in patches:
            p.start()
        try:
            with patch.dict(os.environ, env or {"RENDER": ""}):
                res = form137_ocr.process_image(str(self.ds / "pages" / f"{pid}.jpg"), {},
                                                regions_path=self.regions_path, enable_hwr=False,
                                                reference_dir=str(self.ds), auto_restore=False,
                                                debug_crops=crops)
        finally:
            for p in patches:
                p.stop()
        truth = json.loads((self.ds / "truth" / f"{pid}.json").read_text())
        return res, crops, truth

    def truth_quad(self, truth, name):
        box = G.region_box(self.regions[name], *truth["reference_size"])
        return G.apply(np.array(truth["H_ref_to_photo"]), G.box_quad(box))

    def assert_crops_match_truth(self, res, truth, tol_frac=0.002):
        self.assertEqual(res["document"]["status"], "processed")
        self.assertTrue(res["document"]["geometry"]["registered"])
        for name in sf.FIELD_LAYOUT:
            meta = res["fields"][name]["crop"]
            q_pred = np.array(meta["quad_source"])
            q_true = self.truth_quad(truth, name)
            err = float(np.max(np.hypot(*(q_pred - q_true).T)))
            box_w = float(np.hypot(*(q_true[1] - q_true[0])))
            self.assertLess(err, tol_frac * truth["photo_size"][0] + 4.0,
                            f"{name}: corner error {err:.1f}px (box width {box_w:.0f}px)")
            # crop is at the photo's native density, not reference-frame density
            exp_h = float(np.hypot(*(q_true[3] - q_true[0])))
            self.assertGreater(meta["output_size"][1], 0.9 * exp_h, name)
            self.assertEqual(res["fields"][name]["verification_status"], "unverified")

    def assert_association(self, crops, pid):
        clean = cv2.imread(str(self.ds / "truth" / f"{pid}_clean.png"))
        for name, spec in sf.FIELD_LAYOUT.items():
            x1, y1, x2, y2 = spec["box"]
            truth = cv2.cvtColor(clean[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
            g = cv2.resize(cv2.cvtColor(crops[name], cv2.COLOR_BGR2GRAY), truth.shape[::-1],
                           interpolation=cv2.INTER_AREA)
            ncc = cv2.matchTemplate(g, truth, cv2.TM_CCOEFF_NORMED)[0, 0]
            self.assertGreater(ncc, 0.5, f"{name}: crop does not show the intended field (ncc {ncc:.2f})")

    def test_landscape_page(self):
        res, crops, truth = self.run_page("synthetic_000")
        self.assert_crops_match_truth(res, truth)
        self.assert_association(crops, "synthetic_000")

    def test_sideways_photo(self):
        res, crops, truth = self.run_page("synthetic_001")
        self.assert_crops_match_truth(res, truth)
        self.assert_association(crops, "synthetic_001")

    def test_lower_and_higher_resolution_inputs(self):
        for pid in ("synthetic_002", "synthetic_003"):
            res, crops, truth = self.run_page(pid)
            if not res["document"]["geometry"]["registered"]:
                # Acceptance logic is unchanged in Phase 1C; a page the Phase 0
                # rule rejects must be reported, not forced.
                self.assertEqual(res["document"]["status"], "template_mismatch")
                continue
            self.assert_crops_match_truth(res, truth)

    def test_detail_preserved_vs_legacy_render_crop(self):
        """Render mode: crop resolution no longer follows the 1280px reduction."""
        res, crops, truth = self.run_page("synthetic_000", env={"RENDER": "1"})
        legacy_scale = 1280.0 / max(truth["photo_size"])        # Phase 0 Render load path
        for name in ("general_average", "rating_q1", "student_name"):
            q_true = self.truth_quad(truth, name)
            native_h = float(np.hypot(*(q_true[3] - q_true[0])))
            out_h = res["fields"][name]["crop"]["output_size"][1]
            self.assertGreater(out_h, 0.9 * native_h, name)
            self.assertGreater(out_h, 3.0 * native_h * legacy_scale, name)

    def test_corner_region_coverage_reported(self):
        # Crop the photo so the page's top-left corner is cut off.
        src = self.ds / "pages" / "synthetic_000.jpg"
        img = cv2.imread(str(src))
        cut = img[int(img.shape[0] * 0.12):, int(img.shape[1] * 0.12):]
        page = self.ds / "pages" / "cut_000.jpg"
        cv2.imwrite(str(page), cut)
        crops = {}
        patches = _no_ocr()
        for p in patches:
            p.start()
        try:
            res = form137_ocr.process_image(str(page), {}, regions_path=self.regions_path, enable_hwr=False,
                                            reference_dir=str(self.ds), auto_restore=False, debug_crops=crops)
        finally:
            for p in patches:
                p.stop()
            page.unlink()
        if not res["document"]["geometry"]["registered"]:
            self.skipTest("cut page did not register under the unchanged Phase 0 acceptance rule")
        corner = res["fields"]["corner_mark"]
        self.assertLess(corner["crop"]["coverage"], 0.5)
        self.assertEqual(corner["extraction_status"], "extraction_failed")
        self.assertIn("outside the photographed image", corner["reason"])
        self.assertEqual(res["fields"]["general_average"]["crop"]["coverage"], 1.0)

    def test_invalid_region_is_reported_not_clamped(self):
        regions = dict(self.regions)
        regions["broken"] = {"coordinates": [0.9, 0.1, 1.4, 0.2], "unit": "fraction",
                             "type": "printed", "data_type": "grade"}
        patches = _no_ocr()
        for p in patches:
            p.start()
        try:
            res = form137_ocr.process_image(str(self.ds / "pages" / "synthetic_000.jpg"), regions,
                                            regions_path=self.regions_path, enable_hwr=False,
                                            reference_dir=str(self.ds), auto_restore=False)
        finally:
            for p in patches:
                p.stop()
        self.assertEqual(res["fields"]["broken"]["extraction_status"], "extraction_failed")
        self.assertIn("invalid region", res["fields"]["broken"]["reason"])
        self.assertIn("crop", res["fields"]["general_average"])

    def test_failed_alignment_is_flagged(self):
        noise = (np.random.RandomState(5).rand(2400, 3200, 3) * 255).astype(np.uint8)
        page = self.ds / "pages" / "noise.jpg"
        cv2.imwrite(str(page), noise)
        patches = _no_ocr()
        for p in patches:
            p.start()
        try:
            res = form137_ocr.process_image(str(page), {}, regions_path=self.regions_path, enable_hwr=False,
                                            reference_dir=str(self.ds), auto_restore=False)
        finally:
            for p in patches:
                p.stop()
            page.unlink()
        self.assertEqual(res["document"]["status"], "template_mismatch")
        self.assertFalse(res["document"]["geometry"]["registered"])
        for name, f in res["fields"].items():
            self.assertTrue(f["needs_review"], name)
            self.assertEqual(f["value"], "", name)

    def test_original_file_unchanged(self):
        p = self.ds / "pages" / "synthetic_003.jpg"
        before = hashlib.sha256(p.read_bytes()).hexdigest()
        self.run_page("synthetic_003")
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
