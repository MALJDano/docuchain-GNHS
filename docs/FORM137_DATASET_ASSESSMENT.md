# DocuChain — Form 137 Dataset Assessment (`backend/CV/Images/sf10`)

**Date:** 2026-12-01

**Status:** assessment complete. No training, OCR experiment or production change was made. **Stopped for team review.**

| Tag | Meaning |
|---|---|
| **[M]** | Measured on the dataset in this assessment. |
| **[E]** | Estimate or interpretation; needs confirmation. |
| **[P]** | Published or vendor figure. |
| **[U]** | Unavailable. |

---

## 1. Scope, authorization and data handling

- **Data:** the 230 Form 137 photographs in `backend/CV/Images/sf10/`, all unique by SHA-256 **[M]**.
- **Authorization:** local pixel analysis was confirmed as authorized by the institution on 2026-12-01. **That confirmation does not cover model training** or OCR of personal fields.
- **What was computed:** geometric and photometric statistics, table-line structure, perceptual hashes, Tesseract **OSD** (glyph orientation only) and the production template classifier's match evidence.
- **What was not done:**
  - No field text was read, OCR'd or stored. No name, LRN or grade appears in any output.
  - **No image was viewed by the AI assistant**: viewing would have sent student records off the machine. Every finding below is a local statistic. Visual confirmation is left to authorized staff (§7).
  - Nothing was uploaded, committed or pushed.
- **Where the outputs are:** in `backend/CV/research_runs/dataset_inventory/` (git-ignored), keyed by anonymous id only:
  - `metrics.jsonl`: per image
  - `summary.json`: aggregate
  - `partition_proposal.json`: provisional, **not usable**, see §5
  - `inventory_private.json`: the only file that maps ids to paths
- **Scripts:**
  - `research/dataset_assessment.py --group sf10 --workers 4`
  - `research/dataset_summary.py`
- **Script changes:** both scripts needed small changes for the sf10-only scope.
  - `--group` filter added to the assessment script.
  - The summary now maps metrics to the canonical id through SHA-256.
- **Run:** 230/230 images measured, 0 errors. Median 7.9 s per image per worker at a 1600 px working size, 4 workers **[M]**.

---

## 2. Capture characteristics [M]

| Property | Value |
|---|---|
| Files | 230 HEIC, 1.9–2.8 MB each (median 2.2 MB), 507 MB in total |
| Device | iPhone 16 Pro (all 230) |
| Capture date | all in November 2026; one archive-photographing effort |
| Resolution | 3024 × 4032 portrait (203), 4032 × 3024 landscape (26), 4284 × 5712 (1) |
| EXIF orientation tag | 1 (upright) on all 230 |
| Pixel orientation | 204 portrait, 26 landscape |
| Gap between consecutive shots | median 19 s (p5 9 s, p95 101 s) |
| Capture sessions (gap ≤ 45 s) | 38 sessions; the largest hold 14–31 shots |

**Implication [E]:** the photos were taken in quick sequences of the same document type. Consecutive shots are probably pages, sides or retakes of the same student's record. Any train / validation / test split must keep each record together (§5).

---

## 3. Image quality [M]

Distributions over 230 images, measured at a 1600 px long edge inside the detected page region.

| Metric | p5 | median | p95 | Reading |
|---|---|---|---|---|
| Sharpness (Laplacian variance) | 3,296 | 4,086 | 4,895 | No image is near the blur flag (150). The flag is uncalibrated, and table lines and paper texture raise this metric. |
| Illumination evenness (background p5 / p95) | 0.62 | 0.67 | 0.73 | Moderate shading on every image. 6 images fall below 0.60 (shadow or strong gradient). |
| Ink contrast (background − ink, grey levels) | 96 | 105 | 112 | Strong. No image is flagged as faded (< 45). |
| Red-hue pixels (fraction of the page) | 0.000 | 0.002 | 0.008 | **190 / 230 above 0.1%** |
| Page area (fraction of the frame) | 0.69 | 0.78 | 0.81 | The page fills most of the frame. |
| Perspective (max corner-angle deviation, 78 images with a clean quad) | 1.8° | 6.7° | 12.9° | 31 images above 8° |
| Long horizontal / vertical table lines | 8 / 11 | 64 / 154 | 103 / 211 | Dense ruled tables. Low tail: a few pages have little long horizontal structure. |

