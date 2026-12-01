# DocuChain — Handwritten Pipeline Technical Review (Phase 0.5)

**Scope:** a review and experiment plan only. No application code, models, dependencies or deployment settings were changed in this phase.

**Basis:**
- `backend/CV/agent must read/agents.md`
- `docs/GAP_ANALYSIS_AND_PLAN.md`
- `docs/PHASE_0_IMPLEMENTATION_REPORT.md`
- `backend/CV/README.md`
- the code in `backend/CV/` and `backend/api/`
- `backend/gunicorn.conf.py`, `backend/requirements.txt`
- `backend/CV/Form137 Template/Form137-1page-Template.xlsx`
- the git history

The working tree is the uncommitted Phase 0 state.

**Date:** 2026-12-01

> **Privacy:** Real photographs were read locally, from a scratch directory outside the repository, to measure geometry, timing and memory only. No personal value appears in this document. Images were not sent anywhere.

## Measurement legend

| Tag | Meaning |
|---|---|
| **[M]** | Measured in this review. |
| **[E]** | Estimate or arithmetic from measurements. |
| **[P]** | Published or vendor figure, not verified here. |
| **[U]** | Unavailable; needs the environment or authorization in §14. |

**Measurement machine:**
- 4-core AMD (family 23, model 24), 14 GB RAM, Windows 11
- Python 3.14.2 in an isolated venv: OpenCV-headless, NumPy 2.5.5, Pillow 13.0.0, pillow-heif, scikit-learn, psutil
- **No Tesseract binary, PyTorch, transformers or EasyOCR installed**

Timings on this machine say nothing directly about Render's CPU allocation.

---

## Executive summary

1. **Registration fails because the references are the wrong printing, not because the method is wrong.**
   - Most real photos in the repo (the `sf10/` set) are a DECS "Revised March 1960" Form 137-A. None of the five reference photos is that printing.
   - Two *different students'* sf10 pages register to each other with the **existing ORB method**: 341–762 RANSAC inliers, inlier ratio 0.69–0.89, page coverage 69–94% **[M]**.
   - The same pages against the 1983 reference get 6–11 inliers with ORB and 16–33 with SIFT **[M]**.
   - The fix is **correct, handwriting-free references per form version**, plus a calibrated acceptance rule. A new detector or a lower threshold won't fix it.
2. **The absolute 400-inlier threshold is mis-specified.** A correct same-version match scored only 341 **[M]**. Acceptance should combine inlier ratio, spatial coverage, homography sanity and reprojection error (§4).
3. **Render-mode downscaling destroys field resolution.**
   - `RENDER=1` downsizes every upload to 1280 px, which leaves the general-average crop at **22×38 px** and name and LRN crops **24 px tall**.
   - At full resolution they are 98×171 and 108 px **[M]**.
   - This alone is a likely recognition failure point on the deployed service.
4. **The deployed "handwriting recognition" is not a handwriting model.** On Render, `run_hwr` routes to Tesseract applied to handwriting crops unless `ENABLE_PYTORCH_HWR=true`. TrOCR has never run in the measured environments **[U]**.
5. **Memory is tight before any OCR runs.**
   - Backend import alone is 169 MB RSS, of which about 86 MB is scikit-learn pulled in only by the Model Lab blueprint **[M]**.
   - One page's selection and registration peaks at 315–345 MB in Render mode and 363–490 MB locally **[M]**.
   - Gunicorn runs **4 threads in one 512 MB worker** (the free tier assumed in `gunicorn.conf.py`).
   - The history has three separate "Render 512MB OOM / 502" fixes.
6. **Boundary detection reports success it doesn't achieve.** `document_boundary.detect_and_warp` reported success on 13/13 photos **[M]**. On visual inspection of 8 sf10 results, only 1 was a clean page crop. One cropped an inner table and 6 still contained desk, hands or neighbouring sheets **[M, visual on thumbnails]**.
7. **None of the three stored `.pkl` "models" recognizes text** (§6). Actual recognition is Tesseract, TrOCR (base or small) and optional EasyOCR. None of their accuracies on independent real data has been measured.

**Recommended direction:**
- Fix registration first: version-specific, handwriting-free references and a structural cross-check.
- Stop downscaling before cropping.
- Measure real engines locally on independent pages.
- Only then choose lightweight recognizers.
- Keep production to OpenCV + Tesseract (+ ONNX Runtime if a small model earns its place). Fall back to a **local processing worker** if the measured online footprint does not fit.

---

## 1. Existing handwritten pipeline architecture (Phase 0 state)

```
Browser (ReviewPage.jsx)
  └─ POST /api/form137/extract  (JWT + staff role)         backend/api/cv/routes.py:extract_form137
       └─ api/cv/service.extract_form137                    validate ext → save upload<ext> → load regions (explicit) or {} (auto)
            └─ CV/form137_ocr.process_image
                 1 load_image_as_cv2          (PIL decode full image; RENDER → resize long edge 1280)
                 2 template_selection.select_template
                      assess_page_content (blank?)  →  explicit regions/template respected
                      auto: classify_template = ORB+RANSAC vs 5 reference photos, 4 rotations
                 3 prepare_whole_image
                      orient_image (_raw_aspect/_fixed_rotation, else Tesseract OSD)
                      align_to_reference (ORB 8000@1600px | 1500@800px on Render; RANSAC; sanity; MIN_INLIERS 400 | 80)
                      [detect_and_warp – disabled by default]
                 4 preprocess_common  (grayscale + Otsu-mask deskew)
                 5 per region (fixed fractional boxes from regions_*.json):
                      extract_region → check_ink_density_gate
                      engine routing: printed/typewriter → Tesseract; handwritten → run_hwr (TrOCR | Render: Tesseract) → Tesseract fallback
                      EasyOCR (if installed) → _validated_field → rank_and_arbitrate_candidates
                      Stage 2: restoration filters + 10%-expanded crop → re-rank (flagged)
                      table regions → table_extract.extract_subjects (one subject col + one grade col)
                 6 result {document{status, template_selection, alignment, preview}, fields{...}}
            └─ CV/export_form137.to_target_schema   (flagged → null; field_metadata; verification_required)
  └─ ReviewPage: shows values / provisional values, per-field confirm; nothing persisted (Phase 5)
```

