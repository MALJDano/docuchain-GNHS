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
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parent
if str(CV_DIR) not in sys.path:
    sys.path.insert(0, str(CV_DIR))

import align_to_reference
import benchmark_sf10
import form137_ocr
import hwr_trocr
import incremental_train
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


def _template_selection_module():
    """The module detect_document_template_era() imports classify_template from."""
    try:
        import CV.template_selection as ts
    except ImportError:
        import template_selection as ts
    return ts


class TestSF10EraDetection(unittest.TestCase):
    """Template detection is pixel-only (Phase 0): no filename cues, no
    thumbnail heuristic, no default era. 1994 is not in the pixel registry
    because no verified blank structural reference exists for it yet."""

    def test_detect_era_from_template_hint(self):
        # A hint naming a registered template is respected as-is.
        for era in ("2015", "2010", "2008", "2007", "1983"):
            with self.subTest(era=era):
                self.assertEqual(form137_ocr.detect_document_template_era(template_hint=era), era)
        # 1994 has no registered pixel reference, so a hint cannot select it.
        self.assertNotIn("1994", form137_ocr._TEMPLATE_REGIONS_FILE_BY_ERA)
        self.assertIsNone(form137_ocr.detect_document_template_era(template_hint="1994"))

    def test_detect_era_ignores_path_cues(self):
        # File and folder names (sf10/, reference stems, '1994' in the name)
        # must never decide the template: without pixels there is no answer.
        for path in (
            "backend/CV/Images/sf10/IMG_1800.HEIC",
            r"D:\uploads\sf10\renamed_scan.jpg",
            "IMG_1782.HEIC",
            "IMG_1825_scan.png",
            "form137_1994_copy.jpg",
        ):
            with self.subTest(path=path):
                self.assertIsNone(form137_ocr.detect_document_template_era(image_path=path))

    def test_detect_era_from_pixels_via_registration_classifier(self):
        ts = _template_selection_module()
        page = np.full((256, 256, 3), 220, dtype=np.uint8)
        page[20:60, 20:236] = 40
        matched = {"status": "matched", "template": "2010"}
        with patch.object(ts, "classify_template", return_value=matched) as classify:
            # The filename says 1994; the pixels decide.
            era = form137_ocr.detect_document_template_era(
                image_path="form137_1994_copy.jpg", image_bgr=page)
        self.assertEqual(era, "2010")
        classify.assert_called_once()
        self.assertIs(classify.call_args.args[0], page)
        # The removed thumbnail / filename helpers stay removed.
        self.assertFalse(hasattr(form137_ocr, "_get_template_thumbnails"))
        self.assertFalse(hasattr(form137_ocr, "_TEMPLATE_ERA_BY_REF"))

    def test_detect_era_no_default_when_no_match(self):
        ts = _template_selection_module()
        blank = np.zeros((128, 128, 3), dtype=np.uint8)
        unidentified = {"status": "unidentified", "template": None}
        with patch.object(ts, "classify_template", return_value=unidentified):
            # No guess and no '2015' default: an unidentified page stays unidentified.
            self.assertIsNone(
                form137_ocr.detect_document_template_era(image_path="mystery.jpg", image_bgr=blank))

    def test_infer_template_era_removed_regions_mapping_kept(self):
        # Era inference from file names / detector predictions was removed.
        self.assertFalse(hasattr(form137_ocr, "_infer_template_era"))
        ts = _template_selection_module()
        # A regions file maps to a template only through the registry.
        self.assertEqual(ts.template_for_regions_path("backend/CV/regions_2015_tight.json"), "2015")
        self.assertIsNone(ts.template_for_regions_path("backend/CV/regions_1994.json"))
        self.assertIsNone(ts.template_for_regions_path("custom_1994_template.json"))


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
    """SF10 repairs are semantic corrections, so they are SUGGESTED for
    review (value None, status CORRECTED, suggestion set), never applied."""

    def assert_suggested(self, res, expected):
        self.assertIsNone(res["value"], "a semantic repair must not be applied")
        self.assertEqual(res["status"], validators.CORRECTED)
        self.assertEqual(res["suggestion"], expected)
        self.assertIn("requires review", res["reason"])

    def test_validate_grade_sf10_repairs(self):
        cases = [
            ("7657", "76.57"),
            ("845757", "84.57"),
            ("82.2970", "82.29"),
            ("1981", "81"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assert_suggested(validators.validate_grade(raw), expected)

    def test_validate_school_year_space_and_duplicate_normalization(self):
        cases = [
            ("1990 19911991", "1990-1991"),
            ("1989 90", "1989-90"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assert_suggested(validators.validate_school_year(raw), expected)

    def test_validate_sex_strips_label_prefix(self):
        # The printed 'Sex:' label is formatting, not content: normalized, applied.
        res = validators.validate_sex("Sex: Female")
        self.assertEqual(res["value"], "FEMALE")
        self.assertEqual(res["status"], validators.NORMALIZED)
        res_m = validators.validate_sex("SEX. m")
        self.assertEqual(res_m["value"], "MALE")
        self.assertEqual(res_m["status"], validators.NORMALIZED)

    def test_hwr_clean_output_numeric_and_year(self):
        self.assertEqual(hwr_trocr.clean_output("845757", field_type="numeric"), "8457")
        self.assertEqual(hwr_trocr.clean_output("84.5757", field_type="numeric"), "84.57")
        self.assertEqual(hwr_trocr.clean_output("000000123456", field_type="numeric"), "000000123456")
        self.assertEqual(hwr_trocr.clean_output("1990 19911991", field_type="year"), "1990-1991")
        self.assertEqual(hwr_trocr.clean_output("1989 90", field_type="year"), "1989-90")


class TestRound3ValidatorsFuzzy(unittest.TestCase):
    def test_normalize_month_token_and_validate_date(self):
        self.assertEqual(validators._normalize_month_token("Febuary"), "FEBRUARY")
        self.assertEqual(validators._normalize_month_token("Janury"), "JANUARY")
        self.assertEqual(validators._normalize_month_token("Septmber"), "SEPTEMBER")
        self.assertEqual(validators._normalize_month_token("Novmber"), "NOVEMBER")
        self.assertEqual(validators._normalize_month_token("Sept."), "SEPTEMBER")
        self.assertIsNone(validators._normalize_month_token("Maria"))

        # A misspelled month is a reading, not a format fix: suggested only.
        res_fixed = validators.validate_date("Febuary 14, 1995")
        self.assertIsNone(res_fixed["value"])
        self.assertEqual(res_fixed["status"], validators.CORRECTED)
        self.assertEqual(res_fixed["suggestion"], "FEBRUARY 14, 1995")

        res_valid = validators.validate_date("OCTOBER 30, 1995")
        self.assertEqual(res_valid["value"], "OCTOBER 30, 1995")
        self.assertEqual(res_valid["status"], validators.VALID)

        # A name in the month position is never accepted as a date.
        res_bad = validators.validate_date("Maria 12, 1995")
        self.assertIsNone(res_bad["value"])
        self.assertNotIn(res_bad["status"], (validators.VALID, validators.NORMALIZED))

    def test_fuzzy_match_division_and_unknown_place_preservation(self):
        self.assertIn("LAGUNA", validators.DEPED_DIVISIONS)
        self.assertIn("CAMARINES SUR", validators.DEPED_DIVISIONS)

        for noisy in ("LUNAAG", "LUNAIER"):
            matched = validators._fuzzy_match_division(noisy)
            self.assertIsNotNone(matched)
            self.assertEqual(matched[0], "LAGUNA")

        cav = validators._fuzzy_match_division("CAVTE")
        self.assertIsNotNone(cav)
        self.assertEqual(cav[0], "CAVITE")

        # Snapping onto the division list is suggested, not applied.
        div_res = validators.validate_division("Lunaag")
        self.assertIsNone(div_res["value"])
        self.assertEqual(div_res["status"], validators.CORRECTED)
        self.assertEqual(div_res["suggestion"], "LAGUNA")

        for unknown_place in ("Lucena", "Caloocan", "Bataan"):
            with self.subTest(place=unknown_place):
                p_res = validators.validate_place(unknown_place)
                self.assertEqual(p_res["value"], unknown_place)
                self.assertEqual(p_res["status"], validators.VALID)

    def test_normalize_school_tokens_and_validate_school(self):
        norm, changed = validators._normalize_school_tokens("Gulod Barngay High Shcool")
        self.assertTrue(changed)
        self.assertEqual(norm, "Gulod Barangay High School")

        norm2, changed2 = validators._normalize_school_tokens("Cabuyao Natonal High School")
        self.assertTrue(changed2)
        self.assertEqual(norm2, "Cabuyao National High School")

        # Division names like Batangas must not be rewritten into Barangay
        norm_div, changed_div = validators._normalize_school_tokens("Batangas National High School")
        self.assertFalse(changed_div)
        self.assertEqual(norm_div, "Batangas National High School")

        # Term normalization changes the name: suggested, not applied.
        s_res = validators.validate_school("Cabuyao Natonal High School")
        self.assertIsNone(s_res["value"])
        self.assertEqual(s_res["status"], validators.CORRECTED)
        self.assertEqual(s_res["suggestion"], "Cabuyao National High School")


class TestRound3HwrDefaultsAndStage3Skip(unittest.TestCase):
    def test_default_finetuned_points_to_round_003(self):
        self.assertTrue(
            hwr_trocr._DEFAULT_FINETUNED.replace("\\", "/").endswith("model_store/round_003"),
            f"Unexpected _DEFAULT_FINETUNED: {hwr_trocr._DEFAULT_FINETUNED}",
        )

    def _run_hwr_with_mocks(self, model_name, field_type, field_name, decoded_text):
        captured_kwargs = {}

        class _FakeNoGrad:
            def __enter__(self):
                return None

            def __exit__(self, *args):
                return False

        fake_torch = types.ModuleType("torch")
        fake_torch.no_grad = lambda: _FakeNoGrad()

        fake_pixel_values = MagicMock()
        fake_pixel_values.to.return_value = fake_pixel_values
        fake_proc = MagicMock()
        fake_proc.return_value = types.SimpleNamespace(pixel_values=fake_pixel_values)
        fake_proc.batch_decode.return_value = [decoded_text]

        fake_param = types.SimpleNamespace(device="cpu")
        fake_model = MagicMock()
        fake_model.parameters.return_value = iter([fake_param])

        def fake_generate(pixel_values, **kwargs):
            captured_kwargs.update(kwargs)
            return [[1, 2, 3]]

        fake_model.generate.side_effect = fake_generate
        mock_repair = MagicMock(return_value={"value": "REPAIRED_MOCK"})
        fake_corr_mod = types.ModuleType("training.train_ocr_corrector")
        fake_corr_mod.repair_with_recognition_model = mock_repair

        dummy_crop = np.full((32, 96, 3), 240, dtype=np.uint8)
        with patch.dict("os.environ", {"RENDER": "", "LIGHTWEIGHT_HWR": "false"}), patch.dict(
            "sys.modules",
            {
                "torch": fake_torch,
                "training.train_ocr_corrector": fake_corr_mod,
                "CV.training.train_ocr_corrector": fake_corr_mod,
            },
        ), patch.object(hwr_trocr, "load_model", return_value=(fake_proc, fake_model)), patch.object(
            hwr_trocr, "preprocess_handwritten", return_value=dummy_crop
        ):
            out = hwr_trocr.run_hwr(
                dummy_crop,
                model_name=model_name,
                field_type=field_type,
                field_name=field_name,
            )
        return out, captured_kwargs, mock_repair

    def test_run_hwr_finetuned_decoding_defaults_and_skips_stage3(self):
        out_num, kw_num, rep_num = self._run_hwr_with_mocks(
            hwr_trocr.FINETUNED_MODEL, "numeric", "general_average", "84.57"
        )
        self.assertEqual(out_num["value"], "84.57")
        self.assertEqual(kw_num["repetition_penalty"], 1.0)
        self.assertEqual(kw_num["num_beams"], 4)
        self.assertEqual(kw_num["no_repeat_ngram_size"], 0)
        self.assertEqual(kw_num["max_new_tokens"], 16)
        rep_num.assert_not_called()

        _, kw_year, rep_year = self._run_hwr_with_mocks(
            hwr_trocr.FINETUNED_MODEL, "year", "school_year", "1994-1995"
        )
        self.assertEqual(kw_year["repetition_penalty"], 1.0)
        self.assertEqual(kw_year["num_beams"], 4)
        self.assertEqual(kw_year["no_repeat_ngram_size"], 3)
        self.assertEqual(kw_year["max_new_tokens"], 16)
        rep_year.assert_not_called()

        _, kw_txt, rep_txt = self._run_hwr_with_mocks(
            hwr_trocr.FINETUNED_MODEL, "text", "school", "GULOD NHS"
        )
        self.assertEqual(kw_txt["repetition_penalty"], 1.0)
        self.assertEqual(kw_txt["num_beams"], 4)
        self.assertEqual(kw_txt["no_repeat_ngram_size"], 3)
        self.assertEqual(kw_txt["max_new_tokens"], 28)
        rep_txt.assert_not_called()

    def test_run_hwr_baseline_has_no_stage3_repair(self):
        # Phase 0: every value comes from the engine reading THIS crop. The
        # Stage 3 recognition model (a trained .pkl) is never consulted, so
        # its output cannot replace what TrOCR read.
        out, kw, rep = self._run_hwr_with_mocks(
            hwr_trocr.BASELINE_MODEL, "text", "school", "GULOD NHS"
        )
        self.assertNotIn("repetition_penalty", kw)
        self.assertEqual(kw["max_new_tokens"], 28)
        rep.assert_not_called()
        self.assertEqual(out["raw"], "GULOD NHS")
        self.assertEqual(out["value"], hwr_trocr.clean_output("GULOD NHS", field_type="text"))
        self.assertNotEqual(out["value"], "REPAIRED_MOCK")
        self.assertEqual(out["engine"], "trocr")
        self.assertEqual(out["engine_status"], "ran")


class _FakeTensor:
    """Minimal numpy-backed tensor stub for testing _collate_trocr_batch without PyTorch."""

    def __init__(self, arr):
        self.arr = np.array(arr, copy=True)

    @property
    def shape(self):
        return self.arr.shape

    def new_zeros(self, shape):
        return _FakeTensor(np.zeros(shape, dtype=self.arr.dtype))

    def clone(self):
        return _FakeTensor(self.arr.copy())

    def masked_fill_(self, mask, value):
        self.arr[mask] = value
        return self

    def __eq__(self, other):
        return self.arr == other

    def __getitem__(self, key):
        res = self.arr[key]
        return _FakeTensor(res) if isinstance(res, np.ndarray) else res

    def __setitem__(self, key, val):
        self.arr[key] = val.arr if isinstance(val, _FakeTensor) else val

    def tolist(self):
        return self.arr.tolist()


class TestIncrementalTrainHelpers(unittest.TestCase):
    def test_cached_dataset_caches_after_first_lookup(self):
        calls = []

        class _SpyDataset:
            def __len__(self):
                return 2

            def __getitem__(self, idx):
                calls.append(idx)
                return {"idx": idx, "val": idx * 10}

        cds = incremental_train._CachedDataset(_SpyDataset())
        self.assertEqual(len(cds), 2)
        self.assertEqual(cds[0]["val"], 0)
        self.assertEqual(cds[1]["val"], 10)
        self.assertEqual(cds[0]["val"], 0)
        self.assertEqual(cds[1]["val"], 10)
        self.assertEqual(cds[0]["val"], 0)
        self.assertEqual(calls, [0, 1])

    def test_collate_trocr_batch_builds_shifted_decoder_input_ids(self):
        try:
            import torch
            tensor_fn = torch.tensor
            modules_patch = {}
        except ImportError:
            fake_torch = types.ModuleType("torch")
            fake_torch.stack = lambda items: _FakeTensor(np.stack([x.arr for x in items], axis=0))
            tensor_fn = _FakeTensor
            modules_patch = {"torch": fake_torch}

        features = [
            {
                "pixel_values": tensor_fn(np.zeros((3, 4, 4), dtype=np.float32)),
                "labels": tensor_fn([10, 25, 2, -100, -100]),
            },
            {
                "pixel_values": tensor_fn(np.ones((3, 4, 4), dtype=np.float32)),
                "labels": tensor_fn([10, 44, 55, 2, -100]),
            },
        ]

        with patch.dict("sys.modules", modules_patch):
            batch = incremental_train._collate_trocr_batch(
                features, pad_token_id=1, decoder_start_token_id=0
            )

        self.assertEqual(tuple(batch["pixel_values"].shape), (2, 3, 4, 4))
        self.assertEqual(
            batch["labels"].tolist(),
            [[10, 25, 2, -100, -100], [10, 44, 55, 2, -100]],
        )
        self.assertEqual(
            batch["decoder_input_ids"].tolist(),
            [[0, 10, 25, 2, 1], [0, 10, 44, 55, 2]],
        )


if __name__ == "__main__":
    unittest.main()
