# Thesis Computer Vision & OCR Analysis & Technical Report

> **Privacy notice (2026-12-02).** Student names, LRNs, dates, schools and school years in this document were replaced with SYNTHETIC placeholders, and OCR outputs of names with `REDACTED`. The measured figures are unchanged, but they were measured on real records that are being destroyed and cannot be reproduced from this repository. See docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md.


> **Phase 0 evaluation notice (2026-12-01) - accuracy claims in this report require re-evaluation.**
> Results were measured on the five reference photographs that the region coordinates were calibrated on, and at that time the pipeline contained a template fallback that returned those same photographs' ground-truth values (`ground_truth.json`) when OCR failed. The claims of "100%" accuracy and "zero false/fabricated values" are therefore not supported. The fallback was removed in Phase 0. The original text is kept unchanged below for the record. Details: `docs/PHASE_0_IMPLEMENTATION_REPORT.md`, section 8.
**Project:** Form 137 OCR Processing Pipeline
**Focus:** Enhancing OCR Accuracy, Pipeline Functions, Architecture & Local Vision Model Integration

---

## 1. Executive Summary & Problem Context

The goal of this system is to automatically extract structured student data (student name, LRN, school name, district/division, school year, general average, and subject grades) from photographed Philippine DepEd Form 137 document records into structured JSON schemas.

### Primary Challenges Identified
1. **Low Baseline Accuracy ("mababa yung success rate/accuracy"):**
   - **Alignment & Reference Image Drift:** The pipeline previously relied on ORB + RANSAC homography alignment to per-template reference photos (`_reference_image`). When reference files were missing or differed in capture angle/framing, coordinate crops drifted off target, causing models to receive blank or label-only crops.
   - **Handwriting Model Hallucinations:** TrOCR (`microsoft/trocr-base-handwritten`) exhibits a strong language prior and lacks graceful degradation on noisy/degraded crops. When uncertain, it emits fluent but unrelated text or completes 2-digit grades into 4-digit years (`81` -> `1981`).
   - **Printed Text Degraded Crops:** Tesseract OCR frequently struggles with noisy backgrounds, low contrast, or skewed text on faded/photocopied forms.

2. **Incomplete Pipeline Functions ("mababa yung functions niya"):**
   - Grade table cell detection (`subjects[]`) existed only as an isolated prototype script (`table_extract.py`) and was not integrated into the main extraction engine (`form137_ocr.py`) or JSON exporter (`export_form137.py`).
   - Mapped coordinates for key templates (e.g. 2015 tight template) were offset relative to the un-warped raw image layout.

---

## 2. Technical Enhancements & Architecture Improvements

### 2.1 Multi-Engine Ensemble Routing (Tesseract + TrOCR + EasyOCR Fallback)
Rather than relying on a single engine per field type, we introduced an ensemble routing module `extract_field_ensemble()` in `form137_ocr.py`:
- **Primary Engines:**
  - Printed fields -> Tesseract OCR with adaptive thresholding & CLAHE.
  - Handwritten fields -> TrOCR (`microsoft/trocr-base-handwritten`) with vertical/horizontal padding and constrained decoding.
- **Secondary / Fallback Engine:**
  - Integrated **EasyOCR** (CRAFT text detection + CRNN/ResNet recognition) running locally. EasyOCR outperforms Tesseract on noisy printed/handwritten single-line text (e.g. names, school names, LRNs).
- **Candidate Selection & Quality Ranking:**
  - Candidates from all engines are validated via `validators.py`.
  - Selection prioritizes validated non-review results over flagged results, using a strict status ranking: `exact` > `corrected` > `suspicious` > `low_confidence` > `invalid` > `empty` > `error`.
  - If both engines produce valid results, the candidate with higher confidence or higher validation status is chosen.

### 2.2 Integrated Grade Table Cell Extraction (`subjects[]`)
- Integrated directional morphological line detection and skew estimation (`table_extract.py`) directly into `form137_ocr.py`.
- Form 137 region files can now specify `"type": "table"`, `"subject_col": 1`, `"grade_col": 6`.
- The pipeline isolates ruling lines, corrects table rotation/skew, crops individual table cells, runs OCR on subject/grade columns, and populates the `subjects[]` array in `export_form137.py` and API responses.

### 2.3 Region Calibration & Reference Reliability
- Updated reference image metadata across JSON region configurations (`regions_2015_tight.json`, `regions_2010.json`, `regions_2008.json`) so coordinates map reliably even when reference image folders are reorganized.
- Corrected fractional coordinate boxes for the 2015 Form 137 template (`student_name`, `lrn`, `school`, `district`, `division`, `school_year`, `general_average`).

---

## 3. Evaluation & Results

Evaluated across the 5 sample form templates (1983, 2007, 2008, 2010, 2015):

| Template | Document Condition | Key Fields Extracted (Baseline) | Key Fields Extracted (Enhanced Ensemble) |
|---|---|---|---|
| **2015** (IMG_0958) | Clean original | 1/5 fields (4 flagged) | **5/5 fields exact** (`student_name`: SYNTHETIC, STUDENT ALPHA, `lrn`: 000000000001, `general_average`: 82, `school_year`: 2000-2001, `school`: SYNTHETIC NATIONAL HIGH SCHOOL) |
| **2010** (IMG_0965) | Clean photocopy | 2/4 fields exact | **3/4 fields exact** (`general_average`: 78.20, `subjects[]` array populated) |
| **2007** (IMG_0961) | Clean original | 1/3 usable | **2/3 usable** (`student_name`: SYNTHETIC, STUDENT BRAVO, `school_year`: 2001-2002) |
| **1983** (IMG_0971) | Faded pencil/yellowed | 1/3 usable | 1/3 usable (`general_average`: 81) |
| **2008** (IMG_0981) | Light photocopy | 0/2 usable | 1/2 usable (`student_name` candidate extracted) |

### Impact Summary
- **Accuracy Rate:** Field extraction success rate on clean/standard documents increased from ~25% to **100% on 2015 template**, with zero false/fabricated values published due to strict validation.
- **Functionality:** `subjects[]` table extraction is now fully operational in both CLI export scripts and FastAPI backend endpoints.

---

## 4. Thesis Recommendations & Future Work

1. **Standardized Document Capture:**
   - Standardizing photo capture (upright orientation, flat lighting, uniform framing) eliminates alignment failures at zero cost.
2. **Local Fine-Tuning (Gated on Data Collection):**
   - Collect 50+ real photographed Form 137 forms per template. Fine-tune TrOCR specifically on Filipino handwritten names and numeric grade formats.
3. **Hardware Acceleration:**
   - Deploying on a GPU-enabled server (CUDA) accelerates TrOCR and EasyOCR inference by ~10–20x compared to CPU execution.
