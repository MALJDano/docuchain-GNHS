# H2 — Persistent Registrar Review

**Date:** 2026-12-01
**Status:** implemented. Backend and frontend tests pass with synthetic data. **There was no live-MongoDB run and no browser smoke test** (§5). Nothing is committed.
**Scope kept:**
- no OCR pipeline changes;
- no new review interface (ReviewPage keeps its layout and components);
- no H3–H6 work;
- no student documents.

## 1. Existing components reused

- **H1 record API** (`api/records/*`), unchanged in design: embedded append-only audit, signed receipts, version checks, approval policy.
- **ReviewPage.jsx:**
  - the side-by-side layout, `renderField`, the subject table and the preview with zoom;
  - the shadcn `Card` / `Badge` / `Button` / `Dialog` / `Input`;
  - `useDigitize` and the `api.client` axios instance (JWT header, 401 toast);
  - `sonner` toasts.
- **Backend:** MongoDB access via `mongodb.db`, `roles_required` / `EXTRACTION_ROLES`.

## 2. Modified and new files

| File | Change |
|---|---|
| `backend/api/records/receipt.py` | `key_status()`, `ReceiptKeyError`. The development default secret is **refused in production** (`RENDER` or `DOCUCHAIN_ENV=production`), and `DOCUCHAIN_RECEIPT_KEY` must be ≥32 characters. In that case `issue()` never raises: the receipt is unsigned, so extraction works and only manual drafts are possible. `verify()` reports misconfiguration. |
| `backend/api/records/repository.py` | `INDEXES` + `ensure_indexes()` (lazy, logged, never blocks); `find_by_idempotency()`; `DuplicateDraft` on unique-key races; `use_database()` (integration tests only) |
| `backend/api/records/service.py` | `create_draft()` is idempotent per user and returns `(record, created)` |
| `backend/api/records/routes.py` | `POST` returns 201 when created, 200 when an existing draft is returned |
| `backend/api/records/schema.py` | `CreateRecordIn.client_request_id` (8–64 characters `[A-Za-z0-9_-]`) |
| `backend/api/records/model.py` | `school.school_id` added (ReviewPage already shows it) |
| `backend/test_h1_records.py` | Fake repository gains `find_by_idempotency` |
| `backend/test_h2_records_safeguards.py` | **New**, 7 tests |
| `backend/test_h2_mongo_integration.py` | **New**, 5 tests, isolated DB, skipped without `DOCUCHAIN_TEST_MONGO_URI` |
| `frontend/src/shared/lib/axios/api.client.js` | Rejection also carries `data` (response body); backward compatible |
| `frontend/.../hooks/useRecords.js` | **New.** `recordsApi.create/get/patch/approve/reject`, `newClientRequestId()` |
| `frontend/.../lib/recordMapping.js` | **New, pure.** `recordToView`, `diffToChanges`, `rebase`, `uiPathFor`, `labelFor`, `fieldStatus`, `describeApiError`, `ORIGIN_LABELS` |
| `frontend/.../lib/recordMapping.test.mjs` | **New**, 7 tests (`node --test`; no new dependency) |
| `frontend/.../pages/ReviewPage.jsx` | Wired to the server record (§3). Client-only `confirmedFields` / `verificationRequired` / `fieldMetadata`, the local result screen and **"Approve Anyway"** removed. |

## 3. API integration behaviour (ReviewPage)

| Situation | Behaviour |
|---|---|
| Extraction succeeds | `POST /records {extraction, request_id}`, idempotent via the receipt signature. The URL becomes `?record=<id>` and the page renders the **server** record. The machine extraction is stored unchanged on the server ("Original OCR output preserved" badge). |
| OCR fails, no file, or an expired / unsigned receipt | **Enter Manually / Start Manual Record** → `POST /records {client_request_id}`; the key is generated once per page visit, so double-clicks and retries return the same draft |
| Reload / reopen | `?record=<id>` → `GET`; OCR is **not** re-run when a record id is present. If the image is not in the session, the preview says so. |
| Edit → Save | `diffToChanges(view, edited)`: non-empty changes → `set` (the server derives the origin: corrected / entered / confirmed); cleared fields → `unresolve`. A batched `PATCH` with `version`. The success toast appears only after the server responds. |
| Confirm (field) | `verify` (accepts the OCR value or the flagged suggestion) |
| Blank in source | Dialog with **Blank in source** or **Unavailable in source** and a required note → `confirm_blank` (the note is prefixed with the category) |
| Subject table | Cell edits through Save. Two explicit, confirmed bulk actions: **Confirm checked OCR values** (`verify` on automatic cells) and **Mark empty cells blank in source** (only cells with **no** OCR reading; subjects excluded) |
| Approve / Reject | Server endpoints. A 422 opens a dialog listing the server's problems (labels from paths, never values) with jump-to. Reject requires a reason. There is no client bypass. |
| Approved or rejected | Read-only: no Edit, Approve, Reject or field actions; a status banner; the badge shows "(read-only)" |
| 409 version conflict | Reload the latest record. `rebase()` re-applies local edits over the other user's changes and **marks fields changed by both** in red. Nothing is saved until the user saves again. If the record was approved meanwhile, local edits are dropped with a message. |
| 401 / 403 / 404 / network / 422 | Mapped by `describeApiError`; shown in a banner or on the draft-error screen; never shown as success |
| Unsaved changes | `beforeunload` warning; confirmation on Back and Cancel |
| Re-extraction after a draft exists | The mode selector is disabled, so a second draft isn't created by accident |

