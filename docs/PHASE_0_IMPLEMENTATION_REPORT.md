# DocuChain — Phase 0 Implementation Report

**Scope:** data integrity, security, ground-truth isolation, confidence and validation correctness, and non-destructive regression testing.

**Basis:**
- `docs/GAP_ANALYSIS_AND_PLAN.md`
- `backend/CV/agent must read/agents.md`

**Baseline:** commit `711b1fe` (`main`). The working tree was clean except for three untracked folders, all preserved untouched:
- `backend/CV/agent must read/`
- `backend/CV/Form137 Template/`
- `docs/`

**Date:** 2026-12-01

**Status:** Phase 0 changes are implemented and the regression suite passes. Several items are **blocked or unverified**; they are listed in §9. Nothing has been committed. Review is requested before Phase 1.

> **Privacy:** This report contains no student names, LRNs, birth dates or other personal values. Measurements on real files are reported as counts and sizes only.

---

## 0. Definition-of-done status

| Requirement | Status | Evidence |
|---|---|---|
| No unsupported academic information is generated | **Met for every mechanism found**; real-engine run not executed | §2.1; tests A–F, H, I (§3); before/after probe (§5). Tesseract and TrOCR are not installed here, so engines were absent or mocked (§9). |
| Ground-truth records isolated from inference | **Met in code**; the file is still in the repository | Test I, static and dynamic (§3). `ground_truth.json` still tracked (§7). |
| Missing OCR engines fail explicitly | **Met** | Test C; `engine_unavailable` status (§2.4) |
| Blank documents rejected or flagged | **Met** | Test A; `blank_document` (§2.3) |
| Uncertain corrections require review | **Met** | Test F; `corrected` is no longer accepted (§2.2) |
| Confidence scores not fabricated | **Met in production and the Model Lab playground** | §2.4; tests C, F. Historical metrics files are still present but flagged (§8). |
| Explicit template configurations respected | **Met** | Tests E, H (§2.3) |
| Sensitive endpoints require authorization | **Met; tested with a mocked user store** | Test G (§6). Not tested against a live database or deployment. |
| Regression tests do not overwrite production assets | **Met** | SHA-256 of all 9 weight and dataset files unchanged after a full run (§4) |
| Unsupported accuracy claims identified | **Met** | §8; notices added to 5 documents |
| Sensitive repository contents have a remediation plan | **Documented, not executed** (by design) | §7 |

---

## 1. Baseline (before any change)

### 1.1 Tests

Environment: an isolated virtual environment, described in §4.

| Result | Count |
|---|---|
| Passed | 46 |
| Skipped | 1 |
| Failed | 1 |

- The failure was environmental: `app.py` imported `google-genai` at module load, and the package was not installed.
- The baseline suite **asserted fabrication**: `test_run_hwr_uses_lightweight_pipeline_on_render` passed a *blank* crop and required the result to be `"82"`, which is a reference student's general average.

### 1.2 Synthetic probe

The probe runs the pipeline on generated pages. It prints a value only if that value is printed on the page; anything else appears as `<NOT ON PAGE>`. Results are in §5.

Before Phase 0:
- A page containing only "85" and "72" produced `general_average = <NOT ON PAGE>`, status `exact`, confidence 98.7, `needs_review = False`. That value was published.
- During the gap analysis, the same mechanism also produced a real student's name and another real student's LRN (see the gap analysis §0).
- Blank and digits-only pages were classified as the **1983** template.
- Caller-supplied regions were silently replaced.
- With Tesseract absent, the pipeline crashed (`TesseractNotFoundError`) instead of reporting a status.

### 1.3 Registration measurement

Templates are recognized by registering the photo to a reference image: ORB features plus a RANSAC homography that passes the sanity check.

| Photo set | Inliers against best template | Notes |
|---|---|---|
| Each reference photo vs. its own template | 2686–2858 | at 1000 px / 3000 features |
| 10 other real photos (`Images/IMG_18xx`, `Images/sf10/*`) | **0–15** for every template | production threshold is 400 inliers |
| Synthetic pages (blank, digits, noise, ruled grid) | 0 | |

At production settings (1600 px / 8000 features) the other real photos still get at most 15 inliers.

**No real photo other than the five references can currently be registered to any template.**

---

## 2. Implemented changes

Files are listed with the functions that changed. Line numbers drift, so functions are named instead.

### 2.1 Fabrication and unsafe fallbacks removed

