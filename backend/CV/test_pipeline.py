#!/usr/bin/env python3
"""
Test Suite for Form 137 OCR Pipeline
======================================
Tests end-to-end extraction and field validation across available form templates.
"""

import unittest
import os
import sys
from pathlib import Path

# Add backend/CV to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from form137_ocr import load_regions, process_image
from export_form137 import to_target_schema
from validators import validate_lrn, validate_school_year, validate_grade, validate_name

class TestForm137Pipeline(unittest.TestCase):

    def test_validators(self):
        # LRN
        self.assertEqual(validate_lrn("108245090154")["status"], "exact")
        self.assertEqual(validate_lrn("10824509015")["status"], "suspicious")

        # School year
        self.assertEqual(validate_school_year("2015-2016")["status"], "exact")
        self.assertEqual(validate_school_year("2015-16")["status"], "exact")

        # Grade
        self.assertEqual(validate_grade("82")["status"], "exact")
        self.assertEqual(validate_grade("78.20")["status"], "exact")
        self.assertEqual(validate_grade("1981")["status"], "corrected")

        # Name
        self.assertEqual(validate_name("ZABANAL, PEARLY")["status"], "exact")
        self.assertEqual(validate_name("Attendance 400 000 Illinois")["status"], "suspicious")

    def test_end_to_end_2015(self):
        img_path = "backend/CV/Images/IMG_0958.HEIC"
        reg_path = "backend/CV/regions_2015_tight.json"

        if not os.path.exists(img_path) or not os.path.exists(reg_path):
            self.skipTest("Sample image or region file missing")

        try:
            import transformers
            import torch
        except ImportError:
            self.skipTest("TrOCR dependencies (torch, transformers) not installed")

        regions = load_regions(reg_path)
        res = process_image(img_path, regions, regions_path=reg_path, enable_hwr=True, reference_dir="backend/CV/Images")
        schema = to_target_schema(res)

        self.assertIsNotNone(schema.get("student_name"))
        self.assertIsNotNone(schema.get("lrn"))
        self.assertEqual(schema.get("general_average"), "82")
        self.assertEqual(schema.get("school_year"), "2015-2016")

if __name__ == "__main__":
    unittest.main()
