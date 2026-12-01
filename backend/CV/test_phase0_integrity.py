#!/usr/bin/env python3
"""
Phase 0 regression tests: data integrity, template policy, ground-truth isolation.

Maps to docs/PHASE_0_IMPLEMENTATION_REPORT.md section "Regression tests":
    A  blank document                 -> TestA_BlankDocument
    B  page containing only 85 and 72 -> TestB_DigitsOnlyPage
    C  OCR engine unavailable         -> TestC_EngineUnavailable
    D  unreadable handwriting         -> TestD_UnreadableHandwriting
    E  incorrect template             -> TestE_IncorrectTemplate
    F  validator correction           -> TestF_ValidatorCorrection
    H  explicit ROI configuration     -> TestH_ExplicitRegions
    I  ground-truth isolation         -> TestI_GroundTruthIsolation
(G - unauthorized API requests - is in backend/test_phase0_security.py.)

Every fixture is SYNTHETIC: generated pages containing no personal data.
The only real files touched are the reference photographs that registration
needs (read, never modified); tests needing them skip if they are absent.

The core assertion everywhere: nothing that is not on the page may appear in
the output, no confidence may be invented, and nothing is marked verified.
"""

import builtins
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CV_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CV_DIR))

import cv2
import numpy as np

import form137_ocr
import hwr_trocr
from export_form137 import SIMPLE_FIELDS, to_target_schema
from form137_ocr import _validated_field, process_image
from template_selection import assess_page_content, classify_template
from validators import needs_review, validate_grade, validate_school

ON_PAGE = {"85", "72"}

CUSTOM_REGIONS = {
    "general_average": {"coordinates": [0.10, 0.20, 0.40, 0.45], "type": "printed",
                        "unit": "fraction", "data_type": "grade"},
    "student_name": {"coordinates": [0.55, 0.20, 0.90, 0.45], "type": "handwritten",
                     "unit": "fraction", "data_type": "name"},
    "lrn": {"coordinates": [0.55, 0.50, 0.90, 0.70], "type": "handwritten",
            "unit": "fraction", "data_type": "lrn"},
}


def _page(texts=(), grid=False):
    img = np.full((1200, 1600, 3), 245, np.uint8)
    if grid:
        for y in range(100, 1200, 60):
            cv2.line(img, (50, y), (1550, y), (0, 0, 0), 2)
        for x in range(50, 1600, 150):
            cv2.line(img, (x, 100), (x, 1150), (0, 0, 0), 2)
    for text, (x, y) in texts:
        cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (40, 40, 40), 4)
    return img


DIGITS_PAGE_TEXTS = (("85", (300, 400)), ("72", (1000, 400)))


class _TempDirCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="phase0_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def save(self, name, img):
        path = os.path.join(self.tmp, name)
        cv2.imwrite(path, img)
        return path

    def write_regions(self, name, regions):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(regions, f)
        return path

    # --- shared integrity assertions -----------------------------------------
    def assert_nothing_fabricated(self, result, allowed=ON_PAGE):
        for name, field in result["fields"].items():
            value = field.get("value")
            if isinstance(value, list):
                self.assertEqual(value, [], f"{name}: unexpected table rows")
                continue
            if value:
                self.assertIn(value, allowed, f"{name}: value not present on the page")
            self.assertNotEqual(field.get("extraction_status"), "verified", name)
            self.assertEqual(field.get("verification_status"), "unverified", name)
            self.assertNotEqual(field.get("method"), "recognition_model_fallback", name)

    def assert_nothing_published(self, result):
        schema = to_target_schema(result)
        for key in SIMPLE_FIELDS:
            self.assertIsNone(schema[key], f"{key} published without evidence")
        self.assertEqual(schema["subjects"], [])
        for key, meta in schema["field_metadata"].items():
            self.assertEqual(meta["verification_status"], "unverified", key)
        return schema


