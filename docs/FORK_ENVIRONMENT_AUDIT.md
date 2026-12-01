# Fork Environment and Integration-Test Audit (read-only)

**Date:** 2026-12-01
**Scope:** configuration, git and test readiness of this working tree (`f:\MALJDano\GNHS\docuchain-GNHS`).

**Method:**
- Read source files, `.env.example` templates and git config.
- Listed variable **names** only. **No secret value was read or printed.** The shell was checked only for whether a variable is *set*.
- Nothing was run against any database. No fetch, push or commit; no changes to remotes, `.env` files, credentials or application code; no installs.

Tags: [M] verified in a file or command, [U] unknown (cannot be verified from this machine).

## 1. Existing environment configuration

### 1.1 Where configuration comes from [M]

- **Backend files:** `backend/config.py` and `backend/mongodb.py` load **`backend/.env`**, then **`backend/env.txt`** if present (python-dotenv, or a simple parser that never overrides variables already set).
- **Files present:** **none of `backend/.env`, `backend/env.txt`, `.env`, `frontend/.env`, `frontend/.env.local` exist.** Only `.env.example`, `backend/.env.example` and `frontend/.env.example` (templates).
- **Current shell:** `MONGO_URI`, `JWT_SECRET_KEY`, `DOCUCHAIN_RECEIPT_KEY`, `GEMINI_API_KEY`, `DOCUCHAIN_TEST_MONGO_URI`, `RENDER`, `DOCUCHAIN_ENV`, `ALLOW_EXTERNAL_OCR`, `HF_HUB_OFFLINE` and `VITE_API_URL` are all **unset**.
- **Consequence:** this working tree currently has **no inherited production credentials**. Every backend default points to localhost or development values.

### 1.2 Backend variables (verified from code)

| Variable | Referenced in | Default when unset | Required? |
|---|---|---|---|
| `MONGO_URI` | `config.py`, `mongodb.py`, `test_h2_mongo_integration.py` | `mongodb://localhost:27017/docuchain` | Yes, for a running app |
| *(database name)* | `mongodb.py`: `db = client["docuchaindb-v2"]` | **Hard-coded**; the database name in the URI is **ignored** | — |
| `JWT_SECRET_KEY` | `config.py`; `api/records/receipt.py` (fallback signing key) | development string (known, public in the repo) | Yes (a new value per environment) |
| `DOCUCHAIN_RECEIPT_KEY` | `api/records/receipt.py` | falls back to `JWT_SECRET_KEY`. The development default is refused when `RENDER` or `DOCUCHAIN_ENV=production`; the minimum length is 32. | Recommended |
| `DOCUCHAIN_RECEIPT_MAX_AGE_HOURS` | `receipt.py` | 72 | No |
| `DOCUCHAIN_ENV` | `receipt.py` | unset (= not production) | No |
| `RENDER` | `config.py`, `CV/form137_ocr.py`, `CV/hwr_trocr.py`, `CV/align_to_reference.py`, others | unset | **Leave unset locally.** It switches Render behaviour (cookies, HWR model, thresholds). |
| `JWT_COOKIE_SECURE`, `JWT_COOKIE_SAMESITE`, `JWT_COOKIE_CSRF_PROTECT` | `config.py` | false / Lax / true (local) | No |
| `CORS_ORIGINS` | `config.py` | `http://localhost:5173,http://127.0.0.1:5173,https://docuchain-revamp.vercel.app` | Optional (see §2) |
| `GEMINI_API_KEY` | `api/cv_external/service.py` | unset | No. Used only when `ALLOW_EXTERNAL_OCR=true`. |
| `ALLOW_EXTERNAL_OCR` | `api/cv_external/service.py` | `false` (external OCR disabled) | **Must stay unset or false** |
| `ENABLE_HWR`, `HWR_MODEL`, `HWR_MODEL_OVERRIDE`, `QUANTIZE_HWR`, `ENABLE_PYTORCH_HWR`, `LIGHTWEIGHT_HWR`, `HWR_BASELINE_MODEL`, `FORM137_FINETUNED_MODEL` | `config.py`, `CV/hwr_trocr.py` | HWR on; `trocr-base-handwritten` locally | No |
| `DOCUCHAIN_EXTRACTION_ROLES` | `api/authz.py` | `Admin,Registrar,Teacher` | No |
| `DOCUCHAIN_RECORD_ALL_ACCESS_ROLES`, `DOCUCHAIN_APPROVER_ROLES` | `api/records/service.py` (read through a helper, so not caught by the name scan) | `Admin,Registrar` | No |
| `DOCUCHAIN_ENABLE_MODEL_LAB`, `MODEL_LAB_TRAINING_ENABLED` | `config.py`, `api/model_lab/service.py` | off | **Keep off** (training) |
| `DOCUCHAIN_ALLOW_STUDENT_DATA_TRAINING`, `DOCUCHAIN_DATASET_DIR`, `DOCUCHAIN_WEIGHTS_DIR` | training scripts, `CV/test_model_lab.py` | off / unset | **Keep off** |
| `DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS`, `DOCUCHAIN_EXTRACTION_QUEUE_TIMEOUT_S`, `DOCUCHAIN_CV_THREADS`, `DOCUCHAIN_TORCH_THREADS`, `DOCUCHAIN_DETECTION_LONG_EDGE`, `DOCUCHAIN_MAX_ORIGINAL_LONG_EDGE`, `MAX_UPLOAD_MB`, `RENDER_MAX_IMAGE_DIM`, `ENABLE_EASYOCR_ON_RENDER`, `TESSERACT_CMD` | config / CV | sensible local defaults | No |
| `PORT` | `app.py` | 5001 | No |
| `WEB_CONCURRENCY`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT` | `gunicorn.conf.py` | — | Deployment only |
| `DOCUCHAIN_TEST_MONGO_URI` | `test_h2_mongo_integration.py` | unset, so the tests skip | For integration tests only |
| `OMP_NUM_THREADS` | `CV/research/dataset_assessment.py` | — | Research only |

**Template coverage:** the `.env.example` templates declare `MONGO_URI`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, `JWT_COOKIE_*`, `GEMINI_API_KEY`, and (in backend) `ENABLE_HWR`, `HWR_MODEL`, `HWR_MODEL_OVERRIDE`, `QUANTIZE_HWR` and `ALLOW_EXTERNAL_OCR`. **`DOCUCHAIN_RECEIPT_KEY` is not in any template** [M], so it is easy to forget.

**Flask `SECRET_KEY`:** not set anywhere [M]. The app uses only `JWT_SECRET_KEY`; no Flask session secret is configured.

### 1.3 Frontend variables [M]

| Variable | Referenced in | Behaviour |
|---|---|---|
| `VITE_API_URL` | `src/shared/lib/axios/apiBaseUrl.js` | **Production build:** falls back to `https://docuchain-backend-v2.onrender.com` when unset. **Development:** required and must be a local host, otherwise every request is blocked (H3 safety). |
| `VITE_ALLOW_REMOTE_API` | `apiBaseUrl.js` | Development opt-in for a remote **isolated** server only |

