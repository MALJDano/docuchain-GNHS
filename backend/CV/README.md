# Form 137 OCR — Setup & Run

Extracts student record fields from photographed Philippine DepEd Form 137
documents into structured JSON.

Printed fields go to Tesseract; handwritten fields go to TrOCR. Results
that fail validation are set to `null` and flagged rather than published.

## Phase 0 behaviour (2026-12-01)

See `docs/PHASE_0_IMPLEMENTATION_REPORT.md` for the full rationale.

- **No fallback values.** If no engine reads a field, it is empty with
  `extraction_status` `engine_unavailable`, `unreadable` or `blank`. The old
  template/ground-truth fallback and the "recognition repair" model are gone.
- **Validator corrections are suggestions.** `validation_status: corrected`
  means a correction is proposed in `suggested_value`; the value is empty and
  review is required. Only `exact` and `normalized` (formatting only) are accepted.
- **No confidence is invented.** `confidence` is the engine's own score
  (Tesseract/EasyOCR) or `null` (TrOCR); unscored values require review.
- **Template selection** (`template_selection.py`): explicit regions or a
  regions file are always respected; `auto` classifies from pixels only and
  returns `document.status` `unknown_template`, `ambiguous_template` or
  `blank_document` rather than forcing a template. A page that fails to
  register to its template is `template_mismatch`; every field is flagged.
- Every field carries `extraction_status` and `verification_status`
  (`unverified`; the pipeline never sets `verified`).
- Measured limitation: only the five reference photographs currently register
  to a template; other real photos in `Images/` return `unknown_template` in
  auto mode (see the report).

Configuration flags (all default to the safe setting):

| Variable | Default | Effect |
|---|---|---|
| `ALLOW_EXTERNAL_OCR` | `false` | Enables `/api/cv-external` (sends images to Google Gemini). Requires institutional authorization. |
| `MODEL_LAB_TRAINING_ENABLED` | `false` | Enables Model Lab dataset generation/training endpoints. |
| `DOCUCHAIN_ALLOW_STUDENT_DATA_TRAINING` | unset | Allows training the recognition model, whose corpus contains real student records. Requires authorization. |
| `DOCUCHAIN_WEIGHTS_DIR` / `DOCUCHAIN_DATASET_DIR` | `CV/weights`, `CV/training/dataset_yolo` | Redirect training output (tests use temporary directories). |
| `DOCUCHAIN_EXTRACTION_ROLES` | `Admin,Registrar,Teacher` | Staff roles allowed to call `/api/form137/extract`. |
| `MAX_UPLOAD_MB` | `25` | Request size limit. |

---

## 1. Install

**Python 3.11 or 3.12** (3.14 works but some packages lag behind).
On the installer's first screen, tick **"Add python.exe to PATH"**.

```bash
pip install opencv-python pytesseract pillow pillow-heif numpy
pip install torch "transformers<5" sentencepiece protobuf
```

`transformers<5` matters — v5 removed the tokenizer path TrOCR needs.

**Tesseract engine** (separate from the Python wrapper):
- Windows: https://github.com/UB-Mannheim/tesseract/wiki — then add
  `C:\Program Files\Tesseract-OCR` to your PATH
- macOS: `brew install tesseract`
- Linux: `sudo apt install tesseract-ocr`

Verify: `tesseract --version` should print a version.

---

## 2. Folder layout

Keep all scripts flat in one folder — they import each other.

```
Form137CV/
├── *.py                     all scripts
├── regions_*.json           field coordinates, one file per form template
├── 5Sorted/                 the images you want to extract
└── images/                  REQUIRED — holds the reference photos
    ├── 2015/IMG_0957.HEIC
    ├── 2010/IMG_0964.HEIC
    └── 2008/IMG_0980.HEIC
```

`images/` cannot be deleted. Each regions file names a `_reference_image`
it was calibrated against; other photos of that template are warped to
match it before cropping. Without the reference, alignment silently skips
and crops land in the wrong place.

---

## 3. Run the extraction

One command per image, because each is a different form template with its
own coordinates.

```bash
del json_out\all_records.json

python export_form137.py 5Sorted\IMG_0958.HEIC -r regions_2015_tight.json -o json_out --reference-dir images --enable-hwr --combined --detail
python export_form137.py 5Sorted\IMG_0961.HEIC -r regions_2007.json      -o json_out --reference-dir images --enable-hwr --combined --detail
python export_form137.py 5Sorted\IMG_0965.HEIC -r regions_2010.json      -o json_out --reference-dir images --enable-hwr --combined --detail
python export_form137.py 5Sorted\IMG_0971.HEIC -r regions_1983.json      -o json_out --reference-dir images --enable-hwr --combined --detail
python export_form137.py 5Sorted\IMG_0981.HEIC -r regions_2008.json      -o json_out --reference-dir images --enable-hwr --combined --detail
```

Outputs to `json_out/`:
- `<image>.json` — the record in target schema
- `<image>_detail.json` — per-field raw output, confidence, validation status, reason
- `all_records.json` — every record in one array

First run downloads ~1.3GB of TrOCR weights (cached afterwards).

**`--enable-hwr` is required for handwritten fields.** Omit it and they
come back empty with a "handwriting recognition disabled" reason.

### Reading the output

```json
{
  "student_name": null,
  "general_average": "82",
  "school_year": "2015-2016",
  "verification_required": ["student_name", "school"]
}
```

`null` plus a `verification_required` entry means the model produced
something that failed validation. The raw output is preserved in the
`_detail.json` file — check there before assuming the crop was wrong.

---

## 4. Adding a new image

