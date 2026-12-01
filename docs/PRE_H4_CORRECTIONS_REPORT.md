# Pre-H4 Corrections and Data Model Validation

**Date:** 2026-12-01
**Status:** implemented and tested with synthetic data. **There was no live-MongoDB run and no browser test.** Nothing is committed. H4 has not started.
**Inputs:** `H3_REVIEW_AND_H4_READINESS.md` (F1–F3, F7), `ACADEMIC_RECORD_STRUCTURE.md`, and the destination workbook's labels. The team's reference images have **still not been received**.

## 1. What changed

### F1: Curriculum Year

- **New per-row field:** `row.curriculum_year` is a FieldValue on **every subject entry**. It is independently editable, confirmable and blank-documentable, and one block may hold several curriculum years (e.g. a back subject).
- **Relabelled:** `block.grade_level` is now presented as **"Classified as (Year Level)"**. The path is unchanged, for stored data.
- **Never derived:** Curriculum Year is never filled from Classified as or School Year. Older drafts receive it as **unresolved** (tested).
- **Export data:** `academic_entries()` now gives `curriculum_year` from the row and `classified_as` from the block, plus a `states` map: `blank` / `unreadable` / `not_on_form` / `source_unavailable` / `not_captured` / origin.

### F2: OCR visibility and no silent mapping

- **Column identity:** the table extractor now reports which **grid columns** it read (`fields.subjects.columns`): subject `index`, grade `index`, and a `semantic` **only if the template declares it** (`grade_semantic`). The export passes this into the signed `field_metadata.subjects.columns`.
- **Unknown column (every current template):** the grade reading is **not** put into `final_rating`, nor into CS AVE. It is stored as an immutable **row-level OCR reading** (`row.ocr_readings[]`) with:
  - `value`, `confidence`, `method`, `validation_status` and `raw`;
  - `source_column {extracted_as, index, label, semantic: null, row_index}`;
  - `source_region` when available.

  Readings with ink but no value are kept too, as "writing detected, not readable".
- **Declared column:** if a template declares the semantic (e.g. `final_rating`), the reading becomes that field's machine evidence only. It is never copied to another field.
- **Placing a reading:** new action **`assign_reading {path, reading_id}`**. A person places a reading into a cell **of the same entry**. The cell becomes `automatic` and is verified by that person; its `machine` holds the reading plus `assigned_from_reading`. **The reading itself never changes**, and later corrections keep the machine value beside the registrar's value (tested). The action is refused for another entry's reading, an empty reading, or a non-cell path.
- **UI:** under each entry, **"OCR reading (not yet placed)"** shows the value, the confidence (or "unknown"), "needs review", and the **source column**. When the template does not identify the column, it says "printed column not identified by the template (grid column 6, table row 1)". A "Place in… (you decide which column)" selector is provided, and a placed reading shows "placed in <column>".
- **Selected-cell panel:** shows "Read from: …".
- **Other columns:** the ratings, final rating, units and remarks columns now **open automatically** when any of their cells has a value or OCR evidence.
- **Nothing calculated:** no CS AVE. is computed or inferred anywhere.

### F3: Source-availability states

- **Structured reason:** `confirm_blank` now takes **`reason`** ∈
  - `blank`: empty on the paper;
  - `unreadable`: writing, cannot be read;
  - `not_on_form`: the form has no such field or column;
  - `source_unavailable`: damaged, cut off, or page not supplied.

  It is stored as `fv.blank_reason` and audited (`before` / `after` include it). `set` and `unresolve` clear it. Older clients that omit the reason get `blank`, which is the H1 behaviour.
- **Server guard:** `not_on_form` is **refused** on a cell where OCR saw writing (a reading, raw text, or an `unreadable` / `needs_review` / `extracted` status).
- **UI:** the dialog offers the four states, and opens on **"Unreadable writing"** when OCR saw writing there. Cells display the short state ("unreadable", "not on form", …). Older records' note-prefixed entries are still classified.
- **Column action:** "not on this form" is scoped to **one block**. It includes only cells with **no OCR evidence**; cells with writing are skipped and their number reported. It never resolves or erases them.

### Hierarchy for H4

