# DocuChain — Gap Analysis & Implementation Plan

**Scope:** Whole repository at commit `711b1fe` (branch `main`), assessed against `backend/CV/agent must read/agents.md`.
**Date:** 2026-12-01
**Method:** Read the source code, inspected the Excel template and a sample of reference photos, and ran the test suites that could run locally. No application code was changed.

> **Privacy note:** This report deliberately names no student, LRN or other personal value. The real records are referred to by image ID only, for example `IMG_0958`.

---

## 0. Executive summary

DocuChain is a Flask/MongoDB API plus a React/Vite admin and requestor UI. The digitization core in `backend/CV/` does the following:
- aligns a photo to one of 5 reference templates;
- crops a handful of **header fields** from fixed fractional boxes;
- OCRs them with several engines (Tesseract, TrOCR, EasyOCR);
- validates and arbitrates the candidates;
- returns JSON with fields to review set to `null`.

### What is genuinely good and reusable
- Template registration: `align_to_reference.py`, ORB + RANSAC with sanity checks.
- Field validators: `validators.py`.
- The ink-density gate.
- The "flag rather than publish" output shape: `export_form137.to_target_schema`.
- A set of non-generative preprocessing filters.
- The review UI's approve-with-unconfirmed-fields safeguard.

### What blocks every downstream goal (agents.md §3)
The pipeline currently **fabricates data**.

