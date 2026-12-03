# Form 137 CV/OCR — Results & Methodology

> **Privacy notice (2026-12-02).** Student names, LRNs, dates, schools and school years in this document were replaced with SYNTHETIC placeholders, and OCR outputs of names with `REDACTED`. The measured figures are unchanged, but they were measured on real records that are being destroyed and cannot be reproduced from this repository. See docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md.


> **Phase 0 notice (2026-12-01).** These results were measured on the five reference photographs that the region files were calibrated on (no held-out images), so they are development observations, not accuracy estimates. Some behaviour described here has since changed (validator corrections are now suggestions requiring review). Details: `docs/PHASE_0_IMPLEMENTATION_REPORT.md`, section 8.

Consolidated record of what was built, what was measured, and what was
rejected. Written for a thesis writeup, so negative results are reported
alongside positive ones.

---

## 1. System

Python pipeline extracting fields from photographed Philippine DepEd
Form 137 records into structured JSON.

```
HEIC image
  -> orientation normalization (EXIF-independent)
  -> alignment to a per-template reference photo (ORB + RANSAC homography)
  -> ROI extraction from per-template fractional coordinates
  -> engine routing by FIELD, not by template
        printed     -> Tesseract
        handwritten -> TrOCR (microsoft/trocr-base-handwritten)
  -> output cleanup
  -> field-specific validation
  -> JSON, with unreliable fields nulled and flagged
```

**Dataset: 5 unique documents, each a different form template**
(1983, 2007, 2008, 2010, 2015). One sample per template, no within-template
variety. This constraint shapes every conclusion below.

---

## 2. Extraction results (5 documents)

Ground truth established by reading each document by eye.

| Doc | Template | Field | Output | Truth | Verdict |
|---|---|---|---|---|---|
| 0958 | 2015 | general_average | `82` | `82` | exact |
| 0958 | 2015 | school_year | `2000-2001` | `2000-2001` | exact |
| 0958 | 2015 | lrn | `000000000007` | `000000000001` | 11/12 digits |
| 0958 | 2015 | student_name | `REDACTED, REDACTED` | `SYNTHETIC, STUDENT ALPHA` | close |
| 0961 | 2007 | school_year | `2001-2002` | `2001-2002` | exact |
| 0961 | 2007 | student_name | `REDACTED REDACTED REDACTED` | `SYNTHETIC, STUDENT BRAVO` | close |
| 0961 | 2007 | general_average | flagged | `83.20` | fail |
| 0965 | 2010 | general_average | `78.20` | `78.20` | exact |
| 0965 | 2010 | school_year | `2002-2003` | `2002-2003` | exact |
| 0965 | 2010 | school | flagged (50.6% conf) | `SYNTHETIC NATIONAL HIGH SCHOOL` | close |
| 0965 | 2010 | student_name | flagged | `SYNTHETIC, STUDENT CHARLIE` | fail |
| 0971 | 1983 | general_average | `81` | `81` | exact (after correction) |
| 0971 | 1983 | school_year | flagged | `2003-04` | fail |
| 0971 | 1983 | student_name | flagged | `SYNTHETIC, STUDENT DELTA` | fail |
| 0981 | 2008 | student_name | flagged | `SYNTHETIC, STUDENT ECHO` | fail |
| 0981 | 2008 | school_year | flagged | unverified | fail |

**6 exact, 3 close, 7 flagged for review, 0 fabricated values published.**

Report per-field, not blended: field availability differs by template
(`lrn` exists on one of five), so an averaged figure is misleading in
either direction. An absent field is not an OCR failure.

### By document quality

| Document | Condition | Outcome |
|---|---|---|
| 2015 | clean, recent | 4/4 fields, none flagged |
| 2010 | clean photocopy | 2 exact, 2 flagged |
| 2007 | good original | 2 usable, 1 failed |
| 1983 | faded pencil, yellowed | 1 exact, 2 failed |
| 2008 | light photocopy | 0 usable |

Recognition quality tracks document condition almost exactly. This is the
headline finding: the pipeline's ceiling is set by the source material,
not by the software.

---

## 3. What was measured and rejected

Two plausible improvements were implemented, measured, and **not adopted**.
Both are reported because ruling them out is what justifies the more
expensive path (fine-tuning) rather than assuming it.

