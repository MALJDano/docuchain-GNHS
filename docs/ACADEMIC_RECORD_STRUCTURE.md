# Academic Record Structure and Transcription Workspace

**Date:** 2026-12-01
**Applies to:** H1–H3 records (`backend/api/records/`), ReviewPage, and planning for H4 and H6.
**Status:** implemented and tested with synthetic data. **There was no live-MongoDB run and no browser smoke test.** Nothing is committed.

> **The reference images were not received.** The three reference images mentioned in the request were not attached to the session, so this work follows the written requirements only. No repository folders were searched for them, because they may contain student photos. The items marked **[confirm]** below are assumptions the team should check against the images.

## 1. Domain model

> **Corrected 2026-12-01 (pre-H4):** Curriculum Year is now `row.curriculum_year`; `block.grade_level` = "Classified as"; OCR grade readings with an unknown column are unassigned `row.ocr_readings`; `confirm_blank.reason` has four states; documents, pages and placements were added. See `docs/PRE_H4_CORRECTIONS_REPORT.md`. The table below is superseded where it differs.
>
> **Review 2026-12-01:** the destination workbook shows **Curriculum Year as a per-row column**, separate from "Classified as: ___ Year". The `Curriculum Year = block.grade_level` assumption below is therefore **contradicted** (finding F1). See `docs/H3_REVIEW_AND_H4_READINESS.md` §1.

| Concept | Representation | Notes |
|---|---|---|
| Academic block | `record.academic_blocks[]`, stable `block_id` | One **academic year or one session**, in the order on the paper |
| Session type | `block.session_type`: `regular` \| `summer` \| `remedial` \| `other: <documented type>` | **New.** Validated by the server; set by a person (never by OCR) |
| School | `block.school` | Per block (a summer school can differ) |
| School year / session date | `block.school_year` | Free text as written, e.g. "1990-1991" or "Summer 1991" |
| **Curriculum Year** | `block.grade_level` (path kept, displayed as "Curriculum Year") | **[confirm]** Assumed to be the year level the subjects belong to (e.g. "Second Year"). If the paper carries a separate curriculum-year value, add a separate field. |
| Grading periods | `block.period_count` ∈ {**0**, 2, 3, 4, 6} | **0 is new**, for sources with no period columns (common for summer sessions) |
| Subject entry | `block.rows[]`, stable `row_id` | One per subject written, in source order. No fixed list or count. |
| **Subject** | `row.subject` | The original wording as written |
| **CS AVE.** | `row.cs_ave` | **New.** **[confirm]** Kept separate from `final_rating`; if the team confirms they are the same column, one can be documented "not on this form". |
| **Action Taken** | `row.action_taken` | **New.** Separate from `remarks`, which the requirements list as other information. |
| **Credits Earned** | `row.credits_earned` | **New.** Separate from `units`; the template schema also distinguishes `credits` from `units`. |
| Other source columns | `row.periods.<n>`, `row.final_rating`, `row.units`, `row.remarks` | Kept, never discarded |
| Source association | `block.source = {document_sha256, page}` or `null` (added by a person) | **New.** `page` is `null` until multi-page documents exist (H4). Per-cell machine evidence (`machine.*`) is unchanged. |

**Rules enforced or kept:**
- **Retakes stay separate.** A summer or remedial retake is a separate block. The failing regular entry is never overwritten, merged or de-duplicated; tested with a failed Mathematics II followed by a summer Mathematics II.
- **Nothing is calculated.** CS AVE., Action Taken and Credits Earned are captured as written or entered by a person.
- **No predefined subjects.** New records start with no rows, and the five required fields are separate leaves, so every one needs a value, a confirmation, or a "blank / unavailable" note before approval (unchanged H1 policy).

## 2. Original subject wording (OCR change)

The table extractor used to **replace** a near-miss reading with a gazetteer subject (for example "MATHEMETICS" became "MATHEMATICS"), and dropped rows whose subject had fewer than 3 characters (for example "PE"). Both conflicted with the requirements.

- **Now (`table_extract.py`):**
  - the row keeps the subject **as read**, with only bullet and rule noise stripped;
  - a gazetteer match is only `subject_suggestion` and flags the row for review;
  - subjects of 2+ characters with a letter are kept.
- **Record:** `machine.provisional_value` holds the reading and `machine.suggested_value` the list match. The UI shows "similar listed subject: … (not applied)".
- **Confirm:** the explicit Confirm action adopts the **reading**, never the suggestion.
- **Unchanged:** `clean_subject_name` itself and its tests; the routing, OCR engines and thresholds.
- **Effect on accuracy:** benchmarks were not re-run, as instructed, so the effect on published subject values is **[U]**. Rows were already published only after review.

## 3. Backward compatibility

- **Drafts created before this change:** missing leaves (`session_type`, `cs_ave`, `action_taken`, `credits_earned`, `block.source`) are added as **unresolved** when the record is served. Reading never writes; the first save persists them with a `record_schema_upgraded` audit event that lists the added paths.
- **Approving an older draft:** approval checks the upgraded record, so an older draft can't be approved without the new fields.
- **Approved and rejected records:** never modified. They are served as stored, and the UI shows "n/a" for absent cells.
- **Paths:** all existing paths, ids and actions are unchanged. `academic_blocks` remains the only representation of academic data.

## 4. Source-to-record workspace (ReviewPage)

