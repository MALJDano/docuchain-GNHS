# DocuChain — Existing OCR Path Review

**Date:** 2026-12-01
**Scope:** read-only code trace from `form137_ocr.process_image` through its imports. No code changes, no benchmarks, no dataset processing.
**Evidence tags:** [M] measured (saved runs: `research_runs/baseline_phase0_hwr`, `research_runs/phase1c_hwr`); [E] inferred from code; [U] unknown.

This review builds on the earlier reports and does not repeat them:
- `HANDWRITTEN_PIPELINE_TECHNICAL_REVIEW.md` (component inventory)
- `PHASE_1A_1C_IMPLEMENTATION_REPORT.md` (dual resolution, benchmarks)
- `FORM137_DATASET_ASSESSMENT.md` (230 sf10 photos)

---

## 0. Answer to the team's two claims

| Claim | Finding |
|---|---|
| "An alternative recognition path switches when handwriting is detected" | **Partly true.** A second path exists, but **nothing detects handwriting**. The path is chosen per field from the `type` that the template JSON declares (`handwritten` / `printed` / `typewriter` / `table`). A search of `backend/` found no pixel-based handwriting classifier [E]. |
| "Paper structure recognition is handled by existing preprocessing" | **Partly true.** Three pieces exist: template registration (ORB homography), a ruled-table grid detector, and page-boundary detection. Page-boundary detection is **not** in the live path. On the 230 real photos, **none of these steps runs**: template classification returns `unknown` first, and `process_image` returns before registration [M: dataset assessment §4.2]. |

---

## 1. Actual OCR flow (live path, `backend/CV/form137_ocr.py`)

```
API  api/cv/routes.py:47-66  (mode → auto_restore / force_deep)
 └─ api/cv/service.py:85-113, 234-242   (ENABLE_HWR, HWR_MODEL override)
     └─ process_image                                   1453-1696
         1. load_document (decode once, EXIF, detection image)   1506   document_image.py
         2. select_template → classify_template                 1507   template_selection.py:193-223
            unknown / ambiguous / blank → every field empty, RETURN   1531-1541
         3. register_document (orientation + ORB homography)    1548   570-646
            not registered → every field flagged, doc status mismatch/unregistered  1565-1580
         4. per field (template order)                          1587-1694
            region_box → rectify_region from ORIGINAL pixels    1591-1597  geometry.py
            coverage < 0.5 → EXTRACTION_FAILED                  1601-1607
            type == "table" → _extract_table_field              1609-1613, 1699-1756
            else Stage 1: extract_field_ensemble(deep_restore=False)  1620-1634
                 Stage 2 if (auto_restore and needs_review) or force_deep  1636-1681
            coverage < 0.995 → needs_review                     1683-1687
```

**`extract_field_ensemble` (1183-1400):**
1. **Per-field model choice:** `resolve_model_for_field` (`hwr_trocr.py:108-153`).
2. **Ink-density gate (796-830):** a failing crop returns BLANK or UNREADABLE with no OCR (1227-1232).
3. **Primary routing by `region["type"]`** (1300-1313); details in §2.
4. **EasyOCR** as a secondary candidate when available (1315-1339).
5. **Stage 2 filters**, only when `deep_restore` is set (1341-1374): median fusion, blue channel, Sauvola, typewriter.
6. **Arbitration:** `validators.rank_and_arbitrate_candidates` (1391-1400). The trained `.pkl` arbitrator is not used.
7. **Review flags:**
   - `_validated_field` flags any value with no engine confidence. TrOCR never reports a confidence, so every TrOCR value is flagged (1079-1082).
   - The Phase 1C guard flags every handwritten value (1249-1260).

---

## 2. Printed-versus-handwritten switching