### 3.1 Constrained decoding (rejected)

Hypothesis: TrOCR's language prior converts isolated grades into words or
years (`83.20` -> `talks`, `81` -> `1981`). Restricting the decoder to
digit tokens should prevent this.

| Doc | Truth | Baseline | Beam 3/5 | Constrained | Constrained+Beam |
|---|---|---|---|---|---|
| 0958 | `82` | exact | exact | exact | exact |
| 0961 | `83.20` | `talks` | `talks .` | `1830` | `78325` |
| 0971 | `81` | `1981` | `1981` | `1981` | `1981` |

Findings:
- Beam search changed nothing anywhere. The decoder is not exploring
  alternatives; it is confident in a wrong answer.
- Constraining to digits converted obvious garbage into *plausible*
  garbage (`talks` -> `1830`). Both are caught by validation, but the
  latter is far likelier to survive human review. A mild argument against
  adoption.
- `1981` was unchanged under every configuration including digit-only.
  The year-completion is not a decoding artifact; it is in the model's
  learned representation. Only fine-tuning or a different model addresses
  it.

Kept in the code, disabled by default.

### 3.2 Multi-candidate preprocessing (rejected)

Hypothesis: one fixed preprocessing pipeline cannot suit both a clean 2015
scan and a faded 1983 original. Generating several enhanced versions and
letting validation pick a winner should recover values.

| Crop | Baseline | Multi-candidate | Assessment |
|---|---|---|---|
| 1983 school_year | fails | all 7 candidates fail | no benefit |
| 2010 school | `...HIGH sci` 50.6%, flagged | `...HIGH SCHan` 64%, **accepted** | harmful |
| 2010 general_average | `78.20` 86% exact | `78.20` 83% exact | no change |

The middle row decided it. Multi-candidate pushed a *wrong* value above
the review threshold - a field that had been correctly flagged became
silently accepted.

The mechanism is visible in the third row's candidates: `clahe` produced
`76.26` and `sharpened` produced `76.20`, both passing validation as
plausible grades. Only confidence separated them from the correct `78.20`.
Running seven candidates gives seven chances for a wrong-but-valid value
to win - selection pressure toward confident errors, exactly what the
validation layer exists to prevent.

Kept as a standalone diagnostic tool (`multi_candidate.py`), not wired
into the pipeline.

---

## 4. What worked: validation over raw OCR

The single largest improvement was architectural, not model-related.

Before: `image -> OCR -> cleanup -> JSON`
After: `image -> OCR -> field-specific validation -> accept / flag -> JSON`

Motivation: TrOCR does not degrade gracefully. When uncertain it emits
fluent, well-formed English unrelated to the image. Observed on crops
verified correct by eye:

| True value | Model output |
|---|---|
| `SYNTHETIC, STUDENT DELTA` | `Attendance 400 000 in.000 Illinois` |
| `SYNTHETIC, STUDENT ECHO` | `Luxembourg_non-environment` |
| `83.20` | `talks`, `titles .`, `" Treasury` |
| `81` | `propaq`, `condolescuous`, `1981` |

A pipeline that trusts raw output publishes those as student data.

Validators enforce three rules:
1. **Never fabricate.** An 11-digit LRN is flagged, never padded.
2. **Normalize only when unambiguous.** `1981` -> `81` is allowed (a
   4-digit value is impossible for a grade and the tail is valid);
   `1983-30` is rejected because which digits form the grade is unclear.
3. **Prefer null over garbage.** An admitted gap beats a fabrication,
   especially for historical records.

Confidence is a second, independent signal: Tesseract results below 60%
are flagged regardless of format validity, after a value reading
`——— AGUA Year` (true: `LAGUNA`) passed every format check at 30.5%
confidence. TrOCR reports no confidence, so this affects Tesseract fields
only - no score was invented for the other path.

**Result: fabricated values published went from 5 to 0**, with no false
rejection of the four correct values on the cleanest document.

---

## 5. Table extraction (prototype)

Grade tables are ruled, so structure is derived from the ruling lines:
directional morphology isolates horizontal and vertical rules, skew is
estimated from them and corrected, then row/column boundaries give cells.

Tested on the 2010 template (printed subjects and grades, so Tesseract
throughout):

