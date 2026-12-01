#!/usr/bin/env python3
"""
Existing OCR path optimization (docs/EXISTING_OCR_PATH_REVIEW.md §8).

  1. Stage 2 runs on a recognition failure, not on review flags alone.
  2. Table cells declared handwritten use the existing handwriting route.
  3. Ruling-line suppression inside table-cell crops keeps handwriting,
     decimal points and red annotations.
  4. HWR model precedence: override > per-field routing > default.

All fixtures are synthetic; every recognition engine is mocked, so these
tests check routing, counting and pixel handling, not recognition accuracy.
"""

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
from research import synthetic_forms as sf

# Fictitious values that pass each field's validator.
VALID = {"name": "ANA REYES", "lrn": "123456789012", "school_year": "2019-2020",
         "grade": "85", "school": "SAMPLE NATIONAL HIGH SCHOOL"}


def _hwr_result(value):
    return {"value": value, "raw": value, "confidence": None, "engine": "trocr",
            "engine_status": "ran", "confidence_source": None}


class _HwrMock:
    """run_hwr stand-in: per-field answers, records every call."""

    def __init__(self, answers):
        self.answers = answers          # field_name -> value or list of values (per call)
        self.calls = []

    def __call__(self, img, model_name=None, field_type=None, field_name=None, **kw):
        self.calls.append({"field_name": field_name, "model": model_name, "shape": img.shape})
        ans = self.answers.get(field_name, "")
        if isinstance(ans, list):
            n = sum(1 for c in self.calls if c["field_name"] == field_name) - 1
            ans = ans[min(n, len(ans) - 1)]
        return _hwr_result(ans)

    def count(self, field_name=None):
        return sum(1 for c in self.calls if field_name is None or c["field_name"] == field_name)


class _Dataset:
    _dir = None

    @classmethod
    def get(cls):
        if cls._dir is None:
            cls._dir = tempfile.mkdtemp(prefix="ocrpath_ds_")
            sf.build_dataset(cls._dir, n_pages=1, seed=91, capture_variants=[{"scale": 1.6}],
                             reference_scale=1.6)
        return Path(cls._dir)

    @classmethod
    def cleanup(cls):
        if cls._dir:
            shutil.rmtree(cls._dir, ignore_errors=True)
            cls._dir = None


def tearDownModule():
    _Dataset.cleanup()


def _field_answers(overrides=None):
    layout = sf.FIELD_LAYOUT
    ans = {name: VALID[spec["data_type"]] for name, spec in layout.items()
           if spec["type"] == "handwritten"}
    ans.update(overrides or {})
    return ans


class TestStage2Trigger(unittest.TestCase):
    """Unit rules of _stage2_trigger."""

    def rec(self, **kw):
        base = {"value": "85", "validation_status": "exact", "content_validation_status": "exact",
                "needs_review": True, "extraction_status": "needs_review", "method": "trocr"}
        base.update(kw)
        return base

    def test_review_flag_alone_does_not_retry(self):
        retry, why = form137_ocr._stage2_trigger(self.rec(), registered=True)
        self.assertFalse(retry)
        self.assertIn("passed validation", why)

    def test_failed_validation_retries(self):
        for st in ("invalid", "suspicious", "corrected"):
            retry, _ = form137_ocr._stage2_trigger(
                self.rec(validation_status=st, content_validation_status=st), registered=True)
            self.assertTrue(retry, st)

    def test_no_value_retries_but_gate_and_unavailable_do_not(self):
        self.assertTrue(form137_ocr._stage2_trigger(self.rec(value=""), True)[0])
        self.assertFalse(form137_ocr._stage2_trigger(
            self.rec(value="", method="ink_density_gate"), True)[0])
        self.assertFalse(form137_ocr._stage2_trigger(
            self.rec(value="", extraction_status="engine_unavailable"), True)[0])

    def test_low_confidence_retries(self):
        retry, why = form137_ocr._stage2_trigger(
            self.rec(validation_status="low_confidence"), registered=True)
        self.assertTrue(retry)
        self.assertIn("confidence", why)

    def test_unregistered_page_does_not_retry(self):
        retry, _ = form137_ocr._stage2_trigger(
            self.rec(validation_status="unaligned", content_validation_status="invalid"),
            registered=False)
        self.assertFalse(retry)

    def test_unvalidated_field_keeps_review_without_retry(self):
        retry, why = form137_ocr._stage2_trigger(
            self.rec(validation_status="unvalidated", content_validation_status="unvalidated"), True)
        self.assertFalse(retry)
        self.assertIn("no validator", why)


