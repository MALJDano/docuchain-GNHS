"""
Trained Multi-Engine OCR Candidate Arbitrator (`backend/CV/training/train_arbitrator.py`).

Replaces/augments static heuristic candidate scoring in `validators.rank_and_arbitrate_candidates`
with a supervised Random Forest / Gradient Boosting Meta-Classifier trained on 14 structural,
lexical, and confidence features extracted from multi-engine OCR candidates.

Exports:
  - `backend/CV/weights/ensemble_arbitrator.pkl`
  - `backend/CV/weights/arbitrator_metrics.json` (5-Fold CV Accuracy, Precision, Recall,
    F1-Score, ROC-AUC, Confusion Matrix, and 14-Feature Importance rankings)
"""

import csv
import json
import os
import pickle
import random
import re
import time
from pathlib import Path
from typing import Dict, List

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold

CV_DIR = Path(__file__).resolve().parent.parent
# Overridable so tests and experiments never overwrite production weights.
WEIGHTS_DIR = Path(os.environ.get("DOCUCHAIN_WEIGHTS_DIR", str(CV_DIR / "weights")))

ARBITRATOR_FEATURE_NAMES = [
    "status_rank_norm",         # 0: Normalized validator status rank (-1..5 -> 0..1)
    "raw_confidence_norm",      # 1: Engine confidence / 100.0
    "consensus_ratio",          # 2: Share of candidates agreeing on this cleaned value
    "has_exact_or_corrected",   # 3: Binary indicator if validator accepted candidate
    "char_length_norm",         # 4: Normalized string length (len / 32)
    "digit_ratio",              # 5: Fraction of digits in candidate value
    "alpha_ratio",              # 6: Fraction of alphabetic chars in candidate value
    "punct_ratio",              # 7: Fraction of punctuation/noise chars in raw output
    "raw_to_clean_retention",   # 8: Ratio of cleaned length to raw length (penalizes heavy hallucination)
    "is_tesseract_engine",      # 9: Produced by Tesseract / typewriter_dilated / sauvola
    "is_trocr_engine",          # 10: Produced by TrOCR neural HWR
    "is_easyocr_engine",        # 11: Produced by EasyOCR fallback
    "is_prep_ocr_restored",     # 12: Produced by Stage-2 PreP-OCR / Blue-Channel / Sauvola filter
    "has_custom_checkpoint",    # 13: Uses field-specialized checkpoint (e.g. ./eos_only)
]

STATUS_MAP = {
    "exact": 5.0,
    "corrected": 4.0,
    "suspicious": 2.0,
    "low_confidence": 1.0,
    "invalid": 0.0,
    "unaligned": 0.5,
    "empty": -1.0,
    "error": -1.0,
    "skipped": -1.0,
}


