#!/usr/bin/env python3
"""
Unit & Integration Tests for the Thesis Custom Model Training & Detection Studio
(`backend/CV/test_model_lab.py`).

Tests:
1. Full-page YOLO dataset generation (`generate_yolo_dataset`, `box_to_yolo`, `apply_page_augmentations`)
2. Stage 1 Dual-Stage Detector feature extraction, IoU calculation, training, and ROI prediction
3. Stage 2 Ensemble Candidate Arbitrator 14-feature extraction, 5-fold CV training, and `rank_and_arbitrate_candidates` integration
4. Stage 3 Character N-Gram Recognition & Optical Repair CER computation and training
5. Model Lab Engine status, production pipeline toggle (`active_config.json`), and annotated playground prediction
"""

import contextlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

# --- Non-destructive isolation (Phase 0) -------------------------------------
# These tests TRAIN models. They previously wrote straight into the production
# backend/CV/weights/ directory and the tracked dataset_yolo/ manifest. All
# weights/dataset paths are now redirected to a throwaway directory BEFORE the
# training modules are imported, any copies already imported under the
# production paths are purged, and setUpModule refuses to run if any module
# still points at production.
_ISOLATED_ROOT = tempfile.mkdtemp(prefix="docuchain_model_lab_test_")
os.environ["DOCUCHAIN_WEIGHTS_DIR"] = os.path.join(_ISOLATED_ROOT, "weights")
os.environ["DOCUCHAIN_DATASET_DIR"] = os.path.join(_ISOLATED_ROOT, "dataset_yolo")
for _mod in [m for m in list(sys.modules)
             if m.startswith("training") or m.startswith("CV.training")]:
    del sys.modules[_mod]

from training.generate_yolo_dataset import (
    DETECTION_CLASSES,
    apply_page_augmentations,
    box_to_yolo,
    create_synthetic_template_canvas,
    generate_yolo_dataset,
    load_template_regions,
)
from training.model_lab_engine import (
    ProductionUseBlocked,
    get_active_config,
    get_lab_status,
    predict_with_trained_models,
    set_production_mode,
)
from training.train_arbitrator import (
    ARBITRATOR_FEATURE_NAMES,
    extract_candidate_features,
    score_candidates_with_arbitrator,
    train_arbitrator_model,
)
from training.train_ocr_corrector import compute_cer, train_recognition_model
from training.train_yolo_detector import (
    compute_iou,
    extract_page_visual_features,
    predict_fields_with_detector,
    train_detector_model,
)
from validators import rank_and_arbitrate_candidates
from synthetic_references import SyntheticReferences


_PRODUCTION_WEIGHTS = (Path(__file__).resolve().parent / "weights").resolve()


def setUpModule():
    import training.generate_yolo_dataset as gyd
    import training.model_lab_engine as mle
    import training.train_arbitrator as ta
    import training.train_ocr_corrector as toc
    import training.train_yolo_detector as tyd
    paths = {
        "generate_yolo_dataset": gyd.WEIGHTS_DIR, "model_lab_engine": mle.WEIGHTS_DIR,
        "active_config": mle.ACTIVE_CONFIG_PATH.parent, "train_arbitrator": ta.WEIGHTS_DIR,
        "train_ocr_corrector": toc.WEIGHTS_DIR, "train_yolo_detector": tyd.WEIGHTS_DIR,
    }
    for name, path in paths.items():
        if Path(path).resolve() == _PRODUCTION_WEIGHTS:
            raise unittest.SkipTest(f"refusing to run: {name} would write production weights")
    if Path(gyd.DATASET_DIR).resolve() == (Path(__file__).resolve().parent / "training" / "dataset_yolo").resolve():
        raise unittest.SkipTest("refusing to run: dataset generation would overwrite the tracked dataset")


def tearDownModule():
    import shutil
    shutil.rmtree(_ISOLATED_ROOT, ignore_errors=True)