```
record
 ├─ source_documents[]  {document_id, label, document_sha256, origin: extraction|manual, pages[]}
 │    └─ pages[]        {page_id, page_number|null, label, registered, template}
 └─ academic_blocks[]   {…, placements[] {document_id, page_id, panel_label|null}}
      └─ rows[]         (subject entries) {cells…, periods{}, ocr_readings[]}
```

- **Extraction:** creates one document (signed `source_sha256`) with one page, whose `page_number` is null unless the extraction states it. Block 1 is placed on that page with **`panel_label: null`**; the panel is never invented.
- **New actions:**
  - `add_document {label}`;
  - `add_page {document_id, page_number?, label?}` (page numbers unique per document, 1–50);
  - `set_block_placement {block_id, placements[≤4]}`, so **several blocks (panels) can share one page** and **one block can span regions** (each id is validated and the change audited).
- **UI:** a "Source documents" list with Add document and Add page, plus a per-block "Source page" selector and "Panel…" label. Multi-region placements are shown but edited only through the API (UI limitation).
- **Retired:** the interim `block.source` from the previous step. Drafts carrying it are converted by `upgrade()` into document, page and placement (no panel).

## 2. Changed files and functions

| File | Functions and constants |
|---|---|
| `backend/api/records/model.py` | **Constants:**<br>• `ROW_FIELDS` (+`curriculum_year`)<br>• `REQUIRED_ENTRY_FIELDS`<br>• `BLANK_REASONS`<br>• `COLUMN_SEMANTIC_FIELDS`<br>• `MAX_PLACEMENTS`<br>• `CHANGE_KEYS`<br>**Functions:**<br>• `field` (+`blank_reason`)<br>• `new_block` (`placements`)<br>• `new_row` (`ocr_readings`)<br>• `empty_record` (`source_documents`)<br>• new `new_document`, `new_page`<br>• `record_from_extraction(…, source_sha256)`<br>• `_snapshot`<br>• new `_has_ink_evidence`, `_row_of`, `_label`<br>• `apply_change`: `set` / `confirm_blank` / `unresolve` updated; new `assign_reading`, `add_document`, `add_page`, `set_block_placement`<br>• `upgrade`<br>• `academic_entries` |
| `backend/api/records/service.py` | `create_draft` passes the signed `source_sha256` to the model. The interim `block.source` assignment was removed. |
| `backend/CV/form137_ocr.py` | Table field: `columns` (grid index, `semantic` from `grade_semantic` only, `label`) |
| `backend/CV/export_form137.py` | `to_target_schema`: passes `subjects.columns` into `field_metadata` |
| `frontend/.../lib/recordMapping.js` | `BLOCK_FIELDS` label; `ENTRY_COLUMNS` (+Curriculum Year); `recordToView` (rows' `ocr_readings`, blocks' `placements`, `documents`); new `BLANK_REASONS`, `blankReasonOf`, `blankReasonLabel`, `describeSourceColumn`; `fieldStatus` (+`blankReason`, `sourceColumn`, `assignedFromReading`); `evidenceOf` (+`column`) |
| `frontend/.../pages/ReviewPage.jsx` | **Changed:** blank dialog (4 states, smart default); `submitBlank`, `blankEmptyCells`, `blankColumn` (scoped, skips writing); Curriculum Year is an ordinary cell; other columns auto-open; evidence panel "Read from".<br>**New:** `assignReading`; `addDocument`, `addPage`, `pageOptions`, `placementText`, `setPlacement`, `setPanelLabel`; OCR-reading sub-row; sources list; block placement controls. |
| Tests | **New:** `backend/test_pre_h4_corrections.py` (14).<br>**Updated, intended behaviour change:**<br>• `test_h1_records.py::test_signed_extraction_preserved_and_mapped`: the grade is now an unassigned reading, not `final_rating` evidence;<br>• `test_h3_academic_structure.py`: row `curriculum_year`; placements instead of `block.source`; older-shape fixture.<br>`recordMapping.test.mjs`: +4 tests, column counts updated. |

## 3. Schema compatibility

