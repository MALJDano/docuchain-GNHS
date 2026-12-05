# Validation report: reconstructed 1994–95 Form 137-A template

Date: 2026-12-03. Environment: Linux cloud container, Python 3, OpenCV 4 (headless), Tesseract 5.3.4. The project owner's Windows machine was not used, because its local workspace could not start for lack of disk space.

**Data used:** only synthetic pages, generated from seed 1994 by `synth_eval_1994.py`.
- Every value on them is invented: random syllables, numbers and dates.
- No real record, photograph or spreadsheet was read.

## 1. Test set
| Page | Style | Fill font | Filled fields |
|---|---|---|---|
| page_00 | handwriting | Shadows Into Light | 420 |
| page_01 | handwriting | Patrick Hand | 429 |
| page_02 | typed | TeX Gyre Schola | 425 |
| page_03 | handwriting | Indie Flower | 412 |
| page_04 | handwriting | Indie Flower | 415 |
| page_05 | typed | TeX Gyre Schola | 421 |

That is 2,522 filled fields, 2,096 of them in short rows (4.5 mm or less).

How the pages were made:
- **Text placement:** the text height was 55–80% of the box height, with random baseline wander. On 25% of handwritten short-row fields the text was raised above the box by 15–35% of the box height, to imitate handwriting that rides over the ruling line.
- **Margins:** the reconstruction label was removed from both margins, so registration cannot use it.
- **Degradation:** perspective jitter of ±2% per corner, rotation of ±3°, an illumination gradient, Gaussian blur (σ 0.4–1.1), noise (σ 2–7) and JPEG compression at quality 60–85.
- **Resolution:** 200 dpi, so a 3.5 mm row is about 28 px tall.

## 2. Alignment
Registration used the pipeline's own `align_to_reference.estimate_alignment` (ORB + RANSAC). The error is the distance, after registration, between each region's centre and its true position under the known synthetic homography.

| Page | Inliers | Accepted (≥ 400) | Median error (mm) | p95 (mm) | Max (mm) |
|---|---|---|---|---|---|
| page_00 | 527 | yes | 0.090 | 0.371 | 0.614 |
| page_01 | 387 | **no** | 0.059 | 0.136 | 0.177 |
| page_02 | 566 | yes | 0.053 | 0.084 | 0.099 |
| page_03 | 580 | yes | 0.059 | 0.097 | 0.147 |
| page_04 | 518 | yes | 0.034 | 0.102 | 0.196 |
| page_05 | 508 | yes | 0.031 | 0.063 | 0.082 |

All regions together: median 0.049 mm, p95 0.168 mm, maximum 0.614 mm. Short rows alone: median 0.049 mm, p95 0.169 mm, maximum 0.614 mm.

- **Accuracy:** the registration error is well under 1 mm, far below the 3.5 mm height of the shortest rows.
- **Rejected page:** page_01 registered accurately but was rejected by the shared 400-inlier rule. 5 of 6 pages were accepted.
- **Caveat:** these synthetic pages carry exactly the same printed structure as the reference. Real 1994–95 printings differ in typeface and may differ in position by about 1 mm, so these figures are an **upper bound**.

## 3. Field boundaries
This test asks whether the written values fit inside their boxes. It is measured on the clean pages before degradation, as the share of each field's ink pixels that falls inside its region box.

| Rows | Fields | Mean ink inside | 100% inside | Under 90% inside |
|---|---|---|---|---|
| All | 2,522 | 98.8% | 2,300 | 121 |
| Short (≤ 4.5 mm) | 2,096 | 98.5% | 1,891 | 119 |
| Taller | 426 | 99.9% | 409 | 2 |

Almost all ink spill happens in short rows, and is caused by the simulated "riding over the line" handwriting. The test OCR crops therefore extend the box by 12% vertically. This spill-over is the main boundary risk for real records.

## 4. OCR and extraction accuracy
OCR was run with Tesseract per region, using the regions file's `ocr_psm` and `whitelist` hints, with ruling lines removed from each crop. A field counts as an exact match when the alphanumerics are equal, ignoring case. CER is the character error rate, capped at 1.

| Condition | Fields | Exact match | Mean CER |
|---|---|---|---|
| Typed, clean | 846 | **89.2%** | 0.065 |
| Typed, clean, short rows | 704 | 91.9% | 0.053 |
| Typed, registered and degraded | 846 | 65.6% | 0.256 |
| Typed, degraded, short rows | 704 | 64.8% | 0.275 |
| Handwriting, clean | 1,676 | 42.1% | 0.449 |
| Handwriting, registered and degraded | 1,247 | 20.0% | 0.685 |
| Handwriting, degraded, short rows | 1,034 | 19.9% | 0.700 |