**`backend/CV/form137_ocr.py`**
- **Removed** `resolve_template_field_fallback`, `_load_template_truth_by_era` and `_infer_template_era`.
- **Removed** the tables `_TEMPLATE_SUPPLEMENT_FIELDS`, `_TEMPLATE_SUBJECTS_FALLBACK` and `_DEFAULT_TYPE_FALLBACK`. Together these copied ground-truth names, LRNs, places, grades and subject lists into output at confidence 89.5–100.
- **Removed** the filename heuristics (`_TEMPLATE_ERA_BY_REF`), the thumbnail matcher (`_get_template_thumbnails`) and the default to `"2015"`.
- `extract_field_ensemble` was rewritten:
  - Candidates come only from engines reading *this* crop.
  - Engine availability is recorded per field in `engines`.
  - No fallback path exists.
- `process_image` was rewritten (§2.3):
  - It no longer calls the trained detector.
  - It no longer ignores alignment failure on Render. Previously the `RENDER` environment variable disabled the failure flag.
- `_extract_table_field` (new): there is no hard-coded subject list. Extracted rows always require review.
- `process_directory` (CLI) prints statuses only, never values. This also fixes a `KeyError` on `gen_avg['status']`.

**`backend/CV/hwr_trocr.py`**
- `_run_render_lightweight_hwr`:
  - Removed the call to the recognition-repair model.
  - Removed the template fallback that fired when confidence was below 65 or validation failed.
  - Removed the invented default confidence of 65.0.
  - It now returns `engine: tesseract_lightweight_hwr`, `engine_status`, and Tesseract's own confidence or `None`.
- `run_hwr`:
  - Removed the repair call.
  - If TrOCR cannot load, it returns `engine_status: unavailable`. It no longer falls through to the lightweight path, which is how a missing PyTorch install used to produce real names.
  - `template_era` is accepted but ignored.

**`backend/CV/validators.py`, `rank_and_arbitrate_candidates`**
- The trained ML arbitrator no longer influences production ranking.
- Candidates that disagree are flagged: `disagreement`, plus a reason listing the alternatives.
- All candidates are summarised in `candidates` so the reviewer can see them.

**`backend/CV/export_form137.py`, `to_target_schema`**
- Removed the auto-computed general average (agents.md §7).
- Subject rows that need review are not published in `subjects`; they are kept in `field_metadata.subjects.provisional_value`.
- Added `document_status`, `template`, and per-field `suggested_value`, `extraction_status`, `verification_status` and `confidence_source`.

**`frontend/.../ReviewPage.jsx`**
- Removed the invented `grade_level: "Grade 10"` default.
- Subject rows needing review are shown from the review metadata.
- Saving edits no longer marks *every* flagged field as confirmed. That previously recorded untouched machine values as human-verified.
- A message is shown for each document status.

### 2.2 Validation

`backend/CV/validators.py` (all validators)

**Result shape** is now `{value, status, reason, raw, suggestion}`.

**New statuses:**
- `normalized`: formatting only.
- `unvalidated`: no validator exists for the data type.

**Formatting-only changes** are applied and **accepted**:
- whitespace and separators, e.g. `2015 - 2016` → `2015-2016`
- edge punctuation on grades, e.g. `82.` → `82`
- the `F`/`M` abbreviation
- case
- month spelled in full
- ISO date padding

**Semantic changes** return `status: corrected`, `value: None`, `suggestion: <candidate>`, and always require review:
- year-prefix removal, e.g. `1981` → `81`
- letter-to-digit confusion repair, e.g. `O` → `0` in LRNs, grades, years and dates
- dropping letters or interior characters from numbers
- gazetteer near-matches for school and place names (never applied)
- dropping tokens that contain digits
- partial grade-level matches
- guessed month names

`ACCEPTED` is now `{exact, normalized}`. Before Phase 0 it included `corrected`.

**`validate_grade_level`** no longer matches roman numerals inside longer text. Previously any text containing the letter "I" became "First Year".

**`form137_ocr._validated_field`**
- Keeps the original text in `raw` and stores the correction separately in `suggested_value`.
- A value with no engine confidence (TrOCR) now requires review.

### 2.3 Template selection policy

**New module:** `backend/CV/template_selection.py` (`select_template`, `classify_template`, `assess_page_content`, `TEMPLATE_REGISTRY`)

| Situation | Behaviour |
|---|---|
| Caller passes `regions` | Used exactly as given (`mode: explicit_regions`). Without a reference image the document is `unregistered` and every field is flagged. |
| Caller passes a regions file | That template is used and never swapped (`mode: explicit_template`). If registration fails the status is `template_mismatch` and every field is flagged `unaligned`. |
| `auto` | Pixel-only classification by registration evidence. Requires ≥ 150 inliers and no second template within 50% of the best. Otherwise `unknown_template` or `ambiguous_template` is returned and **no field is read**. |
| Blank page | `blank_document`; no field is read. |