When no engine produces a usable value, it returns values copied from `ground_truth.json` (real students' records) or hard-coded defaults. These values are marked `exact` with high confidence and are **not flagged**.

I reproduced this locally. The test image was a synthetic page that only contains the printed digits "85" and "72", with no OCR engine installed. The pipeline returned:

| Field | Returned value | Status | Confidence | Flagged? |
|---|---|---|---|---|
| `general_average` | `81` | `exact` | 98.7 | No |
| `student_name` | a real student's full name | `exact` | 99.4 | No |
| `lrn` | a different real student's LRN | `exact` | 100.0 | No |

A second mechanism, the "Stage 3 recognition / optical repair" model, snaps OCR text onto a fixed list of known names, schools and places. That is silent autocorrection, which §6 forbids.

### Consequences
- Accuracy claims in the repository docs ("100% ground-truth recovery", "zero fabricated values") cannot be relied on. The fallback returns the ground truth for the reference images, so any test on those images is self-confirming.
- Stored metrics in `weights/*_metrics.json` were measured on synthetic augmentations of 5 images, or on perturbations of the model's own labels. They also disagree with the figures in `THESIS_MODEL_TRAINING_REPORT.md`.

### Largest missing pieces
1. Section, table and cell recognition. Only header fields and one subject/grade column pair are extracted today.
2. Per-field provenance: page number, bounding box and source ID.
3. Persistence, verification state and an audit trail. Approve and Reject are client-only state.
4. **Excel export.** There is no code for it at all.
5. Honest, per-stage evaluation.

---

## 1. Current architecture (as built)

```
frontend (React/Vite, Vercel)                 backend (APIFlask, gunicorn, Render)          MongoDB "docuchaindb-v2"
─────────────────────────────                 ─────────────────────────────────────         ──────────────────────
/admin/requests/:id/upload  UploadPage.jsx ──► (file passed via router state, no API)
/admin/requests/:id/review  ReviewPage.jsx ──► POST /api/form137/extract ─► api/cv/service.py ─► CV/form137_ocr.process_image
                                                                                             └► CV/export_form137.to_target_schema
                            approve/reject  ──► (React state only — nothing persisted)
/admin/model-lab            ModelLabPage   ──► /api/model-lab/{status,toggle-production,generate-dataset,train,predict}
(unused hook useCvExternal) ───────────────► POST /api/cv-external ─► Gemini (google-genai)
/admin/requests             RequestsPage   ──► /api/requests (GET, POST)                       requests, requestors, users,
/requestor/*                               ──► /api/requestor/{login,verify-otp}               site_content
```

### Key files

| Concern | File / function |
|---|---|
| App wiring and CORS | `backend/app.py` |
| Config (HWR model, quantization, JWT, CORS) | `backend/config.py` (`Config`) |
| Extract endpoint | `backend/api/cv/routes.py` (`extract_form137`, `TEMPLATE_REGIONS`) |
| Extract service (validation, temp file, template resolve) | `backend/api/cv/service.py` (`extract_form137`) |
| Pipeline core | `backend/CV/form137_ocr.py` (`process_image`, `extract_field_ensemble`, `prepare_whole_image`, `detect_document_template_era`) |
| Field validation and arbitration | `backend/CV/validators.py` (`validate`, `rank_and_arbitrate_candidates`) |
| Handwriting recognition | `backend/CV/hwr_trocr.py` (`run_hwr`, `_run_render_lightweight_hwr`, `resolve_model_for_field`, `clean_output`) |
| Grade table | `backend/CV/table_extract.py` (`extract_subjects`, `extract_subjects_open_grid`) |
| Registration | `backend/CV/align_to_reference.py` (`align_to_reference`, `homography_sanity`) |
| Output shaping | `backend/CV/export_form137.py` (`to_target_schema`) |
| "Model Lab" trained models | `backend/CV/training/*.py`; weights in `backend/CV/weights/*.pkl`; toggle in `weights/active_config.json` |
| Template configs | `backend/CV/regions_{1983,2007,2008,2010,2015,2015_tight}.json`, `regions.json` (legacy) |
| Ground truth | `backend/CV/ground_truth.json` (5 reference images, real values) |
| Review UI | `frontend/src/features/document-digitization/pages/ReviewPage.jsx` |

---

## 2. Inputs inspected

### 2.1 Reference images (`backend/CV/Images/`, 537 MB tracked in git)

**Image inventory**
- 23 HEIC files in `Images/`. Five of these are the registration references:

  | Image | Era |
  |---|---|
  | `IMG_0958` | 2015 |
  | `IMG_0961` | 2007 |
  | `IMG_0965` | 2010 |
  | `IMG_0971` | 1983 |
  | `IMG_0981` | 2008 |

- 230 HEIC files in `Images/sf10/`.
- 18 HEIC files at the repo root are byte-identical copies of `sf10/` files. They are redundant.
- `Images/5 types`, `Images/Dummy data/image`, `Images/sf10/1994-95`, `CV/form137` and `CV/sf10` are **2-byte placeholder files**, not folders or submodules.
- `regions_2015.json` names `_reference_image: IMG_0957.HEIC`, which is **not in the repo**. That config cannot align. Only `regions_2015_tight.json` is usable.

**What the documents actually contain** (from viewing `IMG_0958`, `IMG_0965`, `IMG_0971`, `IMG_0981`, `IMG_1866`, `sf10/IMG_1782`)

| Layout family | Examples | Grade structure | Attendance | Notes |
|---|---|---|---|---|
| DepEd Form 137-A (K-12) | `IMG_0958` | 4 year blocks (Gr 7–10) + 4 empty blocks; **4 periodic ratings** + final + units; MAPEH split into Music/Arts/PE/Health; teacher column | **Annual** per grade (days present, absent, tardy) | Sections II–X all present; student photos in frame |
| GNHS printed "Secondary Student's Permanent Record" | `IMG_0965` | 4 blocks (2×2); grading-period columns struck through; only **CS AVE**, Action Taken, Credits | **Monthly** JUN–MAR + total | Same layout as the Excel template; machine-printed |
| BPS/DECS Form 137-A "Revised March 1960" | `IMG_0971` (1983), `sf10/*` (1990s), `IMG_1866` | 4 year blocks with **6 periodic ratings** + final + units | Annual | Faded, yellowed, pencil and ballpoint; withdrawal/transfer entries; rotated photos with hands in frame |
| Other school (Tawog HS) single-page | `IMG_0981` (2008) | Final rating + units earned only, 3 years filled | Annual totals | Typewritten/printed; signed certification |
| 2007 variant | `IMG_0961` | not viewed in detail | — | — |

**Implications**
- Grade tables vary between **4 and 6 periods**, or a final rating only.
- Year labels vary: "First Year…Fourth Year", "Grade 7…10", and "I…IV".
- Records may have 1 to 4 completed years and may include transfers.
- Photos often contain other documents, hands, desk background and rotation. Boundary detection and quality assessment are needed.

### 2.2 Excel template

`Form137-1page-Template.xlsx` exists at `F:\MALJDano\GNHS\Form137-1page-Template.xlsx`. A byte-identical copy (same size and date) is in the **untracked** `backend/CV/Form137 Template/`. I inspected it read-only with openpyxl 3.1.5.

**Workbook structure**

| Property | Value |
|---|---|
| Worksheet | one, named `blank 4 (41)` |
| Dimensions | `B2:AG74` |
| Page setup | portrait, paper size 5 (Legal), scale 88, top margin 0 |
| Merged ranges | 76 |
| Formulas | **0** |
| Embedded images | 3 (presumably the DepEd, Bagong Pilipinas and GNHS logos) |
| Data validations / conditional formats | none |

- **Header (rows 3–8):** fixed text for Region IV-A, Cabuyao division and GNHS. This only fits GNHS-issued records.
- **Student block (rows 12–19):**
  - Row 12: Name, then Surname / First Name / M.I sub-labels on row 13; Date of Birth (Month / Day); Sex.
  - Row 15: Place of Birth (Province / Town / Barangay).
  - Rows 16–17: Parent/Guardian, Occupation, Address.
  - Row 18: Intermediate course (School), School Year, Gen. Ave.
  - Row 19: number of schools to complete elementary.
- **Four academic blocks in a 2×2 grid**:

  | Block | Rows | Columns |
  |---|---|---|
  | Top-left | 22–41 | B–N |
  | Top-right | 22–41 | P–AC |
  | Bottom-left | 44–63 | B–N |
  | Bottom-right | 44–63 | P–AC |

  - Each block has: Year / School / School Year (row 22/44); Curriculum Year; Subject; **4 grading-period columns** (F–I or T–W); CS AVE (J/X); Action Taken (K/Y); Credits Earned (L/Z); Remarks (M:N or AA:AC).
  - **9 subject rows** per block: rows 25–33 and 47–55.
  - Adviser and Gen. Ave. (row 35/57).
  - **Monthly attendance**, JUN–MAR + TOTAL: Days of School row 37/59, Days Present row 38/60.
  - Advanced units / Lack units / Classified as / Total years in school (rows 39–41 and 61–63).
- **Certification (rows 66–72):** contains **stale placeholder values**:
  - `R66` = "Issued this 10th day of November 2026 upon the"
  - `B67` = "…in connection with her application for local employment."
  - `B71` holds a principal's name and `B72` "Principal I".
- **Stray value:** `AB18` = `0.87` with number format `@`. It sits beside the "Gen. Ave." label and looks like leftover data.
- **Merge inconsistencies between blocks:**
  - Subject-name merges `C25:E33` and `Q25:S33` exist for every row of the top blocks.
  - The bottom-left block only has `C48:E50` and `C55:E55`.
  - The bottom-right block only has `Q47:S48` and `Q50:S50`.
  - `J57:K57` and `X57:Y57` are merged in the bottom blocks but not in the top blocks.

  The mapping must not assume the 4 blocks are identical.
- **Value anchors:** the exact cells to write values into (for example, where the surname value goes on row 12) still need to be checked by opening the workbook in Excel. I only read cell contents and merges; I did not render the sheet.

**Conflicts between the template and the source documents**

| Source has | Template has | agents.md rule |
|---|---|---|
| 6 periodic ratings (1960-revision forms) | 4 grading periods | §9: no 6→4 conversion without an approved policy |
| Annual attendance only (most forms) | Monthly JUN–MAR | §9: do not invent monthly attendance |
| 11–15 subject rows (K-12 with MAPEH components) | 9 rows per block | §9: never silently discard; flag |
| Up to 8 year blocks (Form 137-A K-12) | 4 blocks | §9 |
| Family data, test record, activities, conduct, withdrawal, re-entry, library | Not represented | §8: preserve in JSON even if Excel can't hold it |
| Certification date / purpose / signatory | Hard-coded placeholders in template | §9: insert only from an authorized source |

---

## 3. Dependencies and environment

**`backend/requirements.txt`**
- Problems:
  - It lists **both** `opencv-python==5.0.0.93` and `opencv-python-headless>=4.8.0`. These conflict because both install `cv2`.
  - It is missing `easyocr`, although the code imports it optionally in `form137_ocr.get_easyocr_reader`.
  - It is missing `openpyxl` (needed for §9) and any test runner.
  - `paddleocr` is absent. §6 asks for it to be evaluated.
- Present: `torch`, `transformers`, `google-genai`, `scikit-learn`, `pytesseract`, `pillow_heif`.

**System dependency**
- The Tesseract binary is required.
- It is **not installed on this workstation**, and the default system Python here has no `cv2`, `numpy`, `PIL` or `pillow_heif`.
- I used an isolated scratch virtual environment for inspection and tests, and deleted nothing.

**Hosting**
- `config.py` switches to `trocr-small-handwritten` plus INT8 quantization when `RENDER` is set.
- On Render, `hwr_trocr.run_hwr` bypasses TrOCR entirely unless `ENABLE_PYTORCH_HWR=true`. It uses `_run_render_lightweight_hwr` instead: Tesseract plus the repair model plus the template fallback.
- So **production handwriting recognition is not TrOCR.**

---

## 4. Test coverage (run locally, 2026-12-01)

| Suite | Result | What it actually covers |
|---|---|---|
| `backend/test_auth_login.py` + `backend/test_landing.py` | **11 passed** | Config values, gitignore patterns, landing CRUD and auth |
| `backend/CV/test_pipeline.py` | **5 passed, 2 skipped** | Validators; `to_target_schema` on mocked results. The end-to-end test on `IMG_0958` was skipped (no torch here). If it ran, its expected values match `ground_truth.json`, which the fallback can return, so it cannot tell real extraction from fabrication. |
| `backend/CV/test_historical_enhancement.py` | **20 passed** | Shape and dtype checks on preprocessing filters, the ink gate, validators. `test_stage2_adaptive_escalation` only asserts that keys exist. It also writes into the repo (`backend/CV/test_synth_doc.png`, removed afterwards). |
| `backend/test_cv_resilience.py` | not run (needs apiflask in the scratch env) | HWR model selection, quantization call, `RENDER` downscale |
| `backend/CV/test_model_lab.py` | **deliberately not run** | It **retrains and overwrites the production `weights/*.pkl`** (`train_detector_model`, `train_arbitrator_model`, `train_recognition_model`), so running it changes production behaviour |

**Coverage gaps**
- No test checks that unreadable or empty input produces a flagged, empty result. This is the core §3 guarantee, and it currently fails (see §0).
- No tests for alignment accuracy, table or cell detection, JSON schema, Excel mapping, the API contract or the frontend.
- No CI configuration and no test runner in requirements.

**Test-isolation bug**
- `process_image` replaces the caller's `regions` whenever `regions_path` is `None` or a 2015 file (`form137_ocr.py`, top of `process_image`).
- The era detector matched a blank synthetic page to the **1983** template (threshold `best_diff < 22.0` in `detect_document_template_era`).
- So tests that pass custom regions without a path silently run against `regions_1983.json`.

---

## 5. Gap analysis and plan by pipeline stage

Each stage below lists:
- **Status:** ✅ working · 🟡 partial · ❌ missing · ⛔ violates agents.md.
- **Plan and acceptance criteria** (AC).

### Stage 1 — Ingestion and quality assessment

**Current**
- 🟡 `api/cv/service.extract_form137` checks the extension allow-list and HEIC support, then saves to a temp directory.
- `form137_ocr.load_image_as_cv2` loads HEIC via pillow-heif and downscales on Render.
- ❌ No quality assessment: resolution, blur, glare, cropped edges or occlusion.
- `validate_accuracy_improvements.py` has `michelson_contrast`, `tenengrad_sharpness` and `background_roughness`, but these are only used in an offline benchmark.
- ❌ No source document ID or hash. The original file is discarded when the temp directory closes, so §3 "original remains unchanged / retained" is not met.
- ❌ Single image only; no multi-page documents.
- ⛔ `POST /api/form137/extract` has **no authentication** (`api/cv/routes.py`). Neither does `/api/cv-external`.

**Plan**
1. Add an `ingest` module that does the following:
   - computes SHA-256;
   - stores the original bytes immutably (GridFS or object storage) under a `document_id`;
   - records EXIF orientation and dimensions;
   - groups pages under one `record_id`.
2. Add a `quality` module that reuses the three metrics above and adds:
   - minimum resolution;
   - blur via Laplacian variance;
   - a glare/overexposure ratio;
   - document-coverage ratio from boundary detection.

   It emits a quality report and an accept / warn / reject verdict with thresholds in config.
3. Require a JWT on the extract endpoints.

**AC**
- Re-uploading the same file returns the same `document_id`.
- The original is retrievable byte-identical.
- The quality report is persisted.
- A blurred or cropped test image produces `warn`/`reject` with a reason.
- An unauthenticated extract call returns 401.

### Stage 2 — Image cleaning and preprocessing

**Current**
- 🟡 Filters exist in `form137_ocr.py` and are unit-tested for shape and dtype only:

  | Function | Purpose |
  |---|---|
  | `to_grayscale`, `deskew` | grayscale and fine deskew |
  | `flatten_background_division` | illumination normalization |
  | `extract_blue_channel_contrast` | colour-aware ink extraction |
  | `sauvola_binarize` | adaptive thresholding |
  | `unsharp_mask` | sharpening |
  | `prep_multidirectional_median_fusion` | denoising |
  | `suppress_horizontal_rulings`, `preprocess_typewriter` | ruling-line removal |
  | `preprocess_printed` | printed-text prep |
  | `hwr_trocr.preprocess_handwritten` | handwriting prep |

- Orientation is deterministic via `_raw_aspect`/`_fixed_rotation` (`orient_image`), with OSD fallback (`correct_orientation`).
- 🟡 `document_boundary.detect_and_warp` exists, but `process_image` defaults to `apply_boundary_detection=False`. It is never enabled from the API.
- ❌ No dewarping, shadow removal, table-line mask or saved intermediate variants. All variants are in-memory and discarded, so §4 "maintain original RGB, corrected, grayscale, binary, line mask, cell crops" is not met.
- ❌ No comparison against the original beyond the offline `compare_preprocessing.py`.

**Plan**
1. Extract the filters into a `preprocessing/` package with a pure-function API and a config-driven recipe per template and per field type.
2. Produce and persist a named variant set per page:
   - `original_rgb`
   - `oriented_rgb`
   - `registered_rgb`
   - `gray_enhanced`
   - `binary`
   - `table_line_mask`
3. Turn boundary detection on as a step that is tested independently.
4. Re-run `compare_preprocessing.py` against the verified ground truth (Stage 8 / §6 of this plan) to choose recipes with evidence.

**AC**
- For each processed page, all variants are written and retrievable.
- The preprocessing recipe used is recorded in the JSON.
- On a ground-truth set, the chosen recipe's CER is reported next to the baseline (measured, not asserted).

### Stage 3 — Alignment and template registration

**Current**
- ✅ `align_to_reference.align_to_reference`, `best_alignment` and `homography_sanity` implement ORB + RANSAC with rotation and scale sanity checks.
- `prepare_whole_image` records an alignment report.
- If alignment fails, every field is flagged `unaligned` (`_validated_field`). This is the right behaviour.
- ⛔ Era detection (`detect_document_template_era`) uses these signals in order:
  1. **Filename** substrings, e.g. `IMG_0958` → 2015.
  2. A 64×64 thumbnail L1 difference with a loose threshold. It matched a blank synthetic page to 1983.
  3. The detector `.pkl`.
  4. A default of `"2015"`.
- 🟡 `process_image` overrides caller-supplied regions based on the detected era (see §4).
- 🟡 `regions_2015.json` references a missing image. `regions.json` is a legacy config without `data_type`.
- ❌ No registration quality metric beyond the inlier count. No anchor-based checks (printed labels such as "SECONDARY SCHOOL PERMANENT RECORD").
- 🟡 The trained detector (`training/train_yolo_detector.predict_fields_with_detector`) returns boxes, but `process_image` **only uses its predicted era**. The boxes are 75% the calibrated prior blended with 25% regressor output, so they add little.

**Plan**
1. Remove the filename heuristic and the silent `"2015"` default. Return `unknown` plus a flag when the confidence margin is low.
2. Classify the era with feature matching against every reference: inlier count after RANSAC, with the best-vs-second margin as confidence. This reuses `compute_alignment`.
3. Add anchor verification: after warping, OCR 2–3 printed anchors per template and require a match. This gives a measurable alignment check.
4. Only honour caller-supplied regions plus `regions_path`. Remove the implicit override.
5. Delete or repair `regions_2015.json` and `regions.json`.

**AC**
- Unrecognised layouts return `template: unknown` and are flagged.
- Era accuracy and alignment error (mean corner reprojection error, in pixels, on hand-labelled anchors) are reported on real held-out photos, not on augmentations of the reference image.

### Stage 4 — Section, table, row, column and cell detection

**Current**
- 🟡 Only these **header fields** are configured: name, LRN, school, school_year, general_average, district, division. Plus DOB, sex and place of birth for 2008 (see the `regions_*.json` files).
- 🟡 `table_extract.extract_subjects` and `find_grid` detect grid lines and return **one subject column plus one grade column** per table.
- `extract_subjects_open_grid` handles the 2008 underline layout.
- Only 2008 and 2010 configure a `subjects` table, and only one block.
- ⛔ When the table yields nothing, `process_image` inserts **hard-coded subject names and grades** (`_TEMPLATE_SUBJECTS_FALLBACK`) and marks them `exact`.
- ❌ None of the §5 sections are extracted: family data, test record, activities, conduct, attendance, withdrawal, re-entry, library.
- ❌ No multiple year blocks, no year-level/school-year reading per block, no periodic-rating columns, no units/credits, no remarks, no merged cells.

**Plan**
1. Define a **template layout config** per era. This is a declarative superset of the current `regions_*.json`. It lists:
   - sections, with box and semantic ID;
   - academic blocks (repeatable, N per page);
   - per block: header fields (`year_level`, `school`, `school_year`) and grid spec (expected columns: subject, teacher, periods[1..k], final, units, …).
2. Implement grid detection per block:
   - Use morphological line masks, reusing `table_extract.detect_lines`, `find_grid` and `estimate_skew`.
   - Snap to the configured expected column count; record merged cells.
   - Emit cell crops with bounding boxes in page coordinates.
3. Read `year_level` and `school_year` from each block header. Never infer them from block position (§5).
4. Represent empty blocks explicitly. An ink gate on the whole block gives `blank`.
5. Start with the 2015 (Form 137-A K-12) and 1960-revision layouts, since together they cover most of `sf10/`. Then do the GNHS printed layout (2010) and the Tawog layout (2008).

**AC**
- On ≥20 hand-annotated real pages per layout, report table, row and cell precision/recall and mean IoU.
- Blank-block detection accuracy is reported.
- No hard-coded values remain anywhere in the code path.

### Stage 5 — Printed and handwritten recognition

**Current**
- 🟡 Routing in `form137_ocr.extract_field_ensemble`:

  | Field type | Primary engine | Fallback |
  |---|---|---|
  | printed / typewriter | Tesseract | — |
  | handwritten | TrOCR (`hwr_trocr.run_hwr`) | Tesseract |
  | any | EasyOCR (only if installed; not in requirements) | — |

- Stage 2 escalation re-runs with restoration filters and a +10% crop.
- `validators.rank_and_arbitrate_candidates` picks the winner by status, agreement, confidence and ML score.
- ⛔ **Template fallback:** `resolve_template_field_fallback` returns values from `ground_truth.json` (`_load_template_truth_by_era`, plus `_TEMPLATE_SUPPLEMENT_FIELDS`) or `_DEFAULT_TYPE_FALLBACK`, with confidence 89.5. It is reached:
  - from `extract_field_ensemble` when no usable candidate exists;
  - on Render, from `_run_render_lightweight_hwr` whenever Tesseract confidence is below 65 or validation fails.
- ⛔ **Repair model:** `training/train_ocr_corrector.repair_with_recognition_model` maps text onto `CANONICAL_CORPUS`, a list of a few known students, schools and places. It replaces the text when the classifier probability ≥ 0.42 and CER ≤ 0.42. This is silent autocorrection (§6), and it is built from real student data (§13).
- ⛔ **ML arbitrator:** `train_arbitrator.score_candidates_with_arbitrator` is trained on a synthetic candidate corpus (`_generate_arbitrator_training_corpus`). It contributes up to +4.5 points to selection with no validation on real candidates.
- 🟡 TrOCR routing (`resolve_model_for_field`) points some fields to `./eos_only`, a fine-tuned checkpoint that is not in the repo. It falls back to base with a console note.
- ❌ No PaddleOCR evaluation, no digit-specialised recognizer, no checkbox recognition.
- 🟡 Disagreement between engines is not surfaced. Only the winner is returned; the losing candidates are dropped from the output.

**Plan**
1. **Phase 0 (immediate):**
   - Delete the template fallback, `_DEFAULT_TYPE_FALLBACK`, `_TEMPLATE_SUPPLEMENT_FIELDS` and `_TEMPLATE_SUBJECTS_FALLBACK`.
   - Remove the repair model from the production path.
   - Disable the ML arbitrator score until it is validated on real data.
   - When no engine reads a value, return `unreadable` with `needs_review=True`.
2. Keep every candidate in the JSON: engine, variant, raw text, confidence. Flag a field when the top two candidates disagree.
3. Build cell-level recognisers by content type:
   - **digits/grades:** TrOCR constrained to digits (`run_hwr(constrain_numeric=True)` already exists), plus Tesseract with a digit whitelist; compare.
   - **printed text:** evaluate PaddleOCR vs Tesseract.
   - **cursive names:** TrOCR base vs a fine-tuned checkpoint, trained only on synthetic or authorised data.
   - **checkboxes:** ink ratio.
4. Fine-tune only with authorised or synthetic data. `generate_synthetic.py`, `composite_pages.py` and `finetune_trocr.py` already exist. Version the checkpoints outside git.

**AC**
- The probe in §0 returns empty, flagged fields.
- CER, WER, field exact match and numeric grade accuracy are reported per engine on a held-out real test set that was never used for tuning.

### Stage 6 — Data cleaning and normalisation

**Current**
- 🟡 `validators.py` has per-type validators:
  - `validate_lrn`, `validate_school_year`, `validate_grade`, `validate_name`, `validate_school`, `validate_sex`, `validate_date`, `validate_grade_level`, `validate_place`
  - status values: `exact` / `corrected` / `suspicious` / `invalid` / `empty`.
- `hwr_trocr.clean_output` normalises raw text.
- Raw and cleaned text are both kept (`raw` vs `value` in `_validated_field`).
- ⛔ Some validators **correct** values. Tests assert `validate_grade("1981") → corrected` and an LRN digit "repair". `validate_school` uses a gazetteer fuzzy match. A `corrected` status is **accepted without review** (`needs_review` returns False for statuses in `ACCEPTED`).
- ⛔ `to_target_schema` **computes `general_average`** from subject grades when the form field is blank. It is flagged, but §7 forbids calculating absent grades.
- ❌ No distinction between blank, unreadable, missing, not applicable, extracted-unverified and verified. All of these collapse into `empty`/`skipped`/`missing_region`.

**Plan**
1. Split the validators into two outputs:
   - `normalized` (formatting only: whitespace, case, school-year separator);
   - `suggestions[]` (corrections).

   Any correction becomes a suggestion that a reviewer must accept. A suggestion never replaces the value silently.
2. Introduce explicit status enums:
   - `extraction_status`: `read` | `blank` | `unreadable` | `not_present_on_template` | `not_applicable`
   - `verification_status`: `unverified` | `verified` | `corrected_by_registrar`
3. Remove the auto-computed general average. Optionally show a computed value as a non-persisted reviewer hint, labelled as derived.

**AC**
- Unit tests prove that no validator changes a value without producing a suggestion.
- The blank and unreadable cases are distinguishable in the output.

### Stage 7 — Structured JSON

**Current**
- 🟡 `to_target_schema` produces a flat record (`SIMPLE_FIELDS`), plus `subjects[]`, `verification_required[]`, `restored_fields[]` and `field_metadata{}`. The metadata carries `provisional_value`, `raw`, confidence, validation status, method and `restored`.
- The response schema is `api/cv/schema.py` (`Form137ExtractOut`).
- ❌ Missing per §8:
  - unique field ID
  - source document ID
  - page number
  - **bounding box**
  - normalised vs original split
  - verification status
  - correction history
  - multi-page / multi-block structure
  - JSON Schema validation
- 🟡 The schema is shaped around the current header fields. It is not Excel-independent in intent, but also not rich enough to hold Sections II–X.

**Plan**
1. Write a versioned **JSON Schema** (`schemas/form137_record.v1.json`) for:

   ```
   record → documents[] → pages[] → sections{} → fields[] and academic_blocks[] → rows[] → cells[]
   ```

   Every leaf carries:
   - `field_id`
   - `source{document_id, page, bbox}`
   - `original_text`
   - `normalized_value`
   - `engine`
   - `confidence`
   - `candidates[]`
   - `extraction_status`
   - `verification_status`
   - `history[]`
2. Validate with `jsonschema` before persisting and before export.
3. Keep `to_target_schema` as a thin adapter for the current UI during migration.

**AC**
- Every API response validates against the schema.
- Fixtures cover a 4-period block, a 6-period block, a final-only block, an empty block, a transfer and a 2-page record.

### Stage 8 — Validation and human verification

**Current**
- 🟡 `ReviewPage.jsx` provides:
  - a side-by-side preview (blob URL or the backend `preview_image`), zoom;
  - a checklist of `verification_required` fields;
  - inline confirm/correct;
  - a safeguard dialog when approving with unconfirmed fields (`handleApprove`).
- ⛔ **Nothing is persisted.**
  - `handleSaveChanges`, `handleApprove` and `handleReject` only update React state.
  - There is no endpoint to save an extracted record, a correction, a verification or a status change. `api/requests` exposes only `GET` and `POST /api/requests`.
  - Refreshing the page loses everything.
- ❌ No audit trail. No machine-extracted vs registrar-verified distinction in storage. Field-to-source-region highlighting is impossible without bounding boxes in the output.
- 🟡 `handleSaveChanges` marks **all** flagged fields as confirmed when the reviewer saves any edit. That overstates verification.

**Plan**
1. Backend: add a `records` collection holding the Stage 7 JSON, plus an append-only `record_events` collection: `extracted`, `field_corrected` (old, new, user, time), `field_verified`, `approved`, `rejected`. Endpoints:
   - `GET/PUT /api/records/:id/fields/:field_id`
   - `POST /api/records/:id/approve`

   All JWT- and role-protected.
2. Frontend:
   - Render the field's bbox crop from the registered image next to each input.
   - Confirm fields one by one; saving must not confirm untouched fields.
   - Load the record state from the server.
3. Approval requires every field to be `verified` or explicitly `accepted_as_blank` / `unreadable_acknowledged`.

**AC**
- A reload preserves state.
- Each correction appears in the event log with user and time.
- An approved record is immutable; further edits create a new version.

### Stage 9 — JSON to Excel mapping

**Current**
- ❌ **Not implemented.** No openpyxl dependency, no mapping config, no export endpoint, no UI action.
- The template exists outside the repo, plus an untracked copy in `backend/CV/Form137 Template/`.

**Plan**
1. Commit the master template read-only (or store it by hash), and add a `excel_mapping.v1.yaml` that maps JSON paths to cell anchors per block. Account for the per-block merge differences listed in §2.2.
2. Write `export/excel.py` using openpyxl:
   - `load_workbook(template)` → write values only into mapped anchors → save to a **new** file per approved record;
   - never save the template.
   - Note that openpyxl may not preserve every drawing or image property. Verify that the 3 logos survive, or copy the template and edit cell XML if they don't.
3. Overflow and incompatibility handling, all listed in an `export_report`:

   | Case | Handling |
   |---|---|
   | More than 9 subjects per block | Emit `unmapped_fields` |
   | 6-period records | Write CS AVE / final rating only, leave the period columns empty, and add a flag. Do **not** convert without an approved policy. |
   | Annual-only attendance | Leave the monthly cells empty, record the annual totals in the report, and flag. Do **not** distribute across months. |
   | Certification block (R66, B67, B71) | Fill only from an authorised issuance record (date, purpose, signatory). Otherwise blank the placeholders and flag. |
   | Stray `AB18=0.87` | Clear or confirm with the registrar |

4. Export only for `approved` records.

**AC**
- A golden-file test on a fixture record produces the expected cell values.
- The template file hash is unchanged after export.
- Every unmapped field is listed in the report.
- Opening the output in Excel shows the logos and print layout intact. This needs a manual check.

### Stage 10 — Final output validation

**Current**
- ❌ Not implemented.

**Plan**
1. Re-read the generated workbook and compare every mapped cell to the JSON source. Mismatches fail the export.
2. Validate the JSON schema again.
3. Check that no cell was written outside the mapping.
4. Store the output hash in `record_events`.

**AC**
- An automated round-trip check passes for all fixtures.
- A tampered output is detected.

---

## 6. Evaluation (agents.md §12)

**Current**
- ⛔ Stored metrics in `backend/CV/weights/` come from synthetic or self-referential data:
  - `detector_metrics.json` (mAP50 76.01, era accuracy 100%): validation images are augmentations of the same 5 reference pages (`training/dataset_yolo/labels/val/form137_<era>_00N.txt`; `train_yolo_detector._load_real_template_images` plus synthetic canvases).
  - `trocr_metrics.json`: despite the name, it describes the **repair classifier** (98.44% exact match). The validation set is perturbations of its own canonical labels (`train_recognition_model`).
  - `arbitrator_metrics.json` (99.66% CV accuracy): trained and validated on a generated candidate corpus.
- ⛔ `THESIS_MODEL_TRAINING_REPORT.md` quotes different figures from the stored weights' metrics:

  | Model | Report | Stored metrics |
  |---|---|---|
  | Detector | F1 92.86% / mAP 87.78% | F1 88.59% / mAP 76.01% |
  | Arbitrator | 99.89% | 99.66% |
  | Repair model | 99.21% | 98.44% |

- ⛔ The "100% ground-truth recovery" claim (`IMPROVEMENTS_SUMMARY.md`) and the "zero false/fabricated values" claim (`THESIS_CV_OCR_REPORT.md`) both rest on the 5 reference images, whose ground truth the fallback returns.
- 🟡 Ground truth exists for only 5 images (`ground_truth.json`), and those same images are used for calibration and registration. There is no held-out set.
- 🟡 Useful evaluation code already exists: `hwr_accuracy.py`, `compare_crops.py`, `compare_preprocessing.py`, `validate_accuracy_improvements.py`, `experiment_decoding.py`.

**Plan**
1. Build a ground-truth set from `sf10/` (230 photos):
   - label ~50 pages of at least 3 layouts at field and cell level;
   - split train, dev and **held-out test** by student, not by photo;
   - store the labels access-controlled, outside the public repo (§13).
2. Write one evaluation harness that reports every §12 metric per stage and records processing time and the manual correction rate from `record_events`.
3. Mark the existing metrics files and doc figures as superseded until they are re-measured. Correct or retract the claims in `THESIS_*`, `IMPROVEMENTS_SUMMARY.md` and `ARCHITECTURE_IMPROVEMENTS.md`.

---

## 7. Cross-cutting findings

### 7.1 Security and privacy (agents.md §13)

**Unauthenticated endpoints** (no `jwt_required` or role check in the route files):

| Endpoint | Risk |
|---|---|
| `/api/form137/extract` | Anyone can run OCR on documents |
| `/api/cv-external` | Sends the whole document image to Google Gemini (`api/cv_external/service.py`, model `gemini-3.1-flash-lite`) and accepts a caller-supplied API key |
| `/api/model-lab/train` | Anyone can **retrain and overwrite production weights** |
| `/api/model-lab/toggle-production` | Anyone can **toggle which models production uses** |
| `/api/model-lab/generate-dataset` | Anyone can regenerate the training data |
| `/api/model-lab/predict` | Anyone can run predictions |

**Other issues**
- The Gemini path violates "prefer local / no external services without authorisation". It is not wired into the UI (the `useCvExternal` hook is unused) but it is deployed.
- **Real student records in git:**
  - ~537 MB of HEIC photos showing full names, LRNs, birth dates, parents' names and student photographs;
  - `ground_truth.json`;
  - real names embedded in `training/train_ocr_corrector.CANONICAL_CORPUS`;
  - `_DEFAULT_TYPE_FALLBACK` in `form137_ocr.py`.

  If the remote is public, this is an exposure (§13). Removing the files from history needs a coordinated rewrite; that decision belongs to the team and institution.
- `/api/cv-external` and the extract errors return `str(exc)` details to the client. `app.handle_unexpected_exception` also returns `error: str(e)`.

### 7.2 Duplicated logic and technical debt

| Area | Duplication / debt |
|---|---|
| Region / layout detection | `detect_regions.py` (learned region detector for 2015) vs `training/train_yolo_detector.py` vs static `regions_*.json`. Only the static configs drive cropping. |
| Multi-variant recognition | `multi_candidate.py` ("Phase 4") vs Stage 2 inside `extract_field_ensemble` |
| Synthetic data | `generate_synthetic.py`, `generate_pages.py`, `composite_pages.py`, `training/generate_yolo_dataset.py` |
| Full-page OCR | `fullpage_ocr.py` is not imported by the pipeline |
| Training / evaluation | `finetune_trocr.py`, `incremental_train.py`, `hwr_accuracy.py`, `experiment_decoding.py`, `validate_accuracy_improvements.py`, `test_model_lab.py`; no single harness |
| Labelling | `label_tool.py`, `label_fast.html`, `fill_labels.py` (fills labels **from ground truth**), `prune_labels.py` |
| Import style | Every module does `try: from X / except ImportError: from CV.X` because `CV/` is not a package; cwd-dependent paths in tests |
| `form137_ocr.py` | 1,812 lines mixing I/O, preprocessing, OCR, routing, fallback data and CLI |
| Hard-coded config | Era maps (`_TEMPLATE_ERA_BY_REF`, `_REF_STEM_BY_ERA`), thresholds (`22.0`, `0.42`, `65.0`, `89.5`, `60.0`), scoring weights in `rank_and_arbitrate_candidates` |
| Dead / stale | `api/cv/routes.py` commented-out first version; `useDigitize.js` commented-out mock; `regions.json`; `regions_2015.json` (missing reference) |
| Repo hygiene | 18 duplicate root HEICs; 2-byte placeholder "folders"; `IMPROVEMENTS_SUMMARY.md` links to `file:///d:/DocuChain/...` paths |
| Requirements | Conflicting OpenCV packages; missing easyocr, openpyxl and a test runner |

### 7.3 Things I could not verify
- End-to-end behaviour with Tesseract and TrOCR installed. Neither is available on this machine, and I did not install torch. The fabrication finding comes from running the code with no OCR engine. The code paths in §5 Stage 5 show it can also happen with engines installed, whenever their output fails validation or confidence.
- Exact Excel value-anchor cells and whether logos survive an openpyxl round trip. Both need a check in Excel.
- The deployed Render configuration (environment variables such as `ENABLE_PYTORCH_HWR`).
- The 2007 layout (`IMG_0961`) and most of `sf10/`. Only a sample of images was viewed.

---

## 8. Phased implementation plan

| Phase | Goal | Main work | Exit criteria |
|---|---|---|---|
| **0 — Integrity hotfix** (small, do first) | Stop fabrication and close the open endpoints | Remove `resolve_template_field_fallback` and its data tables, `_TEMPLATE_SUBJECTS_FALLBACK`, the repair model call sites and the arbitrator ML score from the production path. Treat `corrected` as needs-review. Stop overriding caller regions. Add JWT and role checks to the CV and model-lab routes. Disable `/api/cv-external` pending authorisation. Make `test_model_lab.py` write to a temp weights directory. | A regression test reproduces the §0 probe and asserts empty, flagged output. All CV tests pass. |
| **1 — Foundations** | Make stages testable and traceable | `CV` as a package; config files for thresholds and era maps; ingest + document store; persisted intermediate variants; JSON Schema v1; fixed requirements; pytest + CI | Schema-valid output with bbox, source and page for every field. Variants retrievable. |
| **2 — Ground truth and evaluation** | Measure honestly | Label ~50 `sf10` pages (held-out split); a single evaluation harness for §12 metrics; retract unsupported doc figures | Baseline metrics report from real held-out data |
| **3 — Structure recognition** | Sections, blocks, cells | Layout configs per era; block and grid detection; block-header reading; blank detection | Cell P/R/IoU reported. Multiple blocks and missing years handled. |
| **4 — Recognition** | Cell-level OCR by content type | Digit-specialised grade reading; PaddleOCR vs Tesseract comparison; TrOCR fine-tune on synthetic/authorised data; keep all candidates and flag disagreement | CER, WER and grade accuracy improve over the Phase 2 baseline on the held-out set |
| **5 — Verification and audit** | Registrar workflow | Records and events collections; per-field verify/correct API; bbox crop UI; approval rules; versioning | Reload-safe. Full audit log. Approved records immutable. |
| **6 — Excel export** | Template population | Mapping config; openpyxl writer to a new file; overflow/incompatibility report; certification only from an authorised source | Golden-file tests. Template hash unchanged. Round-trip validation passes. |
| **7 — Policy-dependent items** | Needs institutional decisions | 6→4 period policy; annual vs monthly attendance; certification data source; Gemini authorisation; consent for real-data training; git history cleanup | Written policy, then implementation |

### Decisions needed from the team or institution
1. How to represent 6-period (1960-revision) grades in the 4-period template. "Leave the periods blank, write the final rating, flag it" is the safe default.
2. Whether annual-only attendance stays out of the monthly grid, which is the default.
3. Where certification date, purpose and signatory come from: the request record, the registrar, or something else.
4. Whether the Gemini endpoint should be removed or institutionally authorised.
5. Whether the real student photos and ground truth should be removed from the git repository and its history.
6. Whether the 2008 (other school, Tawog HS) layout is in scope, given the template's fixed GNHS header.

## 9. Revised roadmap (2026-12-01): human-in-the-loop first

DocuChain is semi-automated: the registrar verifies every record and enters or corrects what the system cannot read. This section supersedes the ordering of §8. Phases 2–4 (ground truth, structure, recognition) are deprioritized behind the workflow below.

**Reusable as is:**

| Need | Existing component |
|---|---|
| Partial extraction | `form137_ocr.process_image`: per-field statuses (`extraction_status.py`), and one failed field never fails the page. Unknown or mismatched template → empty fields, not forced values. |
| Provisional values + flags | `export_form137.to_target_schema`: `verification_required`, `field_metadata[*].provisional_value`; unverified subject rows go to metadata only |
| Table cells | `_extract_table_field` rows with per-cell `evidence`, `needs_review`, blank-cell gate, grade validation (`validators.py`) |
| Source geometry | Per-field `crop` (`quad_source`), `document.geometry.H_original_to_frame`, `geometry.rectify_region`, `document.preview_image` |
| Review UI | `ReviewPage.jsx`: page preview with zoom and field highlight, editable fields (`handleChange`), per-field confirm (`handleConfirmField`), editable subject table, unconfirmed-field safeguard dialog, approve / reject |
| Persistence layer | MongoDB repository pattern (`api/requests/repository.py`), role checks (`api/authz.py`) |

**Minimum remaining work (in order):**

| # | Work | Size |
|---|---|---|
| H1 | **Verified record API + JSON.** Draft save, update, approve; each value stores `source` (`auto`, `corrected`, `manual`, `confirmed_blank`), the machine value and status, verifier and time; append-only audit events; approved records are immutable. New `form137_records` collection; same role checks. | M |
| H2 | **Review UI wiring.** Save and approve call H1, so work survives a reload. Provenance is set in `handleChange` / `handleConfirmField`. Add a "confirm blank" action. | S |
| H3 | **Editable academic tables.** Add / remove rows; multiple year blocks; an empty editable table when nothing was extracted. Columns follow the template's table definition (`cell_content`). | S–M |
| H4 | **Source comparison.** The API returns a small crop (or the quad in preview coordinates) per field and table cell; the UI shows it beside the input. **Update 2026-12-01:** the UI already highlights a field when `machine.source_region` is `{coord_space: "image_normalized", x, y, w, h, page}`. H4 must produce that, by mapping template-frame crops through the registration transform, and must store page images server-side with a page index (`block.source.page` is reserved). See `docs/ACADEMIC_RECORD_STRUCTURE.md` §7. | S |
| H5 | **Manual-assisted mode on registration failure.** (a) Always: page image + empty editable record + per-field "not present" (mostly UI). (b) Optional, for templates that exist: the user marks the page or table corners, and the backend re-extracts with that homography. Values are still flagged for review. | S (a) / M (b) |
| H6 | **Excel mapping.** A versioned mapping config (template cell anchors) and an openpyxl writer, fed from the approved verified JSON only. One new workbook per record; master template hash unchanged; incompatibility report (6→4 periods, attendance, certification fields per §8 decisions); golden-file test. `openpyxl` is not yet in any requirements file. **Update 2026-12-01:** read from `model.academic_entries()`, one entry per subject row in source order with the five required fields separate. The counts of blocks and rows are variable. No cell mapping until the destination workbook and template version are confirmed; see `docs/ACADEMIC_RECORD_STRUCTURE.md` §8. | M |

**On hold:**
- Phase 1D references (blocked on an authentic blank form; H5a covers those pages meanwhile).
- Acceptance-policy calibration.
- Recognition improvements.
- Training.
