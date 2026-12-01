# H1 — Verified Record API and JSON Persistence

**Date:** 2026-12-01
**Status:** implemented and tested with synthetic records only. Nothing is committed.
**Scope kept:** no OCR pipeline changes, no ReviewPage redesign, no Excel export, no new dependencies, no student images processed.

## 1. Modified and new files

| File | Change |
|---|---|
| `backend/api/records/__init__.py` | New package |
| `backend/api/records/model.py` | **New.** Pure record logic: `record_from_extraction`, `apply_change`, `approval_problems`, `iter_leaves`, `summarize`; field-origin and approval policy constants |
| `backend/api/records/repository.py` | **New.** `insert`, `find_by_id`, `list_summaries`, `update_draft` (atomic version-checked update + audit `$push`), following `api/requests/repository.py` |
| `backend/api/records/service.py` | **New.** `create_draft`, `get`, `list_records`, `get_audit`, `apply_changes`, `approve`, `reject`; record-level access; server identity and time |
| `backend/api/records/schema.py` | **New.** Strict input schemas (`unknown = RAISE`) |
| `backend/api/records/routes.py` | **New.** Blueprint `/api/form137/records`, guarded by `roles_required(EXTRACTION_ROLES)` |
| `backend/api/records/receipt.py` | **New.** `issue` / `verify` for server-signed extraction receipts (HMAC-SHA256) |
| `backend/api/cv/service.py` | `extract_form137(..., issued_to=None)`: hashes the uploaded file (SHA-256) and attaches `extraction_receipt` before `details` is added. OCR pipeline untouched. |
| `backend/api/cv/routes.py` | Passes `issued_to=get_jwt_identity()` |
| `backend/api/cv/schema.py` | `Form137ExtractOut.extraction_receipt` (Dict) |
| `backend/app.py` | Registers the records blueprint |
| `backend/test_h1_records.py` | **New.** 19 tests |

## 2. API endpoints

All endpoints require an active staff user in `EXTRACTION_ROLES` (`api/authz.py`). Requestor tokens are always refused.

| Method and path | Body | Result |
|---|---|---|
| `POST /api/form137/records` | `{extraction?, request_id?, period_count?}` | 201 draft. An extraction must carry a valid receipt (422 otherwise). Without one, the draft is empty and fully manual. |
| `GET /api/form137/records` | `?status=&request_id=` | Summaries (no values) the user may access |
| `GET /api/form137/records/<id>` | — | Record + `summary`; while it is a draft, also `approval_check` (paths and reasons, never values) |
| `PATCH /api/form137/records/<id>` | `{version, changes:[…]}` | All changes are applied atomically or none. 409 on a stale version or a non-draft record. |
| `POST /api/form137/records/<id>/approve` | `{version}` | Approver roles only. 422 with `detail.problems` if anything is unresolved or unverified. |
| `POST /api/form137/records/<id>/reject` | `{version, reason}` | Approver roles only; a reason is required |
| `GET /api/form137/records/<id>/audit` | — | Append-only event list |

**Change actions** (`changes[]`):

| Action | Effect |
|---|---|
| `set {path, value}` | Equal to the machine value → `automatic` (confirmed). Different → `manual_correction`. No machine value → `manual_entry`. |
| `verify {path}` | Confirms the current machine value, or accepts the flagged provisional reading |
| `confirm_blank {path, note}` | A note is required; name fields cannot be blank |
| `unresolve {path}` | Back to `unresolved` |
| `add_block {period_count ∈ 2,3,4,6}` | Adds an academic-year block |
| `remove_block {block_id}` | Removes a block |
| `add_row {block_id}` | Adds a subject row |
| `remove_row {block_id, row_id}` | Removes a row |

Any other key in a change (e.g. `verified_by`, `verified_at`) → 422.

## 3. Record schema (`docuchain.form137.record/1`)