| Record kind | Behaviour |
|---|---|
| New drafts | Full shape |
| Older drafts (H1–H3 and the interim step) | On read, `upgrade()` adds unresolved `curriculum_year`, `cs_ave`, `action_taken`, `credits_earned`, `session_type`, `ocr_readings: []`, `source_documents: []` and `placements`, converting the interim `block.source`. **Nothing is derived.** Reading never writes; the first save persists it with a `record_schema_upgraded` event. An older draft's existing `final_rating.machine` (from H1's grade mapping) is left as stored and is shown with "source column unknown". |
| Approved and rejected records | **Never modified:** served byte-for-byte as stored; every change returns 409 (tested). `academic_entries` reports `not_captured` for absent fields. |
| Ids and audit | All existing block and row ids, paths and audit events unchanged |
| Deployed data | None. The records API is uncommitted and undeployed, so the meaning change of `grade_level` affects no real record. |

## 4. Test results [M]

| Suite | Result |
|---|---|
| `test_pre_h4_corrections.py` | **14 passed** |
| Full backend regression (20 files) | **232 passed, 5 skipped (MongoDB integration; no isolated DB), 29 subtests, exit 0** → `backend/CV/research_runs/verification/regression_preh4.txt` |
| Frontend `node --test` (mapping 18 + API URL 4) | **22 passed** → `verification/frontend_tests_preh4.txt` |
| `vite build` | exit 0 → `verification/frontend_build_preh4.txt` |
| ESLint | Only the 2 findings already in HEAD → `verification/frontend_lint_preh4.txt` |
| Production `import app` | ok → `verification/prod_startup_preh4.txt` |
| Live MongoDB / browser | **Not performed** |

**Coverage of the requested tests:**

| Requested test | Covered by |
|---|---|
| Curriculum Year per entry, several in one block, not derived | `TestCurriculumYear` (2) |
| OCR original unchanged after edits | `test_original_reading_unchanged_after_registrar_edits` |
| Unknown source column | `test_unknown_column_reading_kept_unassigned_with_identification` |
| Declared column maps to that field only | `test_declared_column_semantic_maps_to_that_field_only` |
| Unreadable vs absent column | `test_not_on_form_refused_where_ocr_saw_writing` |
| Four distinct states | `test_four_states_are_distinct_and_cleared_by_set` |
| Two panels on one page; a block spanning regions | `test_two_panels_on_one_page_and_a_block_spanning_regions` |
| Multiple documents and validation | `test_multiple_documents_and_validation` |
| Extraction placement without a panel | `test_extraction_creates_one_document_page_and_placement_without_panel` |
| Backward compatibility | `test_interim_draft_upgraded_without_derivation` |
| Approved immutability | `test_approved_record_never_modified` |
| Frontend | per-row curriculum year, states, source-column text, readings, placements |

## 5. Assumptions requiring registrar confirmation

1. **Curriculum Year values:** the workbook shows a per-row column; what is written there (e.g. "I", "II", "First Year") on the **historical source** is unknown. The field is free text.
2. **CS AVE.:** its meaning and its relation to Final Rating are unknown; they are kept separate, with no rule.
3. **The OCR "grade" column:** which printed column it reads is unknown for every template. Once confirmed, set `grade_semantic` in that template's region definition.
4. **Units vs Credits Earned** on historical forms: both kept.
5. **The `source_unavailable` and `unreadable` resolutions:** whether registrars may approve a record with these, or whether some fields must be escalated. Approval currently treats them like `blank` (documented, with a note).
6. **Uncaptured workbook fields** (scope): adviser, attendance, advanced and lacking units, end-of-year "Classified as", total years.
7. **Panels:** how panels on a page are named (the free-text `panel_label`).

## 6. Updated H4 plan

### 6.1 Image persistence: evaluation (decision needed before implementing)

| Topic | Finding |
|---|---|
| Where MongoDB runs | `MONGO_URI` points to a **MongoDB Atlas cloud cluster** [M: `.env.example`]. **Persisting page images there means sending student images to an external service**, which the project's standing constraint forbids without institutional authorization. Record text is already stored there, but images are more sensitive: handwriting, signatures and photos. **This needs explicit authorization from the institution's data-protection officer** (Data Privacy Act of 2012 obligations). |
| Size limits | One BSON document is at most **16 MB**, so images must **never** be embedded in the record document; records also grow with the audit. **GridFS** (in pymongo, no new dependency) stores files in 255 KB chunks with no practical file limit. |
| Capacity | The Atlas tier is unknown [U]. Free tiers have small storage quotas (M0: 512 MB). Estimate [E]: a 1600 px page ≈ 0.2–0.4 MB, so 1,000 students × 2 pages ≈ 0.4–0.8 GB plus backups. |
| Retention | Images stay in Atlas **backups** after deletion; any retention policy must cover the backup window. A policy is needed: keep until approval plus N days, or the record's lifetime. |
| Access control | Serve only through an API route with the record's own `_load` access check and `roles_required`; no public URLs; `Cache-Control: private, no-store`; never logged. Optionally audit page views. |
| Privacy minimization | Store the **frame preview** (rectified page at about 1600 px) rather than the original photo. It is generated from pixels, so **no EXIF/GPS metadata** survives. No thumbnails in list views. |
| Render | Ephemeral disk, so the filesystem is not an option |

