# Local Isolated Integration Test Report

**Date:** 2026-12-01
**Scope:** isolated local MongoDB, integration tests, regression suite, local servers, and an API-level smoke test of the ReviewPage flows.
**Not done:** no browser automation was available in this session, so **no in-browser test was executed** (§6). Nothing was committed, pushed or deployed. Git remotes are unchanged. Atlas was never contacted. Only synthetic accounts and documents were used.

## 1. Pre-flight (before any connection)

| Check | Result [M] |
|---|---|
| `backend/.env` (the Atlas configuration) | **Absent.** The user moved it to `backend/.env.atlas.disabled`. |
| `backend/.env.atlas.disabled` | Git-ignored (`backend/.gitignore`: `.env.*`) and not shown by `git status` |
| Other env files | Only the three `.env.example` templates |
| Shell variables (`MONGO*`, `DOCUCHAIN*`, `JWT*`, `GEMINI*`, `RENDER`, `ALLOW_EXTERNAL*`, `VITE_*`, `FLASK*`) | None set |
| Env loaders in code | Only `config.py` and `mongodb.py`, which load `backend/.env` and `backend/env.txt` (absent); no other `load_dotenv` |
| Application MongoDB clients | One: `backend/mongodb.py` |

## 2. Configuration created

**`backend/.env`** (new; **git-ignored**; development only; values never printed):

| Variable | Value |
|---|---|
| `MONGO_URI` | `mongodb://localhost:27017` |
| `JWT_SECRET_KEY` | **newly generated** (`secrets.token_urlsafe(48)`) |
| `DOCUCHAIN_RECEIPT_KEY` | **newly generated** (`secrets.token_urlsafe(48)`) |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` |
| `JWT_COOKIE_SECURE` / `SAMESITE` / `CSRF_PROTECT` | `false` / `Lax` / `true` |
| `ALLOW_EXTERNAL_OCR` | `false` |
| `DOCUCHAIN_ENABLE_MODEL_LAB` | `false` |
| `ENABLE_HWR` | `false` |
| `HF_HUB_OFFLINE` | `1` |

**Frontend:** no file was created. The dev server and the build were started with `VITE_API_URL=http://localhost:5001` set on the command line.

**Test accounts:** synthetic, in the reserved `.test` domain: `admin@`, `registrar@`, `registrar2@` and `teacher@docuchain.test`. Their random passwords are stored **outside the repository** in the session scratchpad: `C:\Users\Kdano\AppData\Local\Temp\claude\6d96f681c86f128c\218cbff1-970b-4572-a09f-0d40460779f8\scratchpad\devtest\dev_accounts.json`. They are never printed.

## 3. Fail-closed MongoDB guard (application change)

`backend/mongodb.py` now runs `check_mongo_target(MONGO_URI)` **before** the client is created.

- **Outside production:** import is refused (`UnsafeMongoTarget`) unless **every** host is `localhost`, `127.0.0.1` or `::1`. A `mongodb+srv` URI, which always resolves to a cluster, is always refused, as is any URI that can't be parsed.
- **Production:** identified by the existing `RENDER` variable (Render sets it automatically) or `DOCUCHAIN_ENV=production`. Production is unaffected.
- **Messages** never include the URI or its credentials.
- **Tests:** `backend/test_mongo_target_guard.py` (new, 4 tests).
- **Manual check:** `import app` with a fictitious `mongodb+srv://…mongodb.net` URI was refused at import, with no network attempt.

## 4. Isolation evidence [M]

| Evidence | Result |
|---|---|
| Container | `docuchain-dev-mongo`, image `mongo:7` (`sha256:41e8195b…f1ae1`), published **`127.0.0.1:27017` only** |
| Listening sockets | `127.0.0.1:27017`, `127.0.0.1:5001` (backend), `127.0.0.1:5173` (Vite) |
| Effective configuration, read through the app's own modules | host `localhost`, local=True; database `docuchaindb-v2`; production markers False; JWT secret not the development default; receipt key from `DOCUCHAIN_RECEIPT_KEY`, ok; external OCR off; HF offline; `GEMINI_API_KEY` unset |
| Server identity | `hostInfo.hostname` equals the container ID; server 7.0.48; `docuchaindb-v2` was empty before testing |
| Established connections during testing | Backend process: **only `127.0.0.1`**. Vite process: none. Point-in-time `netstat`. |
| Frontend dev environment, as served to the browser | `import.meta.env = {DEV: true, VITE_API_URL: "http://localhost:5001"}`; `api.client.js` served with **no** `onrender` reference |
| Local database after testing | Databases: `admin`, `config`, `local`, `docuchaindb-v2`. 4 users (all `@docuchain.test`), 3 records (1 draft, 1 approved, 1 rejected), all synthetic. The integration-test database (`docuchain_test_*`) was dropped. |

