# DocuChain — Phase 1D: Historical Form 137 Structural References

**Date:** 2026-12-01
**Status:** **BLOCKED** — no clean reference exists. Remediation is done (§8–§12). No template was added to the production registry.
**Scope:** authorized local pixel analysis of `backend/CV/Images/sf10` (230 photos). No OCR of personal fields; no training; no new dependencies.
**Evidence tags:** [M] measured, [E] inferred, [U] unknown.
**Code and outputs:** `backend/CV/research/phase1d_structure.py`; all outputs are in git-ignored `research_runs/phase1d/`.

> **Privacy incident: read first (§5).** The consensus reconstruction still contained handwriting-like residue in fillable cells, and two renders of it were viewed during the session. These files must not be shared, committed or used as references.

---

## 1. Layout groups (Tasks 1–3)

| Question | Finding |
|---|---|
| Are the three assessment groups (149 / 47 / 28) distinct printings? | **No [M].** Pairs of photos from different groups register to each other as well as pairs from the same group (e.g. A–B median 92 inliers vs A–A 18, on 6 images per group). The table-line descriptor separated framing and orientation, not printings. |
| What does registration evidence show? | In a 30-image sample (10 per group, distinct capture sessions), the pairwise registration graph has **one dominant page type**: 18/30 at ≥150 inliers, spanning all three groups. A **second, smaller page type** forms its own component at ≥60 inliers [M]. |
| Orientation | 18 of 64 matching pairs needed a quarter turn [M]: many photos are sideways captures. |
| Dominant page type | A landscape form titled **"SECONDARY SCHOOL PERMANENT CUMULATIVE RECORD"**, "Republic of the Philippines, Department of Education, Culture and Sports, Bureau of …". Sections: II Family Data, III Secondary School Standard Test Record, IV Secondary School Progress (four year blocks: subjects, periodic ratings 1–6, final rating, units), V Activities and Honors, VI Appraisal of Student Behavior and Conduct, VII Attendance, VIII Withdrawal, IX Re-entry. Identified by viewing the reconstruction; sparse OCR of the reconstruction (not of any photo) confirmed "SECONDARY", "CUMULATIVE", "RECORD", "ACTIVITIES". |
| Revision label | The small top-left printed label is **not legible** in the reconstruction. "Revised March 1960" is **[U]**: still unconfirmed. |
| Second page type | **Not identified.** Only 5 distinct-session development members register to its seed, below the minimum of 6. Possibly the reverse side or a different printing [U]. |

## 2. Blank references (Tasks 4–5)

- **No authentic blank historical Form 137 exists in the project** [M]. The template stub `templates/examples/decs_137a_rev_1960.template.json` is still `requires_blank_form`.
- **Reconstruction attempted** from development sessions only:
  1. Images registered to a seed photo (`img_0098`, development session) with the existing ORB matching.
  2. The 15 aligned images come from 15 distinct capture sessions.
  3. Kept: pixels that are ink in ≥70% of them (with 1-pixel tolerance).
  4. Rendered as the per-pixel median grey of those pixels; everything else is paper white.
- **Development / test split:** whole capture sessions (gap ≤45 s, seed 2026) go to development (23 sessions, 133 images) or test (15 sessions, 97 images). A session never spans both. This is a *proxy* for record identity; the record-level manifest is still missing (dataset assessment §5).

## 3. Evaluation on test sessions only (97 images; unchanged thresholds)

**Production-equivalent settings:**
- Classifier: ORB 3000 features at 1000 px, best of 4 turns, accept at ≥150 inliers.
- Registration: ORB 8000 features at 1600 px, accept at ≥400 inliers + `homography_sanity`.

**"Structurally correct"** is the independent check: warped table-line recall ≥0.9 *and* ≥60% of reference grid anchors within 5 px of a detected intersection.