class TestStage2EndToEnd(unittest.TestCase):
    """process_image on a registered synthetic page with mocked engines."""

    @classmethod
    def setUpClass(cls):
        cls.ds = _Dataset.get()
        cls.page = str(cls.ds / "pages" / "synthetic_000.jpg")
        cls.regions_path = str(cls.ds / "regions.json")

    def run_page(self, answers, **kw):
        hwr = _HwrMock(answers)
        with patch.object(hwr_trocr, "run_hwr", side_effect=hwr), \
                patch.object(form137_ocr, "_is_tesseract_available", return_value=True), \
                patch.object(form137_ocr, "run_ocr",
                             return_value={"value": VALID["school"], "confidence": 95.0}), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None), \
                patch.dict(os.environ, {"RENDER": ""}):
            res = form137_ocr.process_image(self.page, {}, regions_path=self.regions_path,
                                            enable_hwr=True, reference_dir=str(self.ds),
                                            auto_restore=True, **kw)
        self.assertTrue(res["document"]["geometry"]["registered"])
        return res, hwr

    def handwritten(self):
        return [n for n, s in sf.FIELD_LAYOUT.items() if s["type"] == "handwritten"]

    def test_valid_first_readings_skip_stage2_and_keep_review(self):
        res, hwr = self.run_page(_field_answers())
        hw = self.handwritten()
        # exactly one recognition call per handwritten field - no retries
        self.assertEqual(hwr.count(), len(hw))
        summary = res["document"]["recognition_summary"]
        self.assertEqual(summary["retries_triggered"], 0)
        self.assertEqual(summary["retry_calls"], 0)
        self.assertEqual(summary["fields"], len(sf.FIELD_LAYOUT))
        for name in hw:
            f = res["fields"][name]
            self.assertEqual(f["recognition"]["retry_outcome"], "not_run")
            self.assertEqual(f["recognition"]["initial_calls"], 1)
            # manual review requirement intact
            self.assertTrue(f["needs_review"], name)
            self.assertEqual(f["extraction_status"], "needs_review", name)
            self.assertEqual(f["verification_status"], "unverified")
        # printed field read confidently is still accepted, no retry
        self.assertEqual(res["fields"]["school"]["extraction_status"], "extracted")

    def test_failed_validation_triggers_retry_and_recovers(self):
        answers = _field_answers({"general_average": ["abc", "85"]})
        res, hwr = self.run_page(answers)
        f = res["fields"]["general_average"]
        rec = f["recognition"]
        self.assertTrue(rec["retry_triggered"])
        self.assertIn("validation", rec["retry_reason"])
        self.assertGreater(rec["retry_calls"], 0)
        self.assertEqual(rec["retry_outcome"], "adopted")
        self.assertTrue(rec["retry_value_changed"])
        self.assertEqual(f["value"], "85")
        self.assertEqual(f["stage"], 2)
        self.assertTrue(f["needs_review"])               # recovered value is still provisional
        self.assertGreater(hwr.count("general_average"), 1)
        # other fields untouched
        self.assertEqual(hwr.count("final_rating"), 1)
        self.assertEqual(res["document"]["recognition_summary"]["retries_triggered"], 1)
        self.assertEqual(res["document"]["recognition_summary"]["retries_adopted"], 1)

    def test_failed_retry_keeps_first_reading_evidence(self):
        res, _ = self.run_page(_field_answers({"general_average": "abc"}))
        f = res["fields"]["general_average"]
        self.assertTrue(f["recognition"]["retry_triggered"])
        self.assertEqual(f["recognition"]["retry_outcome"], "kept_initial")
        self.assertTrue(f["needs_review"])
        self.assertEqual(f["raw"], "abc")

    def test_force_deep_still_retries_every_field(self):
        res, hwr = self.run_page(_field_answers(), force_deep=True)
        self.assertEqual(res["document"]["recognition_summary"]["retries_triggered"],
                         len(sf.FIELD_LAYOUT))
        self.assertGreater(hwr.count(), len(self.handwritten()))

    def test_auto_restore_off_never_retries(self):
        hwr = _HwrMock(_field_answers({"general_average": "abc"}))
        with patch.object(hwr_trocr, "run_hwr", side_effect=hwr), \
                patch.object(form137_ocr, "_is_tesseract_available", return_value=True), \
                patch.object(form137_ocr, "run_ocr", return_value={"value": "", "confidence": None}), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None), \
                patch.dict(os.environ, {"RENDER": ""}):
            res = form137_ocr.process_image(self.page, {}, regions_path=self.regions_path,
                                            enable_hwr=True, reference_dir=str(self.ds),
                                            auto_restore=False)
        self.assertEqual(res["document"]["recognition_summary"]["retries_triggered"], 0)


