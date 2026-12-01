# H3 — Editable Academic Tables

**Date:** 2026-12-01
**Status:** implemented. Backend and frontend tests pass with synthetic data. **There was no live-MongoDB run and no browser smoke test** (§5). Nothing is committed.
**Scope kept:** no OCR changes, no training, no student images, no Phase 1D, no source-image storage, no Excel export, no ReviewPage redesign, no new dependencies.

## 1. Summary

A registrar can now complete a whole academic record in ReviewPage whatever the OCR covered:
- add and remove year blocks, with 2, 3, 4 or 6 grading periods each;
- add and remove subject rows;
- enter, correct, confirm or document as blank every cell: subject, each period, final rating, units and remarks.

Every field the approval policy checks is now on screen. Remaining-item links jump to the exact block, row and cell.

## 2. Existing components reused

- **H1 change actions:** `add_block` / `remove_block` / `add_row` / `remove_row` / `set` / `verify` / `confirm_blank` / `unresolve`. Removals already store the full removed block or row in the append-only audit (`before`).
- **H2 infrastructure:**
  - `recordsApi`, `runAction` (success only after the server confirms) and the version-checked PATCH / 409 handling;
  - the blank / unavailable dialog, the two bulk table actions and the problems dialog;
  - read-only mode and the `beforeunload` guard.
- **ReviewPage:** the layout, `renderField`, and the shadcn `Card` / `Badge` / `Button` / `Input` / `Dialog`. The table keeps its look; only its columns and rows are now data-driven.

## 3. Changes

| File | Change |
|---|---|
| `backend/api/records/model.py` | **New action `set_period_count {block_id, period_count}`.** Increasing adds unresolved periods. Decreasing is **refused** if any dropped period holds a value, a confirmation, a note or OCR evidence, so data is never silently discarded. The old period count and the dropped (empty) periods are kept in the audit. |
| `backend/api/records/service.py` | Record responses carry `permissions {can_edit, can_approve, can_reject}` for the requesting user (UI hints; the server still authorizes every call) |
| `frontend/.../lib/recordMapping.js` | **Rewritten around stable record paths.** The view is `{fields, blocks, order}` built from the server record, with no duplicated data. Unsaved input is `edits {recordPath: value}`, so edits follow block and row ids, never display positions. New: `rowColumns` / `periodLabels`, `valueOf`, `pruneEdits`, `rebase`, `resolveConflict`, `jumpTargets` / `domIdFor`, `hasContent`, `isEmptyInSource`. |
| `frontend/.../pages/ReviewPage.jsx` | Dynamic year blocks and tables; per-cell actions; explicit conflict resolution; permission-gated Approve / Reject (§4) |
| `frontend/src/shared/lib/axios/apiBaseUrl.js` (new), `api.client.js`, `frontend/.env.example` | Development safety (§4.5) |
| Tests | `backend/test_h3_academic_tables.py` (new, 14). `recordMapping.test.mjs` rewritten (10). `apiBaseUrl.test.mjs` (new, 4). `backend/test_auth_login.py`: one assertion moved to the file that now holds the production default (same intent). |

## 4. Behaviour

### 4.1 Year blocks (Task 1)

- **Adding:** "Add year block" with a chosen period count (2 / 3 / 4 / 6). The server creates the id.
- **Each block shows:**
  - grade / year level;
  - school year;
  - **school for that year**, a per-block field that was not displayed before;
  - general average.

  Repeated year levels are allowed.
- **Removing:** "Remove block" asks for confirmation when the block holds anything, whether values, OCR readings or confirmations. The removed block is preserved in the audit.
- **Grading periods per block:** changed with `set_period_count` (above). The UI confirms a reduction and shows the server's refusal if data would be lost.
- **Empty manual records:** a manual draft starts with one empty block, and rows are added as needed.

### 4.2 Tables (Task 2)

- **Columns** come from `period_count`:
  - 2 → semesters;
  - 3 → terms;
  - 4 → quarters;
  - 6 → gradings.

  Each table also has Final Rating, **Units** and **Remarks**. These are the backend's `ROW_FIELDS`; no fields were added.
