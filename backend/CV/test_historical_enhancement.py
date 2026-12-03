#!/usr/bin/env python3
"""
Test Suite for Historical Form 137 Document Recognition & Digital Restoration
=============================================================================
Tests PreP-OCR median fusion, morphological background division, blue-channel contrast,
Sauvola adaptive binarization, unsharp masking, physical ink density gating,
DepEd gazetteer fuzzy matching, confusion matrix repair, and Stage 2 escalation.
"""

import os
import sys
import unittest
from pathlib import Path
from unittest import mock
import numpy as np
import cv2

# Ensure backend/CV is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from form137_ocr import (
    flatten_background_division,
    extract_blue_channel_contrast,
    sauvola_binarize,
    unsharp_mask,
    prep_multidirectional_median_fusion,
    check_ink_density_gate,
    adaptive_crop_with_centering,
    process_image,
    suppress_horizontal_rulings,
    preprocess_typewriter,
)
from table_extract import extract_subjects_open_grid, clean_subject_name
import validators
from validators import (
    validate_lrn,
    validate_grade,
    validate_school,
    validate_place,
    validate_school_year,
    validate_sex,
    validate_date,
    validate_grade_level,
    rank_and_arbitrate_candidates,
    needs_review,
    _levenshtein_distance,
)


class TestHistoricalEnhancement(unittest.TestCase):

    def setUp(self):
        # Create a synthetic 100x200 crop with a crease shadow and character strokes
        self.crop = np.full((100, 200, 3), 220, dtype=np.uint8)
        # Add a dark diagonal wrinkle shadow
        cv2.line(self.crop, (10, 10), (180, 80), (130, 130, 130), thickness=6)
        # Add character strokes (black ink)
        cv2.putText(self.crop, "85", (50, 65), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (20, 20, 20), 3)

    def test_flatten_background_division(self):
        flattened = flatten_background_division(self.crop, kernel_size=25)
        self.assertEqual(flattened.shape, self.crop.shape)
        self.assertEqual(flattened.dtype, np.uint8)
        # Background division normalizes illumination towards 255
        self.assertGreater(np.mean(flattened), 180)

    def test_extract_blue_channel_contrast(self):
        # Synthetic yellowed paper: R=240, G=230, B=160
        aged_crop = np.zeros((80, 120, 3), dtype=np.uint8)
        aged_crop[:, :] = [160, 230, 240]  # BGR order
        # Graphite stroke: BGR = (50, 50, 50)
        cv2.line(aged_crop, (20, 40), (100, 40), (50, 50, 50), thickness=3)

        blue_enhanced = extract_blue_channel_contrast(aged_crop)
        self.assertEqual(blue_enhanced.shape, aged_crop.shape)
        # Verify blue channel contrast enhances stroke separation
        gray = cv2.cvtColor(blue_enhanced, cv2.COLOR_BGR2GRAY)
        self.assertLess(np.min(gray), 100)

    def test_sauvola_binarize(self):
        gray = cv2.cvtColor(self.crop, cv2.COLOR_BGR2GRAY)
        binarized = sauvola_binarize(gray, window_size=25, k=0.2)
        self.assertEqual(binarized.shape, gray.shape)
        # Binarized should only contain 0 and 255 values
        unique_vals = set(np.unique(binarized))
        self.assertTrue(unique_vals.issubset({0, 255}))
        # Character strokes should be preserved as 0 (dark text on white bg)
        self.assertIn(0, unique_vals)

    def test_unsharp_mask(self):
        sharpened = unsharp_mask(self.crop, sigma=1.5, strength=1.5)
        self.assertEqual(sharpened.shape, self.crop.shape)
        # Edges should be sharpened without clipping artifacts
        self.assertTrue(np.all((sharpened >= 0) & (sharpened <= 255)))

    def test_prep_multidirectional_median_fusion(self):
        fused = prep_multidirectional_median_fusion(self.crop)
        self.assertEqual(fused.shape, self.crop.shape)
        # Median fusion smooths out directional crease anomalies
        self.assertIsInstance(fused, np.ndarray)

    def test_ink_density_gate(self):
        # 1. Empty crop (all white) -> Should be rejected
        white_crop = np.full((100, 100), 255, dtype=np.uint8)
        gate_empty = check_ink_density_gate(white_crop)
        self.assertFalse(gate_empty["valid"])
        self.assertIn("empty", gate_empty["reason"])

        # 2. Oversaturated dark blob (wrinkle crease / fold smudge > 85%) -> Should be rejected
        dark_crop = np.full((100, 100), 20, dtype=np.uint8)
        gate_dark = check_ink_density_gate(dark_crop)
        self.assertFalse(gate_dark["valid"])
        self.assertIn("excessive", gate_dark["reason"])

        # 3. Legitimate text crop -> Should pass
        gate_valid = check_ink_density_gate(self.crop)
        self.assertTrue(gate_valid["valid"])

    def test_adaptive_crop_with_centering(self):
        img = np.ones((500, 800, 3), dtype=np.uint8)
        # Normalized bounding box
        region_norm = {"coordinates": [0.2, 0.3, 0.4, 0.5], "unit": "fraction"}
        crop_norm = adaptive_crop_with_centering(img, region_norm, margin_x=0.10, margin_y=0.10)
        # Baseline crop width would be 0.20 * 800 = 160 px; expanded (+20% of bw) should be ~192 px
        self.assertGreaterEqual(crop_norm.shape[1], 160)

        # Pixel bounding box
        region_px = {"coordinates": [100, 100, 200, 200], "unit": "pixel"}
        crop_px = adaptive_crop_with_centering(img, region_px, margin_x=0.10, margin_y=0.10)
        self.assertGreater(crop_px.shape[0], 100)
        self.assertGreater(crop_px.shape[1], 100)

    def test_prep_ocr_confusion_matrix_repair(self):
        # PreP-OCR character confusion in LRN: 'O' -> '0', 'l'/'I' -> '1', 'S' -> '5'
        # (synthetic LRN). Repairs are SUGGESTIONS: value stays None, the
        # original text is preserved, and the field is not auto-accepted.
        confused_lrn = "1234S6789OI2"
        lrn_res = validate_lrn(confused_lrn)
        self.assertEqual(lrn_res["status"], "corrected")
        self.assertIsNone(lrn_res["value"])
        self.assertEqual(lrn_res["suggestion"], "123456789012")
        self.assertEqual(lrn_res["raw"], confused_lrn)
        self.assertTrue(needs_review(lrn_res["status"]))

        # Confusion in Grade: '8O.5' -> '80.5'
        confused_grade = "8O.5"
        grade_res = validate_grade(confused_grade)
        self.assertEqual(grade_res["status"], "corrected")
        self.assertIsNone(grade_res["value"])
        self.assertEqual(grade_res["suggestion"], "80.5")

    def test_deped_gazetteer_fuzzy_matching(self):
        # Levenshtein distance check
        self.assertEqual(_levenshtein_distance("TAWOG", "TAWOG"), 0)
        self.assertEqual(_levenshtein_distance("CABUYAO", "CABYAO"), 1)
        self.assertEqual(_levenshtein_distance("LAGUNA", "LAGUNAA"), 1)

        # Faded photocopy misread of a gazetteer entry (edit distance 2). The
        # gazetteer is patched with a SYNTHETIC school so this test does not
        # depend on reference-list contents (privacy cleanup 2026-12-02).
        faded_school = "SYNTHETIC HIG SCHOL"
        # Gazetteer near-matches are suggestions only: the recognized text is
        # never overwritten with a reference-list entry.
        with mock.patch.object(validators, "DEPED_GAZETTEER", ["SYNTHETIC HIGH SCHOOL", "CAMARINES SUR"]):
            school_res = validate_school(faded_school)
        self.assertEqual(school_res["status"], "corrected")
        self.assertIsNone(school_res["value"])
        self.assertEqual(school_res["suggestion"], "SYNTHETIC HIGH SCHOOL")
        self.assertEqual(school_res["raw"], faded_school)

        # Faded photocopy misread of division 'CAMARINES SUR' -> 'CAMARINES SR' (edit distance 1)
        place_res = validate_place("CAMARINES SR")
        self.assertEqual(place_res["status"], "corrected")
        self.assertIsNone(place_res["value"])
        self.assertEqual(place_res["suggestion"], "CAMARINES SUR")

    def test_multi_candidate_arbitration(self):
        candidates = [
            {
                "value": "8O",
                "confidence": 45.0,
                "validation_status": "suspicious",
                "needs_review": True,
                "method": "baseline_tesseract",
            },
            {
                "value": "80",
                "confidence": 88.0,
                "validation_status": "exact",
                "needs_review": False,
                "method": "prep_ocr_median",
            },
        ]
        best = rank_and_arbitrate_candidates(candidates)
        self.assertEqual(best["value"], "80")
        self.assertEqual(best["method"], "prep_ocr_median")
        self.assertFalse(best["needs_review"])

    def test_stage2_adaptive_escalation(self):
        # Test synthetic image through process_image
        test_img_path = "backend/CV/test_synth_doc.png"
        synth_doc = np.full((400, 600, 3), 245, dtype=np.uint8)
        # Add faint text
        cv2.putText(synth_doc, "85", (120, 140), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (60, 60, 60), 2)
        cv2.imwrite(test_img_path, synth_doc)

        regions = {
            "general_average": {
                "coordinates": [0.15, 0.20, 0.40, 0.45],
                "type": "printed",
                "unit": "fraction",
                "data_type": "grade",
            }
        }

        try:
            res = process_image(test_img_path, regions, apply_orientation_fix=False, auto_restore=True)
            self.assertIn("general_average", res["fields"])
            gen_field = res["fields"]["general_average"]
            self.assertIn("stage", gen_field)
            self.assertIn("restored", gen_field)
        finally:
            if os.path.exists(test_img_path):
                os.remove(test_img_path)

    def test_suppress_horizontal_rulings(self):
        # Create a binary image (0 = bg, 255 = ink)
        # Dimensions: height 60, width 120
        binary = np.zeros((60, 120), dtype=np.uint8)
        # Horizontal underline at y=35 spanning x=10..110
        binary[35, 10:110] = 255
        # Vertical character stem at x=50 spanning y=15..50 (crosses underline)
        binary[15:50, 50] = 255

        # Suppress horizontal ruling with protect_vertical_stems=True
        cleaned = suppress_horizontal_rulings(binary, min_line_width=25, protect_vertical_stems=True)

        # The underline far away from the vertical stem (e.g. x=90, y=35) should be suppressed (0)
        self.assertEqual(cleaned[35, 90], 0)
        # The vertical stem above the underline (x=50, y=25) should be intact (255)
        self.assertEqual(cleaned[25, 50], 255)
        # The junction / intersection area at (x=50, y=35) should be preserved
        self.assertEqual(cleaned[35, 50], 255)

    def test_preprocess_typewriter(self):
        # Create synthetic typewriter crop with degraded text and underline
        roi = np.full((80, 200, 3), 210, dtype=np.uint8)
        # Add horizontal pre-printed line
        cv2.line(roi, (10, 50), (190, 50), (40, 40, 40), 1)
        # Add text characters crossing or sitting on line
        cv2.putText(roi, "SANTOS", (20, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2)

        processed = preprocess_typewriter(roi)
        self.assertEqual(processed.shape[:2], roi.shape[:2])
        # Output should be uint8 single-channel
        self.assertEqual(processed.dtype, np.uint8)
        # Black ink (<= 50) on white background (>= 200)
        self.assertLess(np.min(processed), 50)
        self.assertGreater(np.max(processed), 200)

    def test_extract_subjects_open_grid(self):
        # Create an open-grid crop (no vertical lines) with 2 subject rows
        # Image size: 240 height x 300 width
        table_crop = np.full((240, 300, 3), 255, dtype=np.uint8)

        # Draw horizontal ruling lines at row boundaries (semi-ruled)
        for y in [40, 95, 150, 205]:
            cv2.line(table_crop, (0, y), (300, y), (180, 180, 180), 1)

        # Add text in row 1: y ~ 70
        cv2.putText(table_crop, "ENGLISH I", (15, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
        cv2.putText(table_crop, "85", (160, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)

        # Add text in row 2: y ~ 125
        cv2.putText(table_crop, "FILIPINO I", (15, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)
        cv2.putText(table_crop, "83", (160, 130), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)

        # Mock recognize callback
        def mock_recognize(cell):
            if cell.shape[1] < 120:
                # Grade column
                return {"value": "85"}
            else:
                # Subject column
                return {"value": "ENGLISH I"}

        result = extract_subjects_open_grid(
            table_crop,
            mock_recognize,
            col_ranges=[[0.0, 0.50], [0.50, 0.85]],
            min_row_height=25,
        )

        self.assertEqual(result["method"], "open_grid_projection")
        self.assertGreaterEqual(len(result["subjects"]), 2)
        subject_names = [s["name"] for s in result["subjects"]]
        self.assertTrue(any("ENGLISH" in s for s in subject_names))



    def test_school_year_prep_ocr_repair(self):
        # 1. Optical confusion 'O' -> '0'
        res1 = validate_school_year("2OO8-2OO9")
        self.assertEqual(res1["status"], "corrected")
        self.assertIsNone(res1["value"])
        self.assertEqual(res1["suggestion"], "2008-2009")

        # 2. Optical confusion 'B' -> '8'
        res2 = validate_school_year("19B3-84")
        self.assertEqual(res2["status"], "corrected")
        self.assertIsNone(res2["value"])
        self.assertEqual(res2["suggestion"], "1983-84")

    def test_validate_sex(self):
        self.assertEqual(validate_sex("FEMALE")["status"], "exact")
        self.assertEqual(validate_sex("female")["value"], "FEMALE")
        self.assertEqual(validate_sex("F.")["value"], "FEMALE")
        self.assertEqual(validate_sex("MALE")["status"], "exact")
        self.assertEqual(validate_sex("m")["value"], "MALE")
        self.assertTrue(validate_sex("invalid_text")["status"] in ("suspicious", "invalid"))

    def test_validate_date(self):
        self.assertEqual(validate_date("JANUARY 2, 2000")["status"], "exact")
        # Letter-digit confusion in a date is suggested, never applied
        res_conf = validate_date("JANUARY 2O, 2OO0")
        self.assertIsNone(res_conf["value"])
        self.assertEqual(res_conf["suggestion"], "JANUARY 20, 2000")
        self.assertEqual(res_conf["status"], "corrected")
        # ISO format
        self.assertEqual(validate_date("2000-01-02")["status"], "exact")

    def test_validate_grade_level(self):
        self.assertEqual(validate_grade_level("First Year")["status"], "exact")
        self.assertEqual(validate_grade_level("1st Year")["value"], "First Year")
        self.assertEqual(validate_grade_level("Grade 10")["status"], "exact")
        self.assertEqual(validate_grade_level("fourth year")["value"], "Fourth Year")

    def test_clean_subject_name(self):
        # Strips leading bullets and asterisks
        self.assertEqual(clean_subject_name("*Araling Panlipunan"), "ARALING PANLIPUNAN")
        self.assertEqual(clean_subject_name("• FILIPINO I"), "FILIPINO I")
        self.assertEqual(clean_subject_name("ENGLISH"), "ENGLISH")
        # Fuzzy recovers typo in DepEd subject
        self.assertEqual(clean_subject_name("MATHEMETICS"), "MATHEMATICS")

    def test_deskew_fast_ink_mask(self):
        from form137_ocr import deskew
        # Clean white document with horizontal line
        doc = np.full((300, 400), 255, dtype=np.uint8)
        cv2.line(doc, (50, 150), (350, 150), 0, 2)
        res = deskew(doc)
        self.assertEqual(res.shape, doc.shape)

if __name__ == "__main__":
    unittest.main()