**Where processing runs:**
- **Online** is the Render backend. Everything above runs synchronously inside the request, with a gunicorn timeout of 120 s.
- **Local** covers the offline scripts in `backend/CV/`: calibration, labelling, fine-tuning, evaluation, and the Model Lab training code.

---

## 2. File-by-file and function-level assessment

**Decisions:** **R** = retain, **I** = improve, **X** = replace, **D** = remove or retire from the production path.

### 2.1 Ingestion and preprocessing

| Component (file: function) | Input → output | Current implementation | Known failure conditions | Compute | Where | Decision | Tests |
|---|---|---|---|---|---|---|---|
| `api/cv/service.py: extract_form137` | multipart file + template → record | Extension allow-list, 25 MB limit, fixed temp name, calls pipeline | No content sniffing (extension only); no image-dimension or quality checks | negligible | online | **R/I**: add decode/dimension checks and a quality report | Test G and the resilience tests (mocked) |
| `form137_ocr.py: load_image_as_cv2` | path → BGR ndarray | PIL `open().convert("RGB")`; on Render, LANCZOS resize so the long edge is 1280 | **Full 24 MP decode happens before the resize**: decode peak 220–291 MB **[M]**. The 1280 px resize makes field crops 21–29 px tall **[M]**. EXIF orientation is not applied explicitly (`_raw_aspect` compensates). | 0.5–0.8 s per HEIC **[M]** | both | **I**: decode with draft/reduced size where the codec supports it; **never downscale below a field-resolution floor**; crop at full resolution from a registered low-res transform | `test_cv_resilience.test_load_image_as_cv2_downscales_on_render` (asserts the resize, not legibility) |
| `form137_ocr.py: correct_orientation` | BGR → BGR | Tesseract OSD at 2500 px; skipped if confidence < 1.5 | Needs the Tesseract binary; OSD is unreliable on dense handwritten tables | Tesseract call **[U]** | both | **D** from the default path; orientation comes from registration (best of 4 rotations) | none |
| `form137_ocr.py: orient_image` | BGR + regions → BGR | `_raw_aspect` and `_fixed_rotation` from regions metadata | Assumes uploads are photographed like the reference; wrong for sideways sf10 photos (registration then recovers) | trivial | both | **I**: make it advisory once registration handles rotation | indirectly |
| `document_boundary.py: find_document_contour / detect_and_warp` | BGR → (warped, ok) | Largest 4-point contour (15–97% of the frame), perspective warp | Self-reported success 13/13, but visually 1 of 8 sf10 crops was correct; it picks inner tables or regions including desk, hands and other sheets **[M]** | 0.01–0.03 s **[M]** | local only (disabled) | **I**: add a correctness check (page-paper colour, aspect, line content) and evaluate in Experiment B/C; keep disabled until it passes | none |
| `form137_ocr.py: deskew` | gray → gray | Otsu ink mask at 800 px, `minAreaRect` angle, rotate if 0.2–20° | `minAreaRect` over all ink, including handwriting, photos and hands; unreliable on dense tables | small | both | **X** by line-based skew (`table_extract.estimate_skew` already exists) after registration | none |
| `form137_ocr.py: preprocess_common` | color → gray | grayscale + deskew | Grayscale discards colour (blue ink vs black print) before structure and handwriting are separated | small | both | **I**: keep colour variants separate (§5) | none |
| `form137_ocr.py: flatten_background_division, extract_blue_channel_contrast, sauvola_binarize, unsharp_mask, prep_multidirectional_median_fusion` | crop → crop | Classical DIP filters, Stage 2 only | No accuracy evidence; sharpening and binarisation can thin or merge strokes. The median-of-flips "fusion" applies flip-equivariant filters (symmetric morphology, Gaussian, global normalisation), so it is approximately one filtered pass at four times the cost **[E, from code]** | small per crop | both | **R** as candidates to *evaluate* (Experiment B); none should be default without evidence | `test_historical_enhancement` (shape/dtype only) |
| `form137_ocr.py: preprocess_printed` | crop → binary | NL-means/Gaussian, CLAHE, adaptive threshold, 2×2 open/close | Applied to handwriting as Tesseract fallback; morphological opening erodes thin pencil strokes | small; NL-means slower | both | **I**: separate printed and handwriting variants | none |
| `form137_ocr.py: preprocess_typewriter / suppress_horizontal_rulings` | crop → binary | CLAHE, unsharp, threshold, underline removal, dilation | Underline removal can cut descenders (stems are protected only partly) | small | both | **R/I**: evaluate in Experiment B | `test_historical_enhancement` (synthetic) |
| `hwr_trocr.py: preprocess_handwritten` | crop → BGR | upscale to ≥96 px, denoise, CLAHE (LAB), pad toward 3:1 | Upscaling a 22 px Render crop cannot restore lost detail | small | both | **R** | none |

### 2.2 Template classification and registration