- Skew detected and corrected: **-1.82°**
- Grid: 11 rows x 8 columns, column indices identified
- Correct pairings: `Araling Panlipunan -> 75`, `T.L.E. -> 76`, both
  matching ground truth
- Subject-name cell OCR unreliable (`lea sss Dantounan` for
  `*Araling Panlipunan`)

Deskewing proved essential rather than cosmetic: at -1.82° over the table
width, rows shift by roughly half their height, so uncorrected slicing
pairs each subject with the previous row's grade - output that looks
structurally valid and is wrong.

Not wired into the pipeline: `subjects[]` should stay empty rather than
populate with unreliable subject names.

---

## 6. Schema coverage

| Field | Status |
|---|---|
| `general_average` | works on 4/5 templates |
| `school_year` | works on 3/5 |
| `student_name` | works on 2/5, close not exact |
| `lrn` | exists only on the 2015 template |
| `school` | regions calibrated for 2015, 2010, 2007 |
| `grade_level` | **no template has this field** - forms record multiple years (First/Second/Third/Fourth), so no single value exists. Left null deliberately. |
| `subjects[]` | prototype only, see section 5 |

---

## 7. Bugs found — each produced plausible wrong output

Listed because several were initially mistaken for model failure, and the
pattern is itself a methodological finding: in a multi-stage CV pipeline,
most apparent recognition failures were upstream defects.

1. **RANSAC nondeterminism.** `findHomography` samples randomly, so
   identical inputs gave different crops between runs - the same field
   read `1981` on one run and `propaq` on the next. Fixed with a seed.
   Several earlier crop-tuning comparisons were measuring this noise.
2. **Reference warped against itself**, injecting random perturbation
   where there should be none.
3. **Cross-machine EXIF orientation.** HEIC carries a rotation tag; some
   `pillow-heif` versions apply it on load, some do not. The same file
   loaded portrait on one machine and landscape on another, invalidating
   every fractional coordinate.
4. **Pipeline / label_tool divergence.** One applied alignment, the other
   did not; the same field read `82` and `2` depending on the path.
5. **Over-padding wide crops.** An 86x1200 name crop was padded to
   446x1420, making the text a sliver that TrOCR's 384x384 resize
   destroyed.
6. **Wrong engine for printed values.** 2010's `general_average` is
   printed and was routed to TrOCR (a handwriting model), which read `38`.
   Tesseract reads `78.20` exactly. Engine choice must follow the field,
   not the template.
7. **Cleanup ate real names.** A label-stripping rule removed the prefix
   `me`, turning `MENDOZA, LIAM` into `NDOZA, LIAM`.
8. **Table line detection threshold too strict**, so skew silently
   reported `0.00` on a visibly rotated table.

---

## 8. Methodological notes

- **Verify the crop before blaming the model.** Multiple apparent model
  failures were blank or misplaced crops. `--save-processed` writes
  exactly what the model receives.
- **Crop tuning reached diminishing returns.** Five rounds on the same
  two fields produced oscillating, not improving, results.
- **Do not open `labels.csv` in Excel** - it converts 12-digit LRNs to
  scientific notation, corrupting ground truth.
- **The 60% confidence threshold is a chosen parameter, not a derived
  one.** With five documents there is insufficient data to calibrate it.
  It should be reported as a tunable rather than a result.

---

## 9. Conclusions

1. **Locating data works; reading degraded handwriting is the limit.**
   Every crop in the final run was verified correct by eye. Remaining
   failures are recognition, not localization.
2. **Validation is worth more than model tuning at this scale.** The
   architectural change eliminated all fabricated output; two model-level
   interventions produced no improvement.
3. **Engine routing must follow the field.** Printed and handwritten
   values coexist within a single template.
4. **Five documents, each a different template, is too few to fine-tune.**
   That is the stated reason for deferring it, not an assumption.

### Next steps, gated on more data

- Collect more documents, **photographed consistently** - right-side-up,
  uniform framing, plain background. This removes most alignment failures
  at zero cost.
- At roughly 50+ documents per template family, fine-tune TrOCR. The
  year-completion bias (`81` -> `1981`) is the specific behaviour it
  should correct.
- Revisit table extraction once cell-level recognition improves.