| Question | Answer |
|---|---|
| Granularity | **Per field**, set by the template. Not per document, section or table cell [E]. |
| What triggers it | `region["type"]` in `regions_*.json` (1211, 1300-1313). Field counts per template [M, files]: 2015: 4 handwritten / 3 printed; 2010: 2 / 2 / 1 table; 2008: 7 typewriter / 1 table; 2007: 4 / 2; 1983: 3 / 1. |
| Handwritten field | `_trocr` runs first (1308). **Tesseract fallback** (`preprocess_printed`; psm 7 for grade/lrn/school_year) runs if handwriting recognition is disabled, unavailable, errored, **or returned an empty value** (1311-1313). |
| Printed / typewriter field | Tesseract first. The handwriting path runs **only if Tesseract did not run** (unavailable or errored), **not** when it read nothing: `_tesseract` returns True even for an empty read (1263-1276, 1301-1306). |
| Table field | `_extract_table_field` → `recognize_cell`: EasyOCR, then Tesseract psm 7 (1718-1732). **Table cells never use the handwriting path** [E]. |
| Stage 2 | Runs on handwritten crops: TrOCR on median-fused and blue-channel crops. It also runs Tesseract variants on grade-type fields (1343-1374), for both the nominal crop and a +10% crop (1647-1662). |
| Model per field | `FIELD_MODELS` routes `general_average` to `./eos_only` and the rest to the baseline (`hwr_trocr.py:83-90`). `./eos_only` does not exist, so every field falls back to the baseline [M, filesystem]. **The API always passes `hwr_model=Config.HWR_MODEL`. That counts as an override and bypasses the per-field table entirely** (`service.py:109-113`, `hwr_trocr.py:124-125`) [E]. |

---

## 3. Local versus production (Render) recognition