## 5. Tests executed [M]

| # | Test | Command / evidence | Result |
|---|---|---|---|
| 1 | **MongoDB integration** (first live run) | `DOCUCHAIN_TEST_MONGO_URI=mongodb://127.0.0.1:27017 pytest -v backend/test_h2_mongo_integration.py` → `verification/mongo_integration_local.txt` | **5/5 passed:** indexes, atomic version + audit, a stale write changes nothing, 8 concurrent writers with exactly one winner, approved not updatable, unique idempotency key |
| 2 | Fail-closed guard | `backend/test_mongo_target_guard.py` | **4/4 passed** |
| 3 | **Full backend regression** (21 files, integration tests enabled) | → `verification/regression_local_mongo.txt` | **239 passed, 2 failed**, 29 subtests (exit 1) |
| 3a | The 2 failures | `test_auth_login.py::…cors…` expects the production frontend in the *default* `CORS_ORIGINS`; `test_cv_resilience.py:99` expects HWR on by default. Both values are deliberately changed by the development `.env`. | **Environment-dependent, not code regressions.** Re-run with those two values at their defaults (process variables) → **15/15 passed** (`verification/regression_local_mongo_envdefaults.txt`) |
| 4 | Frontend unit tests | `node --test …recordMapping.test.mjs …apiBaseUrl.test.mjs` → `verification/frontend_tests_local.txt` | **22/22 passed** |
| 5 | Frontend build | `VITE_API_URL=http://localhost:5001 vite build` → `verification/frontend_build_local.txt` | exit 0; the bundle contains `localhost:5001`. The production fallback string remains as an unused constant. |
| 6 | Backend start | `python -m flask --app app run --host 127.0.0.1 --port 5001 --no-reload` (`.venv-prod`) | started; `/api/auth/me` → 401 unauthenticated |
| 7 | Frontend start | `VITE_API_URL=http://localhost:5001 vite --host 127.0.0.1 --port 5173 --strictPort` | started; `/` → 200 |
| 8 | **API-level smoke test** of the ReviewPage flows, sending `Origin: http://localhost:5173` | `scratchpad/devtest/smoke_api.py` with synthetic page `synthetic_v1/pages/synthetic_000.jpg` → `verification/smoke_api_local.txt` | **36/37 passed, 1 failed** (§7.1) |