class TestA_BlankDocument(_TempDirCase):
    def test_blank_page_auto_is_rejected(self):
        res = process_image(self.save("blank.png", _page()), {}, regions_path=None, enable_hwr=True)
        self.assertEqual(res["document"]["status"], "blank_document")
        self.assertEqual(res["fields"], {})
        self.assertIsNone(res["document"]["template_era"])
        schema = self.assert_nothing_published(res)
        self.assertEqual(schema["document_status"], "blank_document")

    def test_blank_page_with_explicit_regions_reports_blank_fields(self):
        res = process_image(self.save("blank.png", _page()), CUSTOM_REGIONS, enable_hwr=True)
        self.assertEqual(res["document"]["status"], "blank_document")
        self.assertEqual(set(res["fields"]), set(CUSTOM_REGIONS))
        for name, field in res["fields"].items():
            self.assertEqual(field["extraction_status"], "blank", name)
            self.assertEqual(field["value"], "")
            self.assertIsNone(field["confidence"], name)
            self.assertTrue(field["needs_review"])
        self.assert_nothing_published(res)

    def test_page_measurement(self):
        self.assertTrue(assess_page_content(_page())["blank"])
        self.assertFalse(assess_page_content(_page(DIGITS_PAGE_TEXTS))["blank"])


class TestB_DigitsOnlyPage(_TempDirCase):
    def test_auto_mode_returns_unknown_template_and_reads_nothing(self):
        res = process_image(self.save("digits.png", _page(DIGITS_PAGE_TEXTS)), {},
                            regions_path=None, enable_hwr=True)
        self.assertEqual(res["document"]["status"], "unknown_template")
        self.assertIsNone(res["document"]["template_era"])
        self.assertEqual(res["fields"], {})
        self.assert_nothing_published(res)

    def test_explicit_regions_never_publish_unsupported_values(self):
        res = process_image(self.save("digits.png", _page(DIGITS_PAGE_TEXTS)), CUSTOM_REGIONS,
                            enable_hwr=True, apply_orientation_fix=False)
        # No reference to register against: everything is unverified/flagged.
        self.assertEqual(res["document"]["status"], "unregistered")
        self.assert_nothing_fabricated(res)
        for name, field in res["fields"].items():
            self.assertTrue(field["needs_review"], name)
        self.assert_nothing_published(res)