# ---------------------------------------------------------------------------
# Synthetic ruled cells (Task 3)
# ---------------------------------------------------------------------------

PAPER = (236, 240, 242)
INK = (60, 40, 30)          # blue-black pen
RED = (40, 40, 210)         # BGR red


def _ruled_cell(h=70, w=180, t=2, text=None, text_org=(40, 64), dot=None, red=None,
                tall_one=None):
    """A cell crop with residual ruling lines on all four edges."""
    cell = np.full((h, w, 3), PAPER, np.uint8)
    lines = np.zeros((h, w), np.uint8)
    for (y1, y2, x1, x2) in ((0, t, 0, w), (h - t, h, 0, w), (0, h, 0, t), (0, h, w - t, w)):
        lines[y1:y2, x1:x2] = 255
    # bottom ruling sits a little inside the crop, as when a cell is cut with skew
    lines[h - 8:h - 8 + t, :] = 255
    cell[lines > 0] = (80, 80, 80)
    content = np.zeros((h, w), np.uint8)
    if text:
        cv2.putText(content, text, text_org, cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.5, 255, 3)
    if dot:
        cv2.circle(content, dot, 3, 255, -1)
    if tall_one:
        x = tall_one
        cv2.line(content, (x, 8), (x + 3, h - 14), 255, 3)
    cell[content > 0] = INK
    red_mask = np.zeros((h, w), np.uint8)
    if red:
        # a red annotation stroke long enough to look like a ruling, on the inner bottom line
        cv2.line(red_mask, (20, h - 7), (w - 20, h - 7), 255, 2)
        cell[red_mask > 0] = RED
    return cell, lines, content, red_mask