| Metric (median [p10–p90] over structurally correct registrations) | Text-bearing reconstruction | Lines-only reference (privacy-safe) |
|---|---|---|
| Structurally correct registrations | **69 / 97** | 6 / 97 |
| Pass classifier (≥150) | 35 (0 wrong) | 0 |
| Pass registration (≥400 + sane) | 61 (**2 structurally wrong**) | 0 |
| Good matches | 664 [452–888] | — |
| Inliers | 560 [361–768] | 84 [72–100] |
| Inlier ratio | 0.86 [0.80–0.88] | 0.08 |
| Spatial coverage (4×4 cells / hull of frame) | 0.75 [0.69–0.88] / 0.43 [0.38–0.45] | — |
| Reprojection error (px, 2000-px frame) | 1.21 [1.06–1.51] | 1.34 |
| Table-line recall / precision | 0.97 [0.94–0.99] / 0.81 [0.78–0.85] | — |
| Anchor alignment: median distance / share within 5 px | 1.12 px [1.0–1.8] / 0.79 [0.70–0.84] | — |

**Ambiguity and rejection [M]:**
- **Existing templates:** no test photo exceeds 14 inliers against any of the 5 existing templates. The 6 "ambiguous" flags all fall on non-matching photos with tiny inlier counts.
- **Non-matching test photos:** the 28 photos that are not structurally correct score at most 105 classifier inliers, median 11.5.
- **Rejection controls** (classifier inliers against the reconstruction, all must be <150):
  - existing template reference photos: 0–11;
  - 4 synthetic pages: 0;
  - blank page: 0.

**Interpretation:**
- A reference carrying printed text registers the dominant page type accurately, at about 1 px precision, with **no complete page outline needed**: it matches on internal printed structure.
- At the unchanged thresholds the **classifier is the bottleneck**: 35 of 69 correct pages pass. A threshold change was not made.
- Two registrations passed ≥400 while being structurally wrong. Inlier count alone is not a sufficient acceptance rule; table-line agreement and anchor checks should be added as acceptance evidence before production (the Phase 1A–1C §14 design).
- **Lines alone are not enough for ORB:** a reference of ruling lines only matched 6/97 and passed nothing. Distinctive features come from the printed labels, and that is where the reconstruction leaks handwriting (§5).

**Overlays:** 12 structure-only overlays (reference lines green, photo lines magenta, agreement white; no photo pixels) are in `research_runs/phase1d/overlays_p1/`. They are git-ignored and keyed by anonymous id.

## 4. Integration (Tasks 7–10): not done

Nothing was added to `TEMPLATE_REGISTRY`, `regions_*.json` or `templates/`. Existing templates and all Phase 0 / 1A–1C / OCR-path changes are untouched. Integration is blocked because the only reference that registers reliably is not student-free.

**Once a clean reference exists, integration is small, using the existing format:**
1. Add a registry entry with the reference image stored outside the repository, or as an approved reconstruction.
2. Write a regions file in that frame:
   - the Section IV year blocks as `"type": "table"` with `"cell_content": {"subject": "handwritten", "grade": "handwritten"}`;
   - header fields as `"content": "handwritten"`.

The per-cell geometry will be measured on the clean reference; no coordinates are recorded now.

## 5. Privacy incident and containment

- **What happened:**
  - The ≥70% consensus with 1-pixel tolerance did **not** exclude handwriting in small fillable cells. Grades sit in the same cells on every record, so their dilated strokes overlap often enough to pass.
  - The median render then makes that residue look like handwriting: digit-like marks in Section IV grade cells and faint marks in name and family-data fields.
  - Two renders (`ref_p1_view.png`, binary consensus; `ref_p1_upright_view.png`, median render) were **viewed in this session**, which sends the image to the model for display.
  - The residue is a composite across up to 15 records and mostly illegible at the viewed size. That individual fragments are unreadable cannot be guaranteed.
- **Affected local files** (git-ignored, never committed or uploaded) in `backend/CV/research_runs/phase1d/`:
  - `ref_p1.png`
  - `ref_p1_binary.png`
  - `ref_p1_view.png`
  - `ref_p1_upright_view.png`