## 2. Potential inherited production connections

| # | Connection | Where | Risk |
|---|---|---|---|
| P1 | **MongoDB Atlas cluster** (`…mongodb.net`, from the template host pattern) | `.env.example` hosts; the real URI is supplied by whoever creates `backend/.env` | **High** if someone copies the production `.env`: the database name is **hard-coded `docuchaindb-v2`**, so *any* URI on the production cluster opens the **production database**. A different database name in the URI does **not** isolate. |
| P2 | Production backend `https://docuchain-backend-v2.onrender.com` | `apiBaseUrl.js` (production build fallback); `test_auth_login.py` (a static string check only) | **Low in development** (blocked). **High for a production build** of the fork without `VITE_API_URL`: it would call the original production API. |
| P3 | Production frontend origin `https://docuchain-revamp.vercel.app` | `config.py` default `CORS_ORIGINS`; `backend/.env.example`; tests (string checks) | Medium: a local backend accepts browser calls from the production frontend origin by default. Set `CORS_ORIGINS` to local only. |
| P4 | **Google Gemini** (external OCR) | `api/cv_external/service.py`, `google-genai` | Off unless `ALLOW_EXTERNAL_OCR=true` **and** `GEMINI_API_KEY` are set. Must stay off: it would send student images externally. |
| P5 | **Hugging Face Hub** (model download) | `CV/hwr_trocr.py`, `from_pretrained(...)` | Downloads TrOCR weights on first use unless cached. Both `trocr-base-handwritten` and `trocr-small-handwritten` **are cached** locally [M]. Set `HF_HUB_OFFLINE=1` to guarantee no network. No student data is sent. |
| P6 | Render deployment | No `render.yaml`, `Procfile` or Dockerfile in the repo [M]; `gunicorn.conf.py` only | Render's auto-deploy source repo and branch are configured **in the Render dashboard** [U]. If Render is connected to this repo's `main`, a push would deploy. |
| P7 | Vercel deployment | `frontend/vercel.json` holds SPA rewrites only | The Vercel project link is configured in the dashboard [U]; same push-deploy risk |
| P8 | GitHub Actions | **No `.github/` directory** [M] | No workflow can deploy or read secrets from this tree |
| P9 | Cloud storage / other SDKs | None found: no boto3, cloudinary, firebase or azure in the requirements [M] | — |