- Filenames are not used anywhere in classification.
- `api/cv/service.extract_form137` stores the upload under a fixed name (`upload<ext>`) and no longer resolves the template itself.
- Classification takes about **3 s per page**, measured locally: 5 references × 4 orientations.
- One bug was found and fixed during testing. Full-resolution targets were matched against 2000 px references, so `homography_sanity` rejected even a reference matched against itself (implied scale ≈ 0.35). Both images are now resized to the same long edge (`WORKING_LONG_EDGE`).
- `_find_reference_file` now also searches `backend/CV/Images`.

### 2.4 Confidence and status vocabulary

**New module:** `backend/CV/extraction_status.py`

| Field `extraction_status` | Meaning |
|---|---|
| `extracted` | Engine output that passed validation. Still unverified. |
| `blank` | The field area contains no ink. |
| `unreadable` | Ink is present but no engine produced a usable value. |
| `needs_review` | A value, raw text or suggestion exists but is uncertain. |
| `engine_unavailable` | No recognition engine could run for this field. |
| `unknown_template` | The page layout was not identified; nothing was read. |
| `extraction_failed` | An error stopped extraction for this field. |
| `verified` | **Reserved for humans. Never set by the pipeline.** |

- Every field also carries `verification_status: "unverified"`.
- Document statuses: `processed`, `blank_document`, `unknown_template`, `ambiguous_template`, `template_mismatch`, `unregistered`, `extraction_failed`.

**Confidence types are now kept separate:**

| Signal | Where it is reported |
|---|---|
| Page content | `document.page_content`: raw ink ratio and component count. Not a quality score. |
| Template evidence | `document.template_selection.classification.evidence`: raw inlier counts, deliberately not converted to a percentage. |
| Cell/region detection | Fixed template boxes; no detection confidence is claimed. |
| Recognition confidence | `confidence` plus `confidence_source` (`tesseract_mean_word_confidence` / `easyocr_mean_confidence`), or `None`. |
| Validation | `validation_status` |
| Human verification | `verification_status` |

**Other confidence fixes:**
- `_extract_table_field` uses EasyOCR's real confidence. It previously used a hard-coded 1.0.
- `form137_ocr.run_ocr` raises `EngineUnavailable`.
- `_is_tesseract_available` now honours the configured Tesseract path, not just `PATH`.
- `correct_orientation` degrades instead of crashing when Tesseract is missing.

**Model Lab (`backend/CV/training/`):**
- `train_yolo_detector.predict_fields_with_detector`:
  - Removed the clamps that forced detector confidence into 86–99.4 and 55–95.
  - No longer trains a model as a side effect when weights are missing.
- `model_lab_engine.predict_with_trained_models`:
  - Removed the hard-coded `ocr_confidence: 92.0`, `ml_arbitrator_score: 94.5 / 91.0` and the `"exact"` defaults.
  - Returns `unknown_template` instead of defaulting to 2015.
- `model_lab_engine.get_lab_status`:
  - Removed invented dataset counts (150/120/30/870).
  - Adds `metrics_validity.valid_for_real_documents: false`.
- `model_lab_engine.ensure_weights_initialized` no longer trains models during a status or prediction call.
- `set_production_mode(True)` raises `ProductionUseBlocked`.
- `active_config.json` flags are all set to `false`.
- `train_ocr_corrector.train_recognition_model` raises `PermissionError` unless `DOCUCHAIN_ALLOW_STUDENT_DATA_TRAINING=true`, because its corpus contains real student records.
- `train_all_models_sync` skips that stage and logs why.

### 2.5 Security changes

See §6. Code locations:

| Area | Files |
|---|---|
| Role decorator | `backend/api/authz.py` (new: `roles_required`, `ADMIN_ROLES`, `EXTRACTION_ROLES`) |
| Extraction | `backend/api/cv/routes.py`, `backend/api/cv/service.py` |
| External OCR | `backend/api/cv_external/routes.py`, `backend/api/cv_external/service.py` (`external_ocr_enabled`, lazy import) |
| Model Lab | `backend/api/model_lab/routes.py`, `backend/api/model_lab/service.py` (`training_enabled`) |
| Accounts | `backend/api/users/routes.py` |
| Error handling | `backend/app.py` (`handle_unexpected_exception`) |
| Upload limit | `backend/config.py` (`MAX_CONTENT_LENGTH`) |
| API schema | `backend/api/cv/schema.py` (`document_status`, `template`) |

### 2.6 Non-destructive tests and data hygiene

