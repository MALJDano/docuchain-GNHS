#!/usr/bin/env python3
"""
Unit & Integration Tests for SF10 (1994-95 DECS Form 137-A) Pipeline
======================================================================
Covers:
1. Schema & coordinate bounds validation for regions_1994.json & regions_1994_v2.json
2. 1994 template era auto-detection (`detect_document_template_era`, `_infer_template_era`)
3. Orientation-aware alignment (`align_to_reference_auto_orient` on synthetic rotated/landscape images)
4. `prepare_whole_image_multi_variant` early-exit & highest-inlier fallback logic
5. `benchmark_sf10.py` helper functions (`select_evenly_spaced`, `_levenshtein`)
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parent
if str(CV_DIR) not in sys.path:
    sys.path.insert(0, str(CV_DIR))

import align_to_reference
import benchmark_sf10
import form137_ocr
import hwr_trocr
import validators


EXPECTED_SF10_FIELDS = {
    "student_name",
    "sex",
    "date_of_birth",
    "place_of_birth",
    "division",
    "school",
    "school_year",
    "general_average",
}


def _make_synthetic_form_image(width: int = 640, height: int = 480, seed: int = 123) -> np.ndarray:
    """Builds a high-contrast, feature-rich synthetic landscape form image for fast ORB alignment tests."""
    rng = np.random.default_rng(seed)
    img = np.full((height, width, 3), 245, dtype=np.uint8)

    # Outer border & form ruling lines
    cv2.rectangle(img, (20, 20), (width - 20, height - 20), (25, 25, 25), 2)
    for y in range(56, height - 30, 40):
        cv2.line(img, (28, y), (width - 28, y), (45, 45, 45), 1)
    for x in range(64, width - 48, 100):
        cv2.line(img, (x, 56), (x, height - 30), (60, 60, 60), 1)

    # Distinct printed headers & field labels so keypoints are non-repetitive across the page
    labels = [
        ("DECS FORM 137-A (1994-95)", (44, 44), 0.65),
        ("NAME: ZABANAL, PEARLY", (40, 88), 0.45),
        ("DIVISION: LAGUNA", (260, 88), 0.45),
        ("SCHOOL: GULOD NHS", (425, 88), 0.45),
        ("SEX: FEMALE", (40, 128), 0.45),
        ("BIRTHPLACE: CABUYAO", (170, 128), 0.45),
        ("DOB: OCT 30 1995", (385, 128), 0.45),
        ("SY: 1994-1995", (40, 168), 0.45),
        ("GEN AVE: 86.40", (430, 168), 0.45),
        ("MATHEMATICS I  85  PASSED", (44, 212), 0.42),
        ("SCIENCE & TECH 88  PASSED", (44, 252), 0.42),
        ("ENGLISH I      87  PASSED", (44, 292), 0.42),
        ("FILIPINO I     84  PASSED", (44, 332), 0.42),
        ("ARALING PANLIPUNAN 86", (44, 372), 0.42),
        ("CERTIFIED CORRECT BY PRINCIPAL", (320, 430), 0.42),
    ]
    for text, org, scale in labels:
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (15, 15, 15), 2, cv2.LINE_AA)

    # Unique local corners/markers so ORB finds plenty of distinct keypoints
    for _ in range(150):
        cx = int(rng.integers(28, width - 28))
        cy = int(rng.integers(28, height - 28))
        sz = int(rng.integers(4, 10))
        tone = int(rng.integers(10, 90))
        if rng.random() < 0.5:
            cv2.rectangle(img, (cx - sz, cy - sz), (cx + sz, cy + sz), (tone, tone, tone), 1)
        else:
            cv2.circle(img, (cx, cy), sz, (tone, tone, tone), 1)
            cv2.line(img, (cx - sz, cy), (cx + sz, cy), (tone, tone, tone), 1)

    return img


class TestSF10RegionsSchema(unittest.TestCase):
    def _validate_regions_file(self, filename: str, expected_rotation: int, expected_aspect: str, expected_ref: str):
        path = CV_DIR / filename
        self.assertTrue(path.is_file(), f"Missing regions file: {path}")

        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.assertIsInstance(raw, dict)

        meta = form137_ocr.load_region_metadata(str(path))
        self.assertEqual(meta.get("_fixed_rotation"), expected_rotation)
        self.assertEqual(meta.get("_raw_aspect"), expected_aspect)
        self.assertEqual(meta.get("_reference_image"), expected_ref)
        self.assertIn("1994", str(meta.get("_template_name", "")))

        regions = form137_ocr.load_regions(str(path))
        self.assertEqual(set(regions.keys()), EXPECTED_SF10_FIELDS)

        for field_name, reg in regions.items():
            self.assertIsInstance(reg, dict, f"{filename}:{field_name} must be a dict")
            self.assertEqual(reg.get("unit"), "fraction", f"{filename}:{field_name} unit must be 'fraction'")
            self.assertEqual(reg.get("type"), "handwritten", f"{filename}:{field_name} type must be 'handwritten'")
            self.assertTrue(reg.get("data_type"), f"{filename}:{field_name} missing data_type")

            coords = reg.get("coordinates")
            self.assertIsInstance(coords, list, f"{filename}:{field_name} coordinates must be a list")
            self.assertEqual(len(coords), 4, f"{filename}:{field_name} coordinates must have 4 values")
            x1, y1, x2, y2 = coords
            for val in (x1, y1, x2, y2):
                self.assertIsInstance(val, (int, float))
                self.assertGreaterEqual(val, 0.0, f"{filename}:{field_name} coord < 0")
                self.assertLessEqual(val, 1.0, f"{filename}:{field_name} coord > 1")
            self.assertLess(x1, x2, f"{filename}:{field_name} requires x1 < x2")
            self.assertLess(y1, y2, f"{filename}:{field_name} requires y1 < y2")
            self.assertGreater(x2 - x1, 0.01, f"{filename}:{field_name} box width too small")
            self.assertGreater(y2 - y1, 0.005, f"{filename}:{field_name} box height too small")

    def test_regions_1994_v1_schema_and_bounds(self):
        self._validate_regions_file(
            "regions_1994.json",
            expected_rotation=0,
            expected_aspect="landscape",
            expected_ref="IMG_1782.HEIC",
        )

    def test_regions_1994_v2_schema_and_bounds(self):
        self._validate_regions_file(
            "regions_1994_v2.json",
            expected_rotation=270,
            expected_aspect="portrait",
            expected_ref="IMG_1825.HEIC",
        )

    def test_orient_image_normalizes_both_1994_variants_to_landscape(self):
        landscape_dummy = np.zeros((120, 240, 3), dtype=np.uint8)
        portrait_dummy = np.zeros((240, 120, 3), dtype=np.uint8)
        v1_path = str(CV_DIR / "regions_1994.json")
        v2_path = str(CV_DIR / "regions_1994_v2.json")

        for img in (landscape_dummy, portrait_dummy):
            out_v1 = form137_ocr.orient_image(img, regions_path=v1_path)
            self.assertGreater(out_v1.shape[1], out_v1.shape[0], "v1 oriented image must be landscape")

            out_v2 = form137_ocr.orient_image(img, regions_path=v2_path)
            self.assertGreater(out_v2.shape[1], out_v2.shape[0], "v2 oriented image must be landscape")


class TestSF10EraDetection(unittest.TestCase):
    def test_detect_era_from_template_hint(self):
        self.assertEqual(form137_ocr.detect_document_template_era(template_hint="1994"), "1994")
        self.assertEqual(form137_ocr.detect_document_template_era(template_hint="2015"), "2015")

    def test_detect_era_from_path_cues(self):
        self.assertEqual(
            form137_ocr.detect_document_template_era(image_path="backend/CV/Images/sf10/IMG_1800.HEIC"),
            "1994",
        )
        self.assertEqual(
            form137_ocr.detect_document_template_era(image_path=r"D:\uploads\sf10\renamed_scan.jpg"),
            "1994",
        )
        self.assertEqual(
            form137_ocr.detect_document_template_era(image_path="IMG_1782.HEIC"),
            "1994",
        )
        self.assertEqual(
            form137_ocr.detect_document_template_era(image_path="IMG_1825_scan.png"),
            "1994",
        )
        self.assertEqual(
            form137_ocr.detect_document_template_era(image_path="form137_1994_copy.jpg"),
            "1994",
        )

    def test_detect_era_rotation_invariant_thumbnail_matching(self):
        # Create two clearly separated synthetic 64x64 thumbnails
        thumb_1994 = np.full((64, 64), 220.0, dtype=np.float32)
        thumb_1994[8:20, 8:56] = 40.0
        thumb_2015 = np.full((64, 64), 90.0, dtype=np.float32)

        synthetic_bgr = cv2.cvtColor(thumb_1994.astype(np.uint8), cv2.COLOR_GRAY2BGR)
        synthetic_bgr = cv2.resize(synthetic_bgr, (256, 256), interpolation=cv2.INTER_NEAREST)
        rotated_90_bgr = np.ascontiguousarray(np.rot90(synthetic_bgr, 1))

        fake_thumbs = {"1994": thumb_1994, "2015": thumb_2015}
        with patch.object(form137_ocr, "_get_template_thumbnails", return_value=fake_thumbs):
            self.assertEqual(
                form137_ocr.detect_document_template_era(image_path="unknown.png", image_bgr=synthetic_bgr),
                "1994",
            )
            self.assertEqual(
                form137_ocr.detect_document_template_era(image_path="unknown_rot.png", image_bgr=rotated_90_bgr),
                "1994",
            )

    def test_detect_era_default_fallback_when_no_match(self):
        # High-diff thumbnails + missing detector prediction -> defaults to "2015"
        blank = np.zeros((128, 128, 3), dtype=np.uint8)
        fake_thumbs = {"1994": np.full((64, 64), 200.0, dtype=np.float32)}
        with patch.object(form137_ocr, "_get_template_thumbnails", return_value=fake_thumbs), patch.dict(
            "sys.modules", {"training.train_yolo_detector": None, "CV.training.train_yolo_detector": None}
        ):
            self.assertEqual(
                form137_ocr.detect_document_template_era(image_path="mystery.jpg", image_bgr=blank),
                "2015",
            )

    def test_infer_template_era(self):
        self.assertEqual(form137_ocr._infer_template_era(regions_path="backend/CV/regions_1994.json"), "1994")
        self.assertEqual(form137_ocr._infer_template_era(regions_path="backend/CV/regions_1994_v2.json"), "1994")
        self.assertEqual(form137_ocr._infer_template_era(regions_path="custom_1994_template.json"), "1994")
        self.assertEqual(form137_ocr._infer_template_era(image_path="IMG_1782.HEIC"), "1994")
        self.assertEqual(form137_ocr._infer_template_era(image_path="IMG_1825.HEIC"), "1994")
        self.assertEqual(form137_ocr._infer_template_era(predicted_template="1994"), "1994")
        self.assertEqual(form137_ocr._infer_template_era(regions_path="unknown.json", image_path="doc.png"), "")


class TestSF10AutoOrientAlignment(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        align_to_reference._REF_FEAT_CACHE.clear()
        cls.ref_img = _make_synthetic_form_image(width=640, height=480, seed=123)

    def test_align_landscape_upright_target(self):
        # Slight brightness offset simulates real lighting differences while keeping identical geometry
        target = np.clip(self.ref_img.astype(np.int16) - 8, 0, 255).astype(np.uint8)
        aligned, inliers, ok, rot_deg, detail, valid = align_to_reference.align_to_reference_auto_orient(
            target, self.ref_img, min_inliers=50, return_detail=True, return_mask=True
        )
        self.assertTrue(ok, f"Expected alignment to succeed, got detail={detail}")
        self.assertGreaterEqual(inliers, 50)
        self.assertEqual(rot_deg, 0)
        self.assertEqual(aligned.shape, self.ref_img.shape)
        self.assertEqual(valid.shape, self.ref_img.shape[:2])
        self.assertEqual(valid.dtype, np.uint8)
        self.assertGreater(np.count_nonzero(valid), 0.9 * valid.size)

    def test_align_rotated_portrait_90ccw_target(self):
        # Target rotated 90 deg CCW -> requires 3 quarter turns CCW (270 deg) to restore landscape
        rotated_ccw = np.ascontiguousarray(np.rot90(self.ref_img, 1))
        self.assertGreater(rotated_ccw.shape[0], rotated_ccw.shape[1])

        aligned, inliers, ok, rot_deg = align_to_reference.align_to_reference_auto_orient(
            rotated_ccw, self.ref_img, min_inliers=50
        )
        self.assertTrue(ok)
        self.assertGreaterEqual(inliers, 50)
        self.assertEqual(rot_deg, 270)
        self.assertEqual(aligned.shape, self.ref_img.shape)

    def test_align_rotated_portrait_90cw_target(self):
        # Target rotated 90 deg CW -> requires 1 quarter turn CCW (90 deg) to restore landscape
        rotated_cw = np.ascontiguousarray(np.rot90(self.ref_img, 3))
        self.assertGreater(rotated_cw.shape[0], rotated_cw.shape[1])

        aligned, inliers, ok, rot_deg = align_to_reference.align_to_reference_auto_orient(
            rotated_cw, self.ref_img, min_inliers=50
        )
        self.assertTrue(ok)
        self.assertGreaterEqual(inliers, 50)
        self.assertEqual(rot_deg, 90)
        self.assertEqual(aligned.shape, self.ref_img.shape)

    def test_align_rotated_180_target(self):
        upside_down = np.ascontiguousarray(np.rot90(self.ref_img, 2))
        aligned, inliers, ok, rot_deg = align_to_reference.align_to_reference_auto_orient(
            upside_down, self.ref_img, min_inliers=50
        )
        self.assertTrue(ok)
        self.assertGreaterEqual(inliers, 50)
        self.assertEqual(rot_deg, 180)
        self.assertEqual(aligned.shape, self.ref_img.shape)

    def test_align_blank_image_fails_gracefully(self):
        blank = np.full((300, 400, 3), 240, dtype=np.uint8)
        aligned, inliers, ok, rot_deg = align_to_reference.align_to_reference_auto_orient(
            blank, self.ref_img, min_inliers=50
        )
        self.assertFalse(ok)
        self.assertLess(inliers, 50)
        self.assertEqual(rot_deg, 0)
        self.assertEqual(aligned.shape, blank.shape)


class TestMultiVariantPreparation(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.v1_path = str(Path(self.tmpdir.name) / "regions_1994.json")
        self.v2_path = str(Path(self.tmpdir.name) / "regions_1994_v2.json")
        Path(self.v1_path).write_text("{}", encoding="utf-8")
        Path(self.v2_path).write_text("{}", encoding="utf-8")
        self.dummy_img = np.zeros((40, 60, 3), dtype=np.uint8)

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_stops_on_first_successful_variant(self):
        calls = []

        def fake_prepare(image, regions_path=None, report=None, **kwargs):
            calls.append(regions_path)
            if report is not None:
                report.update({"attempted": True, "ok": True, "inliers": 512, "rotation_deg": 0})
            return np.full((40, 60, 3), 1, dtype=np.uint8)

        out_report = {}
        with patch.object(form137_ocr, "prepare_whole_image", side_effect=fake_prepare):
            aligned, win_path, rep = form137_ocr.prepare_whole_image_multi_variant(
                self.dummy_img,
                regions_paths=[self.v1_path, self.v2_path],
                report=out_report,
            )

        self.assertEqual(calls, [self.v1_path])
        self.assertEqual(win_path, self.v1_path)
        self.assertTrue(rep["ok"])
        self.assertEqual(out_report["inliers"], 512)
        self.assertEqual(int(aligned[0, 0, 0]), 1)

    def test_falls_back_to_second_variant_when_first_fails(self):
        calls = []

        def fake_prepare(image, regions_path=None, report=None, **kwargs):
            calls.append(regions_path)
            if regions_path == self.v1_path:
                report.update({"attempted": True, "ok": False, "inliers": 95, "rotation_deg": 0})
                return np.full((40, 60, 3), 1, dtype=np.uint8)
            report.update({"attempted": True, "ok": True, "inliers": 460, "rotation_deg": 270})
            return np.full((40, 60, 3), 2, dtype=np.uint8)

        out_report = {}
        with patch.object(form137_ocr, "prepare_whole_image", side_effect=fake_prepare):
            aligned, win_path, rep = form137_ocr.prepare_whole_image_multi_variant(
                self.dummy_img,
                regions_paths=[self.v1_path, self.v2_path],
                report=out_report,
            )

        self.assertEqual(calls, [self.v1_path, self.v2_path])
        self.assertEqual(win_path, self.v2_path)
        self.assertTrue(rep["ok"])
        self.assertEqual(out_report["inliers"], 460)
        self.assertEqual(out_report["rotation_deg"], 270)
        self.assertEqual(int(aligned[0, 0, 0]), 2)

    def test_picks_highest_inlier_candidate_when_all_variants_fail(self):
        def fake_prepare(image, regions_path=None, report=None, **kwargs):
            if regions_path == self.v1_path:
                report.update({"attempted": True, "ok": False, "inliers": 110, "rotation_deg": 0})
                return np.full((40, 60, 3), 1, dtype=np.uint8)
            report.update({"attempted": True, "ok": False, "inliers": 285, "rotation_deg": 90})
            return np.full((40, 60, 3), 2, dtype=np.uint8)

        out_report = {}
        with patch.object(form137_ocr, "prepare_whole_image", side_effect=fake_prepare):
            aligned, win_path, rep = form137_ocr.prepare_whole_image_multi_variant(
                self.dummy_img,
                regions_paths=[self.v1_path, self.v2_path],
                report=out_report,
            )

        self.assertEqual(win_path, self.v2_path)
        self.assertFalse(rep["ok"])
        self.assertEqual(out_report["inliers"], 285)
        self.assertEqual(int(aligned[0, 0, 0]), 2)

    def test_skips_missing_files_and_handles_no_existing_variants(self):
        missing_a = str(Path(self.tmpdir.name) / "missing_a.json")
        missing_b = str(Path(self.tmpdir.name) / "missing_b.json")

        def fake_prepare(image, regions_path=None, report=None, **kwargs):
            if report is not None:
                report.update({"attempted": False, "ok": False, "inliers": None, "detail": "missing"})
            return image

        out_report = {}
        with patch.object(form137_ocr, "prepare_whole_image", side_effect=fake_prepare):
            _, win_path, rep = form137_ocr.prepare_whole_image_multi_variant(
                self.dummy_img,
                regions_paths=[missing_a, missing_b],
                report=out_report,
            )

        self.assertEqual(win_path, missing_a)
        self.assertFalse(rep["ok"])
        self.assertEqual(out_report["detail"], "missing")


class TestBenchmarkHelpers(unittest.TestCase):
    def test_select_evenly_spaced(self):
        paths = [Path(f"IMG_{i:04d}.HEIC") for i in range(100)]
        picked = benchmark_sf10.select_evenly_spaced(paths, count=20)
        self.assertEqual(len(picked), 20)
        self.assertEqual(picked[0], paths[0])
        self.assertEqual(picked[-1], paths[-1])
        self.assertEqual(len(set(picked)), 20)
        # Deterministic across repeated calls
        self.assertEqual(picked, benchmark_sf10.select_evenly_spaced(paths, count=20))

    def test_select_evenly_spaced_edge_cases(self):
        self.assertEqual(benchmark_sf10.select_evenly_spaced([], count=20), [])

        short = [Path("a.HEIC"), Path("b.HEIC"), Path("c.HEIC")]
        self.assertEqual(benchmark_sf10.select_evenly_spaced(short, count=20), short)

        ten = [Path(f"{i}.HEIC") for i in range(10)]
        self.assertEqual(benchmark_sf10.select_evenly_spaced(ten, count=1), [ten[0]])
        self.assertEqual(benchmark_sf10.select_evenly_spaced(ten, count=2), [ten[0], ten[-1]])

    def test_levenshtein(self):
        self.assertEqual(benchmark_sf10._levenshtein("", ""), 0)
        self.assertEqual(benchmark_sf10._levenshtein("abc", ""), 3)
        self.assertEqual(benchmark_sf10._levenshtein("", "abcd"), 4)
        self.assertEqual(benchmark_sf10._levenshtein("LAGUNA", "LAGUNA"), 0)
        self.assertEqual(benchmark_sf10._levenshtein("cat", "cut"), 1)
        self.assertEqual(benchmark_sf10._levenshtein("cat", "cart"), 1)
        self.assertEqual(benchmark_sf10._levenshtein("kitten", "sitting"), 3)
        self.assertEqual(
            benchmark_sf10._levenshtein("ZABANAL, PEARLY", "ZABANAL PEARLY"),
            benchmark_sf10._levenshtein("ZABANAL PEARLY", "ZABANAL, PEARLY"),
        )


class TestPhase7ValidatorsAndHwrCleanup(unittest.TestCase):
    def test_validate_grade_sf10_repairs(self):
        cases = [
            ("7657", "76.57"),
            ("845757", "84.57"),
            ("82.2970", "82.29"),
            ("1981", "81"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                res = validators.validate_grade(raw)
                self.assertEqual(res["value"], expected)
                self.assertEqual(res["status"], validators.CORRECTED)

    def test_validate_school_year_space_and_duplicate_normalization(self):
        cases = [
            ("1990 19911991", "1990-1991"),
            ("1989 90", "1989-90"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                res = validators.validate_school_year(raw)
                self.assertEqual(res["value"], expected)
                self.assertEqual(res["status"], validators.CORRECTED)

    def test_validate_sex_strips_label_prefix(self):
        res = validators.validate_sex("Sex: Female")
        self.assertEqual(res["value"], "FEMALE")
        self.assertEqual(res["status"], validators.CORRECTED)

    def test_hwr_clean_output_numeric_and_year(self):
        self.assertEqual(hwr_trocr.clean_output("845757", field_type="numeric"), "8457")
        self.assertEqual(hwr_trocr.clean_output("84.5757", field_type="numeric"), "84.57")
        self.assertEqual(hwr_trocr.clean_output("108245090154", field_type="numeric"), "108245090154")
        self.assertEqual(hwr_trocr.clean_output("1990 19911991", field_type="year"), "1990-1991")
        self.assertEqual(hwr_trocr.clean_output("1989 90", field_type="year"), "1989-90")


if __name__ == "__main__":
    unittest.main()
