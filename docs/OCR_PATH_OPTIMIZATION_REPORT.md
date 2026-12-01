# DocuChain — Existing OCR Path Optimization (Implementation Report)

**Date:** 2026-12-01
**Scope:** `EXISTING_OCR_PATH_REVIEW.md` §8, items 1–3, plus the model-precedence fix (§2 / §6 of that review).
**Status:** nothing is committed. Phase 1D, training and new models have not been started.
**Evidence tags:** [M] measured, [E] inferred from code.

## 1. What changed

| Task | Change | Where |
|---|---|---|
| 1. Stage 2 trigger | Stage 2 now runs only when the first reading **fails** (see the conditions below this table), or when `force_deep` is set. A review flag alone (handwriting guard, missing confidence) no longer triggers it. The adoption rule, review flags and the `force_deep` / `auto_restore` options are unchanged. | `form137_ocr._stage2_trigger`; the Stage 2 block in `process_image` |
| 1. Instrumentation | Each field records `recognition` = {`initial_calls`, `initial_s`, `retry_calls`, `retry_s`, `retry_triggered`, `retry_reason`, `retry_outcome` (`not_run` / `adopted` / `kept_initial`), `retry_value_changed`}. Pages record `document.recognition_summary` with the totals. `_validated_field` adds `content_validation_status`: the validator's own verdict, before `low_confidence` / `unaligned` overwrite `validation_status`. | `form137_ocr.py` |
| 2. Table cells | Structure and content are now separate. A table region declares cell content with `"cell_content": {"subject": …, "grade": …}` or `"content"`. Undeclared tables stay `printed`, which is the behaviour of all existing regions files. Handwritten cells go through `extract_field_ensemble`, giving them TrOCR with Tesseract fallback, grade validation and the handwritten review guard. Printed cells keep EasyOCR → Tesseract psm 7. Cells reach recognition in colour. Each row carries per-cell `evidence` and `needs_review`. | `form137_ocr.region_content_type`, `_extract_table_field`; `table_extract.extract_subjects(…, recognize_grade=)` |
| 3. Ruling removal | `suppress_horizontal_rulings` became a general `ruling_line_mask` (horizontal and/or vertical), and the old name is a wrapper with identical output. `clean_cell_rulings` returns a **separate cleaned copy**. The ink gate and recognition run on that copy; the original crop is not modified. | `form137_ocr.py` |
| 4. Model precedence | Explicit override, then per-field routing, then default. `HWR_MODEL` is now the **default** and no longer disables routing; the new optional `HWR_MODEL_OVERRIDE` is the explicit override. `FIELD_MODELS` lists only real routes (`DEFAULT_ROUTE` = use the default). Fields read by TrOCR record `model_routing` = {model, source}. | `hwr_trocr.resolve_model_selection`; `api/cv/service.py`; `config.py`; `.env.example` |

**Stage 2 retry conditions.** Stage 2 runs when the first reading has no usable value, fails the validator (`invalid`, `suspicious`, `corrected`), or has an engine confidence below the floor.

It does not run:
- when no engine was available;
- when the ink gate found nothing to read;
- on unregistered pages, where the adoption rule could never accept a retry;
- when the reading validated, or the field has no validator.

**Ruling-removal safeguards:**
- A horizontal line must span at least 60% of the cell width.
- A vertical line must span at least 70% of the cell height and lie in the outer 15% of the cell.
- Where a stroke crosses a line, the junction pixels are kept. The minimum stroke length for this scales with the measured line thickness.
- Red-hue pixels are never removed.
- Each cell records `line_suppression` and `variant`. Set `"suppress_rulings": false` on a region to turn removal off.

## 2. Verification

**Tests** (all engines mocked, synthetic fixtures) [M]: `backend/CV/test_ocr_path_optimization.py`, 30 tests.

