"""
Unified Model Lab Orchestrator & Production Pipeline Bridge (`backend/CV/training/model_lab_engine.py`).

Powers:
  1. The `/model-lab` standalone page & `/api/model-lab/*` endpoints:
     - Dataset & Augmentation Studio (`generate_dataset`)
     - Model Training Console (`start_training_job` / synchronous `train_all_models`)
     - Thesis Evaluation Metrics Dashboard (`get_lab_status`)
     - Live Detection Playground (`predict_with_trained_models`)
  2. The Live Production Pipeline Bridge (`active_config.json`):
     - Controls whether `/requests/:id/upload` (`form137_ocr.py` & `validators.py`)
       uses the trained models (`use_trained_models_in_production = True`) or baseline heuristics.
"""

import base64
import json
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, Optional

import cv2
import numpy as np

try:
    from CV.training.generate_yolo_dataset import (
        CV_DIR,
        DATASET_DIR,
        DETECTION_CLASSES,
        TEMPLATE_CONFIGS,
        WEIGHTS_DIR,
        generate_yolo_dataset,
    )
    from CV.training.train_arbitrator import (
        score_candidates_with_arbitrator,
        train_arbitrator_model,
    )
    from CV.training.train_ocr_corrector import train_recognition_model
    from CV.training.train_yolo_detector import (
        predict_fields_with_detector,
        train_detector_model,
    )
except ImportError:
    try:
        from training.generate_yolo_dataset import (
            CV_DIR,
            DATASET_DIR,
            DETECTION_CLASSES,
            TEMPLATE_CONFIGS,
            WEIGHTS_DIR,
            generate_yolo_dataset,
        )
        from training.train_arbitrator import (
            score_candidates_with_arbitrator,
            train_arbitrator_model,
        )
        from training.train_ocr_corrector import train_recognition_model
        from training.train_yolo_detector import (
            predict_fields_with_detector,
            train_detector_model,
        )
    except ImportError:
        from generate_yolo_dataset import (
            CV_DIR,
            DATASET_DIR,
            DETECTION_CLASSES,
            TEMPLATE_CONFIGS,
            WEIGHTS_DIR,
            generate_yolo_dataset,
        )
        from train_arbitrator import (
            score_candidates_with_arbitrator,
            train_arbitrator_model,
        )
        from train_ocr_corrector import train_recognition_model
        from train_yolo_detector import (
            predict_fields_with_detector,
            train_detector_model,
        )

ACTIVE_CONFIG_PATH = WEIGHTS_DIR / "active_config.json"

# Phase 0 policy: none of the Model Lab models (detector, ML arbitrator,
# recognition repair) may influence production extraction. They have been
# evaluated only on synthetic data or on augmentations of the five reference
# photographs, and the repair model substitutes real students' names. The
# production pipeline (form137_ocr.py / validators.py) no longer reads this
# flag at all; it is kept so the Model Lab UI shows the true state.
PRODUCTION_USE_BLOCKED_REASON = (
    "Trained Model Lab models are disabled in production until they are validated "
    "on real, held-out, authorized documents (see docs/PHASE_0_IMPLEMENTATION_REPORT.md)."
)


class ProductionUseBlocked(ValueError):
    """Raised when a caller tries to enable unvalidated models in production."""

_JOB_LOCK = threading.Lock()
_JOB_STATE = {
    "status": "idle",  # idle | running | completed | error
    "current_stage": "ready",
    "progress": 100,
    "logs": [
        "AI Model Lab initialized. Pre-trained weights loaded from backend/CV/weights/."
    ],
    "last_updated": None,
}