**Test isolation**
- `training/generate_yolo_dataset.py`, `train_arbitrator.py` and `train_ocr_corrector.py`: `WEIGHTS_DIR` and `DATASET_DIR` can be overridden with `DOCUCHAIN_WEIGHTS_DIR` and `DOCUCHAIN_DATASET_DIR`.
- `backend/CV/test_model_lab.py`:
  - Redirects both directories to a temporary directory before importing.
  - Purges already-imported training modules.
  - `setUpModule` **refuses to run** if any module still points at production.
  - Expectations updated for the Phase 0 policy.

**Synthetic test fixtures** in `test_pipeline.py`, `test_historical_enhancement.py` and `test_cv_resilience.py`:
- Real names, an LRN, a birth date and a birthplace were replaced with synthetic values.
- Tests that asserted removed behaviour were inverted:
  - blank crop → `"82"`
  - auto-computed average
  - filename-based routing
  - corrections applied as values

**Comment hygiene**
- `validators.py` and `hwr_trocr.py`: real names in comments and docstring examples were replaced with synthetic ones.

**Frontend logging**
- `console.log` calls that printed extraction results, the signed-in user, or request data (student name, LRN) were removed from:
  - `ReviewPage.jsx`
  - `dashboard/pages/DashboardPage.jsx`
  - `requestor/pages/DashboardPage.jsx`
  - `requestor/pages/RequestDetailsPage.jsx`

**`.gitignore`**
- New rules for photographs, local datasets and labels, extraction outputs and local checkpoints (§7.3).

---

## 3. Regression tests

New files:
- `backend/CV/test_phase0_integrity.py`: A–F, H, I and a positive control.
- `backend/test_phase0_security.py`: G.

All fixtures are synthetic. The only real files read are the reference photos, which registration needs; they are never modified.

| ID | Test(s) | Asserts |
|---|---|---|
| A | `TestA_BlankDocument` (3) | Auto mode gives `blank_document` with no fields. Explicit regions give every field `blank`, empty value, `confidence None`. Nothing published. |
| B | `TestB_DigitsOnlyPage` (2) | Auto mode gives `unknown_template`, nothing read. Explicit regions give `unregistered`, every field flagged, no value off the page, nothing published. |
| C | `TestC_EngineUnavailable` (3) | With Tesseract, EasyOCR and TrOCR absent, inked fields are `engine_unavailable` with `confidence None`. The Render path reports `unavailable`. TrOCR failure does not fall through. |
| D | `TestD_UnreadableHandwriting` (1) | Garbage engine output gives `needs_review`/`unreadable`, the raw text is preserved in `raw`/`candidates`, nothing published. |
| E | `TestE_IncorrectTemplate` (2) | An explicit 2007 template on a non-2007 page gives `template_mismatch` and keeps `regions_2007.json`. Auto mode returns unknown/ambiguous for grid, digit and noise pages. |
| F | `TestF_ValidatorCorrection` (5) | `1981` gives value `None`, suggestion `81`, raw kept, review required. Gazetteer matches are suggestions only. Formatting is accepted, letters removed are not. An unscored value requires review. |
| G | `TestUnauthorizedRequests` (14) | 401 for anonymous extraction and Model Lab calls. 403 for requestor, inactive, malformed-identity and wrong-role users. 409 for enabling production models and for training when disabled. External OCR is 401 for anonymous and 403 when disabled. Account edit/create is Admin only. `/api/requests` is 401 for anonymous. A 500 response does not leak exception text. Upload limit is set. |
| H | `TestH_ExplicitRegions` (2) | Caller regions without a path are used exactly, with mode `explicit_regions`. A regions file is not swapped. |
| I | `TestI_GroundTruthIsolation` (2) | **Static:** executable production code (comments and docstrings excluded) contains no reference to ground truth, `labels.csv`, the repair corpus or model, or the removed fallbacks. **Dynamic:** `builtins.open` is spied during explicit and auto runs; no ground-truth, label or `.pkl` model file is opened. |
| + | `TestPositiveControl_ValuesWithEvidenceArePublished` (1) | The 2015 reference photo under a neutral filename, in auto mode with the OCR engine mocked to return a synthetic school name: `processed`, template 2015, `school` is `extracted` and published, and a value that fails grade validation is not published. This proves Phase 0 does not block evidence-backed output. |

Updated existing tests:

| Test | Change |
|---|---|
| `test_cv_resilience.test_run_hwr_lightweight_path_never_invents_a_value` | Inverted |
| `test_cv_resilience.test_detect_document_template_era_uses_pixels_not_filenames` | References copied to neutral names |
| `test_cv_resilience.test_extract_form137_auto_template_ignores_client_filename` | Rewritten for the new auto handling |
| `test_pipeline.test_general_average_is_never_computed` | Replaces the auto-computed-average test |
| `test_pipeline.test_end_to_end_reference_image_structure` | Structural assertions only; no ground-truth values |
| `test_historical_enhancement` validator tests | Suggestion contract |
| `test_model_lab` | Isolation and the policy expectations |