| Component | Input → output | Current | Failure conditions | Compute | Where | Decision | Tests |
|---|---|---|---|---|---|---|---|
| `template_selection.py: assess_page_content` | BGR → measurements | Adaptive-threshold ink ratio + character-like components at 1000 px | Hands or desk count as content; only blank pages are caught | trivial | both | **R** | Test A |
| `template_selection.py: classify_template` | BGR → matched/unknown/ambiguous + evidence | ORB 3000 features at 1000 px vs 5 references × 4 rotations; ≥ 150 inliers, ambiguity ratio 0.5 | No reference of the dominant real printing exists, so real non-reference photos are `unknown` **[M]** | cold 5.9–6.3 s (loads 5 references), warm 2.3–2.5 s **[M]** | both | **I**: version-specific references; ratio, coverage and reprojection acceptance; structural cross-check | Tests B, E; resilience pixel test |
| `align_to_reference.py: compute_alignment` | target, ref → H, inliers | ORB, BFMatcher Hamming, Lowe ratio 0.75, RANSAC 5 px; 8000 features at 1600 px (Render: 1500 at 800 px) | Works between same-version pages (§3). The Render setting halves resolution **and** cuts features 5×; on Render it returned 0 inliers on an sf10 page where local returned 7 **[M]** | 1.0–1.7 s per orientation pair locally; 3.1 s for a full 4-rotation alignment; 0.9 s in Render mode **[M]** | both | **R** as baseline | indirect |
| `align_to_reference.py: homography_sanity` | H → ok/reason | Rotation ≤ 20°, scale 0.6–1.7, shear, anisotropy, area, convexity | Fails if target and reference are at different resolutions; Phase 0 fixed this for classification by normalising to a 2000 px long edge | trivial | both | **R** | indirect |
| `align_to_reference.py: best_alignment / align_to_reference` | target, ref → warped, inliers, ok | Best of 4 rotations; `MIN_INLIERS` 400 (Render 80) | **The absolute count is not a quality measure**: a correct match scored 341 **[M]** | as above | both | **I**: acceptance by inlier ratio, coverage, reprojection error and anchor checks | none for accuracy |
| Reference photos `Images/IMG_0958/0961/0965/0971/0981` | — | One filled-in student record per template | **Contain student handwriting and photos**, so they are personal data, and handwriting keypoints cannot match other students | — | both | **X** with handwriting-free, version-specific references (§4) | — |
| `regions_*.json` | — | Fractional boxes calibrated on each reference photo | Header fields only; no table cells; `regions_2015.json` references a missing image | — | both | **I**: per-version layout configs with table and cell geometry (Phase 3) | — |

### 2.3 Region, table and cell extraction

| Component | Current | Failure conditions | Decision | Tests |
|---|---|---|---|---|
| `form137_ocr.py: extract_region` | Fixed fractional box on the registered image | Only as good as registration; no local refinement | **R** | indirect |
| `form137_ocr.py: adaptive_crop_with_centering` | +10% margins (Stage 2) | Can pull in neighbouring fields; results are now flagged | **I**: replace with local snapping to detected cell borders | `test_historical_enhancement` |
| `form137_ocr.py: check_ink_density_gate` | Adaptive threshold ink ratio and components | Ruling lines inside a crop count as ink, so an empty cell with lines can pass | **R/I**: remove ruling lines before the gate | Test A, historical |
| `table_extract.py: detect_lines, estimate_skew, find_grid, extract_cells` | Morphological line masks, projection boundaries, cell crops | Evaluated on synthetic tables only; merged cells and folds untested | **R/I**: the foundation for structural registration (§4) and cell detection (Experiment D) | `test_historical_enhancement.test_extract_subjects_open_grid` (synthetic) |
| `table_extract.py: extract_subjects / extract_subjects_open_grid` | Reads one subject column + one grade column | 4–6 rating columns, units and remarks ignored; used only by 2008 and 2010 | **X** by per-block cell extraction (Phase 3) | synthetic |
| `form137_ocr.py: _extract_table_field` | Wraps the above; rows always need review | No per-cell validation | **I** | Test (via schema) |

### 2.4 Recognition, confidence, validation, output

| Component | Current | Failure conditions | Compute | Where | Decision | Tests |
|---|---|---|---|---|---|---|
| `form137_ocr.py: run_ocr` (Tesseract) | `image_to_data`; mean word confidence; whitelist and PSM per field | Not built for handwriting; accuracy on these forms **[U]** | external binary; per-call cost **[U]** | both | **R** for printed and typewriter text | mocked |
| `hwr_trocr.py: run_hwr / load_model` (TrOCR) | `trocr-base-handwritten` locally (`trocr-small` + INT8 on Render if PyTorch is enabled); greedy decoding; optional numeric constraint; no confidence | Language prior turns numbers into words or years (documented in the code); never run here **[U]** | base ≈ 334 M params, small ≈ 62 M **[P]**; RAM and latency **[U]** | local (online only if enabled) | **R** as a *candidate* in Experiments E–G; not a production default | mocked load and quantize test |
| `hwr_trocr.py: _run_render_lightweight_hwr` | Tesseract on a handwriting crop (Render default) | Not handwriting recognition; with 22 px crops it is very unlikely to work **[E]** | Tesseract | online | **X** with a measured lightweight recognizer or a local worker | Phase 0 tests |
| `hwr_trocr.py: resolve_model_for_field` | Routes `general_average` to `./eos_only` (absent), others to the baseline | Checkpoint missing, so it falls back to the baseline silently (prints a note) | — | both | **I**: route only to approved, versioned artifacts | none |
| EasyOCR (`get_easyocr_reader`) | Optional; not in requirements; disabled on Render | Unknown accuracy; PyTorch-based | **[U]** | local | **R** as an Experiment F candidate only | none |
| `hwr_trocr.py: clean_output` | Character-class cleanup and label-fragment stripping | `text` mode can strip a real prefix in rare cases (documented guard) | trivial | both | **R** | indirect |
| `validators.py: validate_* / rank_and_arbitrate_candidates` | Phase 0 contract: exact / normalized accepted; corrections suggested | Heuristic thresholds not calibrated | trivial | both | **R** | Tests F, historical, pipeline |
| `form137_ocr.py: _validated_field` | 60% Tesseract confidence floor; no confidence → review | The 60% floor is an uncalibrated choice | trivial | both | **I**: calibrate per engine and field in Experiments E/F | Test F |
| `export_form137.py: to_target_schema` | Flat target record + `field_metadata` | Header fields only; no cell provenance | trivial | both | **R** until the Phase 1 JSON schema | pipeline tests |
| `frontend/.../ReviewPage.jsx` | Side-by-side preview, per-field confirm, status messages | No region crop per field (no bounding boxes returned); nothing persisted | — | browser | **I** (Phases 1 and 5) | none |
| Trained `.pkl` models (`weights/`) | Not used in production after Phase 0 | §6 | — | local | **D** from production (done); the repair model is a remediation item | `test_model_lab` (isolated) |