- **Rows:** "Add subject row" and a per-row remove button (confirmation if the row is populated). React keys and DOM ids use `block_id` / `row_id`.
- **School section:** now shows Division and District, which the approval policy requires but were hidden. The old "School Year" mirror of block 1 was removed, because it duplicated a block field.

### 4.3 Cells (Task 3)

- **Edit mode:** an input per cell. Any OCR reading is shown only as placeholder text, never as a value.
- **View mode:** each cell that needs review gets:
  - **✓ Confirm** (`verify`), when there is a value or reading;
  - **Enter**, which jumps to the input;
  - **blank**, which opens the existing Blank / Unavailable-in-source dialog with a required note.
- **Unreadable vs blank:** the bulk action **Mark empty cells blank in source** now includes only cells the machine saw as empty (`isEmptyInSource`): no evidence, or `extraction_status: blank` with no reading. Cells with ink but no usable reading (`unreadable`) are excluded and stay for the registrar.
- **Nothing is invented:** no grade is calculated or filled automatically. Clearing a value sends `unresolve`.
- **Original values kept:** the original machine values stay in each field's `machine` evidence and in `machine_extraction`.
- **`source_unavailable`:** still awaits registrar confirmation (H2 report §4). The unavailable category remains a prefixed note on `confirmed_blank`.

### 4.4 Persistence, conflicts and approval (Task 4)

- **Persistence:** all structural and field changes go through the PATCH API. Structural actions are allowed while editing; unsaved edits are kept by record path and pruned if their row or block disappears.
- **Jump-to:** remaining-item links now target the exact cell, falling back to the row, then the block, then the table. Labels read like "Year block 2, row 3 (SCIENCE): 2nd Semester", showing positions and subject only, never grades.
- **Conflicts (changed):**
  - After a 409, the other user's record is loaded and this user's non-overlapping edits are kept.
  - Every path both users changed (value, blank status, confirmation or note) is listed with **"Saved by another user: … / Yours: …"** and **Keep mine / Use theirs** buttons.
  - **Save stays disabled until every conflict is resolved.** In H2, the user's value was silently re-applied.
  - Edits to rows or blocks the other user removed are dropped and reported.
- **Permissions:**
  - Approve and Reject are hidden unless the server reports `can_approve` / `can_reject` (default: Admin, Registrar; configurable on the server). A Teacher sees a note instead.
  - The server still returns 403 when called directly; this is tested.
- **Approved and rejected records:** read-only, with no structural or cell actions.

### 4.5 Development safety (Task 5)

- **Development (`npm run dev`):**
  - `VITE_API_URL` is **required** and must be a local host (localhost / 127.0.0.1 / ::1).
  - Otherwise every request is refused **before it leaves the browser**, and a toast and console message explain why.
  - A remote, isolated test server needs the explicit `VITE_ALLOW_REMOTE_API=true`.
- **Production builds** are unchanged: they use `VITE_API_URL` if set, else the deployed backend. The built bundle still contains the default.

## 5. Test results [M]

| Suite | Result |
|---|---|
| `test_h3_academic_tables.py` | **14 passed** |
| Full backend regression (18 files, incl. H1, H2, H3) | **203 passed, 5 skipped, 29 subtests, exit 0** → `backend/CV/research_runs/verification/regression_h3.txt` |
| Frontend `node --test` (mapping 10 + API URL 4) | **14 passed** → `verification/frontend_tests_h3.txt` |
| `vite build` | **exit 0** (an existing chunk-size warning remains) → `verification/frontend_build_h3.txt` |
| ESLint (document-digitization, axios) | No new findings. The 2 findings already present in HEAD remain: `set-state-in-effect` in the preview effect, `exhaustive-deps` on the digitization effect. → `verification/frontend_lint_h3.txt` |
| Production `import app` | ok → `verification/prod_startup_h3.txt` |
| MongoDB integration (5) | **Skipped.** `DOCUCHAIN_TEST_MONGO_URI` is not set and there is no local `mongod`; no further setup was attempted. |
| Browser smoke test | **Not performed.** There is no local MongoDB for login and records, and no browser automation in this session. |