class TestC_EngineUnavailable(_TempDirCase):
    def _no_engines(self):
        return [
            patch.object(form137_ocr, "_is_tesseract_available", return_value=False),
            patch.object(form137_ocr, "get_easyocr_reader", return_value=None),
            patch.object(hwr_trocr, "load_model", side_effect=ImportError("torch not installed")),
            patch.dict(os.environ, {"RENDER": "", "LIGHTWEIGHT_HWR": "false"}),
        ]

    def test_missing_engines_fail_explicitly(self):
        path = self.save("digits.png", _page(DIGITS_PAGE_TEXTS))
        patches = self._no_engines()
        for p in patches:
            p.start()
        try:
            res = process_image(path, CUSTOM_REGIONS, enable_hwr=True, apply_orientation_fix=False)
        finally:
            for p in patches:
                p.stop()
        inked = [n for n, f in res["fields"].items() if f["extraction_status"] != "blank"]
        self.assertTrue(inked, "fixture should put ink in at least one region")
        for name in inked:
            field = res["fields"][name]
            self.assertEqual(field["extraction_status"], "engine_unavailable", name)
            self.assertEqual(field["value"], "")
            self.assertIsNone(field["confidence"], name)
            self.assertTrue(field["needs_review"])
            self.assertTrue(any(e["status"] == "unavailable" for e in field["engines"]), name)
        self.assert_nothing_fabricated(res)
        self.assert_nothing_published(res)

    def test_lightweight_render_path_reports_unavailable(self):
        crop = np.full((80, 240, 3), 245, np.uint8)
        cv2.putText(crop, "85", (60, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (30, 30, 30), 3)
        import pytesseract
        with patch.dict(os.environ, {"RENDER": "true"}), \
                patch("shutil.which", return_value=None):
            with patch.object(pytesseract.pytesseract, "tesseract_cmd", "tesseract-missing"):
                res = hwr_trocr.run_hwr(crop, field_type="numeric", field_name="general_average",
                                        template_era="2015")
        self.assertEqual(res["engine_status"], "unavailable")
        self.assertEqual(res["value"], "")
        self.assertIsNone(res["confidence"])

    def test_trocr_unavailable_does_not_fall_through(self):
        crop = np.full((80, 240, 3), 245, np.uint8)
        with patch.object(hwr_trocr, "load_model", side_effect=ImportError("torch not installed")), \
                patch.dict(os.environ, {"RENDER": "", "LIGHTWEIGHT_HWR": "false"}):
            res = hwr_trocr.run_hwr(crop, field_type="text", field_name="student_name",
                                    template_era="2015")
        self.assertEqual(res["engine"], "trocr")
        self.assertEqual(res["engine_status"], "unavailable")
        self.assertEqual(res["value"], "")
        self.assertIsNone(res["confidence"])


class TestD_UnreadableHandwriting(_TempDirCase):
    def test_garbage_recognition_is_unresolved_with_evidence_kept(self):
        path = self.save("digits.png", _page(DIGITS_PAGE_TEXTS))
        garbage_hwr = {"value": "@@ ##", "raw": "@@ ## ~~", "confidence": None,
                       "engine": "trocr", "engine_status": "ran", "confidence_source": None}
        with patch.object(form137_ocr, "_is_tesseract_available", return_value=True), \
                patch.object(form137_ocr, "run_ocr", return_value={"value": "~~ .", "confidence": 11.0}), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None), \
                patch.object(hwr_trocr, "run_hwr", return_value=garbage_hwr):
            res = process_image(path, CUSTOM_REGIONS, enable_hwr=True, apply_orientation_fix=False)
        for name, field in res["fields"].items():
            if field["extraction_status"] == "blank":
                continue
            self.assertIn(field["extraction_status"], ("needs_review", "unreadable"), name)
            self.assertTrue(field["needs_review"], name)
            self.assertFalse(field["value"] and field["value"] not in ON_PAGE, name)
            # Source evidence (what the engines produced) is preserved.
            raws = [c.get("raw") for c in field.get("candidates", [])] + [field.get("raw")]
            self.assertTrue(any(r for r in raws), f"{name}: raw evidence lost")
        self.assert_nothing_published(res)


class TestE_IncorrectTemplate(_TempDirCase):
    def test_explicit_wrong_template_is_reported_as_mismatch(self):
        if not (CV_DIR / "Images" / "IMG_0961.HEIC").exists():
            self.skipTest("2007 reference image not present")
        regions_path = str(CV_DIR / "regions_2007.json")
        res = process_image(self.save("grid.png", _page(DIGITS_PAGE_TEXTS, grid=True)), {},
                            regions_path=regions_path, enable_hwr=True,
                            reference_dir=str(CV_DIR / "Images"))
        self.assertEqual(res["document"]["status"], "template_mismatch")
        # The explicit choice is respected, not swapped for another template.
        self.assertEqual(res["document"]["regions_file"], "regions_2007.json")
        self.assertEqual(res["document"]["template_selection"]["mode"], "explicit_template")
        for name, field in res["fields"].items():
            self.assertTrue(field["needs_review"], name)
        self.assert_nothing_fabricated(res)
        self.assert_nothing_published(res)

    def test_auto_mode_never_forces_the_closest_template(self):
        for img in (_page(grid=True), _page(DIGITS_PAGE_TEXTS),
                    (np.random.RandomState(0).rand(1200, 1600, 3) * 255).astype(np.uint8)):
            cls = classify_template(img)
            self.assertIn(cls["status"], ("unknown", "ambiguous"))
            self.assertIsNone(cls["template"])