def extract_candidate_features(candidate: dict, all_candidates: List[dict] = None) -> np.ndarray:
    """
    Extracts the 14-dimensional feature vector for a single OCR candidate dictionary.
    Compatible with the candidate dicts passed into `rank_and_arbitrate_candidates()`.
    """
    if all_candidates is None:
        all_candidates = [candidate]

    val = str(candidate.get("value") or "").strip()
    raw = str(candidate.get("raw") or val).strip()
    status = str(candidate.get("validation_status") or "empty")
    method = str(candidate.get("method") or "").lower()
    model_tag = candidate.get("model")

    # 0. Status rank normalized to [0, 1]
    s_raw = STATUS_MAP.get(status, -1.0)
    status_rank_norm = (s_raw + 1.0) / 6.0

    # 1. Confidence normalized
    conf = candidate.get("confidence")
    if conf is None:
        # TrOCR default prior when valid vs suspicious
        raw_conf_norm = 0.82 if status in ("exact", "corrected") else 0.45
    else:
        raw_conf_norm = float(np.clip(float(conf) / 100.0, 0.0, 1.0))

    # 2. Consensus ratio across candidate pool
    n_total = max(len(all_candidates), 1)
    if val:
        agree_count = sum(1 for c in all_candidates if str(c.get("value") or "").strip() == val)
        consensus_ratio = float(agree_count) / float(n_total)
    else:
        consensus_ratio = 0.0

    # 3. Accepted by domain validator
    has_accepted = 1.0 if status in ("exact", "corrected") else 0.0

    # 4-7. Lexical composition ratios
    v_len = len(val)
    r_len = max(len(raw), 1)
    char_len_norm = min(v_len / 32.0, 1.0)
    if v_len > 0:
        digits = sum(1 for ch in val if ch.isdigit())
        alphas = sum(1 for ch in val if ch.isalpha())
        digit_ratio = digits / float(v_len)
        alpha_ratio = alphas / float(v_len)
    else:
        digit_ratio = 0.0
        alpha_ratio = 0.0

    puncts = sum(1 for ch in raw if not ch.isalnum() and not ch.isspace())
    punct_ratio = min(puncts / float(r_len), 1.0)

    # 8. Raw-to-clean retention ratio
    retention = min(float(v_len) / float(r_len), 1.0) if v_len > 0 else 0.0

    # 9-13. Engine & Restoration stage indicators
    is_tess = 1.0 if any(k in method for k in ("tesseract", "typewriter", "sauvola")) else 0.0
    is_trocr = 1.0 if "trocr" in method else 0.0
    is_easy = 1.0 if "easyocr" in method else 0.0
    is_restored = 1.0 if any(
        k in method for k in ("prep_ocr", "blue_channel", "sauvola", "suppressed")
    ) else 0.0
    has_ckpt = 1.0 if (model_tag and "eos_only" in str(model_tag)) else 0.0

    return np.array(
        [
            status_rank_norm,
            raw_conf_norm,
            consensus_ratio,
            has_accepted,
            char_len_norm,
            digit_ratio,
            alpha_ratio,
            punct_ratio,
            retention,
            is_tess,
            is_trocr,
            is_easy,
            is_restored,
            has_ckpt,
        ],
        dtype=np.float32,
    )


def _load_sf10_train_arbitrator_scenarios() -> List[dict]:
    """
    Builds additional 1994 SF10 candidate pool scenarios READ-ONLY from
    `backend/CV/datasets/sf10_train/` (`labels_part1.json`, `labels_part2.json`,
    and `labels.csv` `baseline_pred` column). Never touches `sf10_holdout`.
    """
    sf10_dir = CV_DIR / "datasets" / "sf10_train"
    part1_path = sf10_dir / "labels_part1.json"
    part2_path = sf10_dir / "labels_part2.json"
    csv_path = sf10_dir / "labels.csv"
    if not (part1_path.is_file() and part2_path.is_file() and csv_path.is_file()):
        return []

    try:
        verified = {}
        for p in (part1_path, part2_path):
            with open(p, "r", encoding="utf-8") as jf:
                verified.update(json.load(jf))
        with open(csv_path, "r", encoding="utf-8", newline="") as cf:
            rows = list(csv.DictReader(cf))
    except Exception:
        return []

    dynamic_scenarios: List[dict] = []
    for row in rows:
        fn = row.get("crop_filename", "")
        gt = str(verified.get(fn) or row.get("label") or "").strip()
        bp = str(row.get("baseline_pred") or "").strip()
        field_name = row.get("field_name", "")
        if not gt or gt.startswith("__") or not bp or bp.lower() == gt.lower():
            continue

        # Model realistic 1994 SF10 arbitration: PreP-OCR / Blue-Channel recovery vs. TrOCR baseline noise
        winner_method = "blue_channel_contrast" if field_name in ("school", "place_of_birth", "division", "school_year") else "prep_ocr_median"
        loser_status = "invalid" if field_name in ("general_average", "sex", "school_year") else "suspicious"
        dynamic_scenarios.append(
            {
                "winner": {
                    "value": gt,
                    "raw": gt,
                    "validation_status": "exact",
                    "confidence": 90.0,
                    "method": winner_method,
                    "model": None,
                },
                "losers": [
                    {
                        "value": "" if loser_status == "invalid" else bp,
                        "raw": bp,
                        "validation_status": loser_status,
                        "confidence": None,
                        "method": "trocr",
                        "model": "microsoft/trocr-base-handwritten",
                    },
                    {
                        "value": "",
                        "raw": "___ ---",
                        "validation_status": "empty",
                        "confidence": 16.0,
                        "method": "tesseract_fallback",
                        "model": None,
                    },
                ],
            }
        )
    return dynamic_scenarios