### 2.5 Where exactly the pipeline fails on historical handwritten Form 137 photos

In processing order, with evidence:

1. **Ingestion on Render:** downscaling to 1280 px before cropping leaves fields 21–29 px tall **[M]**. Recognition starts from unrecoverable resolution.
2. **Template identification and registration:** no handwriting-free reference of the dominant printing (DECS 1960) exists. Auto mode returns `unknown_template`; an explicit template returns `template_mismatch` **[M]**. **This is the first hard stop for every non-reference photo.**
3. **Coverage, even when registered:**
   - Only 4–7 header fields are configured per template, plus one subject/grade column on two templates.
   - Grade tables (4–6 ratings, final, units), attendance and the other sections are not extracted (code).
4. **Recognition:**
   - On Render, handwriting goes to Tesseract.
   - Locally, TrOCR runs with no confidence, so every value needs review by Phase 0 policy.
   - Accuracy on independent pages is unknown **[U]**.
5. **Resources:** the request path is synchronous, with 4 threads in a 512 MB process. Memory and time headroom for any model is doubtful (§9).

---

## 3. Root cause of template registration failure

### 3.1 Controlled diagnostic [M]

Setup: 6 real photos, each compared against (a) the 1983 reference (`IMG_0971`) and (b) `sf10/IMG_1890`, a **different student's** page of the same DECS 1960 printing. I visually confirmed from thumbnails that the peer pages belong to different students. Settings: 1600 px, 8000 features, Lowe ratio 0.75, RANSAC 5 px, best of 4 rotations, sanity checked. Coverage is the fraction of a 4×4 grid on the reference that holds at least one inlier.

| Target | vs. 1983 reference, ORB | vs. 1983 reference, SIFT | vs. same-printing peer, ORB | vs. same-printing peer, SIFT |
|---|---|---|---|---|
| sf10/IMG_1878 | 9 inl (ratio 0.11, **insane**) | 25 (0.14) | **669** (0.89, cov 0.81) | 1447 (0.85, cov 0.94) |
| sf10/IMG_1914 | 10 (0.11) | 22 (0.12) | **762** (0.86, cov 0.94) | 1483 (0.83, cov 0.94) |
| sf10/IMG_1951 | 6 (insane) | 16 (0.12) | **425** (0.82, cov 0.75) | 1237 (0.83, cov 0.94) |
| sf10/IMG_2002 | 8 (insane) | 21 (0.12) | **545** (0.81, cov 0.88) | 1290 (0.81, cov 0.94) |
| IMG_1866 | 8 (insane) | 23 (0.12) | **635** (0.87, cov 0.88) | 1370 (0.83, cov 1.00) |
| sf10/IMG_1782 (landscape capture) | 11 (0.12) | 33 (0.15) | **341** (0.69, cov 0.69) | 1091 (0.77, cov 0.94) |

Runtime per comparison, including 4 rotations: ORB 1.0–1.7 s, SIFT 3.6–4.1 s.

### 3.2 Findings

| Factor | Finding | Evidence |
|---|---|---|
| **Reference version** | **Primary cause.** The sf10 photos (230, the bulk of the real data) are a DECS "Revised March 1960" printing. The nearest reference (`IMG_0971`, BPS/MEC printing) differs in typesetting and layout detail, so printed features don't correspond. | §3.1: same method, same photos, 6–11 vs 341–762 inliers |
| Detector/descriptor | Not the cause. SIFT doubles the matches against the wrong reference but stays far from usable; ORB is enough between same-version pages. | §3.1 |
| Handwriting in references | Contributes. All five references are filled-in records, so keypoints on handwriting, photos and stamps can never match other students. Same-version peers still reach a 0.69–0.89 inlier ratio, so printed structure dominates once the version matches. References containing student data are also a **privacy** problem (§12). | thumbnails; inlier ratios |
| Threshold | **Mis-specified.** An absolute 400 rejects a correct match (341, `IMG_1782`). The absolute count scales with resolution, feature budget and capture distance. | §3.1 |
| Resolution / feature budget | The Render setting (800 px, 1500 features) cuts discriminative evidence: explicit registration of an sf10 page gave 0 inliers in Render mode vs 7 locally (both against the wrong reference) **[M]**. Classification now normalises both images to 2000 px (Phase 0 fix). | §9 measurements |
| Orientation | Handled. Rotations are searched, and the best peer matches were found at 0°/270°. | §3.1 `rot` column |
| Lighting, distortion, folds | Present (centre folds, curl, hands) but not limiting for same-version global registration. Folds will matter for **cell-level** accuracy: a global homography cannot model a fold. | visual; §4 option 7 |
| Matching filters / RANSAC | Ratio 0.75 and 5 px RANSAC are reasonable baselines; with the wrong reference, ratio-test survivors are mostly spurious (inlier ratio 0.09–0.15). | §3.1 |
| Spatial distribution | Wrong-reference inliers cover 25–38% of the grid with insane or near-degenerate homographies; correct peers cover 69–100%. **Coverage separates the cases well.** | §3.1 |
| Form-version diversity | At least 6 layout families exist (gap analysis §2.1). Each needs its own reference and layout config. | gap analysis |