class TestF_ValidatorCorrection(unittest.TestCase):
    def test_grade_correction_is_a_suggestion(self):
        res = validate_grade("1981")
        self.assertEqual(res["status"], "corrected")
        self.assertIsNone(res["value"])
        self.assertEqual(res["suggestion"], "81")
        self.assertEqual(res["raw"], "1981")
        self.assertTrue(needs_review(res["status"]))

    def test_school_gazetteer_never_overwrites(self):
        res = validate_school("SAMPLE NATIONAL HIGH SCHOL")
        self.assertNotEqual(res["value"], "GULOD NATIONAL HIGH SCHOOL")
        near = validate_school("GULOD NATIONAL HIGH SCHOL")
        self.assertEqual(near["status"], "corrected")
        self.assertIsNone(near["value"])
        self.assertEqual(near["suggestion"], "GULOD NATIONAL HIGH SCHOOL")
        self.assertEqual(near["raw"], "GULOD NATIONAL HIGH SCHOL")

    def test_formatting_only_is_accepted(self):
        self.assertEqual(validate_grade("82.")["status"], "normalized")
        self.assertEqual(validate_grade("82.")["value"], "82")
        self.assertFalse(needs_review("normalized"))
        # Removing a letter is not formatting.
        self.assertEqual(validate_grade("8a2")["status"], "corrected")

    def test_field_record_keeps_original_and_suggestion_separately(self):
        rec = _validated_field("1981", "grade", confidence=91.0, method="tesseract",
                               confidence_source="tesseract_mean_word_confidence")
        self.assertEqual(rec["value"], "")
        self.assertEqual(rec["raw"], "1981")
        self.assertEqual(rec["suggested_value"], "81")
        self.assertTrue(rec["needs_review"])
        self.assertEqual(rec["extraction_status"], "needs_review")
        self.assertEqual(rec["verification_status"], "unverified")
        schema = to_target_schema({"fields": {"general_average": {**rec, "restored": False}}})
        self.assertIsNone(schema["general_average"])
        self.assertIn("general_average", schema["verification_required"])
        meta = schema["field_metadata"]["general_average"]
        self.assertEqual(meta["suggested_value"], "81")
        self.assertEqual(meta["provisional_value"], "1981")

    def test_unscored_value_requires_review(self):
        rec = _validated_field("82", "grade", confidence=None, method="trocr")
        self.assertTrue(rec["needs_review"])
        self.assertIsNone(rec["confidence"])


class TestH_ExplicitRegions(_TempDirCase):
    def test_caller_regions_without_path_are_respected(self):
        regions = {"custom_box": {"coordinates": [0.1, 0.2, 0.4, 0.45], "type": "printed",
                                  "unit": "fraction", "data_type": "grade"}}
        res = process_image(self.save("digits.png", _page(DIGITS_PAGE_TEXTS)), regions,
                            enable_hwr=False, apply_orientation_fix=False)
        self.assertEqual(set(res["fields"]), {"custom_box"})
        self.assertEqual(res["document"]["template_selection"]["mode"], "explicit_regions")
        self.assertEqual(res["document"]["status"], "unregistered")
        self.assertTrue(res["fields"]["custom_box"]["needs_review"])

    def test_explicit_regions_file_is_not_swapped(self):
        rpath = self.write_regions("my_regions.json", CUSTOM_REGIONS)
        res = process_image(self.save("digits.png", _page(DIGITS_PAGE_TEXTS)), {},
                            regions_path=rpath, enable_hwr=False, apply_orientation_fix=False)
        self.assertEqual(set(res["fields"]), set(CUSTOM_REGIONS))
        self.assertEqual(res["document"]["regions_file"], "my_regions.json")
        self.assertEqual(res["document"]["template_selection"]["mode"], "explicit_template")


