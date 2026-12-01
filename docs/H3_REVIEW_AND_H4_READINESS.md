# H3 Review and H4 Readiness

**Date:** 2026-12-01
**Type:** review only. No code was changed, nothing was run beyond reading files, and nothing is committed. Evidence tags: [M] measured or read from a file, [I] inferred, [U] unknown.

## 0. Evidence used

| Source | Status |
|---|---|
| The team's three Form 137 reference images | **Not available.** They were not attached to this session or the previous one. I did not search the repository for them, because the image folders contain student photographs. Nothing below claims to be verified against them. |
| `backend/CV/Form137 Template/Form137-1page-Template.xlsx` (the school's "SECONDARY STUDENT'S PERMANENT RECORD" workbook) | Header **labels** read from `sharedStrings.xml` and their cell positions from `sheet1.xml`, using the Python standard library only. No values were changed. [M] |
| `backend/CV/templates/examples/decs_137a_rev_1960.template.json` | Placeholder: `status: requires_blank_form`, no columns defined [M] |
| `regions_2008.json`, `regions_2010.json` (production templates) | One table each, with only `subject_col` and `grade_col`; neither says which printed column the "grade" is [M] |
| `templates/template.schema.json` | Column semantics distinguish `period_rating`, `final_rating`, `units`, `credits`, `action_taken`, `remarks`, and repeatable `academic_blocks` with `header_fields` [M] |
| Code: `api/records/*`, `CV/table_extract.py`, `CV/form137_ocr.py`, `CV/export_form137.py`, `CV/geometry.py`, ReviewPage, `recordMapping.js` | Read [M] |

**Destination workbook layout [M]:**
- **Four year panels:** two side by side (columns B–M and P–AA), stacked twice (header rows 21–24 and 43–46).
- **Panel header:**
  - `B21` "Classified as: ___ Year";
  - `E22` "School:";
  - `C22` "Year" (the school year).
- **Panel table:**
  - `B23` **Curriculum Year** and `C23` **SUBJECT**;
  - `F23` **GRADING PERIOD**, with `F24` "1 2 3 4" across F–I;
  - `J23` **CS AVE.**, `K23` **Action Taken**, `L23` **Credits Earned**, `M23` **REMARKS**.
- **Panel footer:**
  - `B35` "Adviser:";
  - monthly attendance (JUN–MAR, "Days of School" and "Days of Present");
  - `B39` "Has advanced units in", `B40` "Lack units in";
  - `B41` "Classified as", `G41` "Total no. of years in school".
- **Capacity:** subject rows lie between row 24 and row 35, so about **10 per panel** [I].
- **Not in the workbook:** there is **no "Final Rating" and no "Units"** column.

## 1. Field definitions

| Field | Source and meaning | Record today | Verdict |
|---|---|---|---|
| **Curriculum Year** | Workbook: a **column on every subject row** (`B23`), separate from the panel's "Classified as: ___ Year" (`B21`) and "Year" (`C22`). Meaning [I]: the curriculum year a subject belongs to, which can differ per subject (e.g. a back subject from an earlier year). | Mapped to `block.grade_level` and shown per row as the block's value | **Incorrect assumption. Needs a fix (F1).** The workbook contradicts "Curriculum Year = block year level". It must be a row field. `block.grade_level` should mean "Classified as (year level)". |
| **School Year** | Workbook "Year" beside "School:" in each panel header | `block.school_year` | Correct; distinct from Curriculum Year |
| **CS AVE.** | Workbook column after the four grading periods. The expansion and the computation rule are **not stated in any repository source** [U]. | `row.cs_ave` | **Keep separate** from Final Rating. The workbook has no Final Rating column, but that does not make them the same. |
| **Final Rating** | Exists in older templates (the `regions_2010` single grade column) and the schema semantic `final_rating`; **absent** from the workbook | `row.final_rating`. The OCR "grade" of legacy templates is mapped here (H1), but which printed column that is remains [U]. | Keep separate. Mapping OCR "grade" to `final_rating` is an **unverified H1 assumption** (F2). |
| **Credits Earned** | Workbook `L23`; schema semantic `credits` | `row.credits_earned` | Correct, separate |
| **Units** | Schema semantic `units` (distinct from `credits`); absent from the workbook | `row.units` | Keep separate; H6 must report it rather than fold it into Credits |
| **Action Taken** | Workbook `K23`; schema `action_taken` | `row.action_taken` | Correct |
| **Remarks** | Workbook `M23`, a separate column from Action Taken | `row.remarks` | Correct, separate |
| **Grading-period ratings** | Workbook: 4 columns under GRADING PERIOD | `row.periods.<n>`, `period_count` ∈ {0, 2, 3, 4, 6} | Correct. The workbook has only 4, so H6 must report 6-period and 0-period blocks. |
| **Subject wording and order** | Rows as written, in order | Row order is append order; the OCR reading is kept as read; the gazetteer match is only a suggestion | Correct [M] |
| **Not modelled** | Workbook: Adviser, end-of-year "Classified as", "Has advanced units in", "Lack units in", "Total no. of years in school", monthly attendance, and header data (parent or guardian, intermediate course, etc.) | — | **Gap (F4).** These need a team decision on scope; the requirements mention adviser information. |

**Unresolved and needing the reference images or registrar confirmation:**
1. The meaning of CS AVE. and whether it ever relates to Final Rating.
2. Whether the **historical source papers** show Curriculum Year per row. The workbook is the destination, not the source.
3. Which printed column the legacy "grade" OCR reads.
4. Whether Units and Credits Earned both appear on historical forms.

## 2. Hierarchy check

| Requirement | Supported? | Evidence |
|---|---|---|
| Multiple academic-year blocks | Yes | No upper limit; `test_repeated_subject_across_years_and_varied_block_counts` (5 blocks) |
| Multiple summer / remedial sessions | Yes | Each is a block with `session_type`; no limit. Only one summer session is tested, but no code path restricts it. |
| Dynamic subjects, different counts per block | Yes | No fixed list; new records have zero rows; tests with 1 and 9 subjects |
| Repeated curriculum years | Yes for blocks | Rows: blocked by F1 |
| Repeated subjects across attempts | Yes | Separate rows and blocks; `academic_entries()` never merges (tested) |
| Incomplete histories | Yes | The minimum is 1 block; there is no four-year assumption in the model or UI |
| No predefined subjects or fixed four years | Yes | The gazetteer only suggests (OCR); the workbook's 4-panel layout is not encoded anywhere |
| **Different source documents and pages** | **Partly** | `block.source = {document_sha256, page}` exists, but a record is created from **one** extraction, and there is no API to add a second page or document to a record. A manually added block cannot be associated with a page. (H4, §5) |
| **One page with several year panels** | **No** | Extraction yields **one** subject table, so one block. The template schema has `academic_blocks` (per-panel tables), but `form137_ocr` does not use them; the production templates have one `subjects` region. A multi-panel page puts every panel's subjects into block 1 (F7). |

## 3. Frontend review (ReviewPage)

| # | Finding | Severity | Recommended fix (not implemented) |
|---|---|---|---|
| F1 | The Curriculum Year column shows `block.grade_level`; it should be its own editable per-row field | **High** | Add `row.curriculum_year`; relabel `block.grade_level` "Classified as (Year Level)"; make the Curriculum Year cell an ordinary editable and confirmable cell |
| F2 | The OCR "grade" reading lands in `final_rating`, inside "other columns on the source", which is **collapsed by default**. The only OCR grade evidence is hidden, and a registrar may type the grade again into CS AVE. | **High** | Auto-expand other columns when any cell there has a value or OCR evidence, and show "OCR reading in Final Rating". Longer term, map OCR columns by the template's column `semantic` instead of the fixed `grade → final_rating`. |
| F3 | "Not on this form" (`blankColumn`) skips cells with a reading, but **includes cells with OCR evidence and no reading** (e.g. `extraction_status: unreadable`). Ink found in a column means the column exists. | Medium | Reuse `isEmptyInSource()` as the filter: no machine evidence, or explicitly blank |
| F4 | Destination fields are not modelled: adviser, end-of-year "Classified as", advanced / lacking units, total years, attendance | Medium (scope) | Team decision; if approved, add block-level fields (same FieldValue pattern and upgrade) |
| F5 | Hidden "other" cells: the collapsed toggle shows "N to resolve", and jump links auto-expand. The approval check lists them. They cannot be lost, but they are easy to postpone. | Low | With F2, the default view is acceptable |
| F6 | The "other" session type uses `window.prompt` | Low | A small dialog with the existing Dialog component |
| F7 | Multi-panel pages are extracted into one block | Medium (OCR / template) | Consume template `academic_blocks` in `form137_ocr`. This depends on authentic template geometry; the DECS template is blocked on a blank form. |
| — | **"Not on this form" scope** | OK | `blankColumn(blockId, …)` filters `blockLeaves(blockId)` (paths under `academic_blocks.<id>.rows.`), so it applies to **one block only**, never the whole student record [M]. A block belongs to exactly one source, so it never spans documents. |
| — | The five primary columns are prominent | OK | Bold headers, shown first; the other columns sit behind a labelled toggle |

**Transfer workflow:** the left "Transcribing: …" panel, per-cell Confirm / Enter / blank, and block grouping support transcription. The main gap is the source image after a reload: the preview is held only in the browser session, so a reopened record shows no page. That is H4.

## 4. Backward compatibility

| Item | Assessment |
|---|---|
| Existing H1–H3 drafts | `model.upgrade()` adds the new leaves as unresolved when the record is served; nothing is written on read; the first save persists them with a `record_schema_upgraded` audit event. Approval is checked on the upgraded record. Tested [M]. |
| Approved and rejected records | Served as stored; never upgraded or written. `iter_leaves` / `get_leaf` tolerate missing leaves. Tested [M]. |
| Audit history | Append-only and unchanged; older events keep their paths. Removed-row snapshots of older rows simply lack the new fields. |
| Stable ids | Unchanged; no path was renamed (`grade_level` kept) |
| Save and conflicts | Unchanged. Concurrent first saves of an older draft both upgrade, and the version check lets only one through. The other gets the 409 resolution flow, and the upgrade event is not duplicated, because the stored record is upgraded after the first save. |
| **Concern C1** | **F1 changes meaning**, not structure. If F1 is implemented, `block.grade_level` returns to "year level", and any value a registrar typed into it under the "Curriculum Year" label would carry the wrong meaning. Risk is low: the records API is uncommitted and undeployed, so no production records exist [M: git status]. Fix F1 before any deployment. |
| **Concern C2** | `academic_entries()` returns `None` for leaves an approved older record never had. H6 must report these as "not captured", never as blank. |
| **Concern C3** | The OCR change (wording kept; 2-character subjects kept) alters future extractions only. Stored `machine_extraction` payloads are untouched. |

## 5. H4 plan: source comparison (existing pipeline, no new OCR)

**Key facts [M]:**
1. `process_image` already computes `H_original_to_frame` and rectifies every crop with `geometry.rectify_region`, whose `meta.box_frame` is the field box in **template-frame** pixels.
2. The backend preview (`_frame_preview`, at most 720 px wide) is the page **warped into the frame**, so a frame box can be highlighted on it **without any new transform**.
3. `export_form137._field_metadata` drops the crop meta, and `details` (preview and geometry) is excluded from the signed payload (`receipt.EXCLUDED_KEYS`). So today **no coordinates and no page image reach the record**.
4. Table cells are cut from the table crop, after a deskew rotation, inside `table_extract`. Their positions are not returned.

### 5.1 Coordinates (backend CV)

| File | Function | Change |
|---|---|---|
| `CV/form137_ocr.py` | `process_image` (field loop; `_crop` at ~l.1780) | Per field, set `source_region = {coord_space: "frame_normalized", x, y, w, h, page, registered}` from `crop_meta["box_frame"] / frame_size`. Optionally add `quad_original_normalized` via `geometry.apply(inv(H), box_quad(box))` for display on the unwarped image. Never present a region as verified when `registered` is false. |
| `CV/table_extract.py` | `extract_subjects`, `extract_subjects_open_grid`, `_row` | Return each cell's box in **table-crop pixels** (grid `rows`/`cols`; open-grid `row_y1/row_y2`, `subj_x*/grade_x*`) plus the deskew `angle`, as `evidence[<cell>].box_crop` |
| `CV/form137_ocr.py` | table branch (`_extract_table_field`, ~l.2095) | Convert `box_crop` to a frame box: undo the deskew rotation about the crop centre, then scale by `box_frame`/crop size; normalize. Attach as `evidence[cell].source_region`. |
| `CV/export_form137.py` | `_field_metadata`; subjects metadata | Pass `source_region` into `field_metadata` (signed payload). Leave `details` excluded. |
| `CV/geometry.py` | new helper | `frame_box_to_normalized(box, frame_size)` and `crop_box_to_frame(box_crop, angle, crop_size, box_frame)`, with unit tests on synthetic H and rotations |

### 5.2 Page image storage and access

| File | Change |
|---|---|
| `api/cv/service.py` | After extraction, store the **frame preview** (a larger one, e.g. 1600 px, via `_frame_preview(max_width=…)`) and optionally a downscaled original, keyed by `(source_sha256, issued_to)`, as a *pending source* |
| **new** `api/records/sources.py` | Storage repository. Recommendation: **MongoDB GridFS** (`gridfs` ships with pymongo, so no new dependency; Render's disk is ephemeral). Functions: `put_pending`, `bind_to_record`, `get_page`, `delete_record_sources`. **Team decisions needed:** retention period, resolution, whether originals are kept. |
| `api/records/service.py` | `create_draft`: bind the pending page whose `source_sha256` equals the **signed** receipt's. The client never uploads the image to the record. Record `record.sources = [{page, document_sha256, template, registered, image_id}]`; older records without `sources` fall back to `doc.source`. |
| `api/records/routes.py` | `GET /api/form137/records/<id>/pages/<n>`: same `_load` access check as the record, `Cache-Control: private, no-store`, never logged |

### 5.3 Multiple pages and documents

| File | Change |
|---|---|
| `api/records/routes.py`, `service.py` | `POST /api/form137/records/<id>/pages {extraction}`: verify the receipt (same user, unexpired), append its blocks with `block.source = {document_sha256, page: n}`, bind the page image, audit `page_added` (version-checked) |
| `api/records/model.py` | `record_from_extraction` returns blocks reusable for appending. `add_block` accepts an optional `source_page` (must exist in `record.sources`) so a manually added block can be tied to the page it was transcribed from. `upgrade()` stays draft-only. |

### 5.4 Frontend

| File | Change |
|---|---|
| `hooks/useRecords.js` | `getPage(id, n)` (blob through `api.client`, so authorization applies); `addPage(id, version, extraction)` |
| `lib/recordMapping.js` | `evidenceOf`: accept `frame_normalized` (and `quad_original_normalized`); return `page`; report "location unverified (page not registered)" when `registered` is false; keep the "not available" state for manual entries |
| `pages/ReviewPage.jsx` | Preview source: the record's stored page (from `getPage`) instead of `location.state.file`. Add a page selector and switch to the selected entry's page (`block.source.page`). Draw a rectangle for frame regions on the frame preview, or a polygon for the original quad. Keep the existing "Transcribing" panel; it already says when a location is missing. Add "Add page" for multi-page records. |

### 5.5 Tests (synthetic only)

- **Geometry:** round trips with a known H and with deskew angles (±3°).
- **Table cells:** a synthetic grid with known cell boxes, mapped to frame coordinates within 2 px.
- **Records:** binding refuses a mismatched sha or another user's pending image; a page endpoint request for another user's record returns 404; multi-page append with version conflict; older records without `sources`.
- **Mapping:** `evidenceOf` for each coordinate space and for unregistered pages.

**Out of scope for H4 and still blocked:**
- DECS template geometry, which needs an authentic blank form, so DECS pages will keep showing "location not available";
- multi-panel extraction (F7);
- quarantined files (never used).

## 6. Recommended order before H4

1. Approve and fix **F1** (row `curriculum_year`), **F2** (auto-expand; OCR reading visible) and **F3** (`isEmptyInSource` in `blankColumn`). These are small and stay inside H3 files.
2. Team decisions:
   - the scope for F4;
   - the meaning of CS AVE.;
   - which printed column the legacy "grade" OCR reads;
   - image retention and storage for H4.
3. Supply the three reference images, or confirm the definitions in §1 directly.
4. Then H4 per §5.