## 3. Git configuration [M]

| Item | Value |
|---|---|
| Current branch | `main`, tracking `origin/main` |
| `origin` | `https://github.com/MALJDano/docuchain-GNHS.git` (fetch and push; no embedded credentials) |
| `upstream` remote | **none configured** |
| Custom push URL or hooks | none (only `.sample` hooks) |
| Is this the fork? | **Cannot be confirmed offline** [U]. The repository is under the `MALJDano` account, and its history has several team authors ("Add files via upload" commits), which suggests a personal copy or fork of the team repo. GitHub's fork relationship and the original repo's name are server-side; `gh` is not installed and fetching was not allowed. |
| Can a workflow deploy to production? | **Not from GitHub Actions** (none exist). A **platform auto-deploy (Render / Vercel) from a pushed branch is possible but unverifiable here** [U]. |

**Uncommitted state:** the working tree holds substantial uncommitted work (Phase 0 to pre-H4). Nothing has been pushed.

## 4. Isolation checklist

| Setting | Fork / dev value | Why |
|---|---|---|
| **Application `MONGO_URI`** | **Replace**, using a separate server: a local `mongod` or a Docker container. **Never the production Atlas cluster**, even with another database name (P1). | Hard-coded database name |
| **`DOCUCHAIN_TEST_MONGO_URI`** | **New**: a disposable server, and a **different string** from `MONGO_URI` (the test refuses identical strings), e.g. `mongodb://127.0.0.1:27017` while the app uses `mongodb://localhost:27017`, or a second container. The test creates and drops `docuchain_test_<random>`. | Integration tests only |
| **`DOCUCHAIN_RECEIPT_KEY`** | **Replace**: a new random value of 32+ characters. Never the production key. | Receipts signed with production keys would be accepted cross-environment |
| **`JWT_SECRET_KEY`** | **Replace**: a new random value of 32+ characters | Tokens from one environment must not validate in another |
| Flask `SECRET_KEY` | Not used | — |
| `GEMINI_API_KEY` | **Leave unset** | External OCR off |
| `ALLOW_EXTERNAL_OCR` | **Leave unset / `false`** | — |
| `CORS_ORIGINS` | **Set** `http://localhost:5173,http://127.0.0.1:5173` | Removes the production frontend origin (P3) |
| `RENDER`, `DOCUCHAIN_ENV` | **Leave unset** | Local behaviour |
| `JWT_COOKIE_SECURE` / `SAMESITE` / `CSRF_PROTECT` | Defaults are fine locally (false / Lax / true) | — |
| `HF_HUB_OFFLINE` | **Set `1`** (models are cached) | No network |
| Model Lab and training flags | **Leave off** | No training |
| **Frontend `VITE_API_URL`** | **Set** `http://localhost:5001` in `frontend/.env` | Required in development; for any fork *build*, it must point to the fork's own backend (P2) |
| HWR / resource tuning | Unchanged | Safe defaults |

The new secrets can be generated with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Store them only in the local `.env`, which is git-ignored; verify with `git check-ignore backend/.env`.

## 5. Safe local testing instructions (not executed)

**Prerequisite:** an isolated MongoDB. `mongod` and `mongosh` are **absent**; **Docker is present** (whether the daemon is running was not checked). For example, with approval:

```bash
docker run -d --name docuchain-dev-mongo -p 127.0.0.1:27017:27017 mongo:7   # pulls an image (= new software; needs approval)
```

**A. Backend regression (no database needed):** every test patches the repositories or only reads files, and with `MONGO_URI` unset the client points at localhost, so **the suite cannot reach production** [M: 232 passed earlier with nothing set].

```bash
cd <repo>; export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1
backend/.venv-research/Scripts/python -m pytest -q backend/test_auth_login.py backend/test_landing.py backend/test_cv_resilience.py \
  backend/test_phase0_security.py backend/test_phase1_model_lab_isolation.py backend/test_phase1_resources.py \
  backend/CV/test_pipeline.py backend/CV/test_historical_enhancement.py backend/CV/test_phase0_integrity.py \
  backend/CV/test_dual_resolution.py backend/CV/test_template_registry.py backend/CV/test_model_lab.py \
  backend/CV/test_ocr_path_optimization.py backend/CV/test_phase1d_guards.py backend/test_h1_records.py \
  backend/test_h2_records_safeguards.py backend/test_h2_mongo_integration.py backend/test_h3_academic_tables.py \
  backend/test_h3_academic_structure.py backend/test_pre_h4_corrections.py
```