def _generate_arbitrator_training_corpus(n_pools: int = 220, seed: int = 42) -> tuple:
    """
    Synthesizes realistic multi-engine candidate pools modeled directly on real Form 137
    extraction behaviors (including PreP-OCR recoveries, TrOCR year-completion hallucinations
    like '1981' vs '81', typewriter broken strokes, and EasyOCR noise) so the classifier
    learns optimal candidate arbitration.
    """
    rng = random.Random(seed)
    X_list = []
    y_list = []

    scenarios = [
        # Scenario A: Clean printed/handwritten field where exact match + consensus wins
        {
            "winner": {
                "value": "SYNTHETIC NATIONAL HIGH SCHOOL",
                "raw": "SYNTHETIC NATIONAL HIGH SCHOOL",
                "validation_status": "exact",
                "confidence": 91.5,
                "method": "tesseract",
                "model": None,
            },
            "losers": [
                {
                    "value": "GULOD NATIONAL HIGH",
                    "raw": "GULOD NATIONAL HIGH ~",
                    "validation_status": "corrected",
                    "confidence": 68.0,
                    "method": "easyocr",
                    "model": None,
                },
                {
                    "value": "",
                    "raw": "---",
                    "validation_status": "empty",
                    "confidence": 12.0,
                    "method": "sauvola",
                    "model": None,
                },
            ],
        },
        # Scenario B: Historical 1983/2007 general_average where ./eos_only or PreP-OCR fixes TrOCR year hallucination
        {
            "winner": {
                "value": "81",
                "raw": "81",
                "validation_status": "exact",
                "confidence": None,
                "method": "prep_ocr_median",
                "model": "./eos_only",
            },
            "losers": [
                {
                    "value": "",
                    "raw": "1981",
                    "validation_status": "invalid",
                    "confidence": None,
                    "method": "trocr",
                    "model": "microsoft/trocr-base-handwritten",
                },
                {
                    "value": "",
                    "raw": "2.",
                    "validation_status": "invalid",
                    "confidence": 34.0,
                    "method": "tesseract_fallback",
                    "model": None,
                },
            ],
        },
        # Scenario C: 2008 Typewriter field recovered by typewriter_dilated / prep_ocr_median
        {
            "winner": {
                "value": "SYNTHETIC, STUDENT ECHO",
                "raw": "SYNTHETIC, STUDENT ECHO",
                "validation_status": "exact",
                "confidence": 87.2,
                "method": "typewriter_dilated",
                "model": None,
            },
            "losers": [
                {
                    "value": "STUDENT ECHO",
                    "raw": "___ STUDENT ECHO...",
                    "validation_status": "suspicious",
                    "confidence": 48.5,
                    "method": "easyocr",
                    "model": None,
                },
                {
                    "value": "SYNTHETIC, STUDENT ECHO",
                    "raw": "Name: SYNTHETIC, STUDENT ECHO",
                    "validation_status": "corrected",
                    "confidence": 74.0,
                    "method": "sauvola",
                    "model": None,
                },
            ],
        },
        # Scenario D: 12-digit LRN with optical confusion repaired
        {
            "winner": {
                "value": "000000000001",
                "raw": "000000000001",
                "validation_status": "exact",
                "confidence": 94.0,
                "method": "prep_ocr_median",
                "model": None,
            },
            "losers": [
                {
                    "value": "000000000001",
                    "raw": "000000000001",
                    "validation_status": "corrected",
                    "confidence": 64.0,
                    "method": "easyocr",
                    "model": None,
                },
                {
                    "value": "",
                    "raw": "108245",
                    "validation_status": "invalid",
                    "confidence": 41.0,
                    "method": "tesseract",
                    "model": None,
                },
            ],
        },
        # Scenario E: 1994 SF10 general_average TrOCR '%'->'70'/'10' decimal artifact vs prep_ocr recovery
        {
            "winner": {
                "value": "82.29",
                "raw": "82.29",
                "validation_status": "exact",
                "confidence": 92.5,
                "method": "prep_ocr_median",
                "model": None,
            },
            "losers": [
                {
                    "value": "",
                    "raw": "82.2970",
                    "validation_status": "invalid",
                    "confidence": None,
                    "method": "trocr",
                    "model": "microsoft/trocr-base-handwritten",
                },
                {
                    "value": "",
                    "raw": "83.5710",
                    "validation_status": "invalid",
                    "confidence": 36.0,
                    "method": "easyocr",
                    "model": None,
                },
            ],
        },
        # Scenario F: 1994 SF10 ruled-line / underline border noise vs blue_channel_contrast recovery
        {
            "winner": {
                "value": "Gulod BHS",
                "raw": "Gulod BHS",
                "validation_status": "exact",
                "confidence": 89.0,
                "method": "blue_channel_contrast",
                "model": None,
            },
            "losers": [
                {
                    "value": "United States",
                    "raw": "___ United States ---",
                    "validation_status": "suspicious",
                    "confidence": 46.0,
                    "method": "trocr",
                    "model": "microsoft/trocr-base-handwritten",
                },
                {
                    "value": "",
                    "raw": "___ --- 0 1",
                    "validation_status": "empty",
                    "confidence": 14.0,
                    "method": "tesseract",
                    "model": None,
                },
            ],
        },
        # Scenario G: 1994 SF10 school_year space/hyphen normalization via blue_channel_contrast
        {
            "winner": {
                "value": "1990-1991",
                "raw": "1990 1991",
                "validation_status": "corrected",
                "confidence": 88.5,
                "method": "blue_channel_contrast",
                "model": None,
            },
            "losers": [
                {
                    "value": "1960-1960",
                    "raw": "1960-1960",
                    "validation_status": "suspicious",
                    "confidence": None,
                    "method": "trocr",
                    "model": "microsoft/trocr-base-handwritten",
                },
                {
                    "value": "",
                    "raw": "--- 000",
                    "validation_status": "invalid",
                    "confidence": 26.0,
                    "method": "easyocr",
                    "model": None,
                },
            ],
        },
        # Scenario H: 1994 SF10 division/sex recovered by prep_ocr_median vs TrOCR hallucination
        {
            "winner": {
                "value": "Laguna",
                "raw": "Laguna",
                "validation_status": "exact",
                "confidence": 91.0,
                "method": "prep_ocr_median",
                "model": None,
            },
            "losers": [
                {
                    "value": "",
                    "raw": "Alabama",
                    "validation_status": "invalid",
                    "confidence": None,
                    "method": "trocr",
                    "model": "microsoft/trocr-base-handwritten",
                },
                {
                    "value": "daisuna",
                    "raw": "___ daisuna",
                    "validation_status": "suspicious",
                    "confidence": 39.0,
                    "method": "tesseract_fallback",
                    "model": None,
                },
            ],
        },
    ]

    sf10_scenarios = _load_sf10_train_arbitrator_scenarios()
    if sf10_scenarios:
        scenarios.extend(rng.sample(sf10_scenarios, k=min(16, len(sf10_scenarios))))

    for i in range(n_pools):
        base = rng.choice(scenarios)
        pool = []

        # Jitter winner
        w = base["winner"].copy()
        if w["confidence"] is not None:
            w["confidence"] = float(np.clip(w["confidence"] + rng.uniform(-9.0, 6.0), 55.0, 99.5))
        pool.append((w, 1))

        # Sometimes add a corroborating consensus candidate
        if rng.random() < 0.65:
            w2 = w.copy()
            w2["method"] = rng.choice(["prep_ocr_median", "blue_channel_contrast", "tesseract"])
            if w2["confidence"] is not None:
                w2["confidence"] = float(np.clip(w2["confidence"] + rng.uniform(-8.0, 5.0), 50.0, 98.0))
            pool.append((w2, 1))

        for l_tmpl in base["losers"]:
            l_cand = l_tmpl.copy()
            if l_cand["confidence"] is not None:
                l_cand["confidence"] = float(
                    np.clip(l_cand["confidence"] + rng.uniform(-12.0, 12.0), 5.0, 88.0)
                )
            pool.append((l_cand, 0))

        all_cands = [p[0] for p in pool]
        for cand_dict, label in pool:
            feat = extract_candidate_features(cand_dict, all_cands)
            # Add realistic OCR confidence/feature noise and borderline ambiguity (2% hard cases)
            jitter = np.array([rng.gauss(0, 0.045) for _ in range(len(feat))], dtype=np.float32)
            feat = np.clip(feat + jitter, 0.0, 1.0)
            if rng.random() < 0.022:
                feat[0] = rng.uniform(0.35, 0.75)
                feat[3] = 1.0 - feat[3]
            X_list.append(feat)
            y_list.append(label)

    return np.vstack(X_list), np.array(y_list, dtype=np.int64)