```text
{ id, schema, status: draft|approved|rejected, version,
  request_id, created_by, created_by_role, created_at, updated_by, updated_at,
  source: { integrity: server_signed|none, source_sha256, extraction_issued_at, document_status, template },
  machine_extraction: <signed extraction payload, unchanged; null for manual records>,
  record: {
    student: {surname, given_name, middle_name, lrn, date_of_birth, place_of_birth, sex},
    school:  {name, division, district},
    general_average,
    academic_blocks: [ { block_id, period_count, grade_level, school_year, school, general_average,
                         rows: [ { row_id, subject, periods: {"1".."n"}, final_rating, units, remarks } ] } ] },
  approval: {approved_by, approver_role, approved_at} | null,
  rejection: {rejected_by, rejector_role, rejected_at, reason} | null,
  audit: [events] }
```

**Every leaf is a FieldValue:**

```text
{ value, origin: automatic|manual_correction|manual_entry|confirmed_blank|unresolved,
  verified, verified_by, verified_at, note, machine }
```

`machine` holds the field's own evidence:
- published and provisional value, suggested value, raw text;
- confidence and its source;
- validation and extraction status;
- method and reason;
- `source_region`, when the extraction supplies one.

**Mapping from extraction** (ReviewPage contract):
- **Published values** start as `automatic` and unverified.
- **Flagged values** are not copied into the record: they start `unresolved`, with the provisional reading kept as evidence (the same policy as `to_target_schema`).
- **"SURNAME, GIVEN"** is split only when the comma exists.
- **Subject rows** from the extraction become block-0 rows, with per-cell evidence when available.

**Leaf paths** use stable ids (`academic_blocks.<block_id>.rows.<row_id>.periods.<n>`), so concurrent structural edits never shift positions.

## 4. Audit history design

**What each event contains:**
- `event_id`, `type`, `path`, `before` / `after` (value, origin, verified);
- removed blocks and rows are stored in full in `before`;
- `actor_id` and `actor_role` from the JWT and user record, never from the client;
- server `at`;
- `version_after`.

**Event types:** `record_created`, `field_entered`, `field_corrected`, `field_confirmed`, `field_confirmed_blank`, `field_unresolved`, `block_added` / `block_removed`, `row_added` / `row_removed`, `record_approved`, `record_rejected`.

**Append-only by construction:**
- Events are `$push`ed in the same single-document update as the change, together with the version check, so an edit and its audit entry are atomic without transactions.
- The repository has no delete, replace or generic update function, and there is no API route to alter the audit (DELETE → 405).

**Approved and rejected records cannot be modified:** every update matches `status: "draft"` → 409, "Amendments require a new revision".

**Future amendments (designed, not implemented):** `POST /records/<id>/revisions` would create a new draft with:
- `supersedes: <id>` and `revision: n+1`;
- a copy of the approved values (origin preserved, verified flags cleared);
- `amendment_reason` and an `amendment_requested` event recorded on both records.

The original stays approved and immutable; the new revision follows the normal approval flow, and exports use the latest approved revision.

## 5. Authorization rules

| Rule | Implementation |
|---|---|
| Staff only, active accounts only | `roles_required(EXTRACTION_ROLES)` (role read from `users` at request time) |
| Record-level access | `ALL_ACCESS_ROLES` (default Admin, Registrar; env `DOCUCHAIN_RECORD_ALL_ACCESS_ROLES`) see all records; other staff (Teacher) only their own. Others' records → **404** (existence not revealed). |
| Approve / reject | `APPROVER_ROLES` (default Admin, Registrar; env `DOCUCHAIN_APPROVER_ROLES`) |
| Verifier identity and timestamps | Always the server's (JWT identity, server UTC clock). Client-supplied `verified_by`, `approved_by`, `created_by` and timestamps → 422. |
| Machine values | Accepted only from an extraction with a valid HMAC receipt: issued to the same user, unaltered, ≤72 h old (`DOCUCHAIN_RECEIPT_MAX_AGE_HOURS`). Key: `DOCUCHAIN_RECEIPT_KEY`, else derived from `JWT_SECRET_KEY`. |
| Concurrent edits | Optimistic `version`; a stale version → 409 with `current_version`, and nothing is written |

