# DocuChain — Phase 1A–1C Implementation Report

**Scope:**
- **1A:** local research environment, real engine checks, benchmark runner and baseline.
- **1B:** production / Model Lab separation.
- **1C:** dual-resolution processing.
- Template registry **design only**.

**Basis:**
- `backend/CV/agent must read/agents.md`
- `docs/GAP_ANALYSIS_AND_PLAN.md`
- `docs/PHASE_0_IMPLEMENTATION_REPORT.md`
- `docs/HANDWRITTEN_PIPELINE_TECHNICAL_REVIEW.md`

**Date:** 2026-12-01

**Status:** implemented and tested locally; all sections final (verification completed 2026-12-01). Nothing committed, pushed or deployed. **Stopped for team review.**

| Tag | Meaning |
|---|---|
| **[M]** | Measured in this phase. |
| **[E]** | Estimate. |
| **[P]** | Published or vendor figure. |
| **[U]** | Unavailable. |

**Data used:**
- **Synthetic only**, for every new benchmark, artifact and test: an invented layout with fictitious values (`backend/CV/research/synthetic_forms.py`).
- No real student document was processed by the new tooling.
- The existing Phase 0 regression tests still read the five reference photographs locally (§10, §13).

---

## 1. Version control and change isolation

- **Starting state:** 44 uncommitted Phase 0 entries on `main` at `711b1fe`, including the user's untracked `backend/CV/Form137 Template/` and `backend/CV/agent must read/`. Nothing was discarded, reverted or overwritten.
- **Phase 0 snapshot** (taken before any Phase 1 change, without modifying the working tree), in the session scratchpad:
  - `phase0_snapshot/phase0_tracked.patch`: `git diff HEAD` of the 36 tracked files
  - `git stash create` object **`bd5d7a49c7c0d1d78663ac04a85dbae921163ad6`**: a dangling commit of the tracked Phase 0 state; not on any branch, no stash entry
  - `phase0_snapshot/phase0_untracked.tar`: the new Phase 0 files and `docs/`
- **Recommendation:**
  1. After review, commit Phase 0 as its own checkpoint, e.g. `git commit` of the Phase 0 file list only.
  2. Then commit the Phase 1A–1C files listed in §2 as a second commit.
- The Phase 1 file list (§2) is separable because the Phase 0 diff is preserved in the snapshot.
- No history rewrite, push, or commit of student records was performed.

---

## 2. Modified and new files (Phase 1A–1C only)