- **Not affected:**
  - `ref_p1_linesonly.png` (long lines only);
  - the overlays (lines only);
  - the `eval_*.json` / `affinity_private.json` / `clusters_private.json` files (anonymous ids and numbers only).
- **Containment (updated by the remediation, §8):** the files are **quarantined**, not deleted. Deletion awaits the team's authorization and retention decision.
- **Lesson:** a pixel consensus over filled records is not a sufficient privacy guarantee for fillable areas. Any reconstruction must exclude fillable areas *by construction*, not by statistics.

## 6. Blocker and options for the team

| Option | Privacy | Expected registration | Effort |
|---|---|---|---|
| **A. Obtain an authentic blank form** of this printing (and the second page type), scanned or photographed flat | Clean | Best: printed labels intact | Institutional request |
| B. Staff-assisted reconstruction: authorized staff erase every fillable area (field lines, table cell interiors) on the consensus image, then a second person verifies it | Clean if verified | Likely close to the text-bearing result (§3), since printed labels sit outside cells [E] | ~1–2 h staff time |
| C. Automatic masking of fillable areas (cell interiors from the grid, fill-in lines) before rendering | Needs verification by staff anyway | Unknown [U] | Development; still needs B's verification |
| D. Lines-only reference | Clean by construction | **Fails** (6/97, 0 passing) [M] | — |

**Recommended:** A, with B as the fallback.

**After that:**
1. Add table-line agreement and anchor checks to acceptance (they would have rejected the 2 false ≥400 registrations).
2. Recalibrate the classifier threshold for this template on the development split only.
3. Re-evaluate on the same test sessions.

**Still required:** a record-level manifest, to replace the capture-session proxy.

## 7. Reproduce (local only)

```bash
cd backend/CV
../.venv-research/Scripts/python -m research.phase1d_structure survey
../.venv-research/Scripts/python -m research.phase1d_structure affinity --n 10 --seed 5
../.venv-research/Scripts/python -m research.phase1d_structure reconstruct --name p1 --seed-key img_0098
../.venv-research/Scripts/python -m research.phase1d_structure evaluate --name p1 --ref-turns 1 --overlays 12
../.venv-research/Scripts/python -m research.phase1d_structure structmatch --name p1 --ref-turns 1
```

`reconstruct` is now **disabled** (§9). `evaluate` and `structmatch` accept only a clean reference passed with `--reference` (§9). The commands above document how the exploratory results were produced; they cannot be re-run on the quarantined files.

---

# Remediation (2026-12-01)

## 8. Privacy containment and incident record

**Quarantine:**
- **Location:** `backend/CV/research_runs/phase1d/quarantine/`, git-ignored and local only.
- **Files:** the four listed files, plus `ref_p1_linesonly.png`, quarantined conservatively because it was derived from `ref_p1_binary.png`.
- **Manifest:** `QUARANTINE.md`, SHA-256 hashes (`sha256.txt`), original timestamps (`files.txt`).
- **Not modified:** original photographs; the files were moved, not altered.
- **Deletion:** after the team confirms authorization and retention.

**Incident record (for institutional review):**

| Item | Detail |
|---|---|
| Date | 2026-12-01, single Phase 1D working session |
| What was transmitted | Two downscaled renders of the consensus reconstruction: `ref_p1_view.png` (binary consensus, about 750×1000 px) and `ref_p1_upright_view.png` (median-grey render, 1400×1050 px) |
| How | Opened with the session's image viewer, which sends the image to the AI model provider for display to the model. No other upload, sync or commit. |
| Content | Printed form structure plus handwriting-like residue in fillable areas: Section IV grade cells, name and family-data fields. Each mark is a composite across up to 15 records from 15 capture sessions. Most residue is illegible at the transmitted size; that no fragment is legible cannot be guaranteed. |
| Not transmitted | Original photographs. Line-mask survey and alignment overlays were viewed, but they are structure-only. |
| Root cause | Statistical consensus was treated as a privacy safeguard. Grades and names occupy the same cells on every record, so their strokes pass a 70% overlap test. |
| Corrective actions | Quarantine (above); reconstruction disabled in code (§9); clean-reference requirements (§10); a standing rule that no image derived from student photographs is viewed unless it is structure-only (long-line masks / line overlays). |
| Open for the institution | Whether this needs reporting under the school's data-privacy procedures; retention or deletion of the quarantined files |