**Approval policy** (`model.approval_problems`). Approval is refused while any of these hold:
- a leaf is `unresolved`;
- an `automatic` value is unverified;
- a name field is blank;
- surname or given name is missing;
- there are no academic blocks;
- a block has no `school_year` (it may be confirmed blank with a note);
- a row has no subject.

Legitimately blank source fields are resolved with `confirm_blank` plus a note.

## 6. Test results [M]

**`backend/test_h1_records.py`: 19 passed.** It covers:
- draft creation and reload;
- the signed extraction preserved unchanged, and correct mapping;
- unsigned, tampered, foreign-user and expired extractions rejected;
- manual entry after a complete OCR failure;
- manual correction keeping the machine value;
- verify and accept-provisional;
- confirmed blank vs unresolved, including the note requirement and the non-blank names;
- multiple blocks with 4 and 6 periods, add / remove rows, removed content kept in the audit;
- append-only audit, with earlier events unchanged and no delete path;
- server-controlled verifier and time, and refusal of client-supplied identity fields;
- anonymous, requestor and inactive users denied;
- record-level 404s and per-role listing;
- approver-only approve and reject;
- approval blocked by unresolved fields and by unverified machine values, then approved;
- approved records immutable, including no reject after approval;
- reject requires a reason and is final;
- concurrent stale edit → 409 with no overwrite;
- the extraction response carries a valid, user-bound receipt.

**Full regression** (the same 12 files as before, plus `test_ocr_path_optimization`, `test_phase1d_guards`, `test_h1_records`): **182 passed, 29 subtests, exit 0** → `backend/CV/research_runs/verification/regression_h1.txt`. Production venv `import app`: ok, with the 7 record routes registered.

The tests use an in-memory repository fake with the same atomic semantics. **The MongoDB queries themselves (`find_one_and_update` filter, `$push`, indexes) have not been exercised against a live MongoDB.**

## 7. Remaining limitations

- **No live-Mongo test**, and no index yet: add `{created_by: 1, updated_at: -1}`, `{status: 1}` and `{request_id: 1}`.
- **Receipt reuse:** one extraction can create several drafts (each is audited). Add a uniqueness check on `source.source_sha256 + extraction_issued_at` if duplicates matter.
- **Source coordinates:** the default extraction response has no per-field crop geometry, so `machine.source_region` is usually null. Adding `crop.quad_source` to `field_metadata` is part of H4.
- **Approval policy constants** (mandatory fields, minimum blocks, period counts) are in `model.py` and need registrar confirmation. Self-approval is allowed; separation of duties is a policy decision.
- **Record size:** the audit is embedded in the record (a 16 MB document limit). This is ample for one Form 137 but needs monitoring.
- Revisions and amendments (§4) and request-status synchronisation are **not implemented**.

## 8. Integration requirements for H2 (ReviewPage)

1. **After extraction:** call `POST /records` with `{extraction: <the full extraction response>, request_id}`.
   - Keep the response untouched, including `extraction_receipt`; `details` may be included, since it is ignored.
   - Then render from `record`, not from local mapping.
2. **On load:** `GET /records/<id>`. Keep `version`, and send it with every PATCH, approve and reject.
3. **Mapping UI actions to changes:**
   - `handleChange` → `set`;
   - one-click confirm (`handleConfirmField`) → `verify`;
   - a new "confirm blank" button → `confirm_blank` with a note;
   - table add / remove → `add_row` / `remove_row` / `add_block`.

   Batch the changes on Save.
4. **Show origin and verified state per field** from `FieldValue`. Show `machine.provisional_value` as the suggestion and `approval_check` as the remaining-items list. This replaces the client-only `confirmedFields` / `verificationRequired` logic.
5. **On 409:** reload, show "changed by someone else", and re-apply local edits after review.
6. **Approve and reject** call the endpoints. A 422 lists the paths to resolve. Hide approve and reject for non-approver roles.
7. **Without extraction:** "manual-assisted mode" (H5a) is simply `POST /records {}`, which gives an empty draft with one block.