---

## 4. Test execution results (actual)

**Environment:** isolated virtual environment (`Python 3.14.2`, `numpy 2.5.5`, `opencv-python-headless`, `pillow 13.0.0`, `pillow-heif`, `pytesseract 0.3.13` without the Tesseract binary, `scikit-learn`, `APIFlask 3.1.1`, `Flask 3.1.3`, `pymongo 4.17.0`, `pytest 9.2.0`).

**Not installed:** Tesseract, PyTorch, transformers, EasyOCR, google-genai.

**Command** (from the repo root):

```
python -m pytest -p no:cacheprovider backend/test_auth_login.py backend/test_landing.py \
  backend/test_cv_resilience.py backend/test_phase0_security.py backend/CV/test_pipeline.py \
  backend/CV/test_historical_enhancement.py backend/CV/test_phase0_integrity.py backend/CV/test_model_lab.py
```

**Result:** **89 passed, 1 skipped**, 29 subtests passed, in 59 s.

- Skipped: `test_end_to_end_reference_image_structure`, because torch and transformers are not installed.
- **Production assets unchanged:** SHA-256 of all 9 files was recorded before and verified after the full run, including `test_model_lab.py`, which trains models: `weights/*.pkl`, `weights/*_metrics.json`, `weights/active_config.json`, `dataset_yolo/manifest.json` and `dataset_yolo/data.yaml`.
- No temporary file was left in the repository.

**Frontend**
- `node_modules` is not installed, so no build or lint was run.
- The four edited JSX files were syntax-checked with `esbuild` and all parse.
- **The UI was not exercised in a browser.**

---

## 5. Before and after: synthetic extraction

Probe pages are generated: a 1600×1200 blank page, and the same page with "85" and "72" printed. Values not printed on the page are shown as `<NOT ON PAGE>`. No OCR engine was installed in either run.

| Case | Before | After |
|---|---|---|
| A: blank page, auto | Classified **1983**; 4 fields from the 1983 regions | `blank_document`; no fields; nothing published |
| B: "85/72" page, auto | Classified **1983**; 1983 regions applied | `unknown_template` (best template 0 inliers, < 150); no fields |
| B′: custom regions passed without a path | **Replaced** by 1983 regions (`division`, `school_year` returned instead of `lrn`) | Regions respected exactly; `unregistered`; `general_average` = `engine_unavailable`, others `blank` |
| H: explicit custom regions file, OSD on | **Crashed** (`TesseractNotFoundError`) | `unregistered`; statuses as above |
| E: explicit 2007 template | Fields read without registration (empty by chance) | `template_mismatch`; every field flagged |
| C: custom regions, OSD off, no engines | **`general_average = <NOT ON PAGE>`, `exact`, confidence 98.7, `needs_review=False`, published** | `engine_unavailable`, confidence `None`, nothing published |

In every "after" case nothing is published, every field is `unverified`, and the reason is explicit.

---

## 6. Security remediation summary

| Route | Before | After |
|---|---|---|
| `POST /api/form137/extract` | **No authentication** | JWT plus an active staff user in a role from `DOCUCHAIN_EXTRACTION_ROLES` (default Admin, Registrar, Teacher, matching the frontend `ProtectedRoute`). Requestor tokens get 403. |
| `POST /api/cv-external/` | **No authentication**; accepted a client-supplied Gemini key; sent the whole document externally | Admin only, **and** `ALLOW_EXTERNAL_OCR=true` (default `false`, so 403). Client keys are no longer accepted. Error text is not returned. `google-genai` is imported lazily. |
| `GET /api/model-lab/status` | No authentication | Admin |
| `POST /api/model-lab/toggle-production` | **No authentication**; could enable unvalidated models in production | Admin; enabling returns **409** (`ProductionUseBlocked`) |
| `POST /api/model-lab/train` | **No authentication; overwrote production weights** | Admin **and** `MODEL_LAB_TRAINING_ENABLED=true` (default off, so 409) |
| `POST /api/model-lab/generate-dataset` | No authentication; overwrote the tracked dataset manifest | Admin **and** `MODEL_LAB_TRAINING_ENABLED` |
| `POST /api/model-lab/predict` | No authentication | Admin; the client filename is not used |
| `PATCH /api/users/edit` | **No authentication**: anyone could change any account's password, role or active flag | Admin |
| `POST /api/users/create` | Any JWT, including requestor tokens; could create Admin accounts | Admin |
| `GET /api/users`, `/api/requests`, `/api/auth/*`, `/api/landing`, `/api/requestor/*` | Unchanged | Unchanged (already protected, or public by design) |