**Conclusion:** registration needs (a) a **handwriting-free reference per printed version** and (b) **acceptance on geometric quality**, not an absolute count. Lowering the threshold would accept wrong-template warps (6–33 inliers) and is rejected.

---

## 4. Registration alternatives and evaluation plan

| # | Method | Expected strengths / weaknesses (to verify) | Cost class | Plan |
|---|---|---|---|---|
| 1 | **Existing ORB + RANSAC (baseline)** | Works same-version **[M]**; global homography only | low (1 s per orientation locally **[M]**) | Baseline in Experiment C |
| 2 | Document boundary + perspective warp | Cheap; but correctness 1/8 visually **[M]**; does not identify the template | very low | Pre-step candidate only once it passes a correctness check |
| 3 | Horizontal/vertical table-line detection (`table_extract.detect_lines`) | Uses printed structure and ignores handwriting; sensitive to faint or broken lines | low | Structural registration and template signature |
| 4 | Table-intersection matching (line-crossing points as keypoints, matched to the layout config) | Geometric, version-specific, handwriting-free; needs robust line detection | low–medium | Primary structural candidate |
| 5 | Printed heading/label anchors (template matching or Tesseract on fixed headings) | Strong for version identification ("Revised March 1960", "DECS" vs "BPS") | low–medium; Tesseract dependent | Version classifier and verification |
| 6 | **Hybrid:** ORB global estimate → refine with line intersections → verify with anchors | Expected best robustness **[E]** | medium | Main candidate |
| 7 | Local grid correction for folds (piecewise homography per table block, or thin-plate spline on intersections) | Handles centre folds; risk of over-fitting | medium | After #6, for cell accuracy |

**Building references without student data:**
1. **Preferred:** scan or photograph blank forms of each printing (institutional request).
2. **Fallback:** a *structure-only* composite. Register several same-version pages, take the pixel-wise median and keep long lines and printed text only. It is derived from records, so it still needs authorization and must be stored securely.

**Evaluation (Experiment C):**
- **Independent set:** pages never used to build references or layout configs, grouped by student (gap analysis §8.3).
- **Ground truth:** a person marks 8–16 printed anchor points per page (table corners and intersections, heading corners). These are geometric annotations only; no personal values are transcribed.
- **Metrics:**
  - registration success rate
  - mean and maximum **reprojection error** of anchors, in px and as a percentage of page width
  - inlier ratio and 4×4 coverage
  - field-box IoU against hand-placed boxes
  - **invalid-transform detection rate**, using deliberately wrong-template pairs
  - time and peak RSS per page
- **Acceptance rule to calibrate:** sanity pass **and** inlier ratio ≥ τr **and** coverage ≥ τc **and** anchor reprojection ≤ τp. Thresholds are chosen on a calibration split and fixed before the test split.

---

## 5. Preprocessing assessment and proposed sequence

**Measured or observed issues:**
- The pre-crop downscale on Render **[M]**.
- Boundary detection's false successes **[M]**.
- Whole-page Otsu deskew includes handwriting, photos and hands (code).
- Morphological opening in `preprocess_printed` is applied to handwriting fallback crops (code).
- Colour is discarded early (code).

**No preprocessing operation has accuracy evidence on independent data.** The Stage 2 filters' claimed gains in earlier docs were measured on calibration images and are invalid (Phase 0 §8).

**Proposed configurable sequence** (Experiment B decides the defaults). All steps are OpenCV/NumPy, non-generative, and each variant is kept:

| Step | Operation | Output variant | Used for |
|---|---|---|---|
| 0 | Keep the original bytes and the decoded RGB (no resize) | `original_rgb` | evidence, display |
| 1 | Working copy at a fixed long edge (e.g. 2000 px) for geometry only | `geom_small` | classification, registration |
| 2 | Boundary detection **with a correctness check** (optional) | `page_quad` | registration initialisation |
| 3 | Registration (hybrid, §4) → transform **applied to full resolution** | `registered_rgb` | all cropping |
| 4 | Line-based deskew residual and local grid correction (optional) | `registered_rgb` | cells |
| 5 | Illumination normalisation (background division) and shadow reduction | `structure_gray` | line and cell detection |
| 6 | Line detection → `table_line_mask` | `line_mask` | cells; removing lines from recognition crops |
| 7 | Colour-aware ink separation (blue/black/pencil via LAB/HSV), annotation preservation | `ink_layers` | recognition, review |
| 8 | Per-cell recognition crops: line-removed, CLAHE, **no binarisation for HTR**; adaptive threshold only for Tesseract | `cell_crops_hwr`, `cell_crops_printed` | recognition |

Expensive dewarping models (learned dewarping networks) are evaluated **locally only**, and only if Experiment C shows folds limit cell accuracy.

---

## 6. Existing model inventory