**Before running, make sure `backend/.env` does not contain a production `MONGO_URI`.** The tests do not write to the database, but `import app` creates a client from it.

**B. MongoDB integration tests (disposable server only):**

```bash
DOCUCHAIN_TEST_MONGO_URI=mongodb://127.0.0.1:27017 backend/.venv-research/Scripts/python -m pytest -v backend/test_h2_mongo_integration.py
```

It skips if the variable is unset, equal to `MONGO_URI`, or the server is unreachable.

**C. Backend server:**
1. Create `backend/.env` with the §4 values.
2. Run:

   ```bash
   cd backend && HF_HUB_OFFLINE=1 .venv-prod/Scripts/python -m flask --app app run --host 127.0.0.1 --port 5001
   ```

**Use `flask run --host 127.0.0.1`, not `python app.py`.** `app.py`'s `__main__` binds `0.0.0.0` with `debug=True`, which would expose the interactive debugger to the local network.

**D. Seed a staff user (disposable database only):**
- **There is no seed script** [M], and accounts can only be created by an Admin through `/api/users/create`.
- The first Admin must be inserted directly into the **local** `docuchaindb-v2.users`: `email`, `password` (a werkzeug `generate_password_hash`), `role: "Admin"`, `is_active: true`, plus any other fields `api/users` expects.
- A script for this needs approval; none has been written.

**E. Frontend:**
1. `frontend/.env` must contain `VITE_API_URL=http://localhost:5001`.
2. Run:

   ```bash
   cd frontend && npm run dev                   # http://localhost:5173 (matches local CORS)
   node --test src/features/document-digitization/lib/recordMapping.test.mjs src/shared/lib/axios/apiBaseUrl.test.mjs
   npx vite build                               # production build: falls back to the PRODUCTION API if VITE_API_URL is unset (P2)
   ```

**F. Browser smoke test (synthetic documents only):**
1. Log in as the seeded Admin.
2. Open Review **without a file**, choose "Enter Manually", and check that the draft appears in local Mongo only.
3. Add a document, a page, a regular year and a summer session; add rows; fill all five entry fields.
4. Document the four blank states; place an OCR reading (needs an extraction of a **synthetic** image, e.g. `backend/CV/research_runs/datasets/synthetic_v1`).
5. Reload, and check that everything persists.
6. Open the same record in a second browser profile, edit the same cell, and check the conflict dialog.
7. Approve, and check that the record becomes read-only.
8. Log in as a Teacher, and check that Approve and Reject are hidden.

## 6. Missing infrastructure or credentials

1. **A local or disposable MongoDB server.** `mongod` is not installed; Docker is available but pulling `mongo:7` needs approval.
2. **Development secrets:** a new `JWT_SECRET_KEY` and `DOCUCHAIN_RECEIPT_KEY`. No `.env` exists yet.
3. **A seed Admin account** in the disposable database (no script).
4. **Fork identity confirmation:** the original repository's name and whether Render or Vercel are linked to `MALJDano/docuchain-GNHS` (check the dashboards).
5. **Synthetic test images** for extraction smoke tests. The synthetic dataset exists under the git-ignored `research_runs/`. **Never use the student HEIC files** in the repo root or `backend/CV/Images`.

## 7. Remaining risks

| Risk | Mitigation |
|---|---|
| Copying the original `backend/.env` into the fork connects the fork to the **production database** (hard-coded database name) | Never copy it; build `backend/.env` from the template with new values. Optional code change, after approval: make the database name configurable, or refuse to start when `MONGO_URI` is remote and `DOCUCHAIN_ENV` is not `production`. |
| A fork **production build** without `VITE_API_URL` calls the original production API | Always set `VITE_API_URL` for fork builds. Optional: drop the fallback for non-official builds. |
| Pushing `main` may auto-deploy through a Render or Vercel link [U] | Check the dashboards before any push; work on a non-deployed branch |
| `python app.py` exposes the debugger on `0.0.0.0` | Use `flask run --host 127.0.0.1` |
| Default `CORS_ORIGINS` includes the production frontend | Set local origins |
| `DOCUCHAIN_RECEIPT_KEY` is missing from the templates | Add it to the local `.env` manually; optionally add the name to the templates (docs change, after approval) |
| Student photos are present in the working tree (root `IMG_*.HEIC`, `backend/CV/Images`) and in git history | Do not upload or process them; the history decision is still open |
| Large uncommitted working tree | Back it up or commit to a feature branch before any environment switching |