| Flag (indicative thresholds, uncalibrated [E]) | Images |
|---|---|
| Page touches ≥ 2 frame edges (cut off or tightly framed) | **191** |
| No clean 4-corner page boundary found | **152** |
| Red ink present | **190** |
| Strong perspective (> 8°) | 31 |
| Uneven illumination (< 0.60) | 6 |
| Much background visible (page < 55% of frame) | 2 |
| Blurred, faded ink, or judged blank | 0 |

**Interpretation [E]:**
- Sharpness and contrast are good. The main risks are **geometric**: tight framing, missing page edges, perspective. Two smaller **photometric** risks are shading and red ink.
- Red-hue pixels on most pages may be red ink entries, red rulings or stamps. What they are needs visual confirmation by staff. Either way, colour handling matters: a grey conversion can weaken red strokes against paper.

---

## 4. Orientation and template coverage [M]

### 4.1 Orientation

| Signal | Result |
|---|---|
| Pixel orientation (after EXIF) | 204 portrait, 26 landscape |
| Tesseract OSD suggested rotation | 0°: 14, 90°: 108, 180°: 36, 270°: 67, error: 5 |
| OSD orientation confidence | median **1.0**; 185 / 225 below 2.0 |

- OSD's confidence is too low to trust its rotation counts on these pages **[E]**. Dense tables and handwriting are a known weak case for OSD.
- The production pipeline's current fallbacks (`_raw_aspect`, OSD) should therefore not be assumed to orient these forms.
- **Orientation should come from template registration over the four quarter turns**, which `classify_template` already tries, rather than from OSD.

### 4.2 Template coverage — key finding

| Result | Value |
|---|---|
| Production `classify_template`: 5 existing templates (1983, 2007, 2008, 2010, 2015) × 4 quarter turns | **230 / 230 `unknown`** |
| Best template inliers per image | median **0**, p75 7, p95 10 (acceptance needs 150) |