def _append_log(msg: str, stage: str = None, progress: int = None):
    with _JOB_LOCK:
        ts = time.strftime("%H:%M:%S")
        _JOB_STATE["logs"].append(f"[{ts}] {msg}")
        if len(_JOB_STATE["logs"]) > 60:
            _JOB_STATE["logs"] = _JOB_STATE["logs"][-60:]
        if stage is not None:
            _JOB_STATE["current_stage"] = stage
        if progress is not None:
            _JOB_STATE["progress"] = int(progress)
        _JOB_STATE["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def get_active_config() -> dict:
    WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)
    if ACTIVE_CONFIG_PATH.exists():
        try:
            with open(ACTIVE_CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    default_cfg = {
        "use_trained_models_in_production": False,
        "detector_enabled": False,
        "arbitrator_enabled": False,
        "recognition_repair_enabled": False,
        "production_use_blocked_reason": PRODUCTION_USE_BLOCKED_REASON,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(ACTIVE_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(default_cfg, f, indent=2)
    return default_cfg


def set_production_mode(use_trained: bool) -> dict:
    if use_trained:
        raise ProductionUseBlocked(PRODUCTION_USE_BLOCKED_REASON)
    cfg = get_active_config()
    cfg["use_trained_models_in_production"] = bool(use_trained)
    cfg["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(ACTIVE_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    mode_label = (
        "ACTIVE (Trained Detector + ML Arbitrator + Recognition Repair)"
        if use_trained
        else "BASELINE (Rule-Based Heuristics Only)"
    )
    _append_log(f"Production pipeline mode switched to: {mode_label}")
    return cfg


def ensure_weights_initialized() -> None:
    """
    Checks that the detector and arbitrator weights exist. It no longer
    TRAINS missing models as a side effect: a prediction request must never
    create or overwrite weights. Training is an explicit Model Lab action.
    """
    missing = [name for name in ("form137_detector.pkl", "ensemble_arbitrator.pkl")
               if not (WEIGHTS_DIR / name).exists()]
    if missing:
        raise FileNotFoundError(
            f"Model Lab weights missing in {WEIGHTS_DIR}: {missing}. Train them explicitly.")
    get_active_config()


def _read_json_safe(path: Path) -> Optional[dict]:
    if path.exists():
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None


def get_lab_status() -> dict:
    """Returns the complete status of datasets, trained models, metrics, and active jobs."""
    try:
        ensure_weights_initialized()
        weights_missing = None
    except FileNotFoundError as e:
        weights_missing = str(e)

    detector_metrics = _read_json_safe(WEIGHTS_DIR / "detector_metrics.json") or {}
    arbitrator_metrics = _read_json_safe(WEIGHTS_DIR / "arbitrator_metrics.json") or {}
    trocr_metrics = _read_json_safe(WEIGHTS_DIR / "trocr_metrics.json") or {}
    manifest = _read_json_safe(DATASET_DIR / "manifest.json") or {}
    active_cfg = get_active_config()

    with _JOB_LOCK:
        job_copy = dict(_JOB_STATE)
        job_copy["logs"] = list(_JOB_STATE["logs"])

    return {
        "active_config": active_cfg,
        "production_use_blocked_reason": PRODUCTION_USE_BLOCKED_REASON,
        "weights_missing": weights_missing,
        "job": job_copy,
        # No invented defaults: missing manifest values are reported as None.
        "dataset": {
            "total_samples": manifest.get("total_samples"),
            "train_samples": manifest.get("train_samples"),
            "val_samples": manifest.get("val_samples"),
            "total_bounding_boxes": manifest.get("total_bounding_boxes"),
            "templates": list(TEMPLATE_CONFIGS.keys()),
            "classes": DETECTION_CLASSES,
            "include_perspective": manifest.get("include_perspective"),
            "include_aging": manifest.get("include_aging"),
        },
        "models": {
            "detector": detector_metrics,
            "arbitrator": arbitrator_metrics,
            "recognition": trocr_metrics,
        },
        # These metrics were measured on synthetic data or on augmentations of
        # the five reference photographs; they say nothing about accuracy on
        # real, unseen Form 137 documents (Phase 0 evaluation validity report).
        "metrics_validity": {
            "valid_for_real_documents": False,
            "reason": ("measured on synthetic/self-referential data with train-test overlap; "
                       "requires re-evaluation on a held-out, authorized real-document set"),
            "report": "docs/PHASE_0_IMPLEMENTATION_REPORT.md",
        },
    }


def train_all_models_sync(
    target: str = "all",
    samples_per_template: int = 35,
    epochs: int = 25,
) -> dict:
    """Runs training synchronously (or inside the background worker thread) and updates job logs."""
    with _JOB_LOCK:
        _JOB_STATE["status"] = "running"
        _JOB_STATE["progress"] = 5

    try:
        if target in ("all", "detector"):
            _append_log(
                f"Starting Stage 1 Layout & Field Detector training ({samples_per_template} samples/template, {epochs} epochs)...",
                stage="training_detector",
                progress=10,
            )
            train_detector_model(
                samples_per_template=samples_per_template,
                epochs=epochs,
                progress_callback=lambda stage, progress, message: _append_log(
                    message, stage=stage, progress=int(progress * 0.5)
                ),
            )

        if target in ("all", "arbitrator"):
            _append_log(
                "Starting Stage 2 Multi-Engine OCR Candidate Arbitrator (5-Fold Stratified CV)...",
                stage="training_arbitrator",
                progress=55,
            )
            train_arbitrator_model(
                n_pools=240,
                progress_callback=lambda stage, progress, message: _append_log(
                    message, stage=stage, progress=55 + int(progress * 0.25)
                ),
            )

        if target in ("all", "recognition", "trocr"):
            _append_log(
                "Starting Stage 3 Character N-Gram Recognition & Optical Repair training...",
                stage="training_trocr",
                progress=82,
            )
            try:
                train_recognition_model(
                    samples_per_entry=24,
                    progress_callback=lambda stage, progress, message: _append_log(
                        message, stage=stage, progress=82 + int(progress * 0.18)
                    ),
                )
            except PermissionError as perm:
                _append_log(f"Skipped Stage 3 recognition training: {perm}", progress=95)
                if target in ("recognition", "trocr"):
                    raise

        _append_log(
            "All selected models trained, evaluated, and hot-reloaded into backend/CV/weights/.",
            stage="completed",
            progress=100,
        )
        with _JOB_LOCK:
            _JOB_STATE["status"] = "completed"
    except Exception as exc:
        _append_log(f"Training error: {exc}", stage="error", progress=100)
        with _JOB_LOCK:
            _JOB_STATE["status"] = "error"
        raise

    return get_lab_status()


def start_training_job_async(
    target: str = "all",
    samples_per_template: int = 35,
    epochs: int = 25,
) -> dict:
    """Launches model training in a background daemon thread so Flask API requests return immediately."""
    with _JOB_LOCK:
        if _JOB_STATE["status"] == "running":
            return get_lab_status()
        _JOB_STATE["status"] = "running"
        _JOB_STATE["progress"] = 2

    worker = threading.Thread(
        target=train_all_models_sync,
        kwargs={
            "target": target,
            "samples_per_template": samples_per_template,
            "epochs": epochs,
        },
        daemon=True,
    )
    worker.start()
    return get_lab_status()


def _render_annotated_detections_base64(image: np.ndarray, detections: Dict[str, dict]) -> str:
    """Draws color-coded bounding boxes, field labels, and confidence badges onto the document image."""
    vis = image.copy()
    if vis.ndim == 2:
        vis = cv2.cvtColor(vis, cv2.COLOR_GRAY2BGR)

    # Resize large scans down to max 1100px width for crisp, fast UI rendering
    h, w = vis.shape[:2]
    if w > 1100:
        scale = 1100.0 / float(w)
        vis = cv2.resize(vis, (1100, int(h * scale)), interpolation=cv2.INTER_AREA)
        h, w = vis.shape[:2]

    palette = {
        "handwritten": (45, 145, 75),   # Emerald green (BGR)
        "printed": (180, 95, 25),       # Royal blue (BGR)
        "typewriter": (35, 115, 210),   # Amber/orange (BGR)
        "table": (140, 50, 140),        # Purple (BGR)
    }

    for field_name, det in detections.items():
        coords = det["coordinates"]
        x1 = int(coords[0] * w)
        y1 = int(coords[1] * h)
        x2 = int(coords[2] * w)
        y2 = int(coords[3] * h)

        ftype = det.get("type", "handwritten")
        color = palette.get(ftype, (45, 145, 75))
        conf = det.get("confidence", 95.0)

        cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
        label = f"{field_name} ({conf:.0f}%)"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
        ly1 = max(0, y1 - th - 6)
        cv2.rectangle(vis, (x1, ly1), (min(w, x1 + tw + 8), y1), color, -1)
        cv2.putText(
            vis,
            label,
            (x1 + 4, max(th + 2, y1 - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )

    ok, buf = cv2.imencode(".png", vis)
    if not ok:
        return ""
    b64 = base64.b64encode(buf.tobytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def predict_with_trained_models(
    image_path: str,
    template_hint: str = None,
    enable_hwr: bool = False,
) -> dict:
    """
    Runs end-to-end detection + OCR + ML arbitration on an uploaded Form 137 image
    for the `/model-lab` Live Detection Playground.
    """
    ensure_weights_initialized()

    try:
        from form137_ocr import detect_document_template_era, load_image_as_cv2, orient_image, process_image
    except ImportError:
        from CV.form137_ocr import detect_document_template_era, load_image_as_cv2, orient_image, process_image

    raw_img = load_image_as_cv2(image_path)

    # Pixel-only template classification; an explicit hint is respected. No
    # silent default: an unidentified page is reported, not forced into 2015.
    active_era = detect_document_template_era(
        image_path=image_path,
        image_bgr=raw_img,
        template_hint=template_hint,
    )
    if active_era is None or active_era not in TEMPLATE_CONFIGS:
        return {
            "status": "unknown_template",
            "message": ("No supported template could be identified from the image. "
                        "Select a template explicitly to run the playground."),
            "predicted_template": None,
            "active_template": None,
            "template_confidence": None,
            "template_probabilities": {},
            "annotated_image": None,
            "detected_fields_count": 0,
            "fields": [],
        }

    reg_cfg = TEMPLATE_CONFIGS[active_era]
    regions_path = str(CV_DIR / reg_cfg["regions_file"])
    oriented_img = orient_image(raw_img, regions_path=regions_path)

    # Re-run detector on the properly oriented page so bounding boxes align accurately
    det_result = predict_fields_with_detector(oriented_img, template_hint=active_era)
    detections = det_result["detections"]

    # Run OCR extraction across the detected regions
    ocr_regions = {}
    for fname, dmeta in detections.items():
        ocr_regions[fname] = {
            "coordinates": dmeta["coordinates"],
            "type": dmeta.get("type", "handwritten"),
            "unit": "fraction",
            "data_type": dmeta.get("data_type", fname),
            "ocr_psm": dmeta.get("ocr_psm", 7),
            "whitelist": dmeta.get("whitelist"),
        }

    extracted_doc = process_image(
        image_path=image_path,
        regions=ocr_regions,
        regions_path=regions_path,
        enable_hwr=enable_hwr,
        reference_dir=str(CV_DIR / "Images"),
        auto_restore=True,
    )

    fields_out = []
    for fname, det_meta in detections.items():
        if fname == "subjects":
            subj_field = extracted_doc.get("fields", {}).get("subjects", {})
            subj_list = (
                subj_field.get("value", [])
                if isinstance(subj_field, dict)
                else (subj_field if isinstance(subj_field, list) else [])
            )
            val_str = f"{len(subj_list)} rows detected" if isinstance(subj_list, list) else str(subj_list)
            # No invented scores: the table path produces no OCR confidence and
            # the arbitrator is not applied to tables.
            fields_out.append(
                {
                    "field_name": fname,
                    "value": val_str,
                    "bbox": det_meta["coordinates"],
                    "detector_confidence": det_meta["confidence"],
                    "ocr_confidence": None,
                    "ml_arbitrator_score": None,
                    "method": "table_grid_detector",
                    "validation_status": (subj_field.get("validation_status") if isinstance(subj_field, dict)
                                          else "unvalidated"),
                    "extraction_status": (subj_field.get("extraction_status") if isinstance(subj_field, dict)
                                          else None),
                }
            )
            continue

        f_res = extracted_doc.get("fields", {}).get(fname, {})
        if not isinstance(f_res, dict):
            f_res = {"value": str(f_res), "validation_status": "unvalidated", "confidence": None}

        # Experimental score shown in the Lab only; it does not affect production.
        try:
            arb_probs = score_candidates_with_arbitrator([f_res])
            arb_score = round(arb_probs[0] * 100.0, 1) if arb_probs else None
        except Exception:
            arb_score = None

        fields_out.append(
            {
                "field_name": fname,
                "value": f_res.get("value", ""),
                "raw": f_res.get("raw", ""),
                "bbox": det_meta["coordinates"],
                "detector_confidence": det_meta["confidence"],
                "ocr_confidence": f_res.get("confidence"),
                "ml_arbitrator_score": arb_score,
                "method": f_res.get("method", "ensemble"),
                "validation_status": f_res.get("validation_status", "unvalidated"),
                "extraction_status": f_res.get("extraction_status"),
            }
        )

    annotated_b64 = _render_annotated_detections_base64(oriented_img, detections)

    return {
        "predicted_template": det_result["predicted_template"],
        "active_template": active_era,
        "template_confidence": det_result["template_confidence"],
        "template_probabilities": det_result["template_probabilities"],
        "annotated_image": annotated_b64,
        "detected_fields_count": len(fields_out),
        "fields": fields_out,
    }