The page keeps its existing left/right layout and components.

**Left: the source paper.**
- Zoom plus **drag-to-pan**.
- A **"Transcribing: …" panel** for the selected field or cell, showing the OCR reading and confidence ("not accepted until you confirm it"), or "No machine reading: transcribe from the paper".
- The source location, in one of three states:
  - **highlighted**, when the field has image-space coordinates;
  - **"recorded but not mappable yet (H4)"**;
  - **"not available — locate it on the paper manually"**.
- When the image is not in the session, the existing message says so.

**Right: "Academic Record Transcription".**
- **Blocks:** one per year or session, with a session badge (summer and remedial blocks are tinted) and "from the uploaded document" or "added manually".
- **Block fields:** Curriculum Year, School Year / Session Date, School, a Session Type selector (saved immediately and audited) and General Average.
- **Table columns:** **Curriculum Year | Subject | CS AVE. | Action Taken | Credits Earned**. Curriculum Year is shown in each row from the block's value.
- **Other source columns:** "Show other columns on the source" reveals the ratings, final rating, units and remarks, with a count of unresolved items. Jump-to links open it automatically.
- **Per-column "not on this form":** documents unresolved, empty cells of one column as unavailable, with a note. Cells with a value or reading are untouched.
- **Adding blocks:** "Add academic year", "Add summer session" and "Add remedial session", with 0/2/3/4/6 grading periods.
- **Adding rows:** "Add subject entry".

**Kept from H1–H3:** saving, the audit, per-cell confirm / enter / blank, unreadable ≠ blank in bulk actions, explicit conflict resolution, server approval, permission-gated Approve / Reject, read-only approved records, and development API safety.

## 5. Tests [M]

| Suite | Result |
|---|---|
| `backend/test_h3_academic_structure.py` (new) | **15 passed** |
| Full backend regression (19 files) | **218 passed, 5 skipped (MongoDB), exit 0** → `backend/CV/research_runs/verification/regression_structure.txt` |
| Frontend `node --test` (mapping 14 + API URL 4) | **18 passed** → `verification/frontend_tests_structure.txt` |
| `vite build` | exit 0 → `verification/frontend_build_structure.txt` |
| ESLint | Only the 2 findings already present in HEAD → `verification/frontend_lint_structure.txt` |
| Production `import app` | ok → `verification/prod_startup_structure.txt` |
| Live MongoDB / browser | **Not run.** No isolated database or browser here (unchanged since H3). |

**Coverage of the requested cases:**

| Requested case | Test |
|---|---|
| One subject; many subjects; unseen names in source order; no predefined subjects | `TestDynamicSubjectEntries` |
| Repeated subject across years; 5 blocks with 4/2/0/6 periods | `test_repeated_subject_across_years_and_varied_block_counts` |
| Regular year followed by summer; failed subject then summer pass, both kept | `test_failed_regular_then_summer_retake_both_kept` |
| Session-type vocabulary | `test_session_type_vocabulary` |
| Unreadable subject or grade entered manually; other cells unaffected; reading kept, suggestion not applied | `TestOcrEvidence` |
| Persistence after reload | GET after every change in these tests |
| Audit (block added with session, actor) and schema-upgrade audit | `test_audit_records_session_block_and_entries`, `TestBackwardCompatibility` |
| Older drafts and approved records | `TestBackwardCompatibility` |
| OCR wording | `TestSubjectReadingOcr` (synthetic crops and stubbed recognizer only) |
| Frontend | session labels; separate regular / summer values; evidence states; alternative hint; old approved record renders |

## 6. Limitations

- **Unconfirmed assumptions:** the **[confirm]** items in §1 (Curriculum Year = `grade_level`; CS AVE. ≠ final rating; Credits Earned ≠ units), because the reference images were not available.
- **Approval effort:** every row has the four required fields plus the other columns. Columns absent from a given form must be documented with "not on this form", once per column per block.
- **No highlight yet:** no extraction produces image-space coordinates, so the highlight never appears until H4.
- **"Other" session type:** described with a browser prompt.
- **Row order:** rows cannot be reordered; they are added at the end.
- **Single page:** one uploaded image per record; `block.source.page` is reserved.
- **Not verified live:** no live MongoDB or browser verification.

## 7. H4 dependencies (source comparison)

- **Highlight contract:** produce `machine.source_region = {coord_space: "image_normalized", x, y, w, h, page}` per field and table cell by mapping template-frame crop geometry through the registration transform. The UI already consumes this.
- **Page images:** store them server-side with the record (access-controlled; never sent externally), indexed by `block.source.page` for multi-page Form 137s. **The two-page layout must come from an authentic form, not be invented.**
- **Manual entries:** show "no source location" for rows and blocks added by hand.

## 8. H6 dependencies (Excel)

- **Data source:** `model.academic_entries(record)` gives one entry per subject row, in source order, with `curriculum_year`, `subject`, `cs_ave`, `action_taken` and `credits_earned` kept separate, plus `session_type`, `school`, `school_year`, `block_id` and `row_id`. Nothing is merged or computed.
- **No cell coordinates are defined.** Mapping waits for the actual destination workbook and a confirmed template version. `backend/CV/Form137 Template/Form137-1page-Template.xlsx` exists but was not opened or treated as confirmed.
- **Variable counts:** the writer must not assume the number of blocks, rows or periods, and must report entries that do not fit the destination layout instead of dropping them.
