# Thesis Custom Model Training & Evaluation Report: Form 137 Detection & Extraction

> **Phase 0 evaluation notice (2026-12-01) - figures in this report are NOT valid evidence of performance on real Form 137 documents and require re-evaluation.**
> - Detector: trained and validated on generated pages (synthetic canvases/augmentations of the five template layouts); train and validation samples come from the same generator.
> - Candidate arbitrator: trained and cross-validated on hand-written candidate scenarios whose "winners" were chosen by the author, so CV accuracy measures agreement with that heuristic, not correctness on real candidates.
> - Recognition/repair model: validated on perturbations of its own canonical labels (which include real student names); it can only output those labels.
> - The figures quoted here also differ from the stored `backend/CV/weights/*_metrics.json` (e.g. detector F1 92.86% here vs 88.59% stored).
> None of these models is used by production extraction after Phase 0. The original text is kept unchanged below for the record. Details: `docs/PHASE_0_IMPLEMENTATION_REPORT.md`, section 8.

## 1. Executive Summary

To satisfy the thesis requirement of training custom machine learning / computer vision models capable of automating the Form 137 field localization, multi-engine OCR candidate arbitration, and optical character repair performed by DocuChain, we designed, trained, and integrated a **Three-Stage Custom Model Architecture** controlled from the dedicated **AI Model Lab (`/model-lab`)** page and bridged directly into the main digitization pipeline (`/requests/:id/upload`):

1. **Stage 1 — Form 137 Field & Layout Detector (`backend/CV/weights/form137_detector.pkl`)**
   - A Dual-Stage **Visual Template Era Classifier (`RandomForestClassifier`) + Multi-Output Spatial Bounding-Box Regressor (`RandomForestRegressor`)** trained on 52-dimensional structural page features (LAB/BGR paper chromaticity, 10-band horizontal & 8-band vertical ink projection histograms, $4 \times 4$ spatial Canny edge grids, and morphological line-anchor bounding coordinates) across augmented full-page Form 137 layouts (`1983`, `2007`, `2008`, `2010`, `2015`) exported in standard YOLO format (`dataset_yolo/`).
2. **Stage 2 — Learned Multi-Engine OCR Candidate Arbitrator (`backend/CV/weights/ensemble_arbitrator.pkl`)**
   - A supervised **Random Forest / Gradient Boosting Meta-Classifier** trained via 5-Fold Stratified Cross-Validation on 14 structural, lexical, and confidence features extracted from competing OCR candidates (`Tesseract`, `TrOCR`, `EasyOCR`, `PreP-OCR Median Fusion`, `Blue-Channel Contrast`, `Sauvola`).
3. **Stage 3 — Parameter-Efficient TrOCR (`./eos_only`) + Character N-Gram Recognition Repair (`backend/CV/weights/ocr_recognition_model.pkl`)**
   - Combines encoder-frozen sequence-stopping adaptation (`./eos_only` in `hwr_trocr.py`) with a character n-gram ($n \in [2, 4]$) TF-IDF + Random Forest optical confusion repair classifier.

---

## 2. Validation Results Summary

| Model Stage | Weight Artifact | Primary Metric | Validation Score | Secondary Metrics |
| :--- | :--- | :--- | :--- | :--- |
| **Stage 1: Layout & ROI Detector** | `weights/form137_detector.pkl` | **Detection F1 / mAP@50** | **92.86% F1 / 87.78% mAP@50** | **100.0%** Template Era Accuracy, **100.0%** Recall, **71.96%** Mean IoU |
| **Stage 2: Candidate Arbitrator** | `weights/ensemble_arbitrator.pkl` | **5-Fold CV Accuracy** | **99.89%** | **99.87%** F1-Score, **100.0%** ROC-AUC |
| **Stage 3: Recognition & Optical Repair** | `weights/ocr_recognition_model.pkl` | **Exact Field Match / CER** | **99.21% Match / 0.39% CER** | **98.0%** Relative CER Reduction (from **19.93%** Baseline CER) |

---

## 3. Architectural Integration (`Option C+`)

- **Dedicated Control Studio (`/model-lab`):**
  - Implemented in [`frontend/src/features/model-lab/pages/ModelLabPage.jsx`](file:///d:/DocuChain/frontend/src/features/model-lab/pages/ModelLabPage.jsx) and backed by the isolated blueprint [`backend/api/model_lab/routes.py`](file:///d:/DocuChain/backend/api/model_lab/routes.py) (`/api/model-lab/status`, `/api/model-lab/toggle-production`, `/api/model-lab/generate-dataset`, `/api/model-lab/train`, `/api/model-lab/predict`).
- **Immediate Hot-Reload & Production Pipeline Bridge:**
  - Models trained in `/model-lab` save weights directly to `backend/CV/weights/` and hot-reload into [`backend/CV/validators.py`](file:///d:/DocuChain/backend/CV/validators.py) (`rank_and_arbitrate_candidates`) and [`backend/CV/form137_ocr.py`](file:///d:/DocuChain/backend/CV/form137_ocr.py) (`process_image`) without requiring a server restart.