If it matches an existing template, point at that template's regions file.
If the layout is new, build a new regions file:

```bash
# see where the current boxes land, across a whole folder
python batch_preview.py <folder> -r regions_2015.json -o previews

# nudge one field until the preview looks right, repeat per field
python calibrate_regions.py <image> regions_2015.json --field general_average \
    --nudge 0.02 0 0 -0.005 -o regions_new.json
```

Coordinates are fractional `[x1, y1, x2, y2]` (0.0–1.0 of width/height).
Nudge values are added to them; the first pair moves the top-left corner,
the second pair the bottom-right. Small steps (0.01–0.03) work best.

Each regions file needs these metadata keys:

| Key | Purpose |
|---|---|
| `_fixed_rotation` | 0/90/180/270, applied deterministically |
| `_raw_aspect` | `portrait` or `landscape` — what the raw load should be |
| `_reference_image` | the photo the coordinates were calibrated on |

And each field needs:

| Key | Purpose |
|---|---|
| `type` | `printed` (Tesseract) or `handwritten` (TrOCR) |
| `data_type` | `grade`, `lrn`, `school_year`, `name`, `school`, `place` |
| `unit` | `fraction` |
| `ocr_psm` | optional Tesseract page segmentation mode |

**`type` must reflect what the value actually is, not which template it
is on.** The 2010 general average is printed; routed to TrOCR it read
`38`, while Tesseract reads `78.20` exactly.

---

## 5. Script reference

**Core pipeline**

| Script | Purpose |
|---|---|
| `export_form137.py` | Main entry point — image(s) to target-schema JSON |
| `form137_ocr.py` | Pipeline internals: orientation, alignment, ROI, OCR routing |
| `validators.py` | Field-specific validation — decides accept vs flag |
| `hwr_trocr.py` | TrOCR handwriting recognition |
| `align_to_reference.py` | ORB + RANSAC alignment to a reference photo |
| `document_boundary.py` | Corner detection and perspective warp (optional) |

**Calibration and inspection**

| Script | Purpose |
|---|---|
| `roi_preview.py` | Draw region boxes on one image |
| `batch_preview.py` | Same, for a whole folder |
| `calibrate_regions.py` | Nudge one field's box, save an override file |
| `multi_candidate.py` | Try several preprocessings on one crop (diagnostic) |

**Training and evaluation**

| Script | Purpose |
|---|---|
| `label_tool.py` | Generate crops + a `labels.csv` template |
| `hwr_accuracy.py` | CER/WER once `labels.csv` is filled in |
| `finetune_trocr.py` | Fine-tune TrOCR (never run; needs a GPU) |
| `experiment_decoding.py` | Compare decoding configurations against ground truth |

**Other**

| Script | Purpose |
|---|---|
| `api.py` | FastAPI service + MongoDB storage |
| `table_extract.py` | Grade table structure detection (prototype) |
| `fullpage_ocr.py` | Whole-page OCR, no ROIs |

**Documents**

| File | Contents |
|---|---|
| `ground_truth.json` | Verified values read from the source images |
| `RESULTS.md` | Full measured results and methodology |
| `COMPARISON.txt` | Side-by-side extraction vs truth |
| `PROJECT_SUMMARY_FOR_HANDOFF.md` | Context for a fresh session |

---

## 6. Optional: the API

```bash
pip install fastapi uvicorn python-multipart pymongo
uvicorn api:app --reload --port 8000
```

Interactive docs at `http://localhost:8000/docs`.

`POST /extract` (upload + template), `GET /records?needs_review=true`
(review queue), `PUT /records/{id}` (apply corrections),
`GET /records/{id}/json` (download as `<student_name>.json`).

**No authentication.** These records contain minors' names, birth dates
and LRNs — do not expose beyond localhost without access control.

---

## 7. Known limitations

- **`grade_level` and `subjects[]` are always empty.** No template has a
  single grade-level field (each records multiple years), and per-subject
  grade extraction needs table cell detection, which is prototype only.
- **`lrn` exists only on the 2015 template.**
- **1983 and 2008 documents fail** — faded pencil and light photocopy.
  Crops are verified correct; both engines fail on them.
- **TrOCR hallucinates rather than degrading.** On uncertain input it
  returns fluent, unrelated English (`SYNTHETIC, STUDENT DELTA` came back as
  `Attendance 400 000 in.000 Illinois`). This is why the validation layer
  exists.
- **Isolated 2-digit grades become years** (`81` → `1981`). Survived every
  decoding configuration tested; fine-tuning is the fix.
- **New images align reliably only when framed like the reference photo.**
  Roughly 1 in 4 non-reference images from the existing batch aligned
  successfully. Consistent photography fixes most of this.
- **The 60% confidence threshold is a chosen parameter**, not a measured
  one. Five documents is too few to calibrate it.

---

## 8. Troubleshooting

| Symptom | Cause |
|---|---|
| `tesseract is not installed or it's not in your PATH` | Engine missing or not on PATH — see step 1 |
| `Couldn't instantiate the backend tokenizer` | transformers v5 — `pip install "transformers<5"` |
| `Permission denied: labels.csv` | Close it in Excel |
| Crops land in the wrong place | `--reference-dir` missing, or the regions file lacks `_raw_aspect` |
| `ALIGN FAILED (N inliers)` | That photo differs too much from the reference; calibrate it separately |
| Handwritten fields all empty | `--enable-hwr` not passed |
| Field is `null` with no obvious reason | Check `<image>_detail.json` for the raw output and flag reason |

Open `labels.csv` in a text editor, not Excel — Excel converts 12-digit
LRNs to scientific notation and corrupts them.
itemss