**Coverage of the requested checks:**

| Check | Tests |
|---|---|
| Adding and removing blocks | backend: `test_multiple_blocks…`, `test_removed_block_and_row_preserved_in_audit` |
| Adding and removing rows, stable ids | backend: `test_row_ids_stable_after_removing_a_middle_row`; mapping: `edits are keyed by stable ids…` |
| 2/3/4/6 periods | backend: `test_multiple_blocks…`; mapping: `period labels…`, `record -> view covers every leaf…` |
| Period-count change without data loss | backend: `TestPeriodCountChange` (5 tests) |
| Manual completion of an empty table, approval | backend: `test_empty_manual_table_completed_and_approved`; mapping: `manual completion…` |
| Editing and confirming grades, units and remarks | backend: `test_units_and_remarks_persist`; mapping: diff tests |
| Multi-block save and reload mapping | mapping: `record -> view…`; backend: reload via GET |
| Removal audit | backend: row and block `before` snapshots, actor |
| Concurrency | backend: `test_concurrent_structural_edit_conflict`; mapping: `rebase…` (overlaps, explicit resolution, dropped edits) |
| Jump-to | mapping: `jump targets and labels…` |
| Unauthorized visibility | backend: `test_permissions_follow_server_roles` (hint plus server 403) |
| Approved read-only | backend: structural PATCH on an approved record returns 409; `permissions.can_edit` is false |
| Unreadable is not blank | mapping: `unreadable is never bulk-blank…` |
| Dev safety | `apiBaseUrl.test.mjs` |

## 6. Remaining limitations

- **No live MongoDB run and no browser test yet.** The React rendering paths are verified by build and lint only, not by interaction. Before deployment:

  ```bash
  DOCUCHAIN_TEST_MONGO_URI=mongodb://localhost:27017 backend/.venv-research/Scripts/python -m pytest backend/test_h2_mongo_integration.py
  ```

  Then run a manual smoke test with `VITE_API_URL=http://localhost:5001`.
- **Confirmations:** they use `window.confirm`, the existing page pattern, not a styled dialog.
- **Row order:** rows cannot be reordered; new rows are appended. Their order can be fixed by entering subjects in the intended rows.
- **Unsaved edits and structural actions:** these act immediately on the server. Unsaved cell edits are kept, but are only saved with Save.
- **Per-cell actions** appear in view mode only; edit mode shows inputs.
- **`cell_content` routing (H2 §8 item 4)** was not used: the template's content types are not part of the stored record. The labels are generic.
- **Self-approval and the `source_unavailable` policy** still need registrar confirmation.
- **Large tables** (many 6-period blocks) render all inputs at once. This is acceptable for Form 137 sizes but has not been measured.

## 7. H4 integration requirements (source-region comparison)

1. **Image storage:** store the source image (or a derived page image) server-side with the record, keyed by `source.sha256`. It must be access-controlled like the record, retained per institutional policy, and never sent to external services.
2. **Crops:** each field's `machine.source_region` gives the crop for the field or cell. Show it beside the input in `renderField` and `renderCell`, and on hover or focus in the tables. Manually added rows and blocks have no region, so show "no source region".
3. **Lookups:** look up regions by record path (stable ids). The H3 `domIdFor` / `jumpTargets` helpers can drive "show in source" from the remaining-items list.
4. **Read-only records:** keep crops available for approved and rejected records.
5. **Tests:** synthetic images only; check that crop coordinates map correctly after registration, and that access is refused for records the user cannot open.

## Addendum (2026-12-01): academic record structure

The table now leads with Curriculum Year, Subject, CS AVE., Action Taken and Credits Earned. Blocks carry a session type (regular / summer / remedial / other), and subject wording is preserved from OCR. See `docs/ACADEMIC_RECORD_STRUCTURE.md` for the schema, backward compatibility, tests and the [confirm] assumptions.