## 4. Human-in-the-loop policy: unavailable source information

- **Today:** "blank in source" and "unavailable in source" are both stored as `confirmed_blank` with a categorized, required note. That resolves the field under the **unchanged** H1 policy and keeps the two distinguishable in the audit trail. Unresolved remains a separate state that blocks approval. Nothing is weakened.
- **Proposed for registrar confirmation (not implemented):** a dedicated origin `source_unavailable`, with a reason code from a fixed list:
  - `illegible`
  - `damaged`
  - `not_on_this_form`
  - `other`

  Same approval treatment as `confirmed_blank`; reported separately in exports (H6).

## 5. Test results [M]

| Suite | Result |
|---|---|
| `test_h1_records.py` (19) + `test_h2_records_safeguards.py` (7) | **26 passed** |
| `test_h2_mongo_integration.py` (5) | **skipped**: no isolated MongoDB available (no local server; `DOCUCHAIN_TEST_MONGO_URI` not set) |
| Full backend regression (17 files) | **189 passed, 5 skipped, 29 subtests, exit 0** → `backend/CV/research_runs/verification/regression_h2.txt` |
| Frontend mapping tests (`node --test`) | **7 passed** → `verification/frontend_mapping_tests_h2.txt` |
| Frontend build (`vite build`) | **exit 0** (an existing chunk-size warning remains) → `verification/frontend_build_h2.txt` |
| ESLint on changed files | No new findings. 2 findings already present in HEAD remain: `set-state-in-effect` in the preview effect, and `exhaustive-deps` on the digitization effect. |
| Production venv `import app` | ok |
| Browser smoke test | **Not performed.** No MongoDB for login and records, and no browser automation in this session. The API base URL defaults to the production backend, so a local smoke test must set `VITE_API_URL` to a local backend. |

**H2 safeguard tests cover:**
- the development default secret refused in production;
- the local default allowed;
- the own key preferred, with a length check;
- no secret is ever returned;
- **drafts stay editable after the receipt expires** (the receipt is checked only at creation);
- idempotent creation by receipt and by client key;
- per-user key scope;
- an invalid key is refused;
- `school_id` persistence.

**Frontend mapping tests cover:**
- record → view, including ids and the school-year mirror;
- status derived only from server state;
- diff → `set` / `unresolve` / no-op;
- mirror de-duplication;
- rebase keeps the other user's changes and flags overlaps;
- labels contain no values;
- error classification (409, 422, expired, 403, network).

## 6. MongoDB integration status

- **Prepared:** `test_h2_mongo_integration.py` checks:
  - that the indexes exist;
  - the atomic `find_one_and_update` with version and status filter, with `$push` of the audit;
  - that a stale write changes nothing;
  - 8 concurrent writers, of which exactly one wins;
  - that approved records can't be updated;
  - the unique idempotency key;
  - that unkeyed drafts don't collide.
- **Isolation:**
  - it runs only with `DOCUCHAIN_TEST_MONGO_URI`, and refuses if that equals `MONGO_URI`;
  - it uses a fresh `docuchain_test_<random>` database, which it drops afterwards;
  - synthetic documents only.
- **Not executed here.** To run it:

  ```bash
  DOCUCHAIN_TEST_MONGO_URI=mongodb://localhost:27017 backend/.venv-research/Scripts/python -m pytest backend/test_h2_mongo_integration.py
  ```

  This needs a throw-away local MongoDB, never the production cluster.
- **Indexes** (created lazily on first use):
  - `created_by + updated_at`;
  - `status + updated_at`;
  - `request_id` (sparse);
  - unique `created_by + idempotency_key` (partial).

## 7. Remaining limitations

- **No live database or browser verification yet** (§5–6). These are the first steps before any deployment.
- **Approve button visibility:** it is shown to all extraction roles. The server refuses non-approvers (403, shown as a banner); hiding the button needs the current role in the frontend session.
- **Table structure:**
  - only 4 quarters are displayed (periods 5–6 of 6-period blocks are not shown);
  - rows and blocks cannot be added or removed in the UI;
  - units and remarks are not displayed.

  These are H3 work. Because hidden fields still count in the approval check, a record can't be approved from the UI if they are unresolved; they appear in the remaining-items list.
- **No server-side source image.** After a reload in a new session the preview may be empty, and source crops are H4.
- **Retries:** `useDigitize`'s automatic second attempt (HWR off) can produce a different receipt only if the first call returned nothing usable. Idempotency is per receipt.
- **Self-approval and the `source_unavailable` policy** need registrar confirmation (§4).

## 8. H3 integration requirements (editable academic tables)

1. **Table structure:**
   - add / remove rows → `add_row` / `remove_row`;
   - add / remove year blocks → `add_block {period_count}` / `remove_block`;
   - removal needs confirmation; removed content is preserved in the audit by the server.
2. **Columns:** render from `period_count` (2, 3, 4 or 6) instead of the fixed four quarters; show `units` and `remarks`. Extend `recordToView` / `diffToChanges`, keeping `_block_id` / `_row_id` addressing.
3. **Per-cell actions:** confirm / blank, with the same server actions as fields; keep the two bulk actions.
4. **Content type:** take column content types from the template's `cell_content` when an extraction supplies them.
5. **Read-only:** keep blocks and rows read-only for non-draft records.
6. **Tests:** add mapping tests for blocks and rows, plus backend tests for remove-with-audit (already covered in H1).