## 9. Unsafe reconstruction prevented (code)

`research/phase1d_structure.py`:
- **`reconstruct` refuses to run** unless `--privacy-config` names an approved JSON (`approved: true`, `approved_by_role`, `approval_date`, `method: "consensus_with_fillable_exclusion"`, `fillable_mask`, `acknowledges_threshold_is_not_a_safeguard`).
  - A threshold-only method is refused; a higher consensus threshold is **not** accepted as a safeguard.
  - With an approved config, every pixel inside the staff-made fillable mask is forced to paper white before writing.
  - Output goes to `pending_review/`, with no provenance sidecar until a second person verifies it.
- **`guarded_read_reference`** (used by `evaluate` and `structmatch`) refuses:
  - anything in the quarantine folder;
  - any file whose SHA-256 matches a quarantined artifact (so renamed copies are refused);
  - any reference without a `_provenance.json` declaring `kind` ∈ {`authentic_blank_form`, `manual_structural_specification`} and `contains_student_pixels: false`.
- **Measured results are preserved:** `eval_p1*.json`, `affinity_private.json`, `clusters_private.json`, `ref_p1_meta.json`.
- **Tests:** `backend/CV/test_phase1d_guards.py` (15 tests; synthetic files only, the real quarantine is never touched).
  - **Disabled path:** reconstruction is refused without a config, with an incomplete config, and with a threshold-only method.
  - **Reference guard:** a quarantined file, a renamed copy and a missing sidecar are each refused; a clean sidecar loads.
  - **Renderer:** fillable areas stay empty; a label placed inside a field is rejected.
  - **Policy:** inlier floors are never lowered.

## 10. Clean structural reference: approach, evidence, requirements

**Priority 1: an authentic blank form.** No authentic blank exists in the project (§2).

**Fallback: a manual structural specification**, rendered by `research/structural_spec.py`:
- **Source:** a template JSON in the existing schema, with a new optional `drawing` section (`lines`, `labels` with exact text and baseline position, `typeface`) added to `templates/template.schema.json`.
- **Rendering:** vector lines, table row and column lines, and rendered printed text only. **No photo pixel is read.**
- **Empty-field check:** after rendering, every field box and table body cell must be empty, or the reference is rejected.
- **Provenance:** a sidecar is written (`manual_structural_specification`, `contains_student_pixels: false`, spec SHA-256). Production use still requires template status `verified`.

**Feasibility [M, synthetic pages only, 8 pages, unchanged thresholds]** (`research_runs/phase1d/spec_feasibility_synthetic.txt`):

| Reference rendered from the exact synthetic spec | Pass registration ≥400 | Pass classifier ≥150 | Median classifier inliers |
|---|---|---|---|
| Same typeface as the printed form | 7/8 | 3/8 | 134 |
| Different typeface (Hershey duplex) | 0/8 | 0/8 | 90 |
| Lines only | 0/8 | 0/8 | 0 |

(In this OpenCV build, the duplex, complex and triplex typefaces render identically, so one distinct alternative typeface was tested.)

**Conclusion [M + E]:**
- A specification-rendered reference registers only when the printed text matches the real typeface closely, and lines alone never do.
- A manual specification of the historical form therefore needs the **exact printed wording, positions and a close typeface match**. That cannot be produced reliably without an authentic source. Writing the geometry from the contaminated render, or from memory, would be fabrication, so **no DECS specification was created**.

**What authorized staff must provide** (any one of the following):
1. **Preferred: an authentic blank form, or a clean scan of one,** for the dominant page type, and if possible the second page type.
   - Flat, 300 dpi or better, the whole sheet including margins.
   - Printing identity recorded: title, issuer, revision label as printed.
