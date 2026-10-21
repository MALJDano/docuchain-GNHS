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

    def test_to_target_schema_with_provisional_metadata(self):
        mock_result = {
            "fields": {
                "student_name": {
                    "value": "DELA CRUZ, JUAN",
                    "raw": "DELA CRUZ, JUAN",
                    "confidence": 92.5,
                    "validation_status": "exact",
                    "needs_review": False,
                    "reason": None,
                    "method": "trocr",
                    "restored": False,
                },
                "lrn": {
                    "value": "108245090154",
                    "raw": "108245090154",
                    "confidence": 54.2,
                    "validation_status": "low_confidence",
                    "needs_review": True,
                    "reason": "OCR confidence 54.2% below 60%",
                    "method": "tesseract",
                    "restored": False,
                },
                "general_average": {
                    "value": "88",
                    "raw": "88",
                    "confidence": 85.0,
                    "validation_status": "exact",
                    "needs_review": False,
                    "reason": None,
                    "method": "tesseract",
                    "restored": True,
                },
            }
        }

        schema = to_target_schema(mock_result)

        # Standard safety: low-confidence LRN must be nulled in root schema
        self.assertEqual(schema["student_name"], "DELA CRUZ, JUAN")
        self.assertIsNone(schema["lrn"])
        self.assertEqual(schema["general_average"], "88")
        self.assertIn("lrn", schema["verification_required"])
        self.assertIn("general_average", schema["restored_fields"])

        # Provisional metadata retained for human-in-the-loop review
        meta = schema.get("field_metadata", {})
        self.assertIn("lrn", meta)
        self.assertEqual(meta["lrn"]["provisional_value"], "108245090154")
        self.assertEqual(meta["lrn"]["confidence"], 54.2)
        self.assertTrue(meta["lrn"]["needs_review"])
        self.assertEqual(meta["lrn"]["validation_status"], "low_confidence")

        # Verified metadata
        self.assertEqual(meta["student_name"]["provisional_value"], "DELA CRUZ, JUAN")
        self.assertFalse(meta["student_name"]["needs_review"])
        self.assertTrue(meta["general_average"]["restored"])

        # Missing region handling
        self.assertIn("school", meta)
        self.assertIsNone(meta["school"]["provisional_value"])
        self.assertEqual(meta["school"]["validation_status"], "missing_region")

    def test_auto_computed_general_average(self):
        mock_result = {
            "fields": {
                "subjects": {
                    "value": [
                        {"name": "ENGLISH I", "grade": "85"},
                        {"name": "FILIPINO I", "grade": "83"},
                        {"name": "MATHEMATICS I", "grade": "84"},
                        {"name": "SCIENCE I", "grade": "84"},
                    ],
                    "raw": "...",
                    "confidence": 85.0,
                    "validation_status": "exact",
                    "needs_review": False,
                }
            }
        }
        schema = to_target_schema(mock_result)

        # In root schema, general_average is None until human confirms
        self.assertIsNone(schema["general_average"])
        # Flagged in verification_required
        self.assertIn("general_average", schema["verification_required"])
        # Populated in field_metadata with calculated arithmetic mean (84)
        meta = schema["field_metadata"]["general_average"]
        self.assertEqual(meta["provisional_value"], "84")
        self.assertEqual(meta["validation_status"], "computed")
        self.assertTrue(meta["needs_review"])
        self.assertIn("Auto-computed", meta["reason"])

    def test_historical_fields_mapping(self):
        mock_result = {
            "fields": {
                "student_name": {
                    "value": "NAELGA, ROWEGINE M.",
                    "raw": "NAELGA, ROWEGINE M.",
                    "confidence": 88.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "school": {
                    "value": "TAWOG HIGH SCHOOL",
                    "raw": "TAWOG HIGH SCHOOL",
                    "confidence": 91.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "date_of_birth": {
                    "value": "OCTOBER 30, 1995",
                    "raw": "OCTOBER 30, 1995",
                    "confidence": 86.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "place_of_birth": {
                    "value": "CALOOCAN CITY",
                    "raw": "CALOOCAN CITY",
                    "confidence": 89.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "sex": {
                    "value": "FEMALE",
                    "raw": "FEMALE",
                    "confidence": 95.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
            }
        }
        schema = to_target_schema(mock_result)
        self.assertEqual(schema["student_name"], "NAELGA, ROWEGINE M.")
        self.assertEqual(schema["school"], "TAWOG HIGH SCHOOL")
        self.assertEqual(schema["birth_date"], "OCTOBER 30, 1995")
        self.assertEqual(schema["place_of_birth"], "CALOOCAN CITY")
        self.assertEqual(schema["sex"], "FEMALE")



    def test_export_schema_with_division_district_sex(self):
        mock_result = {
            "fields": {
                "student_name": {"value": "DELA CRUZ, JUAN", "raw": "DELA CRUZ, JUAN", "confidence": 90.0, "validation_status": "exact", "needs_review": False},
                "sex": {"value": "MALE", "raw": "MALE", "confidence": 95.0, "validation_status": "exact", "needs_review": False},
                "division": {"value": "LAGUNA", "raw": "LAGUNA", "confidence": 88.0, "validation_status": "exact", "needs_review": False},
                "district": {"value": "CABUYAO", "raw": "CABUYAO", "confidence": 92.0, "validation_status": "exact", "needs_review": False},
            }
        }
        schema = to_target_schema(mock_result)
        self.assertEqual(schema["sex"], "MALE")
        self.assertEqual(schema["division"], "LAGUNA")
        self.assertEqual(schema["district"], "CABUYAO")
        self.assertIn("division", schema["field_metadata"])
        self.assertIn("district", schema["field_metadata"])

    def test_api_schema_serialization_includes_metadata_and_sex(self):
        try:
            try:
                from api.cv.schema import Form137ExtractOut
            except ImportError:
                sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
                from api.cv.schema import Form137ExtractOut
        except (ImportError, ModuleNotFoundError):
            self.skipTest("apiflask not installed in test environment")

        data = {
            "student_name": "DELA CRUZ, JUAN",
            "sex": "MALE",
            "division": "LAGUNA",
            "district": "CABUYAO",
            "school": "GULOD NHS",
            "school_year": "2015-2016",
            "general_average": "88",
            "lrn": "108245090154",
            "grade_level": "Grade 10",
            "subjects": [{"name": "ENGLISH", "grade": "85"}],
            "verification_required": [],
            "restored_fields": ["general_average"],
            "field_metadata": {"general_average": {"restored": True}},
            "details": {"test": 123},
        }
        serialized = Form137ExtractOut().dump(data)
        self.assertEqual(serialized["sex"], "MALE")
        self.assertEqual(serialized["division"], "LAGUNA")
        self.assertEqual(serialized["district"], "CABUYAO")
        self.assertEqual(serialized["details"], {"test": 123})

if __name__ == "__main__":
    unittest.main()