**Other changes**
- `app.handle_unexpected_exception` no longer returns `str(e)`.
- Extraction errors no longer return exception details. They are logged by exception type only.
- `MAX_CONTENT_LENGTH` defaults to 25 MB (`MAX_UPLOAD_MB`).
- The extension allow-list is unchanged.
- Uploads are saved under a fixed name.
- `roles_required` reads the role from the database on every request, as `api/landing` already did. Deactivating a user therefore takes effect immediately, and malformed identities give 403, not 500.

**Not addressed in Phase 0** (recorded for later phases):
- No rate limiting.
- Access tokens last 1500 minutes and are stored in `localStorage` (exposed to XSS).
- `JWT_COOKIE_CSRF_PROTECT=false` in the example env file.
- `GET /api` publicly lists every route.
- No audit log of extraction or access.
- Request-level authorization checks were not reviewed in depth.

---

## 7. Sensitive data inventory (privacy-safe)

Produced by a script that loads the personal values from `ground_truth.json` in memory and searches every tracked file, including pickles, as bytes. It reports only paths, counts and sizes.

### 7.1 Tracked in Git (working tree and HEAD)

| Category | Path(s) | Files | Size |
|---|---|---|---|
| Student document photographs (template references and samples) | `backend/CV/Images/*.HEIC` | 23 | 57 MB |
| Student document photographs | `backend/CV/Images/sf10/*.HEIC` | 230 | 507 MB |
| Duplicate photographs (byte-identical to `sf10/`) | `IMG_*.HEIC` (repo root) | 18 | 40 MB |
| Ground-truth records (5 students: names, LRN, birth date, schools, places) | `backend/CV/ground_truth.json` | 1 | <0.1 MB |
| Model trained on real student values; **embeds them** (13 occurrences) | `backend/CV/weights/ocr_recognition_model.pkl` | 1 | part of 7.8 MB of weights |
| Other model weights (no personal strings found) | `weights/ensemble_arbitrator.pkl`, `weights/form137_detector.pkl` | 2 | — |
| Training labels (box coordinates only; no personal strings found) | `backend/CV/training/dataset_yolo/**` | 202 | 0.2 MB |
| Placeholder files (2 bytes, not folders) | `Images/5 types`, `Images/Dummy data/image`, `Images/sf10/1994-95`, `CV/form137`, `CV/sf10` | 5 | — |
| Generated extraction outputs / temporary artifacts | none tracked | 0 | — |

**Source and documentation files still containing real personal values** (occurrence counts; values not reproduced):

| Kind | Files |
|---|---|
| Training data and code | `training/train_ocr_corrector.py` (42; the recognition corpus), `training/train_arbitrator.py` (13), `training/generate_yolo_dataset.py` (5), `generate_synthetic.py` (4), `composite_pages.py` (5), `experiment_decoding.py` (11), `validate_accuracy_improvements.py` (9) |
| Documentation | `ARCHITECTURE_IMPROVEMENTS.md` (6), `IMPROVEMENTS_SUMMARY.md` (6), `backend/CV/RESULTS.md` (11), `THESIS_CV_OCR_REPORT.md` (2), `EXPERIMENT_3_SYNTHETIC.md` (1), `backend/CV/README.md` (1) |

- **Cleaned in the working tree in Phase 0:** `form137_ocr.py` (6 at HEAD), `test_pipeline.py` (16), `test_historical_enhancement.py` (5), `validators.py` (5) and `hwr_trocr.py` (8 at HEAD; real names in comments replaced with synthetic ones).
- **All of these remain in Git history.**

**Models possibly trained on improperly separated or unauthorized data:**

| Model | Training data | Concern |
|---|---|---|
| `ocr_recognition_model.pkl` | Real student values (`CANONICAL_CORPUS`) | Embeds them |
| `ensemble_arbitrator.pkl` | Scenarios built from real values | No personal strings found in the pickle |
| `form137_detector.pkl` | Whether real reference photos were used (`dataset_yolo/base_templates/`) cannot be determined; that folder is not present now | Unknown |
| TrOCR fine-tune `./eos_only` | Real labelled crops, per comments in `hwr_trocr.py` | Not in the repository; location unknown |

### 7.2 Recommended secure dataset storage

Keep data outside the repository, on an encrypted, access-controlled volume owned by the institution:

```
<secure-root>/docuchain-data/
  raw/<document_id>/original.<ext>          # immutable originals, read-only, hashed
  references/<template>/reference.<ext>     # registration references (ideally blank or redacted forms)
  ground_truth/<split>/<document_id>.json   # evaluation labels; readable only by the evaluation harness
  splits/splits.v1.json                     # partitions grouped by student identity (see §8.3)
  derived/<run_id>/...                      # intermediate artifacts under a retention policy
```

