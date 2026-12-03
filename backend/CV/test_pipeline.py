#!/usr/bin/env python3
"""
Test Suite for Form 137 OCR Pipeline
====================================
Validators, target-schema shaping, and a structural end-to-end check.

All personal values in this file are SYNTHETIC (agents.md section 13). The
end-to-end test runs on a generated synthetic page registered against a
generated synthetic reference (synthetic_references.py); no real photograph
is used (privacy cleanup decision D15). It asserts only structure and
integrity properties.
"""

import unittest
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Add backend/CV to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2

from form137_ocr import load_regions, process_image
from export_form137 import to_target_schema
from synthetic_references import SyntheticReferences
from validators import validate_lrn, validate_school_year, validate_grade, validate_name

CV_DIR = Path(__file__).resolve().parent


class TestForm137Pipeline(unittest.TestCase):

    def test_validators(self):
        # LRN Validation
        self.assertEqual(validate_lrn("123456789012")["status"], "exact")
        self.assertEqual(validate_lrn("12345678901")["status"], "suspicious")

        # School Year Validation
        self.assertEqual(validate_school_year("2015-2016")["status"], "exact")
        self.assertEqual(validate_school_year("2015-16")["status"], "exact")

        # Grade Validation
        self.assertEqual(validate_grade("82")["status"], "exact")
        self.assertEqual(validate_grade("78.20")["status"], "exact")
        # '1981' -> '81' is a semantic change: suggested, not applied.
        res = validate_grade("1981")
        self.assertEqual(res["status"], "corrected")
        self.assertIsNone(res["value"])
        self.assertEqual(res["suggestion"], "81")

        # Name Validation
        self.assertEqual(validate_name("SANTOS, MARIA")["status"], "exact")
        self.assertEqual(validate_name("Attendance 400 000 Illinois")["status"], "suspicious")

    def test_end_to_end_reference_image_structure(self):
        """
        Runs the full pipeline (real OCR/HWR engines, nothing mocked) on the
        synthetic 2015 page with the explicit 2015 template. Asserts integrity
        properties only: the page registers, it is processed with the explicit
        template, nothing is marked verified, and every published value is an
        extracted (not fabricated or review-pending) reading.
        """
        reg_path = CV_DIR / "regions_2015_tight.json"
        if not reg_path.exists():
            self.skipTest("region file missing")

        try:
            import transformers  # noqa: F401
            import torch  # noqa: F401
        except ImportError:
            self.skipTest("TrOCR dependencies (torch, transformers) not installed")

        tmp = tempfile.mkdtemp(prefix="pipeline_")
        self.addCleanup(shutil.rmtree, tmp, True)
        with SyntheticReferences() as refs:
            img_path = os.path.join(tmp, "page.png")
            cv2.imwrite(img_path, refs.page("2015"))
            regions = load_regions(str(reg_path))
            res = process_image(img_path, regions, regions_path=str(reg_path), enable_hwr=True)
        schema = to_target_schema(res)

        self.assertTrue(res["document"]["geometry"]["registered"])
        self.assertEqual(set(res["fields"]), set(regions))
        self.assertEqual(res["document"]["template_selection"]["mode"], "explicit_regions")
        for name, field in res["fields"].items():
            self.assertEqual(field["verification_status"], "unverified", name)
        for key, meta in schema["field_metadata"].items():
            if key == "subjects":
                continue
            if schema.get(key):
                self.assertEqual(meta["extraction_status"], "extracted", key)
                self.assertFalse(meta["needs_review"], key)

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
                    "method": "tesseract",
                    "restored": False,
                    "extraction_status": "extracted",
                },
                "lrn": {
                    "value": "123456789012",
                    "raw": "123456789012",
                    "confidence": 54.2,
                    "validation_status": "low_confidence",
                    "needs_review": True,
                    "reason": "OCR confidence 54.2% below 60%",
                    "method": "tesseract",
                    "restored": False,
                    "extraction_status": "needs_review",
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
                    "extraction_status": "extracted",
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
        self.assertEqual(meta["lrn"]["provisional_value"], "123456789012")
        self.assertEqual(meta["lrn"]["confidence"], 54.2)
        self.assertTrue(meta["lrn"]["needs_review"])
        self.assertEqual(meta["lrn"]["validation_status"], "low_confidence")

        # Nothing produced by the machine is marked verified
        for key, m in meta.items():
            self.assertEqual(m["verification_status"], "unverified", key)
        self.assertEqual(meta["student_name"]["provisional_value"], "DELA CRUZ, JUAN")
        self.assertFalse(meta["student_name"]["needs_review"])
        self.assertTrue(meta["general_average"]["restored"])

        # Missing region handling
        self.assertIn("school", meta)
        self.assertIsNone(meta["school"]["provisional_value"])
        self.assertEqual(meta["school"]["validation_status"], "missing_region")

    def test_general_average_is_never_computed(self):
        """agents.md section 7: never calculate grades absent from the record."""
        mock_result = {
            "fields": {
                "subjects": {
                    "value": [
                        {"name": "ENGLISH I", "grade": "85"},
                        {"name": "FILIPINO I", "grade": "83"},
                    ],
                    "raw": "...",
                    "confidence": None,
                    "validation_status": "unvalidated",
                    "needs_review": True,
                    "extraction_status": "needs_review",
                }
            }
        }
        schema = to_target_schema(mock_result)

        self.assertIsNone(schema["general_average"])
        meta = schema["field_metadata"]["general_average"]
        self.assertIsNone(meta["provisional_value"])
        self.assertNotEqual(meta["validation_status"], "computed")
        # Subject rows that need review are not published as values...
        self.assertEqual(schema["subjects"], [])
        self.assertIn("subjects", schema["verification_required"])
        # ...but remain available to the reviewer as evidence.
        self.assertEqual(len(schema["field_metadata"]["subjects"]["provisional_value"]), 2)

    def test_historical_fields_mapping(self):
        mock_result = {
            "fields": {
                "student_name": {
                    "value": "SANTOS, MARIA L.",
                    "raw": "SANTOS, MARIA L.",
                    "confidence": 88.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "school": {
                    "value": "SAMPLE NATIONAL HIGH SCHOOL",
                    "raw": "SAMPLE NATIONAL HIGH SCHOOL",
                    "confidence": 91.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "date_of_birth": {
                    "value": "JANUARY 2, 2000",
                    "raw": "JANUARY 2, 2000",
                    "confidence": 86.0,
                    "validation_status": "exact",
                    "needs_review": False,
                },
                "place_of_birth": {
                    "value": "SAMPLE CITY",
                    "raw": "SAMPLE CITY",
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
        self.assertEqual(schema["student_name"], "SANTOS, MARIA L.")
        self.assertEqual(schema["school"], "SAMPLE NATIONAL HIGH SCHOOL")
        self.assertEqual(schema["birth_date"], "JANUARY 2, 2000")
        self.assertEqual(schema["place_of_birth"], "SAMPLE CITY")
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
            "school": "SAMPLE NHS",
            "school_year": "2015-2016",
            "general_average": "88",
            "lrn": "123456789012",
            "grade_level": "Grade 10",
            "subjects": [{"name": "ENGLISH", "grade": "85"}],
            "document_status": "processed",
            "template": {"template": "2015"},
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
        self.assertEqual(serialized["document_status"], "processed")
        self.assertEqual(serialized["template"], {"template": "2015"})


if __name__ == "__main__":
    unittest.main()