| Step | Local (`RENDER` unset) | Render (`RENDER` set) | Source |
|---|---|---|---|
| Handwritten engine | TrOCR `trocr-base-handwritten`, unquantized. No confidence score. | **Tesseract** (`_run_render_lightweight_hwr`) on `preprocess_handwritten`, gray image, psm 7 only. TrOCR runs only if `ENABLE_PYTORCH_HWR=true`. | `hwr_trocr.py:493-512, 410-490` |
| `HWR_MODEL`, `QUANTIZE_HWR` | Used | **Ignored** unless `ENABLE_PYTORCH_HWR=true`. `.env.example:37-39` suggests they take effect. | `config.py:102-123` |
| Effective handwritten path | TrOCR, then Tesseract if TrOCR fails or reads nothing | Tesseract, then **Tesseract again** (`tesseract_fallback`) if the first read is empty. One engine, two preprocessings. | 1308-1313 |
| EasyOCR | Used when installed. It is not installed in `.venv-research`; the saved runs record 84-85 `easyocr unavailable` notes [M]. | Disabled unless `ENABLE_EASYOCR_ON_RENDER=true` | 106-119 |
| Denoise | `fastNlMeansDenoising(Colored)` | Gaussian 3×3 | 857-861; `hwr_trocr.py:231-235` |
| Registration acceptance | `MIN_INLIERS` 400, ORB 8000 features | 80 inliers, ORB 1500 features (documented in the Phase 1A–1C report, §13 #4) | `align_to_reference.py:44` |

**When the handwriting engine is unavailable:**
- If TrOCR fails to load, the field records `engine_status = unavailable` and the Tesseract fallback reads it (1290-1292, 1311-1313).
- If no engine ran at all, the field is `ENGINE_UNAVAILABLE`, distinct from `UNREADABLE` (1376-1389).
- There is no template or ground-truth fallback (removed in Phase 0).
- Every handwritten value goes to review whichever engine produced it (1255-1260).

---

## 4. Paper structure and preprocessing that already exist

| Capability | Where | Live? | Reusable for the 230 photos? |
|---|---|---|---|
| EXIF orientation, decode once, detection image + original | `document_image.load_document` | yes | **Yes**, as is |
| Template classification over 4 quarter turns (ORB + sanity + ambiguity check) | `template_selection.py:177-223` | yes | **Yes**: the mechanism works (positive control passes). It needs references for the DECS 137-A families. |
| Orientation: `_fixed_rotation`, then aspect ratio, then OSD | `orient_with_matrix` 512-550 | yes | Weak: OSD is unreliable on these pages (dataset §4.1). Harmless only because registration tries all four quarter turns (`align_to_reference.py:185-221`) [E]. |
| Registration (homography from detection image to template frame) | `register_document` 570-646; `align_to_reference.estimate_alignment` 202-229 | yes | **Yes**, once matching references exist. The acceptance rule is still the uncalibrated inlier count. |
| Rectified field crops at native resolution | `geometry.rectify_region` | yes | **Yes** |
| Page boundary + perspective warp | `document_boundary.detect_and_warp` 116 | **No.** Only via legacy `prepare_whole_image` (260-357; offline tools). The live path records "requested but not applied" (1561-1562). | Not as a dependency: 152/230 photos have no clean 4-corner outline (dataset §3) |
| Ruled-table grid: line morphology → skew → row/column boundaries → cells | `table_extract.py`: `detect_lines` 51, `estimate_skew` 76, `find_grid` 151-170, `extract_cells` 173, open-grid fallback 259 | yes, for `table` fields | **Yes. This is the most reusable structure component.** Its skew estimate and line morphology match the dataset's dense ruled tables (≈60 horizontal / ≈150 vertical lines). Column indices and subject-name logic are 2010-specific (docstring lines 26-31). |
| Ink-density gate (blank / shadow / no character-like strokes) | 796-830 | yes | Yes, but the thresholds are uncalibrated. Ruling lines inside a crop add to the ink ratio, so a blank ruled cell can pass [E]. |
| Printed cleanup: denoise → CLAHE → adaptive threshold → open/close | `preprocess_printed` 836-882 | yes | Yes, for printed and fallback reads |
| Horizontal underline suppression that protects vertical strokes | `suppress_horizontal_rulings` 885-918 | only via `preprocess_typewriter` | **Yes**, for removing ruling lines inside cells. No vertical-line counterpart exists. |
| Handwriting crop prep: upscale to ≥96 px, denoise, LAB-CLAHE, aspect padding (keeps colour) | `hwr_trocr.preprocess_handwritten` 202-273 | yes | **Yes** |
| Numeric-constrained TrOCR decoding | `run_hwr(constrain_numeric=True)` `hwr_trocr.py:540-544` | **No**, only `experiment_decoding.py` | Candidate for grade cells; no accuracy evidence yet |
| Stage 2 filters: background division, blue channel, Sauvola, unsharp, median-of-flips | 710-793 | Stage 2 only | Blue channel and background division are relevant to the red-ink and shading findings (dataset §3). Median-of-flips is ≈1 filter pass at 4× the cost (technical review). |
| Unused in the live path | `preprocess_common` 388-401 (no callers), `deskew` 232-257 (only via `preprocess_common` and a test), `adaptive_crop_with_centering` 679-707 (tests only), `prepare_whole_image` (offline tools), `detect_regions.py` (learned box regressor; disabled in production, 1526-1527) | — | — |

---

## 5. Measured observations from the saved runs (no re-run)

Tallied from `research_runs/{baseline_phase0_hwr,phase1c_hwr}/local.jsonl`, 7 handwritten fields × 8 synthetic pages [M]:

| Value came from | Phase 0 correct / wrong | Phase 1C correct / wrong |
|---|---|---|
| Stage 1 (`trocr` / `tesseract_fallback` / ink gate) | 34 / 11 | 41 / 6 |
| Stage 2 `prep_ocr_median` | 5 / 0 | 5 / 0 |
| Stage 2 `sauvola` / `typewriter_suppressed` | 4 / 0 | — |
| Stage 2 `blue_channel_contrast` | 0 / 2 | 1 / 3 (3 of the wrong ones are `student_name`) |

- **Stage 2 contributes:** in Phase 1C it supplied 6 of the 47 correct handwritten values. The sample is small and synthetic.
- **Stage 2 is not targeted.** TrOCR values have no confidence, and the Phase 1C guard flags every handwritten value, so `needs_review` is true for every handwritten field that has a value. Stage 2 therefore runs on **every** such field when `auto_restore` is on (the API default for `mode=auto`).
- **The extra runs are mostly unusable.** A Stage 2 result can replace a handwritten Stage 1 value only if Stage 1 failed validation and Stage 2 passes (1664-1668). Clause (a) on 1665 cannot fire, because every Stage 2 handwritten value is also flagged.
- **Cost [E, from code]:** each escalated handwritten field adds 4 TrOCR calls (median and blue, each on the nominal and +10% crops) plus Tesseract variants. That is about 5 TrOCR calls per handwritten field instead of 1. It is consistent with the ≈160 s/page measured in both phases, but the escalation count is not recorded in the saved output [U].

---

## 6. Retain / improve / replace / remove

| Component (file:lines) | Decision | Reason |
|---|---|---|
| `process_image` orchestration, dual-resolution crops, coverage rules (1453-1696) | **Retain** | Correct, already tested (Phase 1C) |
| Template-declared per-field `type` routing (1300-1313) | **Retain** | A fixed form has fixed handwritten positions, so pixel-based handwriting detection is unnecessary [E] |
| Phase 1C handwritten guard (1249-1260); no template fallback | **Retain** | Integrity |
| `classify_template` + `register_document` | **Retain**; improve acceptance later | Phase 1D (calibrated acceptance); needs DECS 137-A references |
| `table_extract.find_grid` / `detect_lines` / `estimate_skew` / `extract_cells` | **Retain + extend** | Best fit for the real dataset's ruled tables |
| `_extract_table_field.recognize_cell` (1718-1732) | **Improve** | No handwriting route for cells; no per-cell validation |
| `check_ink_density_gate` (796-830) | **Improve** | Exclude ruling-line pixels from the ratio before gating cells |
| `suppress_horizontal_rulings` (885-918) | **Retain + extend** | Reuse for in-cell ruling removal; add a vertical counterpart |
| `preprocess_handwritten` (`hwr_trocr.py:202-273`) | **Retain** | Measured geometry rationale in its docstring |
| Stage 2 escalation condition (1639-1640) | **Improve** | Skip it when the Stage 1 value already validates, since Stage 2 cannot replace it then (§5) |
| Stage 2 `prep_multidirectional_median_fusion` | **Retain for now**; evaluate later | 5/5 correct where selected [M, n=5 synthetic], but costs 4× a single filter pass |
| Stage 2 `blue_channel_contrast` on names | **Improve** (evaluate per field) | 1/4 correct in Phase 1C, all wrong on `student_name` [M, small n] |
| Render "lightweight HWR" naming and config (`hwr_trocr.py:493-512`, `config.py:102-123`, `.env.example:37-39`) | **Improve (documentation and labelling)** | Production reads handwriting with Tesseract, and `HWR_MODEL`/`QUANTIZE_HWR` have no effect there |
| API `hwr_model` override bypassing `FIELD_MODELS` (`service.py:109-113`) | **Improve** (decide which is authoritative) | No effect today (`./eos_only` is absent), but it will silently ignore routing once a checkpoint exists |
| `document_boundary` as a pipeline step | **Do not adopt** | 152/230 photos have no clean outline; registration covers perspective |
| OSD in `orient_with_matrix` | **Replace later** with registration-chosen quarter turn | Unreliable on these pages (dataset §4.1); registration already tries all four turns |
| `preprocess_common`, `deskew` (form137), `adaptive_crop_with_centering`, `prepare_whole_image` | **Remove later** (after team review; not now) | Not in the live path; `prepare_whole_image` still feeds offline tools and the benchmark's legacy fields |
| EasyOCR branch | **Retain as optional** | Off on Render; not installed locally; no evidence either way |

---

## 7. Limitations specific to the 230 real Form 137 photos

1. **Nothing past template selection runs.** All 230 return `unknown` (best inliers: median 0, threshold 150), so registration, grid detection and recognition are never reached [M: dataset §4.2]. This is a reference-image gap, not a code defect.
2. **Handwritten table cells would be read by printed-text engines.** In the DECS 137-A layouts, grades sit in ruled table cells. The only table route is EasyOCR/Tesseract (1718-1732), so handwritten grades would never reach TrOCR or the numeric constraint [E].
3. **The table logic is 2010-specific.** `extract_subjects` pairs a printed subject column with a grade column by fixed indices and drops rows whose subject is under 3 characters (`table_extract.py:345-400`). Multi-column, multi-year grade blocks are not modelled [E].
4. **Ruling lines inside crops.** There is no in-cell line masking for handwritten or table cells, and the ink gate counts rulings as ink [E]. The dataset has ≈60 horizontal and ≈150 vertical long lines per page [M].
5. **Red ink.** Stage 1 Tesseract and the ink gate see only the grey conversion (1615). TrOCR receives colour. The blue-channel view exists only in Stage 2. 190/230 pages have red-hue content [M]; its effect on reads is [U].
6. **Orientation.** OSD rotation is applied before registration. It is wasted work on these pages but does not cause harm, as long as registration keeps trying all four quarter turns [E].
7. **Production handwriting engine.** On Render, handwriting is read by Tesseract. With the review guard in place this is safe, but it provides no handwriting-specific recognition [E].
8. **Per-page cost.** Unconditional Stage 2 on handwritten fields multiplies TrOCR calls (§5). Real forms have many more handwritten cells than the 7 synthetic fields, so the local cost per page would grow accordingly [E].

---

## 8. Smallest necessary changes for the next implementation phase

These are proposals only; nothing has been implemented. Each reuses existing code, needs no new model or library, and keeps production inference light. Items 1–3 can be developed and tested on synthetic pages. Items 4–5 depend on the DECS 137-A references.

| # | Change | Reuses | Verification |
|---|---|---|---|
| 1 | **Gate Stage 2 for handwritten fields:** escalate only when the Stage 1 value fails validation (`validation_status` not exact/normalized) or is empty, or when `force_deep` is set. This targets the stated intent and should not change any outcome, since Stage 2 cannot replace a validated value (1664-1668). | 1639-1640 | Re-run only the existing synthetic local benchmark. Expect identical field outcomes and lower s/page. |
| 2 | **Cell-level engine routing in `_extract_table_field`:** a region option (e.g. `cell_types: {grade: "handwritten"}`) sends those cells through the same `_trocr` → Tesseract-fallback route as handwritten fields. Add numeric cleanup, `validate_grade`, and the handwritten review guard. | `run_hwr`, `FIELD_CLEANUP_TYPES`, `validate_grade`, guard 1249-1260 | Unit test with synthetic cells |
| 3 | **In-cell ruling removal before the ink gate and recognition:** apply `suppress_horizontal_rulings` plus a vertical counterpart (about 10 lines, the same morphology) to cell and field crops. Compute the gate ratio after removal. | 885-918, `table_extract.detect_lines` | Synthetic ruled-cell tests; blank ruled cell → BLANK |
| 4 | **DECS 137-A templates as configuration:** add references and regions with per-field/per-column `type` for each layout family, and table regions with `col_ranges`. No code change needed. | template registry, `classify_template`, `find_grid` | Blocked on blank forms (dataset §7) |
| 5 | **Registration-chosen orientation:** use `estimate_alignment`'s `quarter_turns` as the orientation and drop OSD from the path when a reference exists. | `align_to_reference.py:185-221` | Phase 1D, together with calibrated acceptance |
| 6 | **Documentation and config clarity, no behaviour change:** state in `.env.example` and the API response `engines` that Render's handwriting path is Tesseract, and choose whether `HWR_MODEL` or `FIELD_MODELS` is authoritative. | — | Review only |

**Not recommended:**
- Building a pixel-based handwriting detector. Field type is fixed by the template.
- Adopting page-boundary detection.
- Running a heavier handwriting engine on Render.

Per the dataset assessment §6.6, a small grade recogniser for cells remains the later target. It needs separate authorization and the record-level split.