- **The classifier itself works.** Its positive control on the reference photos (Phase 0 Test E, `test_phase0_integrity.py`) passed in today's regression run (Phase 1A–1C report §10).
- The finding therefore means that **none of the existing templates matches the forms in this dataset**. This is consistent with the earlier review: the dominant archive printing is DECS Form 137-A "Revised March 1960", for which no template or blank reference exists (Phase 1A–1C report §12, §13 #2).
- **Today the production pipeline would flag every one of these 230 pages `template_mismatch`** and publish nothing **[E]**, which is a safe failure.

### 4.3 Layout families

Hierarchical clustering on a 128-value table-line profile (rows and columns, normalised to portrait):

| Cut distance | Clusters | Largest clusters |
|---|---|---|
| 2.0 | 57 (33 singletons) | 45, 32, 17, 16, 11 |
| **3.0** | **7** | **149, 47, 28**, then 3, 1, 1, 1 |
| 4.0 | 1 | 230 |

- At distance 3.0 there are **three main layout families** (149, 47, 28 images) plus 6 outliers **[M]**.
- The 47-image family mixes 21 landscape and 26 portrait images. It may be a different side of the form, a sideways capture, or a second printing **[E]**.
- What each family is (front, back, printing revision, insert) needs one look at a few anonymous-id samples per cluster by authorized staff.
- The descriptor is coarse. It separates families; it does not identify revisions.

---

## 5. Duplicates and partitioning [M]

| Check | Result |
|---|---|
| Exact duplicates within sf10 (SHA-256) | 0 |
| Same files elsewhere in the repo | 18 also in `backend/CV/Images/`, 18 also at the repo root |
| Near-duplicate pairs by perceptual hash (dHash, incl. 180°): distance ≤ 4 / ≤ 8 / ≤ 12 | 12 / 240 / 1,681 |
| Near-duplicate groups at ≤ 8 | 11 groups, 149 images; largest group 104 |
| Provisional partition (near-dup ∪ capture burst ≤ 20 s) | 38 groups; **one group holds 162 of 230** → 162 train/dev, 34 validation, 34 test |

**Interpretation:**
- **dHash at distance ≤ 8 merges pages of the same layout**, not true retakes: all filled copies of one ruled form look alike at 9 × 8 px. Only the 12 pairs at ≤ 4 are plausible retakes **[E]**; they need a visual check.
- The provisional partition is **not usable**. The single 162-image group comes from layout similarity, not record identity.
- **A leakage-safe split needs record-level grouping.** Which photos belong to the same student's record has to come from a manifest made by authorized staff, for example while photographing or from the archive's own folder order, not from OCR of names.
- Capture sessions (§2) can help build that manifest.

---

## 6. Recommendations for development

These are ordered by dependency. None is started (Phase 1D and training are on hold). All are **[E]** until measured.

1. **Templates first. They are the blocker for every downstream step.**
   - Obtain a **blank** DECS 137-A (Rev. 1960) and blank forms for each layout family in §4.3, scanned or photographed flat.
   - Register them in `backend/CV/templates/` with `anchors`, `academic_blocks` and table line geometry.
   - Until then, no real page from this dataset can be registered (§4.2).
2. **Image preprocessing** (sharpness and contrast are fine, so no enhancement models are needed):
   - Use EXIF orientation, then **registration-based quarter-turn selection**, not OSD (§4.1).
   - Do not depend on page-boundary detection: 152/230 images have no clean 4-corner boundary and 191 touch the frame. Register on table structure instead; page edges are optional.
   - Correct the moderate shading with a background-division step before binarisation (median evenness 0.67).
   - **Keep colour through cropping.** Red-hue content is on 190 pages. Choose the channel per field, and measure red strokes before any grey conversion.
3. **Template registration:**
   - Register against blank-form line structure (≈ 150 long vertical and ≈ 60 long horizontal lines per page). Use table-line agreement and anchor reprojection as acceptance evidence (Phase 1D design, Phase 1A–1C §14).
   - Calibrate on these real pages **only after the record-level split exists**.
   - Perspective up to ≈ 13° (p95) and tight framing must be covered.
4. **Table detection:** the dense ruled grid is the most reliable structure in the data. Detect long lines with morphology (as measured here), then snap the template's row and column model to the detected lines. The few pages with little horizontal structure (p5 ≈ 8 lines) are the first stress test.
5. **Cell extraction:**
   - Use the Phase 1C dual-resolution crops (native photo density; ≈ 2.4–2.5 × the reference frame on synthetic pages, not yet measured on real ones).
   - Mask the ruling lines inside each cell before recognition.
   - Treat red-hue strokes as content until their meaning is confirmed.
6. **Lightweight recognition:**
   - Most table cells hold short numeric grades. A small digit/grade recogniser on cell crops is a better first target than full-line TrOCR (≈ 2.0–2.4 GB, ≈ 160 s per page, Phase 1A–1C §5.4).
   - Training it requires separate authorization (§1) and the record-level split (§5).
   - The handwritten acceptance guard (every handwritten value goes to review) stays in place until such a recogniser has measured accuracy on held-out real pages.

---

## 7. Blockers and decisions for the team

| # | Item | Owner |
|---|---|---|
| 1 | **All 271 HEIC student photos (incl. these 230) are tracked in Git history and present on `origin/main`** (commits `c60f186`, `30797c6`, `c6f5eff`). They are now git-ignored, but history still contains them. Repository visibility could not be checked from this machine (`gh` is not installed). **If the repository is public or widely shared, this is a data-protection exposure.** Removing them requires a history rewrite and coordinated re-clone, which was **not** done. | team / institution — urgent |
| 2 | No blank form for the dataset's printing(s); 0/230 match existing templates | institution |
| 3 | Record-level manifest (which photos form one student's record) for leakage-safe splits | authorized staff |
| 4 | Visual confirmation by authorized staff, using anonymous ids from `metrics.jsonl`: <br>– the 3 layout families <br>– what the red-hue content is <br>– the 12 near-retake pairs | authorized staff |
| 5 | Authorization scope for training on these images (current authorization: local analysis only) | institution |
| 6 | Uncalibrated quality thresholds (§3). Calibrate them against staff judgements on a sample before using them as gates. | technical |

---

## 8. Reproduce

```bash
cd backend/CV
../.venv-research/Scripts/python -m research.dataset_assessment --workers 4 --group sf10   # ~8 min, 4 cores
../.venv-research/Scripts/python -m research.dataset_summary                               # aggregate only
```