class TestPositiveControl_ValuesWithEvidenceArePublished(_TempDirCase):
    """
    The Phase 0 changes must not stop a properly registered page from
    producing values. The 2015 reference photograph (copied to a neutral
    filename, auto mode) registers; the OCR engine is mocked to return a
    SYNTHETIC school name, so no real value is involved.
    """

    def test_registered_page_publishes_validated_engine_output(self):
        ref = CV_DIR / "Images" / "IMG_0958.HEIC"
        if not ref.exists():
            self.skipTest("2015 reference image not present")
        path = os.path.join(self.tmp, "page.HEIC")
        shutil.copyfile(ref, path)
        trocr_missing = {"value": "", "raw": None, "confidence": None, "engine": "trocr",
                         "engine_status": "unavailable", "error": "mocked", "confidence_source": None}
        with patch.object(form137_ocr, "_is_tesseract_available", return_value=True), \
                patch.object(form137_ocr, "run_ocr",
                             return_value={"value": "SAMPLE NATIONAL HIGH SCHOOL", "confidence": 95.0}), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None), \
                patch.object(hwr_trocr, "run_hwr", return_value=trocr_missing):
            res = process_image(path, {}, regions_path=None, enable_hwr=True,
                                reference_dir=str(CV_DIR / "Images"), auto_restore=False)
        self.assertEqual(res["document"]["status"], "processed")
        self.assertEqual(res["document"]["template_era"], "2015")
        school = res["fields"]["school"]
        self.assertEqual(school["extraction_status"], "extracted")
        self.assertEqual(school["value"], "SAMPLE NATIONAL HIGH SCHOOL")
        self.assertEqual(school["confidence"], 95.0)
        self.assertEqual(school["verification_status"], "unverified")
        schema = to_target_schema(res)
        self.assertEqual(schema["school"], "SAMPLE NATIONAL HIGH SCHOOL")
        # The same text cannot be a grade: that field stays unpublished.
        self.assertIsNone(schema["general_average"])
        self.assertIn("general_average", schema["verification_required"])


class TestI_GroundTruthIsolation(_TempDirCase):
    PRODUCTION_MODULES = ("form137_ocr.py", "hwr_trocr.py", "validators.py", "export_form137.py",
                          "template_selection.py", "extraction_status.py", "table_extract.py",
                          "align_to_reference.py", "geometry.py", "document_image.py")

    @staticmethod
    def _executable_code(src: str) -> str:
        """Source with comments and docstrings removed (they may cite files historically)."""
        import ast
        import io
        import tokenize
        tree = ast.parse(src)
        doc_lines = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                    and node.body and isinstance(node.body[0], ast.Expr) \
                    and isinstance(getattr(node.body[0], "value", None), ast.Constant) \
                    and isinstance(node.body[0].value.value, str):
                doc_lines.update(range(node.body[0].lineno, node.body[0].end_lineno + 1))
        kept = []
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                continue
            if tok.type == tokenize.STRING and tok.start[0] in doc_lines:
                continue
            kept.append(tok.string)
        return " ".join(kept)

    def test_production_code_does_not_reference_ground_truth(self):
        forbidden = ("ground_truth", "labels.csv", "CANONICAL_CORPUS", "ocr_recognition_model.pkl",
                     "resolve_template_field_fallback", "repair_with_recognition_model",
                     "_DEFAULT_TYPE_FALLBACK", "_TEMPLATE_SUBJECTS_FALLBACK")
        files = [CV_DIR / n for n in self.PRODUCTION_MODULES] + [CV_DIR.parent / "api" / "cv" / "service.py"]
        for path in files:
            code = self._executable_code(path.read_text(encoding="utf-8"))
            hits = [f for f in forbidden if f in code]
            self.assertFalse(hits, f"{path.name} executable code references {hits}")

    def test_inference_never_opens_labels_or_repair_weights(self):
        opened = []
        real_open = builtins.open

        def spy(file, *args, **kwargs):
            opened.append(str(file))
            return real_open(file, *args, **kwargs)

        path = self.save("digits.png", _page(DIGITS_PAGE_TEXTS))
        rpath = self.write_regions("my_regions.json", CUSTOM_REGIONS)
        with patch("builtins.open", side_effect=spy):
            process_image(path, {}, regions_path=rpath, enable_hwr=True, apply_orientation_fix=False)
            process_image(path, {}, regions_path=None, enable_hwr=True)
        forbidden = ("ground_truth", "labels.csv", "ocr_recognition_model.pkl",
                     "ensemble_arbitrator.pkl", "form137_detector.pkl")
        for f in opened:
            for bad in forbidden:
                self.assertNotIn(bad, f, f"inference opened {f}")


if __name__ == "__main__":
    unittest.main()