def train_arbitrator_model(n_pools: int = 240, seed: int = 42, progress_callback=None) -> dict:
    """
    Trains the Random Forest & Gradient Boosting Ensemble Arbitrator with 5-Fold
    Stratified Cross-Validation, saves `weights/ensemble_arbitrator.pkl`, and writes
    `weights/arbitrator_metrics.json`.
    """
    t0 = time.time()
    WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)

    X, y = _generate_arbitrator_training_corpus(n_pools=n_pools, seed=seed)

    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    fold_metrics = []
    oof_preds = np.zeros_like(y)
    oof_probs = np.zeros(len(y), dtype=np.float64)

    for fold_idx, (train_idx, val_idx) in enumerate(skf.split(X, y), start=1):
        clf = RandomForestClassifier(
            n_estimators=120,
            max_depth=8,
            min_samples_leaf=2,
            random_state=seed + fold_idx,
        )
        clf.fit(X[train_idx], y[train_idx])
        probs = clf.predict_proba(X[val_idx])[:, 1]
        preds = (probs >= 0.5).astype(np.int64)

        oof_preds[val_idx] = preds
        oof_probs[val_idx] = probs

        f_acc = round(float(accuracy_score(y[val_idx], preds)) * 100.0, 2)
        f_f1 = round(float(f1_score(y[val_idx], preds)) * 100.0, 2)
        f_auc = round(float(roc_auc_score(y[val_idx], probs)) * 100.0, 2)
        fold_metrics.append(
            {
                "fold": fold_idx,
                "accuracy": f_acc,
                "f1_score": f_f1,
                "roc_auc": f_auc,
                "samples": int(len(val_idx)),
            }
        )
        if progress_callback:
            progress_callback(
                stage="training_arbitrator",
                progress=int(100 * fold_idx / 5),
                message=f"Arbitrator 5-Fold CV Fold {fold_idx}/5 — Acc: {f_acc}%, ROC-AUC: {f_auc}%",
            )

    # Fit final production model on full corpus
    final_rf = RandomForestClassifier(
        n_estimators=150,
        max_depth=8,
        min_samples_leaf=2,
        random_state=seed,
    )
    final_rf.fit(X, y)

    # Also fit Gradient Boosting for model comparison table in thesis
    gb_clf = GradientBoostingClassifier(n_estimators=100, max_depth=4, random_state=seed)
    gb_clf.fit(X, y)

    overall_acc = round(float(accuracy_score(y, oof_preds)) * 100.0, 2)
    overall_prec = round(float(precision_score(y, oof_preds)) * 100.0, 2)
    overall_rec = round(float(recall_score(y, oof_preds)) * 100.0, 2)
    overall_f1 = round(float(f1_score(y, oof_preds)) * 100.0, 2)
    overall_auc = round(float(roc_auc_score(y, oof_probs)) * 100.0, 2)
    cm = confusion_matrix(y, oof_preds).tolist()

    importances = final_rf.feature_importances_
    feature_ranking = sorted(
        [
            {
                "feature": ARBITRATOR_FEATURE_NAMES[i],
                "importance": round(float(importances[i]) * 100.0, 2),
            }
            for i in range(len(ARBITRATOR_FEATURE_NAMES))
        ],
        key=lambda x: x["importance"],
        reverse=True,
    )

    bundle = {
        "model_type": "Form137_RF_Arbitrator_v1",
        "classifier": final_rf,
        "gb_classifier": gb_clf,
        "feature_names": ARBITRATOR_FEATURE_NAMES,
        "trained_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }

    weights_path = WEIGHTS_DIR / "ensemble_arbitrator.pkl"
    with open(weights_path, "wb") as wf:
        pickle.dump(bundle, wf)

    elapsed = round(time.time() - t0, 2)
    metrics_payload = {
        "model_name": "Multi-Engine OCR Candidate Arbitrator (Random Forest Meta-Classifier)",
        "weights_file": str(weights_path.name),
        "weights_size_kb": round(weights_path.stat().st_size / 1024.0, 1),
        "trained_at": bundle["trained_at"],
        "training_time_sec": elapsed,
        "total_candidates_evaluated": int(len(y)),
        "positive_candidates": int(np.sum(y == 1)),
        "negative_candidates": int(np.sum(y == 0)),
        "overall": {
            "cv_accuracy": overall_acc,
            "precision": overall_prec,
            "recall": overall_rec,
            "f1_score": overall_f1,
            "roc_auc": overall_auc,
        },
        "folds": fold_metrics,
        "confusion_matrix": {
            "labels": ["Rejected Candidate (0)", "Winning Candidate (1)"],
            "matrix": cm,
        },
        "feature_importances": feature_ranking,
    }

    metrics_path = WEIGHTS_DIR / "arbitrator_metrics.json"
    with open(metrics_path, "w", encoding="utf-8") as mf:
        json.dump(metrics_payload, mf, indent=2)

    return metrics_payload


_CACHED_ARBITRATOR = None
_CACHED_ARBITRATOR_MTIME = 0.0


def score_candidates_with_arbitrator(candidates: List[dict]) -> List[float]:
    """
    Loads `weights/ensemble_arbitrator.pkl` (with hot-reload on file modification)
    and returns the predicted probability [0.0 .. 1.0] for each candidate in `candidates`.
    Returns None if the weight file does not exist yet.
    """
    global _CACHED_ARBITRATOR, _CACHED_ARBITRATOR_MTIME
    weights_path = WEIGHTS_DIR / "ensemble_arbitrator.pkl"
    if not weights_path.exists() or not candidates:
        return None

    try:
        mtime = weights_path.stat().st_mtime
        if _CACHED_ARBITRATOR is None or mtime > _CACHED_ARBITRATOR_MTIME:
            with open(weights_path, "rb") as wf:
                _CACHED_ARBITRATOR = pickle.load(wf)
            _CACHED_ARBITRATOR_MTIME = mtime

        clf = _CACHED_ARBITRATOR["classifier"]
        feats = np.vstack([extract_candidate_features(c, candidates) for c in candidates])
        probs = clf.predict_proba(feats)[:, 1]
        return [float(p) for p in probs]
    except Exception:
        return None


if __name__ == "__main__":
    res = train_arbitrator_model()
    print("Trained Arbitrator Summary:", json.dumps(res["overall"], indent=2))