**Smoke-test checks (#8):**

| Area | Checks |
|---|---|
| Accounts | First Admin through `api.users.service.create_user` (the app's own creation path; the `/api/users/create` route needs an existing Admin). Registrar, Teacher and a second Registrar created **through `/api/users/create` as the Admin**. All log in. A Teacher cannot create users (403). |
| Extraction | A synthetic extraction returns a signed receipt (`document_status=unknown_template`, as expected for the synthetic layout). |
| Drafts | A draft is created from the signed extraction. Repeating the create returns the same draft. It records one document (receipt sha256) and one page, and places block 1 with **no panel invented**. The machine extraction is stored. |
| Transcription (manual draft) | A document, a page, regular and summer blocks, and **two blocks (panels) on one page**. The five entry fields with a per-row Curriculum Year ("II" and "I" in one block). The **four distinct no-value states**. A failed regular entry plus its summer retake. |
| Reload | Values, blank reasons, retake entries and the server-side verifier all persist on GET |
| Conflict | A second Registrar's stale write → **409** with `current_version`; the first user's change is not overwritten and no audit event is written for the refused write |
| Permissions | A Teacher gets 404 on a Registrar's record. A Teacher's draft reports `can_approve/can_reject: false`, and the Teacher's approve → **403**. A Registrar sees approve on any record. |
| Approval | Refused with 30 problem paths (422). After documenting them, approval succeeds and the approver is recorded by the server. The approved record is **read-only (409)**. |
| Rejection | Refused without a reason (422); succeeds with one; the rejected record is **read-only (409)** |
| Audit | 63 events including every action type; actors are server-side identities |

## 6. Browser checks: NOT performed by me

**Not available here:** no browser-automation tool was available in this session, so I did **not**:
- click through the UI;
- inspect a real browser's network panel;
- test the conflict dialog visually.

The servers were left running for a manual check.

**Manual browser checklist** (use the accounts in `dev_accounts.json`):

1. Open `http://localhost:5173`. In DevTools → Network, filter for `onrender`: **no requests should appear**, and every API call should go to `localhost:5001`.
2. Log in as the Registrar. Open the review page without a file and click "Enter Manually".
3. Add a document and a page. Add a summer session. Set source pages and panels, add entries, and fill Curriculum Year, Subject, CS AVE., Action Taken and Credits Earned.
4. Document one cell in each of the four states. Reload the page and check that everything persists.
5. In a second browser profile, log in as `registrar2`. Edit the same cell in both and save both. Check the "Keep mine / Use theirs" prompts and that Save stays disabled until each is resolved.
6. Approve: check the remaining-items list and its jump links, then approval and the read-only view.
7. Log in as the Teacher: Approve and Reject should be hidden.
8. Open the records already created by the smoke test (approved, rejected): both should be read-only. The ids are in `scratchpad/devtest/smoke_api_result.json`.

## 7. Findings

1. **Wildcard CORS in `app.py` (pre-existing, security).** `ensure_cors_headers` (around line 80) returns `Access-Control-Allow-Origin: <origin>` with **`Allow-Credentials: true`** for **any origin ending in `.vercel.app`**, whatever `CORS_ORIGINS` says. Measured: `https://docuchain-revamp.vercel.app` was allowed although `CORS_ORIGINS` was local-only.
   - **Impact:** any site hosted on Vercel can make credentialed requests to a DocuChain backend and read the responses for cookie-authenticated GETs. That risks exposing student records in production.
   - **Not changed** (outside this task). **Recommended fix:** allow only `CORS_ORIGINS`.
2. **Environment-sensitive tests.** Two tests assert default configuration, so they fail for any developer with a correct isolated `.env`. Recommendation: make them clear or patch the variables they assert.
3. **No supported first-Admin mechanism.** Accounts can only be created by an Admin. Bootstrapping uses the service function directly. Recommendation: a guarded, local-only bootstrap command.
4. **`DOCUCHAIN_RECEIPT_KEY` is still missing from the `.env.example` templates** (from the audit).
5. **`FLASk_RUN_PORT` typo** in the moved Atlas `.env` (not used now).

## 8. Files changed (all uncommitted)

| File | Change |
|---|---|
| `backend/mongodb.py` | Fail-closed guard (`check_mongo_target`, `is_local_mongo_uri`, `mongo_hosts`, `is_production_environment`, `UnsafeMongoTarget`) |
| `backend/test_mongo_target_guard.py` | New, 4 tests |
| `backend/.env` | **New, git-ignored, development only** (generated secrets; local MongoDB) |
| `docs/LOCAL_INTEGRATION_TEST_REPORT.md`, `docs/RESUME_CONTEXT.md` | Report and checkpoint |
| Outside the repository | `scratchpad/devtest/dev_accounts.json`, `smoke_api.py`, `smoke_api_result.json` |
| Git-ignored outputs | `backend/CV/research_runs/verification/*_local*.txt`; the rebuilt `frontend/dist/` (ignored) |

`backend/.env.atlas.disabled` was **not** opened for its values, modified or moved by me.

## 9. Running services and cleanup

| Service | Details |
|---|---|
| MongoDB | Container `docuchain-dev-mongo`, still running (disposable) |
| Backend | `127.0.0.1:5001`, running as a background process of this session; it stops when the session ends |
| Frontend | `127.0.0.1:5173`, same |

**Cleanup when finished:**

```bash
docker stop docuchain-dev-mongo && docker rm docuchain-dev-mongo   # deletes all synthetic test data
```

Restart the servers with the §5 rows 6–7 commands.