class TestThesisModelLab(unittest.TestCase):
    def test_box_to_yolo_format(self):
        yolo_line = box_to_yolo([0.10, 0.20, 0.50, 0.40], class_id=2)
        parts = yolo_line.split()
        self.assertEqual(parts[0], "2")
        self.assertAlmostEqual(float(parts[1]), 0.30, places=4)
        self.assertAlmostEqual(float(parts[2]), 0.30, places=4)
        self.assertAlmostEqual(float(parts[3]), 0.40, places=4)
        self.assertAlmostEqual(float(parts[4]), 0.20, places=4)

    def test_synthetic_canvas_and_augmentation(self):
        canvas = create_synthetic_template_canvas("2015", width=320, height=420)
        self.assertEqual(canvas.shape, (420, 320, 3))
        regions = load_template_regions("2015")
        import random

        aug_img, boxes, meta = apply_page_augmentations(
            canvas, regions, rng=random.Random(7), include_perspective=True, include_aging=True
        )
        self.assertEqual(aug_img.shape, canvas.shape)
        self.assertIn("student_name", boxes)
        self.assertIn("general_average", boxes)
        self.assertEqual(len(boxes["student_name"]), 4)
        self.assertIn("angle_deg", meta)

    def test_page_visual_features_and_iou(self):
        canvas = create_synthetic_template_canvas("1983", width=320, height=420)
        feats = extract_page_visual_features(canvas)
        self.assertEqual(feats.shape, (52,))
        empty_feats = extract_page_visual_features(np.array([]))
        self.assertEqual(empty_feats.shape, (52,))

        iou_same = compute_iou([0.1, 0.1, 0.4, 0.4], [0.1, 0.1, 0.4, 0.4])
        self.assertAlmostEqual(iou_same, 1.0, places=4)
        iou_disjoint = compute_iou([0.1, 0.1, 0.2, 0.2], [0.5, 0.5, 0.6, 0.6])
        self.assertAlmostEqual(iou_disjoint, 0.0, places=4)

    def test_detector_training_and_prediction(self):
        metrics = train_detector_model(samples_per_template=30, epochs=20, seed=42)
        self.assertIn("overall", metrics)
        self.assertGreater(metrics["overall"]["mAP50"], 75.0)
        self.assertGreaterEqual(metrics["overall"]["template_era_accuracy"], 90.0)

        canvas = create_synthetic_template_canvas("2008", width=480, height=640)
        pred = predict_fields_with_detector(canvas, template_hint="2008")
        self.assertEqual(pred["active_template"], "2008")
        self.assertIn("student_name", pred["detections"])
        self.assertEqual(len(pred["detections"]["student_name"]["coordinates"]), 4)

    def test_arbitrator_features_and_training(self):
        candidates = [
            {
                "value": "82",
                "raw": "82",
                "validation_status": "exact",
                "confidence": 93.0,
                "method": "prep_ocr_median",
                "model": "./eos_only",
            },
            {
                "value": "",
                "raw": "1982",
                "validation_status": "invalid",
                "confidence": 30.0,
                "method": "trocr",
                "model": "microsoft/trocr-base-handwritten",
            },
        ]
        f0 = extract_candidate_features(candidates[0], candidates)
        self.assertEqual(len(f0), len(ARBITRATOR_FEATURE_NAMES))

        arb_metrics = train_arbitrator_model(n_pools=80, seed=42)
        self.assertGreater(arb_metrics["overall"]["cv_accuracy"], 90.0)
        self.assertEqual(len(arb_metrics["folds"]), 5)

        probs = score_candidates_with_arbitrator(candidates)
        self.assertIsNotNone(probs)
        self.assertEqual(len(probs), 2)
        self.assertGreater(probs[0], probs[1])

        # Production ranking must NOT use the unvalidated arbitrator, and the
        # Lab cannot switch it on (Phase 0).
        with self.assertRaises(ProductionUseBlocked):
            set_production_mode(True)
        winner = rank_and_arbitrate_candidates(candidates)
        self.assertEqual(winner["value"], "82")
        self.assertNotIn("ml_arbitrator_score", winner)

    def test_recognition_repair_and_cer(self):
        self.assertAlmostEqual(compute_cer("LAGUNA", "LAGUNA"), 0.0)
        self.assertGreater(compute_cer("LA6UNA", "LAGUNA"), 0.0)

        # The recognition corpus contains real student records; training on it
        # is blocked unless the institution authorizes it.
        if os.environ.get("DOCUCHAIN_ALLOW_STUDENT_DATA_TRAINING", "").lower() != "true":
            with self.assertRaises(PermissionError):
                train_recognition_model(samples_per_entry=12, seed=42)
            return
        rec_metrics = train_recognition_model(samples_per_entry=12, seed=42)
        self.assertLess(
            rec_metrics["overall"]["trained_cer"],
            rec_metrics["overall"]["baseline_cer"],
        )

    def test_model_lab_engine_status_toggle_and_playground(self):
        status = get_lab_status()
        self.assertIn("models", status)
        self.assertIn("detector", status["models"])
        self.assertIn("arbitrator", status["models"])
        self.assertIn("recognition", status["models"])

        # Production mode can be turned off but not on (Phase 0 policy)
        cfg_off = set_production_mode(False)
        self.assertFalse(cfg_off["use_trained_models_in_production"])
        with self.assertRaises(ProductionUseBlocked):
            set_production_mode(True)
        self.assertFalse(get_active_config()["use_trained_models_in_production"])
        self.assertFalse(status["metrics_validity"]["valid_for_real_documents"])

        # Test playground prediction on a synthetic Form 137 image.
        # Registration runs against a GENERATED 2015 reference
        # (synthetic_references.py, privacy cleanup decision D15 / Q-T2): the
        # fallback to backend/CV/Images is removed and any load from there, of
        # a HEIC file or of check.png fails the test, whether or not the real
        # photo folders are present.
        canvas = create_synthetic_template_canvas("2015", width=480, height=640)
        registrations = []

        def _spy(module):
            original = module.register_document

            def spy(*args, **kwargs):
                out = original(*args, **kwargs)
                registrations.append(out["report"])
                return out
            return mock.patch.object(module, "register_document", spy)

        with SyntheticReferences(templates=["2015"]) as refs, \
                tempfile.TemporaryDirectory() as tmp_dir, contextlib.ExitStack() as stack:
            # The fixture has imported both module names by now.
            for name in ("form137_ocr", "CV.form137_ocr"):
                if name in sys.modules:
                    stack.enter_context(_spy(sys.modules[name]))
            img_path = os.path.join(tmp_dir, "sample_2015.png")
            cv2.imwrite(img_path, canvas)
            playground_out = predict_with_trained_models(
                image_path=img_path, template_hint="2015", enable_hwr=False
            )
            self.assertEqual(playground_out["active_template"], "2015")
            self.assertTrue(
                playground_out["annotated_image"].startswith("data:image/png;base64,")
            )
            self.assertGreater(playground_out["detected_fields_count"], 0)

            # Registration used the synthetic reference, and only that.
            synthetic_ref = refs.reference_path("2015")
            self.assertTrue(refs.lookups, "no reference lookup happened")
            for requested, found in refs.lookups:
                self.assertEqual(found, synthetic_ref, requested)
            self.assertIn(synthetic_ref, refs.loaded)
            self.assertEqual(len(registrations), 1)
            self.assertTrue(registrations[0]["attempted"] or registrations[0]["ok"],
                            "registration against the synthetic reference did not run")
            # No real reference path was accessed.
            images_dir = (Path(__file__).resolve().parent / "Images").resolve()
            for path in refs.loaded:
                resolved = Path(path).resolve()
                self.assertNotIn(images_dir, resolved.parents, path)
                self.assertNotIn(resolved.suffix.lower(), (".heic", ".heif"), path)
                self.assertTrue(path in (img_path, synthetic_ref), path)


if __name__ == "__main__":
    unittest.main()