def _is_ink(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return gray < 170


class TestCellRulingSuppression(unittest.TestCase):

    def test_original_is_unchanged_and_lines_removed(self):
        cell, lines, content, _ = _ruled_cell(text="85")
        before = cell.copy()
        cleaned, rep = form137_ocr.clean_cell_rulings(cell)
        self.assertTrue(np.array_equal(cell, before), "input crop must not be modified")
        self.assertTrue(rep["applied"])
        line_only = (lines > 0) & ~(cv2.dilate(content, np.ones((7, 7), np.uint8)) > 0)
        removed = (~_is_ink(cleaned))[line_only].mean()
        self.assertGreater(removed, 0.95, f"only {removed:.0%} of ruling pixels removed")

    def test_handwriting_touching_lines_survives(self):
        # digits whose strokes cross the inner bottom ruling
        cell, lines, content, _ = _ruled_cell(text="85", text_org=(40, 66))
        self.assertGreater(int(((content > 0) & (lines > 0)).sum()), 0, "fixture must overlap")
        cleaned, _ = form137_ocr.clean_cell_rulings(cell)
        kept = _is_ink(cleaned)[content > 0].mean()
        self.assertGreater(kept, 0.97, f"handwriting kept {kept:.1%}")
        # strokes stay connected: no more ink components inside the text box than before
        ys, xs = np.where(content > 0)
        box = (slice(ys.min(), ys.max() + 1), slice(xs.min(), xs.max() + 1))
        n_text = cv2.connectedComponents(content[box])[0]
        cleaned_ink = (_is_ink(cleaned)[box] & (content[box] > 0)).astype(np.uint8)
        self.assertLessEqual(cv2.connectedComponents(cleaned_ink)[0], n_text)

    def test_decimal_point_on_line_survives(self):
        cell, lines, content, _ = _ruled_cell(text="85", text_org=(30, 50), dot=(100, 60))
        cleaned, _ = form137_ocr.clean_cell_rulings(cell)
        dot = np.zeros_like(content)
        cv2.circle(dot, (100, 60), 3, 255, -1)
        self.assertGreater(_is_ink(cleaned)[dot > 0].mean(), 0.8)

    def test_tall_stroke_in_cell_is_not_a_vertical_ruling(self):
        cell, _, content, _ = _ruled_cell(tall_one=90)
        cleaned, _ = form137_ocr.clean_cell_rulings(cell)
        self.assertGreater(_is_ink(cleaned)[content > 0].mean(), 0.97)

    def test_red_annotation_is_preserved(self):
        cell, _, _, red = _ruled_cell(text="85", text_org=(40, 50), red=True)
        cleaned, rep = form137_ocr.clean_cell_rulings(cell)
        self.assertTrue(np.array_equal(cleaned[red > 0], cell[red > 0]))
        self.assertGreater(rep["red_protected_px"], 0)

    def test_blank_ruled_cell_becomes_blank_for_the_gate(self):
        cell, _, _, _ = _ruled_cell()
        cleaned, _ = form137_ocr.clean_cell_rulings(cell)
        self.assertFalse(form137_ocr.check_ink_density_gate(cleaned)["valid"])

    def test_horizontal_wrapper_behaviour_unchanged(self):
        binary = np.zeros((60, 120), np.uint8)
        binary[35, 10:110] = 255
        binary[15:50, 50] = 255
        cleaned = form137_ocr.suppress_horizontal_rulings(binary, min_line_width=25)
        self.assertEqual(cleaned[35, 90], 0)
        self.assertEqual(cleaned[25, 50], 255)
        self.assertEqual(cleaned[35, 50], 255)


# ---------------------------------------------------------------------------
# Table cell routing (Task 2)
# ---------------------------------------------------------------------------

def _table(rows=3, blank_grade_row=None, subjects=("ENGLISH", "SCIENCE", "MATH")):
    """Ruled 2-column table: subject | grade, handwriting-style ink."""
    rh, w1, w2 = 60, 260, 120
    h, w = rows * rh + 4, w1 + w2 + 4
    img = np.full((h, w, 3), PAPER, np.uint8)
    for r in range(rows + 1):
        cv2.line(img, (0, 2 + r * rh), (w - 1, 2 + r * rh), (70, 70, 70), 2)
    for x in (2, 2 + w1, 2 + w1 + w2):
        cv2.line(img, (x, 0), (x, h - 1), (70, 70, 70), 2)
    for r in range(rows):
        y = 2 + r * rh + 42
        cv2.putText(img, subjects[r % len(subjects)].title(), (14, y),
                    cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.1, INK, 2)
        if r != blank_grade_row:
            cv2.putText(img, "85", (2 + w1 + 25, y + 4), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.3, INK, 2)
    return img


class TestTableCellRouting(unittest.TestCase):

    def run_table(self, region, answers, enable_hwr=True, img=None):
        hwr = _HwrMock(answers)
        printed = []

        def fake_ocr(image, psm=6, **kw):
            printed.append(image.shape)
            return {"value": "PRINTED", "confidence": 90.0}

        with patch.object(hwr_trocr, "run_hwr", side_effect=hwr), \
                patch.object(form137_ocr, "_is_tesseract_available", return_value=True), \
                patch.object(form137_ocr, "run_ocr", side_effect=fake_ocr), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None), \
                patch.dict(os.environ, {"RENDER": ""}):
            rec = form137_ocr._extract_table_field(
                img if img is not None else _table(), region, registered=True,
                enable_hwr=enable_hwr)
        return rec, hwr, printed

    def test_handwritten_grades_and_subjects_use_handwriting_route(self):
        region = {"type": "table", "subject_col": 0, "grade_col": 1,
                  "cell_content": {"subject": "handwritten", "grade": "handwritten"}}
        rec, hwr, printed = self.run_table(region, {"table_subject": "ENGLISH", "table_grade": "85"})
        rows = rec["value"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(printed, [], "no printed-engine call for handwritten cells")
        self.assertEqual(hwr.count("table_grade"), 3)
        self.assertEqual(hwr.count("table_subject"), 3)
        for row in rows:
            self.assertEqual(row["name"], "ENGLISH")
            self.assertEqual(row["grade"], "85")
            self.assertTrue(row["needs_review"])
            ev = row["evidence"]["grade"]
            self.assertEqual(ev["content"], "handwritten")
            self.assertEqual(ev["method"], "trocr")
            self.assertEqual(ev["validation_status"], "exact")
            self.assertIn(ev["variant"], ("ruling_suppressed", "original"))
            self.assertEqual(len(hwr.calls[0]["shape"]), 3, "cells reach TrOCR in colour")
        self.assertEqual(rec["extraction_status"], "needs_review")
        self.assertEqual(rec["cell_content"], {"subject": "handwritten", "grade": "handwritten"})
        self.assertEqual(rec["recognition"]["initial_calls"], 6)

    def test_invalid_handwritten_grade_is_not_published(self):
        region = {"type": "table", "subject_col": 0, "grade_col": 1, "content": "handwritten"}
        rec, _, _ = self.run_table(region, {"table_subject": "ENGLISH", "table_grade": "1981"})
        for row in rec["value"]:
            self.assertIsNone(row["grade"])
            self.assertTrue(row["needs_review"])
            self.assertNotEqual(row["evidence"]["grade"]["validation_status"], "exact")

    def test_blank_grade_cell_is_not_read(self):
        region = {"type": "table", "subject_col": 0, "grade_col": 1, "content": "handwritten"}
        rec, hwr, _ = self.run_table(region, {"table_subject": "ENGLISH", "table_grade": "85"},
                                     img=_table(blank_grade_row=1))
        self.assertEqual(hwr.count("table_grade"), 2)
        blank = rec["value"][1]
        self.assertIsNone(blank["grade"])
        self.assertEqual(blank["evidence"]["grade"]["method"], "ink_density_gate")
        self.assertTrue(blank["needs_review"])

    def test_undeclared_table_stays_printed(self):
        region = {"type": "table", "subject_col": 0, "grade_col": 1}
        rec, hwr, printed = self.run_table(region, {})
        self.assertEqual(hwr.count(), 0)
        self.assertGreater(len(printed), 0)
        self.assertEqual(rec["cell_content"], {"subject": "printed", "grade": "printed"})

    def test_mixed_printed_subject_handwritten_grade(self):
        region = {"type": "table", "subject_col": 0, "grade_col": 1,
                  "cell_content": {"grade": "handwritten"}}
        rec, hwr, printed = self.run_table(region, {"table_grade": "85"})
        self.assertEqual(hwr.count("table_subject"), 0)
        self.assertEqual(hwr.count("table_grade"), len(rec["value"]))
        self.assertGreater(len(printed), 0)

    def test_handwriting_disabled_falls_back_to_tesseract_with_review(self):
        region = {"type": "table", "subject_col": 0, "grade_col": 1,
                  "cell_content": {"subject": "printed", "grade": "handwritten"}}
        rec, hwr, printed = self.run_table(region, {}, enable_hwr=False)
        self.assertEqual(hwr.count(), 0)
        for row in rec["value"]:
            self.assertTrue(row["needs_review"])

    def test_content_type_helper_keeps_legacy_regions(self):
        rct = form137_ocr.region_content_type
        self.assertEqual(rct({"type": "handwritten"}), "handwritten")
        self.assertEqual(rct({"type": "printed"}), "printed")
        self.assertEqual(rct({"type": "table"}, "grade"), "printed")
        self.assertEqual(rct({"type": "table", "content": "handwritten"}, "grade"), "handwritten")
        self.assertEqual(rct({"type": "table", "content": "handwritten",
                              "cell_content": {"subject": "printed"}}, "subject"), "printed")
        for f in sorted(CV_DIR.glob("regions*.json")):
            for name, reg in json.loads(f.read_text()).items():
                if isinstance(reg, dict) and not name.startswith("_") and reg.get("type") != "table":
                    self.assertEqual(rct(reg), reg.get("type"), f"{f.name}:{name}")


# ---------------------------------------------------------------------------
# Model precedence (Task 4)
# ---------------------------------------------------------------------------

class TestModelPrecedence(unittest.TestCase):

    def test_override_wins(self):
        self.assertEqual(hwr_trocr.resolve_model_selection("general_average", override="O",
                                                           default_model="D"), ("O", "override"))

    def test_default_does_not_disable_routing(self):
        with tempfile.TemporaryDirectory() as ckpt:
            routes = {"general_average": ckpt}
            self.assertEqual(hwr_trocr.resolve_model_selection(
                "general_average", field_models=routes, default_model="D"), (ckpt, "field_routing"))
            self.assertEqual(hwr_trocr.resolve_model_selection(
                "lrn", field_models=routes, default_model="D"), ("D", "default"))

    def test_missing_checkpoint_falls_back_to_default(self):
        model, src = hwr_trocr.resolve_model_selection(
            "general_average", field_models={"general_average": "./no_such_ckpt"}, default_model="D")
        self.assertEqual((model, src), ("D", "default_missing_checkpoint"))

    def test_builtin_table_routes_unlisted_fields_to_default(self):
        self.assertEqual(hwr_trocr.resolve_model_selection("lrn", default_model="D"), ("D", "default"))
        self.assertEqual(hwr_trocr.resolve_model_selection("lrn"),
                         (hwr_trocr.BASELINE_MODEL, "default"))
        self.assertEqual(hwr_trocr.resolve_model_for_field("unknown_field", default_model="D"), "D")

    def test_ensemble_records_routing(self):
        crop = np.full((80, 240, 3), 245, np.uint8)
        cv2.putText(crop, "85", (60, 60), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.6, (30, 30, 30), 3)
        hwr = _HwrMock({"general_average": "85"})
        with patch.object(hwr_trocr, "run_hwr", side_effect=hwr), \
                patch.object(form137_ocr, "get_easyocr_reader", return_value=None), \
                tempfile.TemporaryDirectory() as ckpt:
            rec = form137_ocr.extract_field_ensemble(
                cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), crop,
                {"type": "handwritten", "data_type": "grade", "field_name": "general_average"},
                enable_hwr=True, field_models={"general_average": ckpt}, default_model="D")
        self.assertEqual(rec["model_routing"], {"model": ckpt, "source": "field_routing"})
        self.assertEqual(hwr.calls[0]["model"], ckpt)


if __name__ == "__main__":
    unittest.main()