"Registered and degraded" excludes page_01, which was not accepted.

What the numbers show:
- **The template boxes are correct.** Clean typed text reads at about 90% from the boxes as defined, and short rows do no worse than tall ones.
- **Degradation causes most of the loss, not alignment.** Alignment error is under 0.2 mm (p95), yet blur and JPEG at 28 px row height cut typed accuracy to about 65%. Capturing pages at 300 dpi or more should help; this has not been measured.
- **Tesseract cannot read handwriting.** These handwriting figures say little about the production path. That path routes handwriting to TrOCR, which was **not run** here because its model was unavailable.

## 5. End-to-end pipeline check
`form137_ocr.process_image` was run on page_02 (typed) and page_00 (handwriting), with 60 fields each from Sections I and IV block 1.
- Options: `regions_path=regions_1994_reconstructed.json`, `enable_hwr=False`.
- Registration found the reference PNG through the regions file and accepted both pages (638 and 579 inliers). Both returned `status: processed`, in about 8 seconds for 60 fields.
- Results:
  - Typed page: 22 of 60 exact, with 52 fields `needs_review` and 8 `unreadable`.
  - Handwritten page: 4 of 60 exact.
- **Problem found (fixed 2026-12-04, see 5a):** the pipeline's Tesseract stage returned empty values for many one- and two-digit cells in short rows.
  - This was not changed here, because that code is shared with the five existing templates.

## 5a. Short-row fix (2026-12-04)
The fix has two parts:
- **Opt-in pipeline step.** `form137_ocr.preprocess_ruled_row` upscales the crop to at least 64 px, binarizes it, subtracts the long horizontal and vertical printed rules, and pads it.
  - It is used only for regions that declare `remove_ruling_lines`, which today means only the 868 short rows of `regions_1994_reconstructed.json`.
  - Those regions also declare `crop_pad: [0.02, 0.12]`, and `process_image` grows their crop box by that amount. Regions without these keys follow exactly the old code path.
- **Data-type correction.** Units, periods, scores and counts changed from `decimal` to `count`, and the school-year digits from `school_year` to `year_suffix` (see the template document).

**Measurement:** `process_image` with `enable_hwr=False` on the same 6 synthetic pages, 90 randomly chosen filled fields per page (540 fields), before and after. "Empty" means the pipeline published no value.

| Fields | n | Exact before | Exact after | Empty before | Empty after |
|---|---|---|---|---|---|
| All | 540 | 15.0% | **33.7%** | 59.3% | 38.9% |
| Typed, numeric, short rows | 88 | 22.7% | **61.4%** | 77.3% | 33.0% |
| Typed, text, short rows | 67 | 44.8% | 67.2% | 3.0% | 1.5% |
| Handwritten, numeric, short rows | 188 | 0.0% | 16.5% | 100% | 72.9% |
| Handwritten, text, short rows | 114 | 11.4% | 23.7% | 9.6% | 9.6% |

- **Tall-row numeric gains:** tall-row numeric fields improved only through the data-type correction, since their preprocessing is unchanged.
- **Handwriting:** these handwriting figures are still Tesseract's. The TrOCR path, which is the real handwriting route, was not run.
- **What remains empty:** most remaining empty numeric reads are Tesseract returning nothing on handwritten digits, or validation rejecting grade misreads (for example "19" read for "91").

## 6. Automated tests
`backend/CV/test_form137a_reconstructed.py` contains 16 tests (3 added on 2026-12-04 for the short-row opt-in). Together with the existing `test_template_registry.py` (3 tests), the result was **19 passed** (cloud copy, 2026-12-04; 16 on the PC on 2026-12-03 before the 3 new tests) under the repository's `conftest.py`, with the Class B image guard active. The tests check that:
- all 969 regions are identical to the original file, with the same section counts;
- the label and an honest provenance statement are present in the JSON and in the PDF metadata;
- the pipeline regions file has every region with the same box, the photo area is kept but not read, the reference is found next to the regions file, and the reference is not under `Images/` and is not a HEIC file;
- the structural template validates against the schema, with `reconstructed_for_evaluation` status and a matching reference image hash;
- the five existing templates' regions files match their recorded sha256 hashes, and `TEMPLATE_REGISTRY` still holds exactly those five;
- the generator has no absolute font path, regenerates identical regions from any working directory, and stops with a clear message when a font is missing.

These tests were run in the cloud container on copies of the repository files. They have **not** been run on the project owner's machine.

## 7. Not verified
- Accuracy on real, authorized Class A 1994–95 records.
- The TrOCR handwriting path.
- The full backend test suite.
- Alignment on real phone photos and scans of the actual printing.