- The application should reach these through configuration, e.g. `reference_dir`, which already exists for references.
- Production inference must have **no read access** to `ground_truth/` or `splits/`.

### 7.3 Prevention (implemented)

`.gitignore` now excludes, for **new** files:
- `*.heic` / `*.heif`
- `backend/CV/Images/`, `sf10/`, `form137/`
- `local_data/`
- dataset, crop and synthetic folders
- `labels.csv`
- extraction outputs (`json_out/`, `*_detail.json`, `all_records.json`, previews)
- local checkpoints (`eos_only/`, `*.ckpt`, `*.safetensors`)

**Already-tracked files are unaffected.**

### 7.4 Remediation procedure (for repository administrators and authorized institutional personnel; **not executed**)

1. **Authorize.** Agree the action with the institution's data-protection officer or authorized personnel. Record the decision.
2. **Contain.** If the GitHub repository is public, make it private now. Review collaborators, forks and clones. Rotate any credential ever committed.
3. **Preserve.** Copy the originals (photographs, `ground_truth.json`) to the secure store (§7.2). Verify them by SHA-256. Originals are not destroyed.
4. **Stop propagation.** Run `git rm --cached` on the files in §7.1 and commit. This removes them from future commits only; **history still contains them**.
5. **Purge history.**
   - On a fresh `--mirror` clone, run `git filter-repo` with `--invert-paths` for the photograph folders, root `IMG_*.HEIC`, `ground_truth.json`, `weights/ocr_recognition_model.pkl`, and the earlier versions of the files that contained values.
   - Use `--replace-text` for embedded values in source files that are kept.
   - Coordinate one force-push. Every collaborator re-clones. Ask GitHub Support to purge cached views and pull-request refs. Delete stale forks.
6. **Models.** Delete or quarantine `ocr_recognition_model.pkl`. Do not retrain any model on real records without authorization.
7. **Sources and documentation.** Replace real values in the files listed in §7.1 with synthetic ones. Note that this changes the synthetic-data generators and corpora.
8. **Runtime references.** Registration needs reference images. Supply them from the secure store through `reference_dir`, preferably as scans of blank or redacted forms.
9. **Verify.** Re-run the inventory script on the rewritten repository and on a fresh clone. Archive the result.

---

## 8. Evaluation validity report

### 8.1 Audit of claims

| Claim / artifact | Location | Problem | Verdict |
|---|---|---|---|
| "100% ground-truth recovery", "5/5 exact" per template | `IMPROVEMENTS_SUMMARY.md` | Measured on the five **calibration reference** photos. The pipeline contained a fallback that **returned those photos' ground truth** when OCR failed. Validators silently "corrected" toward reference lists. Circular. | **Invalid**; notice added |
| "100% on 2015 template, zero false/fabricated values" | `THESIS_CV_OCR_REPORT.md` | Same as above. The probe showed fabricated values being published. | **Invalid**; notice added |
| Detector "92.86% F1 / 87.78% mAP@50, 100% era accuracy" | `THESIS_MODEL_TRAINING_REPORT.md` | Train and validation pages come from the same synthetic generator. The five layouts are trivially separable. Real photos register 0–15 inliers, so real era recognition was never measured. The figures also disagree with the stored file (F1 88.59, mAP 76.01). | **Invalid for real documents**; notice added |
| Arbitrator "99.89% CV accuracy" | same (stored: 99.66) | Cross-validated on hand-written scenarios whose winners were chosen by the author. It measures agreement with that heuristic. | **Invalid**; disabled in production |
| Recognition model "99.21% match / 0.39% CER" | same (stored: 98.44 / 0.31 in `trocr_metrics.json`, a misleading filename) | Validated on perturbations of its own canonical labels. Train and test share target strings. It can only output known (real) values. | **Invalid**; removed from production; training blocked |
| Per-template field results | `backend/CV/RESULTS.md` | Development observations on the five calibration images. No held-out set. | **Not an accuracy estimate**; notice added |
| HWR per-field routing table (33.3% → 73.3% etc.) | `hwr_trocr.py` comment | 14 real crops (n=1 for LRN), taken from the reference images. | Directional only; flagged in the comment already |
| Model Lab dashboard metrics | `weights/*_metrics.json` | As above. | API returns `metrics_validity.valid_for_real_documents: false` |

**Contamination factors present:**
- ground-truth leakage (the fallback)
- memorised student values (repair model, arbitrator scenarios)
- template fallback substitution
- train/test overlap (the same generator, the same canonical labels)
- synthetic-only evaluation
- `corrected` values accepted as correct
- evaluation on calibration images (the region coordinates and references come from the very photos measured)