| Artifact | Type / architecture | On disk | Load | Runtime deps | Used in production? | Real-data accuracy |
|---|---|---|---|---|---|---|
| `weights/form137_detector.pkl` | RandomForestClassifier (60 trees, depth 12) for era + RandomForestRegressor (60, 12) for boxes, on 52 global page features | 4.9 MB **[M]** | 3.0 s, +117 MB RSS, including the scikit-learn import **[M]** | scikit-learn | No (Phase 0) | none; synthetic/augmented validation only |
| `weights/ensemble_arbitrator.pkl` | RandomForest (150, depth 8) + GradientBoosting (100, depth 4) over candidate features | 0.3 MB **[M]** | 0.01 s **[M]** | scikit-learn | No | none (author-labelled scenarios) |
| `weights/ocr_recognition_model.pkl` | TF-IDF char n-grams + RandomForest (140, depth 18) → **24 fixed strings** | 2.6 MB **[M]** | 0.04 s **[M]** | scikit-learn | No; embeds real names (remediation) | not a recognizer |
| `microsoft/trocr-base-handwritten` | ViT encoder + Transformer decoder | ≈ 1.3 GB fp32 **[P]**, ≈ 334 M params **[P]** | **[U]** | torch, transformers | local default when HWR is enabled | **[U]** |
| `microsoft/trocr-small-handwritten` (+ dynamic INT8) | DeiT-small encoder + small decoder | ≈ 62 M params **[P]**; INT8 size **[U]** | **[U]** | torch, transformers | Render only if `ENABLE_PYTORCH_HWR=true` | **[U]** |
| `./eos_only` (fine-tuned TrOCR) | TrOCR fine-tuned (`finetune_trocr.py`) | **absent** | — | torch | routed for `general_average`, falls back to base | 14 crops in code comments (n tiny, from reference images) |
| Tesseract 5 (LSTM) | external binary | **[U]** (not installed) | — | system package | printed fields; Render "HWR" | **[U]** |
| EasyOCR | CRAFT + CRNN (PyTorch) | **[U]** | — | torch | optional, disabled on Render | **[U]** |
| `detect_regions.py` (learned 2015 box regressor) | offline script | — | — | sklearn/numpy | No | — |

Cached Hugging Face weights: none on this machine (`~/.cache/huggingface/hub` absent). **Every recognition-engine row in the latency, memory and accuracy columns needs Experiment A.**

---

## 7. Computational bottlenecks (measured where possible)

| Stage | Local (4-core) | Render mode (`RENDER=1`, same machine) | Note |
|---|---|---|---|
| Backend import (`from app import app`) | 3.8–4.0 s, **169 MB RSS** | same | web stack ≈ 60 MB; + CV libraries ≈ 77 MB; scikit-learn adds ≈ 86 MB; **scikit-learn is loaded only because `app.py` imports the Model Lab blueprint** |
| HEIC decode (24 MP) | 0.5 s, peak 291 MB | 0.8 s, peak 220 MB (decode before resize) | per request |
| `select_template` (auto), cold (loads 5 references) | 6.0–6.3 s, peak 363 MB | 5.9–6.4 s, peak 315 MB | |
| `classify_template`, warm | 2.5 s | 2.3 s | 5 references × 4 rotations |
| Explicit alignment (4 rotations, ORB 8000) | 3.1 s | 0.9 s (ORB 1500 @ 800 px) | |
| Peak RSS for two pages processed in one process (selection + alignment) | 490 MB | 345 MB | |
| Field OCR / HTR per crop, per document | **[U]** | **[U]** | Experiment A |
| Model load (TrOCR base/small, INT8) | **[U]** | **[U]** | Experiment A/G |

**Rough single-request estimate on Render [E]:** 169 MB at startup + about 270 MB above baseline for selection and registration ≈ **440 MB before any recognition model**. Gunicorn's 4 threads allow concurrent requests in the same process. Render's 0.1 vCPU (free tier, **[P]**, plan unverified) would multiply CPU time by an unknown factor against the 120 s gunicorn timeout. This is consistent with the three OOM/502 fixes in history (`776b149`, `ffa9843`, `68f60ba`), whose messages record no measurements.

---

## 8. Local research profile vs production inference profile

| | Local research profile | Production inference profile |
|---|---|---|
| Purpose | experiments A–H, annotation, training (authorized), export and quantization, benchmarking | extraction for authenticated staff |
| Python deps | everything in production **+** torch, transformers, scikit-learn, easyocr, onnx, onnxruntime-tools / optimum, matplotlib, jupyter, psutil, pytest, annotation tools | Flask/APIFlask stack, pymongo, opencv-python-headless (one OpenCV only), numpy, pillow, pillow-heif, pytesseract, **onnxruntime only if an approved ONNX recognizer is adopted** |
| System deps | Tesseract 5 + traineddata, optional CUDA | Tesseract 5 + `eng` traineddata |
| Model artifacts | any candidate, versioned in local storage | **approved, versioned, hashed artifacts only** (e.g. `models/<name>/<version>/model.onnx` + `MODEL_CARD.md` with eval results) |
| Data access | authorized datasets in the secure store (Phase 0 §7.2) | **none**: no ground truth, labels, training data or student-specific correction models |
| Code | `backend/CV/` scripts, `training/`, Model Lab | `form137_ocr`, `template_selection`, `align_to_reference`, `table_extract`, `validators`, `export_form137`, `extraction_status`, `api/*` |
| Model Lab blueprint | enabled | **not registered** (removes the scikit-learn import ≈ 86 MB **[M]** and the training endpoints) |

**Proposed files (not created in this phase):**
- `backend/requirements-prod.txt`
- `backend/requirements-research.txt` (`-r requirements-prod.txt` plus research dependencies)
- an env flag `DOCUCHAIN_ENABLE_MODEL_LAB` (default off in production) gating the blueprint registration in `app.py`
- a production Dockerfile or Render build command installing Tesseract

The current `requirements.txt` installs `torch==2.14.0` and `transformers` in production, and lists both `opencv-python` and `opencv-python-headless` (gap analysis §3).

---

## 9. Deployment resource assessment

**What the repository shows**
- No `render.yaml`, Procfile or Dockerfile. The service is configured in the Render dashboard, which is **not inspectable from here [U]**.
- `gunicorn.conf.py`: comment "Render free-tier (0.1 vCPU / 512MB RAM)"; timeout 120 s; `workers=1`, `threads=4`.
- The frontend's default API URL is `docuchain-backend-v2.onrender.com`.
- History: three OOM/502 fixes.

