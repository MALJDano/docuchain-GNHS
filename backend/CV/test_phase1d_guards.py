#!/usr/bin/env python3
"""
Phase 1D remediation guards. Synthetic files only - no quarantined artifact
is opened, copied or hashed by these tests (the quarantine folder is replaced
by a temporary one).
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CV_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CV_DIR))

import cv2
import numpy as np

from research import acceptance_policy as ap
from research import phase1d_structure as p1
from research import structural_spec as ss


class _TmpOut(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.q = self.root / "quarantine"
        self.q.mkdir()
        self.patches = [patch.object(p1, "OUT", self.root), patch.object(p1, "QUARANTINE_DIR", self.q)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def img(self, name, value=200, folder=None):
        path = (folder or self.root) / name
        cv2.imwrite(str(path), np.full((40, 60), value, np.uint8))
        return path


class TestReconstructionDisabled(_TmpOut):
    def test_refuses_without_config(self):
        with self.assertRaises(p1.PrivacyGuardError) as cm:
            p1.check_privacy_config(None)
        self.assertIn("disabled", str(cm.exception))

    def test_refuses_unapproved_or_incomplete_config(self):
        cfg = self.root / "cfg.json"
        cfg.write_text(json.dumps({"approved": False, "method": "consensus_with_fillable_exclusion"}))
        with self.assertRaises(p1.PrivacyGuardError):
            p1.check_privacy_config(str(cfg))

    def test_refuses_threshold_only_method(self):
        mask = self.img("mask.png")
        cfg = self.root / "cfg.json"
        cfg.write_text(json.dumps({"approved": True, "approved_by_role": "registrar", "approval_date": "x",
                                   "method": "higher_consensus_threshold", "fillable_mask": str(mask),
                                   "acknowledges_threshold_is_not_a_safeguard": True}))
        with self.assertRaises(p1.PrivacyGuardError):
            p1.check_privacy_config(str(cfg))

    def test_accepts_complete_approved_config(self):
        mask = self.img("mask.png")
        cfg = self.root / "cfg.json"
        cfg.write_text(json.dumps({"approved": True, "approved_by_role": "registrar", "approval_date": "x",
                                   "method": "consensus_with_fillable_exclusion", "fillable_mask": str(mask),
                                   "acknowledges_threshold_is_not_a_safeguard": True}))
        self.assertTrue(p1.check_privacy_config(str(cfg))["approved"])


class TestReferenceGuard(_TmpOut):
    def clean_sidecar(self, path):
        path.with_name(path.stem + "_provenance.json").write_text(json.dumps(
            {"kind": "manual_structural_specification", "contains_student_pixels": False}))

    def test_quarantine_folder_refused(self):
        path = self.img("ref_x.png", folder=self.q)
        self.clean_sidecar(path)
        with self.assertRaises(p1.PrivacyGuardError):
            p1.guarded_read_reference(path)

    def test_renamed_copy_of_quarantined_content_refused(self):
        bad = self.img("bad.png", value=77, folder=self.q)
        (self.q / "sha256.txt").write_text(hashlib.sha256(bad.read_bytes()).hexdigest() + " *bad.png\n")
        copy = self.root / "innocent_name.png"
        copy.write_bytes(bad.read_bytes())
        self.clean_sidecar(copy)
        with self.assertRaises(p1.PrivacyGuardError) as cm:
            p1.guarded_read_reference(copy)
        self.assertIn("quarantined", str(cm.exception))

    def test_reference_without_clean_provenance_refused(self):
        path = self.img("ref_consensus.png")
        with self.assertRaises(p1.PrivacyGuardError):
            p1.guarded_read_reference(path)
        path.with_name("ref_consensus_provenance.json").write_text(json.dumps(
            {"kind": "consensus_of_student_photos", "contains_student_pixels": True}))
        with self.assertRaises(p1.PrivacyGuardError):
            p1.guarded_read_reference(path)

    def test_clean_reference_loads(self):
        path = self.img("ref_clean.png")
        self.clean_sidecar(path)
        g, prov = p1.guarded_read_reference(path)
        self.assertEqual(g.shape, (40, 60))
        self.assertFalse(prov["contains_student_pixels"])


def _spec(label_origin=(60, 50)):
    return {
        "status": "draft", "printing": {"verified_by": None},
        "frame": {"width": 400, "height": 300},
        "fields": [{"id": "student.name", "box": [100, 100, 300, 150], "content": "handwritten",
                    "data_type": "name"}],
        "academic_blocks": [{"id": "b1", "box": [20, 180, 380, 290], "table": {
            "row_lines": [180, 210, 250, 290], "column_lines": [20, 200, 380], "columns": []}}],
        "drawing": {"typeface": "hershey_simplex", "lines": [[100, 150, 300, 150, 2]],
                    "labels": [{"text": "NAME", "origin": list(label_origin), "size": 0.8, "weight": 2}]},
    }


class TestStructuralSpec(unittest.TestCase):
    def test_render_draws_only_spec_and_keeps_fillable_empty(self):
        spec = _spec()
        img = ss.render_spec(spec)
        ss.check_fillable_empty(img, spec)
        self.assertLess(int(img[209:212, 25:195].min()), 128)    # table row line is drawn
        self.assertEqual(int(img[255:285, 25:195].min()), 255)   # body cell interior empty

    def test_label_inside_fillable_area_is_rejected(self):
        spec = _spec(label_origin=(150, 135))                    # inside the name field
        with self.assertRaises(ss.FillableAreaNotEmpty):
            ss.check_fillable_empty(ss.render_spec(spec), spec)

    def test_write_reference_sidecar_passes_guard(self):
        with tempfile.TemporaryDirectory() as d:
            sp = Path(d) / "spec.json"
            sp.write_text(json.dumps(_spec()))
            out = Path(d) / "ref_spec.png"
            _, prov = ss.write_reference(sp, out)
            self.assertEqual(prov["kind"], "manual_structural_specification")
            self.assertFalse(prov["contains_student_pixels"])
            with patch.object(p1, "QUARANTINE_DIR", Path(d) / "q"):
                g, _ = p1.guarded_read_reference(out)
            self.assertEqual(g.shape, (300, 400))


class TestAcceptancePolicy(unittest.TestCase):
    good = {"sane": True, "classify_inliers": 200, "reg_inliers": 500, "inlier_ratio": 0.8,
            "coverage_cells": 0.75, "reproj_median_px": 1.2, "line_recall": 0.97,
            "anchor_within_5px": 0.8, "ambiguity": 0.05}

    def test_p0_is_todays_rule(self):
        self.assertEqual(ap.POLICIES["P0_inliers_only"], {"min_classify_inliers": 150, "min_reg_inliers": 400})

    def test_floors_never_lowered(self):
        for name, pol in ap.POLICIES.items():
            for key, floor in (("min_classify_inliers", 150), ("min_reg_inliers", 400)):
                v = pol.get(key)
                self.assertTrue(v is None or v >= floor, f"{name}.{key}={v}")
            self.assertGreaterEqual(pol["min_reg_inliers"], 400)

    def test_structure_rejects_what_inliers_accept(self):
        bad = dict(self.good, coverage_cells=0.3, line_recall=0.5)
        self.assertTrue(ap.decide(bad, ap.POLICIES["P0_inliers_only"])[0])
        ok, reasons = ap.decide(bad, ap.POLICIES["P1_inliers_plus_structure"])
        self.assertFalse(ok)
        self.assertTrue(any("coverage" in r for r in reasons))

    def test_insane_homography_always_rejected(self):
        for pol in ap.POLICIES.values():
            self.assertFalse(ap.decide(dict(self.good, sane=False), pol)[0])


if __name__ == "__main__":
    unittest.main()