| File | Kind | Functions / content |
|---|---|---|
| `backend/requirements-prod.txt` | new | Production inference profile: Flask stack, pymongo, OpenCV-headless, NumPy, Pillow, pillow-heif, pytesseract, gunicorn. No torch, transformers, scikit-learn or google-genai. |
| `backend/requirements-research.txt` | new | prod + torch 2.14.0 (CPU), transformers 4.57.6, psutil, pytest, jsonschema, scikit-learn, scipy |
| `backend/requirements-train.txt` | new | research + accelerate (needed by `finetune_trocr.py`'s `Seq2SeqTrainer`) |
| `.gitignore` | modified | `backend/.venv-*/`, `backend/CV/research_runs/` |
| `backend/config.py` | modified | `ENABLE_MODEL_LAB` (`DOCUCHAIN_ENABLE_MODEL_LAB`, default false); `MAX_CONCURRENT_EXTRACTIONS`, `EXTRACTION_QUEUE_TIMEOUT_S` |
| `backend/app.py` | modified | Model Lab blueprint registered only when `ENABLE_MODEL_LAB` |
| `backend/api/model_lab/service.py` | modified | `_engine()`: training stack imported lazily on first Model Lab call |
| `backend/api/cv/service.py` | modified | `_extraction_slot()` (optional bounded concurrency, 503 when busy), `_apply_thread_limits()` (`DOCUCHAIN_CV_THREADS`) |
| `backend/CV/document_image.py` | new | `DocumentImage`, `load_document()`: single decode; read-only original; detection copy; explicit scale matrix; safety cap |
| `backend/CV/geometry.py` | new | `scale_matrix`, `cv2_rotate_matrix`, `rot90_matrix`, `apply`, `region_box` (+ `InvalidRegion`), `expand_box`, `box_quad`, `quad_coverage`, `rectify_region` |
| `backend/CV/align_to_reference.py` | modified | `estimate_alignment()`: same algorithm and acceptance as `align_to_reference()`, returns H + quarter turns, no warp |
| `backend/CV/form137_ocr.py` | modified | `osd_rotate_code()` (split from `correct_orientation`); `orient_with_matrix()`; `_reference_detection_image()`; `register_document()`; `_frame_preview()`; `process_image()` rewritten for dual resolution (`debug_crops` research hook, coverage handling, invalid-region handling); `_extract_table_field()` takes a rectified crop; integrity guard in `extract_field_ensemble._cand` (§5.6) |
| `backend/CV/hwr_trocr.py` | modified | `load_model`: optional `DOCUCHAIN_TORCH_THREADS` |
| `backend/CV/research/` | new package | `synthetic_forms.py`, `engine_check.py`, `benchmark.py`, `crop_comparison.py`, `concurrency_probe.py`, `hwr_compare.py` (§5.4); `dataset_assessment.py`, `dataset_summary.py` (Form 137 dataset assessment, separate report) (never imported by production) |
| `backend/CV/templates/` | new | `template.schema.json`; `examples/synthetic_t9.template.json`; `examples/decs_137a_rev_1960.template.json` (stub) |
| Tests | new | `backend/CV/test_dual_resolution.py`, `backend/CV/test_template_registry.py`, `backend/test_phase1_model_lab_isolation.py`, `backend/test_phase1_resources.py` |
| Tests | modified | `backend/test_phase0_security.py` (enables Model Lab for its own auth tests), `backend/CV/test_phase0_integrity.py` (Test I scans `geometry.py`, `document_image.py`) |
| `docs/PHASE_1A_1C_IMPLEMENTATION_REPORT.md`, `docs/artifacts/phase1/*` | new | this report; synthetic visual artifacts |

Untouched on purpose:
- `backend/requirements.txt`: the file the current Render service presumably installs. Switching the deployment to `requirements-prod.txt` is a deployment decision (§13).
- `gunicorn.conf.py`: not changed blindly (§11).
- The alignment acceptance rule: `MIN_INLIERS`, ORB parameters and sanity checks are all unchanged.

---

## 3. Local environment configuration [M]

| Item | Value |
|---|---|
| Machine | Windows 11, 4-core AMD (family 23, model 24), 14 GB RAM |
| Python | 3.14.2 (`py -3.14`); 3.10 also present, unused |
| Tesseract | **5.4.0.20240606** (UB-Mannheim build), installed with `winget install --id UB-Mannheim.TesseractOCR -e` (machine scope; user scope has no installer); languages `eng`, `osd`; `C:\Program Files\Tesseract-OCR\tesseract.exe` (not on PATH; found by `_configure_tesseract`) |
| `backend/.venv-prod` (274 MB) | `requirements-prod.txt`: numpy 2.5.3, opencv-python-headless 5.1.0.95, pillow 12.3.0, pillow_heif 1.7.0, pytesseract 0.3.13, APIFlask 3.1.1, Flask 3.1.3, pymongo 4.17.0, gunicorn 26.0.0. Also psutil 7.2.2, **added only for measurement** and not in the profile. |
| `backend/.venv-research` (1.3 GB) | prod + torch 2.14.0+cpu, transformers 4.57.6, scikit-learn 1.9.1, opencv 5.1.0, psutil 7.2.2, pytest 9.2.0, jsonschema 4.26.0 |
| Hugging Face cache (`~/.cache/huggingface/hub`) | `trocr-base-handwritten` 1.3 GB, `trocr-small-handwritten` 471 MB: public weights, downloaded once; later runs use `HF_HUB_OFFLINE=1` |
| EasyOCR | **not installed** (optional; Experiment E/F) |

Reproduce:

```
winget install --id UB-Mannheim.TesseractOCR -e          # or: apt-get install tesseract-ocr
py -3.14 -m venv backend/.venv-research
backend/.venv-research/Scripts/python -m pip install -r backend/requirements-research.txt
cd backend/CV
../.venv-research/Scripts/python -m research.engine_check --trocr microsoft/trocr-small-handwritten --trocr microsoft/trocr-base-handwritten
../.venv-research/Scripts/python -m research.synthetic_forms research_runs/datasets/synthetic_v1 --pages 8 --seed 1234
../.venv-research/Scripts/python -m research.benchmark --dataset research_runs/datasets/synthetic_v1 --configs local,render --label <label>
```

---

## 4. Actual OCR engine availability [M]

`research/engine_check.py` performs **real initialization and inference** on synthetic images. An importable wrapper does not count as availability.

| Engine | Available | Inference check (synthetic) | Time | Memory |
|---|---|---|---|---|
| Tesseract 5.4.0 | **yes** | printed "SAMPLE 2015-2016 83" → read **exactly**, confidence 95.0 | 279–318 ms per call (includes process spawn) | external process |
| TrOCR small (`microsoft/trocr-small-handwritten`) | **yes** | handwriting-font "85" → **"5000"** (raw "5 000"): wrong | load 3.8 s from cache (21.0 s on the first run, including download); inference 440–540 ms per crop (3 runs) | process RSS **706 MB** after load and inference |
| TrOCR base (`microsoft/trocr-base-handwritten`) | **yes** | handwriting-font "85" → **"85"**: correct | load 3.4 s from cache (80.3 s on the first run, including download); inference 1.92–2.20 s per crop | process RSS **1,808 MB** after load and inference |
| EasyOCR | no | `ModuleNotFoundError` | — | — |

Notes:
- **One synthetic sample per engine. This is an availability check, not an accuracy measurement.**
- TrOCR timings were taken one model per process, with no other load. A first concurrent run gave slower, contaminated numbers, which were discarded.
- The `load_rss_delta` that transformers reports right after `from_pretrained` understates memory because weights are paged in lazily, so total process RSS is reported instead.
- Both TrOCR process footprints exceed 512 MB **[M]**. Render's free tier is 512 MB **[P]**, and the account's actual plan is unverified.

---

## 5. Baseline and Phase 1C pipeline results

### 5.1 Benchmark runner

`backend/CV/research/benchmark.py` runs `process_image` over a dataset, one subprocess per configuration. It records:
- document dimensions and configuration
- engine availability (real checks)
- template selection and alignment (`ok`, inliers, detail)
- field statuses (coverage), recognition result vs synthetic truth (exact match, CER of the evidence text)
- published values and **incorrectly published** values
- legacy and dual-resolution crop geometry
- crop **association** NCC against the clean synthetic field and its lower neighbour
- dual-resolution **corner error** against exact ground truth
- startup RSS, per-document peak RSS, processing time, errors

Outputs go to `backend/CV/research_runs/<run>/` (git-ignored). It refuses non-synthetic datasets without `--authorized-by`.

**Dataset `synthetic_v1`:** 8 pages, seed 1234, reference rendered at 2.4× (4800 × 3600), four capture variants cycled:

| Pages | Variant | Photo size |
|---|---|---|
| 000, 004 | landscape | 5568 × 4176 |
| 001, 005 | sideways (rotated 90°) | 4176 × 5568 |
| 002, 006 | 1.6× lower resolution, stronger perspective | 3712 × 2784 |
| 003, 007 | 2.9×, uneven light | 6728 × 5046 |

The reference resolution matches real use: the Phase 0 pipeline registers against ~24 MP reference photos.

### 5.2 Configurations

| Config | Meaning |
|---|---|
| **local** | `RENDER` unset: ORB 8000 features at 1600 px, `MIN_INLIERS` 400 |
| **render** | `RENDER=1`, same machine. Simulates Render's *code path* only: 1280 px load in Phase 0, ORB 1500 features at 800 px, `MIN_INLIERS` 80, Tesseract-based "HWR". **Not** Render's CPU or RAM. |

### 5.3 Results without handwriting recognition (`enable_hwr=False`) [M]

Handwritten fields fall back to Tesseract here. Ranges are over 8 pages.

| Metric | Phase 0 baseline, local | **Phase 1C, local** | Phase 0 baseline, render | **Phase 1C, render** |
|---|---|---|---|---|
| Pages registered (`processed`) | 7 / 8 | **8 / 8** | 1 / 8 | **3 / 8** |
| Inliers (registered pages) | 400–729 | 438–828 | 89 | 80–92 |
| `general_average` crop h × w (px) | 130–167 × 464–600 (reference-frame resampling) | **101–216 × 366–735** (native photo density) | **44 × 160** | **128–232 × 464–841** |
| `general_average` association NCC (registered pages) | 0.48–0.94 | **0.77–0.94** | 0.10 | 0.44–0.94 |
| Dual-resolution max corner error, all fields (registered pages) | n/a | **0.6–5.0 px** | n/a | **6.3–9.4 px** |
| Processing time per page | 14.9–32.3 s | 11.7–23.2 s | 13.9–16.9 s | 10.0–20.8 s |
| Peak process RSS per page | 316–539 MB | 300–565 MB | 182–373 MB | 229–467 MB |
| Values published | 17 | 20 | 1 | 7 |
| **Values published incorrectly** | **1** | **2** | 0 | **3** |

**Interpretation, measured only:**
- **Registration:** the acceptance rule did not change. Both images now reach `compute_alignment` at the same 2000 px detection resolution, where previously it was full-resolution target vs reference. That raised inlier counts: page 002 went from 344 to 438 and passes; Render pages 001/004 went from 73/72 to 80/81.
  - Render-setting registration still fails on 5/8 synthetic pages. Those pages are `template_mismatch`, every field is flagged and nothing is published.
  - Replacing the acceptance rule is Phase 1D (§14).
- **Crop placement:** corner error against exact synthetic ground truth is 0.6–5.0 px locally and 6.3–9.4 px under Render settings, on 3.7k–6.7k px photos.
- **Crop resolution:** with Render settings the crops follow the original photo, not the 1280 px reduction. The general-average crop is 128–232 px tall instead of 44 px.
- **Association:** NCC improved where Phase 0 resampled poorly. Local pages 006/007 went from 0.48/0.53 to 0.93/0.91. Page 003 went from 0.94 to 0.85; both are well above the neighbour-field score.
- **Incorrectly published values rose with Phase 1C** (§5.6). All handwritten ones came from Tesseract reading handwriting with confidence 66–79. **This led to the integrity guard in §5.6**, and the table above was measured *before* that guard.
- **Time and memory:** similar ranges. The original is kept in memory at full resolution (for example 6728 × 5046 × 3 B ≈ 102 MB **[E]**), but no full-resolution warped page is allocated any more.

### 5.4 Results with handwriting recognition (TrOCR base, local) [M]

Synthetic dataset `synthetic_v1`, TrOCR base, `enable_hwr=True`, local config. Per-page records are in `backend/CV/research_runs/baseline_phase0_hwr/local.jsonl` and `backend/CV/research_runs/phase1c_hwr/local.jsonl`.

Both runs are complete (8/8 pages each) and use the same dataset, engine and machine. Aggregated with `backend/CV/research/hwr_compare.py`; output saved at `backend/CV/research_runs/verification/hwr_compare.txt`. "Correct" means an exact match with the synthetic truth. CER is the character error rate of the produced value, counted as 1.0 when no value was produced.

**All 8 pages [M]**

| Metric | Phase 0 baseline | **Phase 1C (with guard)** |
|---|---|---|
| Pages registered | 7/8 (page 002: 344 inliers, `template_mismatch`) | **8/8** (page 002: 438 inliers) |
| Handwritten fields | 56 | 56 |
| — correct | 43 | **47** |
| — incorrect recognition | 5 | 6 |
| — validation rejection (no value kept) | 1 | 3 |
| — registration failure | 7 | **0** |
| Handwritten coverage (value produced) | 48/56 | **53/56** |
| Handwritten mean CER | 0.221 | **0.049** |
| Handwritten fields sent to manual review | 56/56 | 56/56 |
| Handwritten values auto-accepted | 0 | 0 |
| Printed field (`school`) correct | 7/8 | **8/8** |
| Printed values auto-accepted / of which incorrect | 7 / 0 | 7 / 0 (1 correct value went to review) |
| Processing time per page | 121.5–197.9 s, mean 158.8 s | 142.5–175.4 s, mean 164.5 s |
| Peak RSS per page | 2,125–2,361 MB | 2,042–2,385 MB |

**Paired: the 7 pages registered in both runs [M]**

| Field | Phase 0 exact / mean CER | Phase 1C exact / mean CER |
|---|---|---|
| student_name | 1/7 / 0.214 | 1/7 / 0.349 |
| lrn | 7/7 / 0.000 | 7/7 / 0.000 |
| school (printed) | 7/7 / 0.000 | 7/7 / 0.000 |
| school_year | 7/7 / 0.000 | 6/7 / 0.016 |
| general_average | 7/7 / 0.000 | 7/7 / 0.000 |
| rating_q1 | 7/7 / 0.000 | 7/7 / 0.000 |
| rating_q2 | 7/7 / 0.000 | 7/7 / 0.000 |
| final_rating | 7/7 / 0.000 | 7/7 / 0.000 |
| **Handwritten total** | **43/49, CER 0.031** | **42/49, CER 0.052** |
| Time per page | mean 164.2 s | mean 164.8 s |

**Interpretation, measured only:**
- **The whole-run gain comes from registration, not recognition.** Phase 1C registered page 002 (§5.3), which turned 7 registration failures into 5 correct values, 1 incorrect value and 1 validation rejection. On the 7 paired pages, recognition accuracy is **unchanged or slightly lower**: 43 → 42 correct, CER 0.031 → 0.052. **No OCR improvement is claimed.**
- **`student_name` is the weak field in both runs** (1/7 exact). TrOCR drops the comma or the case, or merges tokens (`aquinoquian` for `AQUINO, JUAN`; `RE REYES, JUNIOR` for `REYES, JUAN`). The Phase 1C crop changed the misreading on pages 005 and 006 and made it worse (CER 0.349 vs 0.214). Page 001 produced no value in both runs (rejected as `suspicious`).
- **`school_year`:** on pages 002 and 007, Phase 1C read a value that failed format validation, so the field is left empty and flagged. Phase 0 read page 007 correctly. One page is too few to tell crop change from TrOCR's sensitivity to input size (the crop grew from 167 × 600 to 216 × 723 px).
- **Integrity:** every handwritten field went to review in both runs, and no incorrect value was auto-accepted in either run. In Phase 1C, one correct printed value (page 005) was also sent to review.
- **Resources:** time and RSS are unchanged within run-to-run spread (paired mean 164.2 vs 164.8 s). TrOCR base dominates both.
- **Sample size:** 8 synthetic pages, one handwriting style generator. The differences of 1–2 fields are within what one page can change and are not statistically meaningful.

Time and memory with TrOCR base (~2.1–2.3 GB peak, ~2.5 min per page on this machine) exceed what a small hosted instance can provide [E]. TrOCR stays a local research engine.

### 5.5 Per-page records

- Phase 0 baseline: `research_runs/baseline_phase0_nohwr/{local,render}.jsonl`, `baseline_phase0_hwr/local.jsonl`
- Phase 1C: `research_runs/phase1c_nohwr/...`, `phase1c_hwr/...` (each with `summary.md`)
- Verification outputs (§5.4, §10, §11): `research_runs/verification/` (`hwr_compare.txt`, `regression.txt`, `prod_startup.txt`, `weights_after.sha`, `concurrency.txt`, `crop_comparison.txt`)

The HWR baseline was produced by running the benchmark against an exact rebuild of the Phase 0 tree in the scratchpad (the stash object plus the untracked archive), since TrOCR only became available after the code had changed. Student photographs copied by `git archive` into that scratch tree were deleted immediately; the benchmark used only the synthetic dataset.

### 5.6 Integrity finding and guard (`form137_ocr.extract_field_ensemble`, `_cand`)

| Run | Field | Synthetic truth | Published | Engine | Confidence |
|---|---|---|---|---|---|
| baseline local, page 000 | general_average | 95.79 | 95.719 | tesseract_fallback | 79 |
| 1C local, page 001 | general_average | 82.83 | 52.853 | tesseract_fallback | 66 |
| 1C local, page 001 | lrn | 12 digits | different 12 digits | tesseract_fallback | 73 |
| 1C render, page 001 | general_average, lrn | as above | as above | tesseract_fallback | 78 / 74 |
| 1C render, page 004 | school (printed) | `SAMPLE NATIONAL HIGH SCHOOL` | `SAMPLE NATIONALHIGHSCHOOL` | tesseract | 70.5 |

- Every **handwritten** misread came from a printed-text engine. The readings passed format validation and the 60% confidence floor.
- Sharper crops made Tesseract *more* confident on handwriting without making it correct.
- **Guard (implemented):** a value read from a field declared `handwritten` is kept as provisional evidence (`value`, `raw`, candidates) but always `needs_review`, with the reason "no recognition engine has measured accuracy on handwriting yet". This applies to every engine, including TrOCR, which already required review because it has no confidence score.
- **Effect:** no handwritten value is auto-accepted in Phase 1. Extraction coverage of handwritten fields is unchanged (the evidence is still produced); only automatic acceptance stops.
- Tests: `test_dual_resolution.TestHandwrittenAcceptanceGuard`.
- The printed-field spacing error (`NATIONALHIGHSCHOOL`) is **not** addressed. It is a recognition error on a printed field, recorded for Experiment F and §13.

---

## 6. Production dependency isolation (Phase 1B)

**Import chain found (Phase 0):**

```
app.py → api/model_lab/routes.py → api/model_lab/service.py
       → CV/training/generate_yolo_dataset.py + CV/training/model_lab_engine.py
       → train_arbitrator.py / train_ocr_corrector.py / train_yolo_detector.py → scikit-learn
```

These are executed at application import. In an environment without scikit-learn, `model_lab_engine`'s triple-fallback import masked the real error as `ModuleNotFoundError: No module named 'generate_yolo_dataset'`, and **the app could not start** **[M]**.

**Change:**
- `DOCUCHAIN_ENABLE_MODEL_LAB` (default `false`): `app.py` registers the Model Lab blueprint only when it is true.
- `api/model_lab/service.py` imports the training stack only inside the endpoint functions.
- Admin-only authorization and the Phase 0 policies (409 for production enablement and disabled training) are unchanged when enabled.
- Production inference imports no training module, model weight, ground-truth or label file. Phase 0 Test I still passes and now also scans `geometry.py` and `document_image.py`.

**Effect on the frontend:**
- With the flag off, `/api/model-lab/*` returns 404.
- The Model Lab page will show its error state.
- To use the Lab locally, set `DOCUCHAIN_ENABLE_MODEL_LAB=true`.

**Dependency removal:**
- No package was removed from `requirements.txt`.
- `requirements-prod.txt` omits torch, transformers, scikit-learn, scipy and google-genai, after confirming that active production code imports them only lazily, behind disabled features:
  - TrOCR on Render requires `ENABLE_PYTORCH_HWR`.
  - Gemini requires `ALLOW_EXTERNAL_OCR`.
  - The Model Lab requires the new flag.
- The app starts and serves the extraction route in `.venv-prod` (tests below).
- **Caveat:** in the production profile, enabling HWR without the lightweight path, or enabling the Model Lab, would need the research profile's packages. A clear error is returned, since `run_hwr` reports `engine_unavailable`.

---

## 7. Startup memory before and after [M]

`from app import app` in a fresh interpreter, 3 runs each. RSS is the process total.

| Environment | Before (Phase 0 code) | After (Phase 1B) | Change |
|---|---|---|---|
| `.venv-research` (scikit-learn installed) | **170.7–171.0 MB**, import 3.07–4.29 s; scikit-learn loaded; Model Lab routes registered | **81.2–81.9 MB**, import 1.36–1.44 s; scikit-learn not loaded | **−89 MB (−52%)**, about −2 s |
| `.venv-prod` (no scikit-learn) | **app fails to import** (`ModuleNotFoundError`) | **80.6–81.0 MB**, import 1.20–1.28 s | starts |
| `.venv-research`, `DOCUCHAIN_ENABLE_MODEL_LAB=true` | n/a | 81.1 MB; routes registered; scikit-learn **not** loaded until first use | — |

The reduction was measured, not inferred from package size. The earlier review's attribution estimate (≈ 86 MB) is close to the measured 89 MB.

---

## 8. Crop dimensions before and after

- **Synthetic pages [M]:** see §5.3. The general-average crop under Render settings went from **44 × 160 px** to **128–232 × 464–841 px**, depending on the photo's own resolution.
- **Visual artifacts [M]** (synthetic only), in `docs/artifacts/phase1/`, generated by `research/crop_comparison.py` for all 8 pages under both settings:
  - `crops_{local,render}_synthetic_00N.png`: each field's legacy crop next to its dual-resolution crop, labelled with pixel sizes.
  - `overlay_{local,render}_synthetic_00N.png`: field boxes projected onto the photo.
  - `summary_{local,render}.json`: per-page status, legacy alignment result and crop sizes.
  - They match §5.3. Local: legacy alignment 7/8, dual 8/8; `general_average` legacy 464–600 × 130–167 px, dual 366–735 × 101–216 px. Render: legacy 1/8, dual 3/8; legacy 160 × 44 px, dual 464–841 × 128–232 px.
  - Inspected page 003: framing is the same and text is complete in both; dual crops are larger.
- **Real photos [E]:** not processed in this phase. Applying the measured geometry from the technical review (Phase 1 rule: crop size = the field's size in original pixels), a 24 MP reference photo whose general-average field was 98 × 171 px in the original would now be cropped at about that size under Render settings, instead of the measured 22 × 38 px.

---

## 9. Coordinate transformation design

**Coordinate systems**, all pixel-centre, as in OpenCV:

| System | Description |
|---|---|
| `original` | The decoded upload. Read-only (`setflags(write=False)`). |
| `detection` | Long edge `DOCUCHAIN_DETECTION_LONG_EDGE` (default 2000). Mapped from the original by `S = anisotropic_scale_matrix(nw/w, nh/h)` (centre-aligned, exactly as `cv2.resize`). |
| `oriented` | Detection after deterministic quarter turns (`_raw_aspect`, `_fixed_rotation`, or OSD). Mapped from detection by `R` (product of `cv2_rotate_matrix`). |
| `frame` | Template frame: the reference image at detection resolution (`registered`) or the oriented detection image (`unregistered`). |

**Composition** (applied right to left):

```
H_original_to_frame = H_reg · Rot90(k) · R · S
H_reg, k  = align_to_reference.estimate_alignment(oriented, reference_detection)   (unchanged acceptance)
```

**Crops.** `geometry.rectify_region(original, H_original_to_frame, box)`:
- **Box:** `region_box` turns fractional coordinates into frame pixels (same truncation as `extract_region`) and rejects malformed or out-of-range regions with `InvalidRegion`.
- **Quad:** the box corners are mapped to the original through `H⁻¹`.
- **Output size:** the quad's edge lengths, i.e. native original density, capped at 6000 px.
- **Sampling:** `warpPerspective` with the matrix `A · H`, where `A` maps the frame box onto the output pixel grid. **Only the crop is allocated**: tracemalloc peak is < 5% of a 6000 × 4500 source in tests.
- **Coverage:** the fraction of the quad inside the photo (`intersectConvexConvex`).
  - Below 0.5 → `extraction_failed` ("lies mostly outside the photographed image").
  - Below 0.995 → read, but flagged.
  - Out-of-image pixels are filled with a paper-like value, never treated as content.
- **Stage 2** expanded crops use `expand_box` in frame coordinates, also rectified from the original.

**Metadata returned:**
- `document.geometry`: decoded, original and detection sizes; `S`; frame; frame size; `registered`; `H_original_to_frame`.
- Each field's `crop`: box (frame), quad (original), output size, pixels per frame pixel, coverage, matrix.

**Retained for offline tools:** `prepare_whole_image` / `extract_region` (`label_tool.py`, `roi_preview.py`, `batch_preview.py`, `calibrate_regions.py`) and the benchmark's legacy comparison.

**Behavioural differences** (in addition to resolution):
- Page-level Otsu deskew is no longer applied before field crops. The homography rectifies registered pages; unregistered pages are flagged anyway.
- `apply_boundary_detection` is recorded as "not applied" in the dual-resolution path. It was off everywhere.

---

## 10. Regression test results [M]

Run once after all Phase 1A–1C changes, including the handwritten acceptance guard, on 2026-12-01 in `.venv-research` (Python 3.14.2). Output: `backend/CV/research_runs/verification/regression.txt`.

| Check | Result |
|---|---|
| Full suite: 12 files (`test_auth_login`, `test_landing`, `test_cv_resilience`, `test_phase0_security`, `test_phase1_model_lab_isolation`, `test_phase1_resources`, `CV/test_pipeline`, `CV/test_historical_enhancement`, `CV/test_phase0_integrity`, `CV/test_dual_resolution`, `CV/test_template_registry`, `CV/test_model_lab`) | **118 passed, 29 subtests passed, 0 failed, 0 skipped**, 338 s, exit 0 [M] |
| Production startup: `.venv-prod`, `import app` | **ok**, exit 0 [M] (`prod_startup.txt`) |
| Model weights (`backend/CV/weights/*`, 7 files) vs SHA-256 taken before any Phase 1 change | **7/7 byte-identical** [M] (`weights_after.sha`). `active_config.json` shows as modified against `HEAD`, but it matches the pre-Phase-1 hash, so that change belongs to the earlier working tree, not Phase 1. |

- `CV/test_model_lab.py` runs in its own temporary-directory isolation and does not touch `weights/`.
- As noted in §13 #7, `test_cv_resilience`, `test_phase0_integrity` and `test_pipeline` still read the five reference photographs locally.

---

## 11. Processing time, memory and resource settings [M]

**Concurrency probe [M].** `research/concurrency_probe.py` runs N simultaneous `process_image()` calls in one process, as gunicorn threads would. Recognition engines are **mocked**, so it measures decoding, registration and cropping only. Synthetic dataset, 4-core machine. Output: `backend/CV/research_runs/verification/concurrency.txt`.

| Configuration | Concurrency | Wall time | Wall / document | Peak RSS |
|---|---|---|---|---|
| local, OpenCV default threads (4) | 1 | 2.64 s | 2.64 s | 345 MB |
| | 2 | 5.17 s | 2.58 s | 575 MB |
| | 4 | 6.99 s | 1.75 s | 735 MB |
| local, `DOCUCHAIN_CV_THREADS=1` | 1 | 5.76 s | 5.76 s | 341 MB |
| | 2 | 5.53 s | 2.77 s | 575 MB |
| | 4 | 7.52 s | 1.88 s | 816 MB |
| render settings, default threads | 1 | 0.53 s | 0.53 s | 342 MB |
| | 2 | 0.73 s | 0.37 s | 577 MB |
| | 4 | 1.12 s | 0.28 s | 770 MB |

**Interpretation, measured only:**
- **Memory grows by about 115–120 MB per concurrent document** before any OCR (≈ 345 MB at 1, ≈ 735–816 MB at 4). Most of it is the full-resolution original kept for dual-resolution cropping (§5.3).
- **Threads:** limiting OpenCV to 1 thread makes a single document 2.2× slower (5.76 vs 2.64 s) but costs little at concurrency 4 (7.52 vs 6.99 s), because parallel requests already use the cores.
- **Render-setting times are not comparable to local ones.** The 800 px ORB path is cheaper, and most synthetic pages stop at `template_mismatch` under those settings (§5.3), skipping field work. They also do not reflect Render's CPU.
- **With recognition**, one TrOCR-base page needs ≈ 2.0–2.4 GB and ≈ 140–200 s on this machine (§5.4). The probe's figures are a lower bound.

**Resource settings (implemented, all off by default, so behaviour is unchanged):**

| Setting | Default | Effect |
|---|---|---|
| `DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS` | `0` (unbounded) | At most N extractions per process; further requests wait |
| `DOCUCHAIN_EXTRACTION_QUEUE_TIMEOUT_S` | `60` | Waiting longer than this returns HTTP 503 |
| `DOCUCHAIN_CV_THREADS` | unset (OpenCV default) | `cv2.setNumThreads` |
| `DOCUCHAIN_TORCH_THREADS` | unset | PyTorch intra-op threads for local TrOCR |

**`gunicorn.conf.py` was not changed.** It defaults to `WEB_CONCURRENCY=1` worker and `GUNICORN_THREADS=4`, so four extractions can run at once in one process: ≈ 735–816 MB before OCR [M], which exceeds a 512 MB instance [P]. **Recommendation [E], pending the Render plan facts (§13 #3):** on a 512 MB instance, set `DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS=1` (≈ 345 MB peak, before OCR, measured locally) and `DOCUCHAIN_CV_THREADS` to the instance's core count. Keep the remaining threads for light requests.

---

## 12. Proposed template registry structure

Files:
- `backend/CV/templates/template.schema.json` (JSON Schema 2020-12)
- `examples/synthetic_t9.template.json`, a complete example for the synthetic layout
- `examples/decs_137a_rev_1960.template.json`, a **stub** with `status: requires_blank_form`

`test_template_registry.py` validates the examples and verifies that the schema **rejects** `contains_student_data: true` and any per-field `value`.

| Element | Purpose |
|---|---|
| `template_id`, `version` (semver), `status` | `draft` / `requires_blank_form` / `reconstructed_for_evaluation` / `verified`. A reconstructed structure can never be labelled as an authentic blank form. |
| `printing` | form name, printed revision label, issuer, known variants, `verified_by` (a role, not a name) |
| `frame` | reference frame size and orientation |
| `reference` | kind (`blank_form_scan`, `blank_form_photo`, `reconstructed_structure`, `synthetic`), image path in the secure store, SHA-256, `contains_student_data: false` (enforced), optional precomputed ORB descriptors (detector, params, detection long edge, file and hash) |
| `anchors` | printed, handwriting-free landmarks (table corners, line intersections, heading boxes, labels) for reprojection-error verification |
| `sections` | semantic section boxes (student information, family data, progress, attendance, …) |
| `academic_blocks` | repeatable blocks, each with header fields (year level and school year are **read**, never assumed from position) and a `table` (row and column lines, column semantics including period number, merged cells) |
| `fields` | semantic id, box, content type (printed/handwritten/typewriter/checkbox/mixed), validator `data_type` |
| `validation` | registration acceptance thresholds (`min_inlier_ratio`, `min_spatial_coverage`, `max_anchor_reprojection_px`, `min_anchor_count`). **All null until calibrated** in Experiment C. |

**DECS Form 137-A "Revised March 1960"** (the dominant printing in the archive photos):
- No geometry is recorded, because **no clean blank form is available**.
- **Requirement:** the institution supplies a blank form, scanned or photographed flat.
- **Fallback, evaluation only:** a manually reconstructed structure with status `reconstructed_for_evaluation`, never presented as an official blank. Building it from filled records would need authorization.

The registry is **not yet used by production code**. Production still uses `regions_*.json` plus reference images. Migration is part of Phase 1D/3.

---

## 13. Remaining technical and institutional blockers

| # | Blocker | Type |
|---|---|---|
| 1 | No real-document evaluation: processing real records for evaluation needs **institutional authorization**. All Phase 1 numbers are synthetic and do not measure handwriting on real Form 137 pages. | institutional |
| 2 | **Blank DECS 1960 form** (and blank forms of other printings) needed as handwriting-free references | institutional |
| 3 | **Render plan facts** (RAM, CPU, timeout, concurrency, build-size limits) not available from the repository; `requirements.txt` vs `requirements-prod.txt` switch and gunicorn threads await them | deployment owner |
| 4 | Render-setting registration fails on 5/8 synthetic pages under the unchanged Phase 0 acceptance rule (ORB 1500 features at 800 px, `MIN_INLIERS` 80). Needs Phase 1D's measured acceptance criteria. | technical |
| 5 | Handwriting recognition: TrOCR-small misread the single synthetic sample; TrOCR-base needs ≈ 1.8 GB process RSS **[M]**. Neither fits a 512 MB instance **[P]**, so online handwriting recognition needs a smaller model or a local worker (Experiments E–H). | technical |
| 6 | Printed-field misread (spaces dropped in a school name, confidence 70.5) is still auto-acceptable | technical (Experiment F) |
| 7 | Existing Phase 0 tests (`test_cv_resilience` era detection, `test_phase0_integrity` positive control / Test E, `test_pipeline` end-to-end) read the five reference **photographs** locally. With PyTorch installed, the end-to-end test now actually runs TrOCR on the 2015 reference photo. Recommend replacing them with synthetic equivalents once authorization status is settled. | process |
| 8 | Frontend not rebuilt: the Model Lab page shows an error when the flag is off | technical |
| 9 | Phase 0 and Phase 1 remain uncommitted (§1) | process |

---

## 14. Recommended next experiment: Phase 1D, registration acceptance (Experiment C, first slice)

1. **Data:** extend `synthetic_forms.py` with harder captures (folds, curl, partial occlusion by hands, other sheets in frame, JPEG at lower quality) and **wrong-template pairs**.
   - Generate the anchor ground truth automatically from the template's `anchors`.
   - Real data only with authorization.
2. **Measurements per registration:** inlier count, inlier ratio, 4×4 spatial coverage, anchor reprojection error (using the template `anchors`), table-line agreement (`table_extract.detect_lines` on the rectified detection image vs template lines), homography sanity, and runner-up template score (ambiguity).
3. **Acceptance rule:** fit thresholds on a calibration split and fix them before the test split. **Hard requirement: 0 accepted wrong-template registrations.** Report success rate, reprojection error and time under local and Render settings (Render's ORB budget included).
4. **Production change, only after review:** replace `MIN_INLIERS` with the calibrated rule. Keep it configurable and recorded in `document.alignment`.
5. In parallel and independent of registration: Experiment E, measuring numeric recognition (TrOCR base/small constrained to digits, Tesseract digits, a small CRNN) on synthetic digit crops at the new native resolution.