**Not assumed.** The plan, instance type, RAM, CPU, request timeout, build-size and disk limits, autoscaling and spin-down behaviour must be read from the Render dashboard by the account owner (§14).

**Reproducible measurement method (Experiment H):**
1. Record the plan and instance type from the dashboard; export the service's environment variable *names*.
2. Deploy a staging service with the **production profile** and identical settings.
3. Add a guarded diagnostics endpoint (Admin only, staging only) returning `psutil` RSS and peak counters per stage. Alternatively, log stage timings and RSS at INFO level, with no document content.
4. Load-test synthetic and authorized-test pages:
   - cold start: first request after spin-down
   - warm single request
   - 2 and 4 concurrent requests
   - oversized uploads
5. Record per stage: startup RSS, model-load RSS, peak during preprocessing, registration and OCR, total latency, timeouts, OOM restarts (Render events), and error responses.
6. OOM handling: confirm the client gets a clear failure and no partial record is stored. Consider `threads=1`, or a queue with one in-flight extraction.

**If the footprint does not fit, use a local processing worker:**
- A worker on a school-controlled machine runs preprocessing, registration, cell extraction and recognition.
- The online app stores only **authorized structured results** plus the evidence crops the registrar needs, or keeps the evidence local.
- The worker pulls jobs over an authenticated channel; uploads can go directly to the worker on the school network.
- No original photo leaves institution-controlled infrastructure without authorization. This also removes the need for heavy runtimes online.

---

## 10. Lightweight model candidates (to evaluate, not adopt)

| Field kind | Candidate(s) | Rationale (to verify) | Size class |
|---|---|---|---|
| Printed text, headings, typewriter | Tesseract 5 (existing); PaddleOCR PP-OCR mobile recognizer via ONNX as comparison | Existing; no GPU | Tesseract external; PP-OCR mobile rec ≈ 10 MB **[P]** |
| Single handwritten digits (ratings 65–99, codes) | small CNN (LeNet-style) on segmented digits | Ratings are 2–3 digits in fixed cells | < 1 MB **[E]** |
| Numeric sequences (grades, averages "83.20", attendance, LRN) | CRNN + CTC with a digit alphabet (`0-9 . -`) | Avoids segmentation; the constrained alphabet stops TrOCR's "1981"/"talks" failure modes | ≈ 1–10 MB **[E]** |
| Names, subjects, schools, places, remarks | TrOCR-small (+ INT8 / ONNX), a compact CRNN-HTR, EasyOCR recognizer; vs TrOCR-base as the accuracy reference | Cursive needs an HTR model; compare size, latency and CER | 62 M params for TrOCR-small **[P]** |
| Dates, school years | field-aware sequence model, or digit CRNN + month-word recognizer, plus deterministic parsing | Structured fields | as above |
| Checkboxes (economic status, etc.) | deterministic fill ratio inside the box after line removal | No model needed | none |
| Empty cells | ink-density gate after line removal (existing gate, improved) | Distinguish blank from unreadable | none |

**Optimization candidates (Experiment G), each compared on the same independent set:**
- ONNX export
- dynamic INT8 / FP16
- reduced input size
- greedy vs beam decoding
- `max_new_tokens` per field
- lazy loading and a single shared instance
- `torch.set_num_threads` / ORT intra-op threads
- controlled batching of cells per document
- distillation only if justified

**Training rule:** training or fine-tuning on real student data requires authorization (Phase 0 §9). Until then, use synthetic data (`generate_synthetic.py`, `composite_pages.py`, after scrubbing their real-name lists) and public datasets with compatible licences (e.g. MNIST/EMNIST for digits, IAM for HTR; licences to be checked).

---

## 10b. Incremental experiment plan

Each experiment:
- runs **locally** in its own environment (`research` profile) and config file
- writes artifacts to `<secure-root>/docuchain-data/derived/<experiment>/<run_id>/`
- **does not modify production code** until its acceptance criteria are met and reviewed

Rollback for every experiment: discard its config and artifacts. Production is unchanged until a reviewed merge, which can be reverted by commit.

| Exp. | Goal | Configuration | Input dataset | Evaluation | Success criteria (proposed, §11) | Artifacts |
|---|---|---|---|---|---|---|
| **A** Baseline | Reproduce current behaviour with real engines | Phase 0 code; Tesseract 5; TrOCR base and small; EasyOCR optional; full-res and `RENDER=1` | Synthetic fixtures + the five references (development only) + an authorized independent set when available | Per-field status counts; CER/EM where labels exist; time and RSS per stage | Complete measurement table; no unsupported values | `baseline_report.md`, per-page JSON (no values in logs) |
| **B** Preprocessing | Choose non-destructive variants | Variants from §5 (with/without resize, threshold, line removal, ink layers) | Cell crops from independent pages (labelled) | CER/EM per variant vs original crop; ink-loss check (stroke-pixel recall vs original) | No variant lowers CER vs the original crop by more than the noise band; chosen default improves or equals | variant comparison table, sample crops (secure store) |
| **C** Alignment | Make registration work on independent pages | Baseline ORB vs boundary-assisted vs line/intersection vs hybrid vs local grid; version-specific handwriting-free references | Anchor-annotated independent pages per printing + wrong-template pairs | Success rate, reprojection error, coverage, field IoU, invalid-transform detection, time, RSS | §11 thresholds | registration report, overlays |
| **D** Cell detection | Localise rating, units and attendance cells | `table_extract` grid + layout configs; merged cells; folds | Cell-annotated pages | Precision, recall, IoU ≥ 0.5 / 0.75, blank-cell accuracy | §11 | cell boxes JSON, overlays |
| **E** Numerical recognition | Grades, averages, attendance, credits | Tesseract digits, TrOCR constrained, digit CNN, CRNN-CTC | Labelled numeric cells (independent, grouped by student) + synthetic | Numeric EM, CER, abstention/review rate, time, RSS, size | §11 | model cards, confusion tables |
| **F** HTR | Names, subjects, places, remarks | TrOCR base/small, EasyOCR, compact CRNN | Labelled text cells (authorized) | CER, WER, field EM, review rate, time, RSS, size | §11 | model cards |
| **G** Optimization | Shrink the chosen models | ONNX, INT8/FP16, input size, decoding, threads | Same test set as E/F | Accuracy delta, size, RSS, latency | Accuracy loss ≤ the agreed tolerance; RSS fits the production budget | before/after table |
| **H** Production resources | Fit under real limits or decide on a local worker | Production profile on staging with the real Render plan | Synthetic and authorized test pages | §9 measurements | Peak RSS ≤ 80% of instance RAM at the chosen concurrency; p95 latency < the timeout | resource report; deploy/worker decision |