**Options:**
- **A. No server image storage (recommended default).** Store only coordinates and the document hash. On reopening, the registrar re-selects the local file; the browser computes SHA-256 and shows the image **only if it matches** `document_sha256`. Highlighting works fully, and no image leaves the school's device beyond the existing extraction call.
- **B. GridFS in the same database**, only after written authorization, with a retention policy and the access controls above.
- **C. On-premises storage** if the system is deployed on a school server.

### 6.2 Implementation steps (after the decision)

| # | Work | Files and functions |
|---|---|---|
| 1 | **Field coordinates:** `source_region = {coord_space: "frame_normalized", x, y, w, h, page_id, registered}` from `crop_meta["box_frame"] / frame_size`. Unregistered pages are flagged `registered: false` and never highlighted as verified. | `CV/form137_ocr.py` `process_image` (field loop, `_crop`); `CV/geometry.py` new `frame_box_to_normalized` |
| 2 | **Cell coordinates:** cell boxes in table-crop pixels plus the deskew angle, mapped to frame coordinates | `CV/table_extract.py` `extract_subjects`, `extract_subjects_open_grid`, `_row`; `CV/form137_ocr.py` table branch; `CV/geometry.py` new `crop_box_to_frame` |
| 3 | **Signed passthrough:** coordinates reach `field_metadata`, row `evidence`, then `machine.source_region` and `ocr_readings[].source_region` | `CV/export_form137.py` `_field_metadata`; `api/records/model.py` `_machine_evidence`, `record_from_extraction` (already reads `source_region`) |
| 4 | **Page identity:** the extraction states its page (when the caller supplies a page number); the record's page gets `registered` and `template` | `api/cv/routes.py`, `schema.py` (optional `page_number` input); `model.record_from_extraction` |
| 5 | **More pages and documents:** `POST /records/<id>/pages {extraction, document_id?}` verifies the receipt, appends a page (new or existing document) and its blocks with placements, version-checked and audited | `api/records/routes.py`, `service.py`; `model.record_from_extraction` refactored to build blocks for a given page |
| 6 | **Multiple panels on one page:** only once a template defines `academic_blocks` (per-panel tables). `form137_ocr` must consume them, producing one extracted block per panel with `panel_label` from the template. This needs authentic template geometry, so **DECS stays blocked on a blank form**. | `CV/form137_ocr.py`, template loader, `templates/*.template.json` |
| 7 | **Image display:**<br>• option A: local file plus SHA-256 match;<br>• option B: a `GET /records/<id>/pages/<page_id>` blob.<br>Plus a page selector and switching to the selected block's placement page. Draw a frame-normalized rectangle on the frame preview; a quad on the original image needs `quad_original_normalized` from inv(H). | `pages/ReviewPage.jsx` (preview, `selectedEvidence`); `lib/recordMapping.js` `evidenceOf` (accept `frame_normalized`, `registered`, `page_id`); `hooks/useRecords.js` |
| 8 | **Manual fallback (unchanged):** registration failed, no coordinates, or a manual block → "Source location not available — locate it on the paper"; every cell stays enterable | already in place |
| 9 | **Tests (synthetic only):**<br>• geometry round trips (known H, ±3° deskew);<br>• cell boxes within 2 px;<br>• receipt / sha binding;<br>• page endpoint access (404 for other users);<br>• multi-page append with conflicts;<br>• option-A hash mismatch refuses display;<br>• older records without coordinates | new `backend/test_h4_source_regions.py`; `recordMapping.test.mjs` |

**H4 must not:** create another OCR pipeline, process quarantined or real student images, or invent page and panel layouts.