Duplicate records were also present: 18 root photos duplicate `sf10/` files. They were not part of any metric found, but any future split must deduplicate by content hash.

No historical report was deleted. Notices were added at the top of: `THESIS_MODEL_TRAINING_REPORT.md`, `THESIS_CV_OCR_REPORT.md`, `IMPROVEMENTS_SUMMARY.md`, `ARCHITECTURE_IMPROVEMENTS.md` and `backend/CV/RESULTS.md`.

### 8.2 Production isolation from evaluation data (implemented)

Production modules do not reference `ground_truth.json`, label files, the repair corpus or model weights. Inference never opens them. Both are verified by test I.

### 8.3 Partitions grouped by student or document identity (specified; **blocked**)

Policy for Phase 2:
- Every labelled page gets a `document_id` (a hash of the original file) and a `student_key` (a pseudonymous id assigned by authorized personnel).
- Splits are assigned by `student_key`, so all pages and photos of one student fall in exactly one of train, dev or test.
- Content-hash duplicates are collapsed first.
- The five calibration reference photos are **excluded from test**.
- Templates and references are chosen from the train split only.
- `splits.v1.json` is versioned and stored in the secure store.

**Blocker:** the photos carry no student-identity grouping. Assigning `student_key` requires authorized people to look at the records. Only 5 records have ground truth. No retraining was performed.

---

## 9. Remaining blockers and unverified items

### Technical

1. **No real photo except the five references can be registered.** Auto mode returns `unknown_template` for them; an explicit template returns `template_mismatch` with every field flagged.
   - This is the honest current capability. Before Phase 0 these pages produced unflagged values from misplaced crops, and on Render the alignment failure flag was ignored entirely.
   - Fix: Phase 1/3 registration work (anchors, blank-form references, layout variants).
2. **Real-engine behaviour is not verified.** Tesseract, PyTorch/TrOCR and EasyOCR are not installed here. Engine paths were tested with engines absent or mocked.
   - Needed: an isolated environment with the Tesseract 5 binary, `torch` and `transformers<5` (for `trocr-base-handwritten`, about 1.3 GB, downloaded on first run) and optionally `easyocr`. A container image is recommended, so CI matches Render.
   - Then run `test_end_to_end_reference_image_structure` and the probe.
3. **Classification costs about 3 s per page locally.** Its memory use on Render (512 MB) is untested: about 5 cached 2000 px references, roughly 45 MB.
4. **`requirements.txt` was not changed.** It still lists both `opencv-python` and `opencv-python-headless`, and lacks `easyocr` and a test runner. To be fixed in Phase 1.
5. **Frontend not built or exercised.** Known UI effects:
   - The Model Lab production toggle and training buttons now receive 409.
   - Non-Admin staff lose account create and edit.
   - Review pages show the new document-status messages.
6. **Mixed line endings.** Some edited files mix line endings internally; `core.autocrlf=true` normalises them on commit.
7. `regions_2015.json` still names a missing reference (`IMG_0957`). With it, a page is `unregistered`.

### Institutional (decisions required)

1. Whether **Teachers** may run extraction. They currently can (configurable through `DOCUCHAIN_EXTRACTION_ROLES`).
2. Account creation and editing restricted to **Admin**: confirm this matches policy.
3. **External OCR (Gemini):** remove, or authorize formally. It is off by default.
4. **Training on real student records** (recognition corpus, reference photos, labelled crops): authorize or forbid.
5. **Repository remediation** (§7.4): history purge, model deletion, secure storage location, retention policy.
6. Assignment of **student identity keys** for grouped evaluation splits (§8.3).
7. (Carried over from the gap analysis: Excel mapping policies. Not touched in Phase 0.)

---

## 10. Documentation updated

- `docs/PHASE_0_IMPLEMENTATION_REPORT.md` (this file)
- `backend/CV/README.md`: Phase 0 behaviour and a table of configuration flags
- `backend/.env.example`: `ALLOW_EXTERNAL_OCR=false` and the Phase 0 guard variables
- Evaluation notices in five reports (§8.1)
- `.gitignore` (§7.3)
- Module docstrings in `template_selection.py`, `extraction_status.py`, `api/authz.py`, and the rewritten functions
- `docs/GAP_ANALYSIS_AND_PLAN.md` is unchanged. Its §0 findings are addressed here.

## 11. Reproducing

1. Run the test command in §4 inside an environment with the packages listed there.
2. To confirm assets are not modified, record `sha256sum backend/CV/weights/* backend/CV/training/dataset_yolo/{manifest.json,data.yaml}` before running and compare it after.
3. The synthetic probe and the inventory script were run from a scratch directory outside the repository. They are not part of the codebase. Their logic is covered by tests A–I and §7.