---

## 11. Proposed acceptance criteria (to be agreed before Experiment C)

Coverage and correctness are judged together. **A configuration that rejects every page fails**, regardless of zero fabrication.

| Metric | Proposed target (initial, revisable after Experiment A) |
|---|---|
| Unsupported value generation rate | **0** (hard requirement; any non-zero is a blocker) |
| Registration success rate on independent same-version pages | ≥ 90% |
| Anchor reprojection error | median ≤ 0.5% of page width; max ≤ 1.5% |
| Invalid-transform detection (wrong-template pairs) | 100% rejected |
| Cell detection IoU ≥ 0.5 | precision and recall ≥ 0.95 |
| Numeric exact match on accepted (non-flagged) cells | ≥ 99% (wrong accepted grades must be rarer than human transcription error; to be agreed) |
| Incorrect field association rate | ≤ 0.5% |
| Extraction coverage (fields with a machine value, flagged or not) | report; target ≥ 80% of non-blank numeric cells |
| Manual review rate | report; target decreasing per iteration |
| CER / WER / field EM (HTR fields) | report per engine; select by CER at a fixed review rate |
| Model size / peak RSS / CPU time / document latency | within the Experiment H budget |

All thresholds are fixed on the calibration split and reported on a test split grouped by student, never re-tuned on the test split.

---

## 12. Privacy and security considerations

- **Experiments use real records only with authorization.** Geometric annotation (anchors, cell boxes) still processes student documents and needs the same approval as transcription. Use synthetic or anonymized fixtures until then.
- Reference images should be **blank or redacted forms**; current references are filled-in records with photos.
- Research data stays in the secure store (Phase 0 §7.2), never in git (the Phase 0 `.gitignore` rules cover new files).
- Production must not load evaluation labels or student-specific models (Phase 0 test I must remain green). Model artifacts need provenance: training data description, authorization reference, evaluation results.
- A local worker must authenticate to the online app and send only authorized structured results. Photos must not go to external services (Gemini stays disabled).
- Logs and benchmark outputs record statuses, timings and hashes only; never values or crops.
- All Phase 0 guarantees are preserved: no fallbacks, no invented confidence, corrections are suggestions, explicit templates are respected, endpoints are protected.

---

## 13. Recommended implementation sequence

1. **Decisions and environment** (§14): Render plan facts; authorization for local evaluation on real photos; a research environment with Tesseract and PyTorch.
2. **Experiment A** baseline with real engines (no code change beyond measurement scripts outside production modules).
3. **Quick, low-risk production fixes**, each with tests and a before/after measurement:
   - stop downscaling before cropping: register at low resolution, crop at full resolution
   - acceptance by inlier ratio and coverage instead of an absolute count
   - remove Model Lab from the production app
   - split the requirements
4. **References:** obtain blank forms per printing (or an authorized structure-only composite) and layout configs per version, starting with DECS 1960 (most sf10 pages).
5. **Experiment C** → adopt the hybrid registration if it meets §11.
6. **Experiments B and D** → per-version cell geometry and recognition variants.
7. **Experiments E and F** → choose recognizers; **G** → optimize; **H** → decide between online inference and a local worker.
8. Then proceed with gap-analysis Phases 1, 3 and 4 (schema, structure, recognition) on top of this.

---

## 14. Outstanding blockers and unverified assumptions

| # | Item | Type | Needed from |
|---|---|---|---|
| 1 | Actual Render plan, RAM, CPU, request timeout, disk and build limits, spin-down, concurrency | **[U]** | Account owner (Render dashboard) |
| 2 | Tesseract, TrOCR (base/small, INT8), EasyOCR accuracy, latency and memory | **[U]** | Research environment with these installed (Experiment A) |
| 3 | Authorization to use real photos locally for geometric and recognition evaluation, and to assign student-grouping keys | institutional | Data-protection officer / registrar |
| 4 | Blank (unfilled) forms of each printing for references | institutional | Registrar |
| 5 | Inventory of form printings present in the archive (beyond the six families seen) | data | Registrar + sampling |
| 6 | Whether some sf10 photos are re-shoots of the same document (needed for grouped splits) | data | Perceptual-hash dedupe + human check |
| 7 | Published figures (TrOCR parameter counts, PP-OCR size, Render free-tier specs) | **[P]**, unverified | Experiment A/H |
| 8 | Whether a local worker is acceptable operationally (machine, network, maintenance) | institutional | School IT |
| 9 | Phase 0 report review and commit (this review builds on the uncommitted Phase 0 tree) | process | Project team |

Measurement scripts used for this review (registration diagnostic, resource sampler, contact sheets, boundary check) were run from a scratch directory outside the repository. They are not part of the codebase and wrote nothing into it.