2. **Or a staff-prepared structural specification** from an authentic printed copy, measured in one stated unit (mm or px at stated dpi):
   - Every ruling line: endpoints and thickness.
   - Every printed label and heading: exact text, baseline position, size, typeface (name or a photo of an unfilled area).
   - Field boxes and table blocks: row and column lines, column semantics.
   - The printed revision label.
   - Checked by a second staff member against the authentic copy.
3. **Or a staff-assisted erasure** (option B, §6), done under the approved privacy config of §9.
   - Requires a staff-drawn fillable mask and second-person verification.
   - The erasure and its verification happen on institutional equipment, without the AI session viewing the image.

**Also needed:**
- **The record-level manifest** (which photos belong to the same student) for leakage-safe splits.
- **Confirmation of the second page type's identity**, e.g. the reverse side of the form.

## 11. Registration acceptance-policy experiment (prepared; isolated)

`research/acceptance_policy.py` is research-only and not imported by production. It reuses `match`, `best_turn`, `structure_metrics` and `homography_sanity`.

**Features:** inlier ratio, spatial coverage (cells / hull), reprojection error, table-line recall and precision, printed-anchor agreement, ambiguity (second-best template / best).

**Policies:**
- **P0 (today's rule):** ≥150 classifier and ≥400 registration inliers.
- **P1:** P0 plus structural checks.
- **P2:** structural evidence replaces the classifier count, while the ≥400 registration floor is kept.
- No policy lowers 150 or 400 (enforced by a unit test). The structural thresholds in P1/P2 are starting points for calibration, not tuned values.

**Labels must be independent of the features:**
- **Synthetic pages:** the true homography. A page counts as correct when the maximum error at field and table corners is ≤8 px, the Phase 1C crop tolerance (0.2% of width + 4 px), reused rather than chosen after the fact.
- **Real pages:** staff-annotated printed anchors, 6–10 per development image, marked locally. Not available yet.

**Synthetic demonstration [M, n = 8; not a calibration]** (`acceptance_synthetic_summary.txt`):
- **Accurate registrations:** with the same-typeface reference, only 2 of 8 registrations were accurate to ≤8 px. Matches clustered in one area (coverage 0.5–0.56) give 11–37 px corner errors despite 1.2–1.7 px fit residuals.
- **False accepts:** P0 falsely accepted 3 inaccurate registrations; P1 falsely accepted 1; P2 accepted 1 correct registration and 2 incorrect ones.
- **Structural-check label:** the check used in §3 agreed with the true label on only 6/8 pages; both disagreements were lenient.
- **Correction to §3:** the "69/97 structurally correct" figure **likely overstates crop-accurate registration**. It should be read as "plausibly the right page and orientation", not "crops within tolerance".

**Data discipline** (frozen in `research_runs/phase1d/final_test_frozen_private.json`; anonymous ids only; SHA-256 `4e3cb316…`):

| Set | Images | Use |
|---|---|---|
| Exploratory validation | 97 (15 test sessions of §2) | Already influenced design; no calibration claims |
| Calibration (development) | 124 development images | Fit policy thresholds and reference acceptance only |
| **Final test (frozen, untouched sessions)** | **9 images, 5 sessions** | Evaluate once, after the reference and policy are fixed |

The frozen final set is **too small** for a reliable estimate, and sessions are only a proxy for students. A credible final evaluation needs the **record-level manifest** and preferably **fresh captures** of records not yet photographed. Any image previously processed in Phase 1D is excluded from the final test.

**When a clean reference exists (Phase 1D continuation; not Phase 1E):**
1. Staff annotate anchors on the calibration images.
2. Compute features with the clean reference.
3. Choose P1/P2 thresholds for zero false accepts on calibration.
4. Report once on the frozen final set, including false accepts, false rejects and ambiguity.
5. Re-check the wrong-template rejection controls.

## 12. Status

**Blocked.** There is no authentic blank form or independently verified specification, so no reference was created and nothing was integrated. Phase 1E has not been started. Waiting for:
- the staff inputs in §10;
- the deletion and retention decision for the quarantined files;
- the institutional review of §8.