| Area | Verified |
|---|---|
| Stage 2 | Unnecessary Stage 2 is skipped: one recognition call per handwritten field, 0 retries. A failed validation triggers a retry and recovers the value (`adopted`, still `needs_review`). A failed retry keeps the first reading. `force_deep` still retries every field. `auto_restore=False` never retries. Unregistered pages and ink-gate results never retry. |
| Manual review | Every handwritten field is still `needs_review`. A confident printed field can still be `extracted`. |
| Tables | Handwritten grades and subject names use the handwriting path (no printed-engine calls). An invalid handwritten grade (`1981`) is not published. A blank grade cell is gated and never read. Undeclared tables stay printed. A printed subject column can sit beside a handwritten grade column. Every existing regions file keeps its content type. |
| Ruling lines | Lines removed ≥95%. Handwriting crossing a line kept ≥97%, with no extra breaks. A decimal point on the line survives. A tall '1' mid-cell survives. Red annotations are byte-identical. A blank ruled cell becomes blank for the ink gate. The old wrapper's behaviour is unchanged. |
| Model precedence | Override, then routing, then default. A missing checkpoint falls back to the default. The ensemble records its routing. The API passes `HWR_MODEL` as the default and `HWR_MODEL_OVERRIDE` as the override. |

One existing test, `test_cv_resilience.test_extract_form137_uses_configured_hwr_model`, asserted the old behaviour (`HWR_MODEL` passed as an override). I updated it to assert the new precedence.

**Full regression suite** (the same 12 files as the Phase 1A–1C report §10, plus the new file): **148 passed, 29 subtests, exit 0** → `research_runs/verification/regression_ocr_opt.txt`. Production venv `import app`: ok → `verification/prod_startup_ocr_opt.txt`.

**Synthetic TrOCR benchmark** (same dataset, local config, TrOCR base; one run) → `research_runs/ocr_opt_hwr/`, compared with `phase1c_hwr` in `verification/hwr_compare_ocr_opt.txt`. In that file, the block labelled "Phase 0" is Phase 1C and the block labelled "Phase 1C" is this run (the script's labels are fixed).

| Measure (8 pages, 64 fields) | Phase 1C | After this change |
|---|---|---|
| Field outcomes (value, exact match, review flag) | — | **identical on 64/64 fields** [M] |
| Handwritten fields correct / incorrect / rejected | 47 / 6 / 3 | 47 / 6 / 3 |
| Published / published incorrect | 7 / 0 | 7 / 0 |
| Time per page | 142.5–175.4 s, mean 164.5 | **18.6–71.4 s, mean 46.7** [M] |
| Peak RSS | 2,042–2,385 MB | 2,037–2,380 MB (dominated by the TrOCR model) |
| Retries | not recorded | 13 triggered, **10 adopted**; 148 retry calls vs 64 initial calls; 218 s retry vs 143 s initial over the run |

**Interpretation:**
- Local per-page time fell about 3.5× with no change in any field outcome [M, n = 8 synthetic pages].
- Retries now go to failed readings. 10 of 13 replaced the first reading, so the ability to recover a failed reading is kept.
- Memory is unchanged because it is set by the loaded model, not by the number of calls.
- These are synthetic pages. Real-photo figures depend on the DECS 137-A templates (dataset assessment §7).

## 3. Limits and open items

- The new table routing has been tested only on synthetic ruled cells with mocked engines. No real-table accuracy has been measured, because no DECS 137-A template exists yet.
- The ruling-removal thresholds (60% / 70% / 15% edge band) are conservative engineering choices [E]. Calibrate them on real cells once a record-level split exists.
- Red rulings, if the archive forms have them, are kept rather than removed (red pixels are protected). Revisit once staff confirm what the red content is.
- Render behaviour is unchanged: handwriting there is still read by Tesseract unless `ENABLE_PYTORCH_HWR=true` (now documented in `.env.example`).
- Not done, by instruction: Phase 1D, training, new OCR models or libraries, a handwriting detector.
