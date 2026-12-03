# Vercel Services Deployment Audit (read-only)

Date: 2026-12-02. Scope: whether DocuChain can run as one Vercel project with a Flask service and a Vite service.

**What was done:** files were read only. No `vercel.json` was created or changed. No application code, `.env` files or Git remotes were changed. Nothing was installed, committed, pushed or deployed. No dashboard settings were touched and no database was contacted. No secret values were read or shown. Images under `backend/CV/Images/` and the repo-root `IMG_19xx.HEIC` files were not opened; only their names and sizes were listed.

**Tags:** [V] verified in this repository. [D] taken from Vercel's documentation, read on 2026-12-02. [U] could not be verified offline and needs a preview deployment or a dashboard check.

---

## 0. Summary

| # | Finding | Severity |
|---|---|---|
| B1 | **The extraction endpoint needs the Tesseract binary.** Vercel's Python runtime does not document a way to install system packages. Container services, which could install it, are in beta and need Secure Compute or Static IPs [D]. Without Tesseract, `/api/form137/extract` raises `EngineUnavailable` [V]. | **Blocker for OCR** |
| B2 | **A production frontend build falls back to `https://docuchain-backend-v2.onrender.com`** when `VITE_API_URL` is unset or empty [V]. Relative `/api` calls need a code change. | **Blocker** |
| B3 | **The backend service folder is about 581 MB**, of which `CV/Images/` is about 537 MB of tracked student photographs [V]. Vercel does not tree-shake Python and limits a Python bundle to 500 MB [D]. Without `excludeFiles`, the build fails or ships student records inside the function. | **Blocker / privacy** |
| B4 | **Template registration reads six real filled Form 137 photographs at runtime** (`CV/Images/IMG_0957/0958/0961/0965/0971/0981.HEIC`) [V]. They would have to be shipped in the function. This is the same privacy issue noted for Phase 1D. | **Needs your decision** |
| B5 | **`backend/requirements.txt` is the research profile.** It includes torch, transformers, scikit-learn and both `opencv-python` and `opencv-python-headless`. Vercel installs `requirements.txt` by default [D], which would exceed 500 MB. The lean profile is `requirements-prod.txt` [V]. | **Blocker** |
| H1 | Production behaviour is keyed on the `RENDER` env var: Secure cookies, the production MongoDB guard, receipt-key refusal and low-memory CV tuning [V]. On Vercel `RENDER` is unset, so `DOCUCHAIN_ENV=production` and the cookie variables must be set explicitly. | High |
| H2 | The MongoDB database name is hard-coded as `docuchaindb-v2` [V]. Any preview that uses the production cluster URI writes to the production database. | High |
| H3 | Vercel rejects request bodies over 4.5 MB by default (a 20 MiB beta exists) [D]. The backend allows 25 MB uploads (`MAX_UPLOAD_MB`) [V]. | Medium |
| H4 | `JWT_SECRET_KEY` silently falls back to a public development default. Unlike the receipt key, it is **not refused in production** [V]. | Medium |
| H5 | `GET /api` returns the full route map without authentication [V]. | Low |
| OK | Every backend blueprint already uses an `/api/...` prefix, and every frontend call uses `/api/...` paths [V]. Vercel passes the original path to the service unchanged [D]. **No route changes are needed.** | — |
| OK | **No service binding is needed.** The backend makes no calls to the frontend, and the frontend calls the backend only from the browser through public rewrites [V]. | — |

**Recommendation:** the Vercel Services layout itself is straightforward. Choose how OCR will run (B1) and handle the image privacy issue (B3 and B4) before any deployment. Some options in §10 keep OCR off Vercel.

---

## 1. Actual repository architecture [V]

```
docuchain-GNHS/
├── frontend/          Vite 8 + React 19 SPA (npm, package-lock.json), output dist/
│   └── vercel.json    SPA fallback only: /(.*) -> /index.html
├── backend/           Flask app (APIFlask 3.1 subclass of Flask), entry app.py -> `app`
│   ├── app.py         registers blueprints, CORS, JWT, error handlers
│   ├── config.py      env loading (.env / env.txt), CORS allowlist, JWT cookie config
│   ├── mongodb.py     MongoClient at import, fixed DB "docuchaindb-v2", non-prod remote-URI guard
│   ├── api/*          auth, users, requests, requestor, landing, cv (form137), cv_external, records, model_lab
│   ├── CV/            OCR pipeline (OpenCV, Pillow/pillow_heif, pytesseract, optional TrOCR)
│   │   ├── regions_*.json      used at runtime
│   │   ├── Images/             ~537 MB, tracked, real photographs (6 used as registration references)
│   │   ├── weights/, fonts/, training/, research/   not used by the production API
│   ├── gunicorn.conf.py   Render settings (timeout 120 s, 1 worker, 4 threads)
│   └── requirements*.txt  full (research) / prod / research / train profiles
├── docs/
├── IMG_1976..1994.HEIC    tracked at the repository root (about 40 MB, photographs)
└── package-lock.json      empty root lock file (no root package.json)
```

- **Only two services exist.** There is no worker, cron job, queue or third process. The Model Lab is a blueprint that is off by default, not a separate service.
- **Backend routes and prefixes:**

| Blueprint | Prefix |
|---|---|
| auth | `/api/auth` |
| users | `/api/users` |
| requests | `/api/requests` |
| requestor | `/api/requestor` |
| landing | `/api/landing` |
| cv | `/api/form137` |
| records | `/api/form137/records` |
| cv_external | `/api/cv-external` |
| model_lab | `/api/model-lab` (only when `DOCUCHAIN_ENABLE_MODEL_LAB=true`) |
| route listing | `GET /api` |

- **Frontend API client:** a single axios instance in `frontend/src/shared/lib/axios/api.client.js` with `withCredentials: true`. It sends a Bearer token from `localStorage` and uses CSRF cookie `csrf_access_token` with header `X-CSRF-TOKEN`. There are no direct `fetch()` calls. The only external URL is a placeholder avatar image.
- **Base URL resolution** (`frontend/src/shared/lib/axios/apiBaseUrl.js`):
  - Production build: `VITE_API_URL || "https://docuchain-backend-v2.onrender.com"`.
  - Development: `VITE_API_URL` is required and must point to a local host.
- **Authentication:**
  - Flask-JWT-Extended reads tokens from both headers and cookies. The access token lasts 1,500 minutes.
  - Login (`/api/auth/login`, `/api/requestor/...`) returns the token in the body and also sets access cookies. Refresh cookies are not used.
  - Cookie flags come from `JWT_COOKIE_SECURE`, `JWT_COOKIE_SAMESITE` and `JWT_COOKIE_CSRF_PROTECT`. When unset, the defaults are `Secure` only if `RENDER` is set, `SameSite=None` if Secure (otherwise `Lax`), and CSRF protection `true`.
- **CORS:** an exact-origin allowlist from `CORS_ORIGINS`, validated by `config.parse_cors_origins`, with wildcards and patterns rejected. The default value includes `localhost:5173`, `127.0.0.1:5173` and `https://docuchain-revamp.vercel.app`. Credentials are allowed only for listed origins.
- **Receipts** (`api/records/receipt.py`):
  - Signed with HMAC from `DOCUCHAIN_RECEIPT_KEY` (at least 32 characters), falling back to a value derived from `JWT_SECRET_KEY`.
  - The development default is refused in production, where production means `RENDER` is set or `DOCUCHAIN_ENV=production`.
  - Maximum age is `DOCUCHAIN_RECEIPT_MAX_AGE_HOURS` (default 72).
- **MongoDB** (`mongodb.py`):
  - The URI comes from `MONGO_URI`. The database name is fixed in code as `docuchaindb-v2`.
  - At import, the module refuses any non-local URI unless the process counts as production.
  - The client is created when the module loads.
- **Service-to-service calls and hard-coded hosts:**
  - The backend makes no calls to the frontend.
  - It calls Google Gemini only when `ALLOW_EXTERNAL_OCR=true`, which is off by default.
  - Hugging Face is contacted only when TrOCR loads, and torch is not in the prod profile.
  - Hard-coded hosts: the Render URL in `apiBaseUrl.js`, and `docuchain-revamp.vercel.app` in the CORS default and `.env.example`.
- **Temporary files:** the CV service uses `tempfile.TemporaryDirectory`, which is compatible with Vercel's writable `/tmp` [D]. No other runtime writes were found in the API path.
- **Current deployment configuration:**
  - The repository has no `render.yaml`, `Procfile`, Dockerfile, `.vercelignore` or GitHub Actions.
  - Render and Vercel links are set only in the dashboards [U].

## 2. Proposed service names

| Service | Root | Verdict |
|---|---|---|
| `frontend` | `frontend/` | Appropriate. It matches the folder. |
| `backend` | `backend/` | Appropriate. Flask runs as a Python (WSGI) function: Vercel looks for a Flask instance named `app` in `app.py` [D], and `backend/app.py` exports `app` (an APIFlask object, which is a Flask subclass) [V]. Whether Vercel detects the APIFlask subclass, how it sets `sys.path` for `import api.*` and `import config`, and the working directory inside a service root are [U]. Confirm these on the first preview. |

No third service is needed.

## 3. Proposed public rewrites and paths

| Public path | Service | Path the code sees |
|---|---|---|
| `/api/*` | `backend` | Unchanged, for example `/api/auth/login`. Vercel says "The service receives the original request path" [D]. |
| `/*` (everything else) | `frontend` | Static `dist/` files. Unknown paths fall back to `index.html` for client-side routing. |

- No prefix stripping or `path` rewriting is needed, because the Flask routes already start with `/api`.
- The bare path `/api` (the route listing) is deliberately **not** routed to the backend. The `/api/(.*)` pattern does not match `/api` itself, so that path reaches the SPA's 404 page (see H5).
- Rewrites are evaluated in order, and "routing into a service is final" [D]. An unknown `/api/...` path therefore gets Flask's JSON 404, not the SPA.

## 4. Service bindings

**None are required.** Vercel defines a binding as a way for *server-side* code in one service to call another service privately [D]. DocuChain has no server-side caller: the Vite app is static, and only the browser calls the backend, through the public `/api` rewrite. Adding a binding would grant access nobody uses.

## 5. Required code changes (proposal, not implemented)

| # | Change | Files | Why |
|---|---|---|---|
| C1 | Production build defaults to **same-origin relative URLs** (empty `baseURL`). Remove the `PRODUCTION_API_URL` Render fallback. Accept `VITE_API_URL` only when it is set deliberately. Update `apiBaseUrl.test.mjs`. | `frontend/src/shared/lib/axios/apiBaseUrl.js` and its test | B2. Without this, the deployed frontend silently calls the original Render backend. |
| C2 | Choose an OCR runtime strategy (§10 Q1). For the bundled-binary option: build-time packaging of a static `tesseract` and `eng.traineddata`, plus `TESSERACT_CMD` and `TESSDATA_PREFIX`. | build script and `CV/form137_ocr.py` (already honours `TESSERACT_CMD`) | B1 |
| C3 | Move the registration references out of `CV/Images/` into a small dedicated folder, for example `CV/references/`. Ideally replace them with structure-only (blank or redacted) references, as in Phase 1D. | `CV/template_selection.py`, `CV/form137_ocr.py` (`_find_reference_file`), `regions_*.json` | B3, B4. It also makes `excludeFiles` simple. |
| C4 | Give Vercel a lean dependency manifest. For example, add `backend/pyproject.toml` (or swap the profiles) built from `requirements-prod.txt`, and pin the Python version. Remove the conflicting `opencv-python` / `opencv-python-headless` pair if `requirements.txt` stays the Vercel input. | `backend/` | B5. **This may affect Render**, which presumably installs `requirements.txt` [U]. |
| C5 | Replace the `RENDER` checks with a platform-neutral flag. Production keys on `DOCUCHAIN_ENV=production`, and low-memory CV tuning keys on something like `DOCUCHAIN_LOW_RESOURCE=true`. Keep `RENDER` as an alias. | `config.py`, `mongodb.py`, `receipt.py`, `CV/*.py` | H1. The alternative of setting `RENDER=1` on Vercel works but is misleading. |
| C6 | Refuse the development default `JWT_SECRET_KEY` in production, as `receipt.py` already does for receipts. | `config.py` | H4 |
| C7 | Optional: a configurable database name (`MONGO_DB_NAME`) so previews can use a separate database. | `mongodb.py` | H2 |
| C8 | Frontend pre-check of upload size (under 4.5 MB, or the beta limit). Set `MAX_UPLOAD_MB` to match. | `UploadPage.jsx` / `useDigitize.js` | H3. Otherwise oversized scans get Vercel's raw 413. |
| C9 | Restrict `GET /api` (route listing) to development or Admin users. | `app.py` | H5 |
| C10 | Add a root `.vercelignore` covering `.env*`, `env.txt`, `.venv*`, `**/CV/Images/**`, `*.HEIC`, `research_runs/`, `__pycache__/`. | repo root | A `vercel` CLI deploy from this machine would upload the untracked `backend/.env`, `backend/.env.atlas.disabled` and venvs. Git deploys only see tracked files. |
| C11 | Optional: `maxPoolSize` and `serverSelectionTimeoutMS` on `MongoClient`. | `mongodb.py` | Serverless instances each open a pool, and Atlas has per-tier connection limits. |

## 6. Environment variables by service

Do not reuse values from the original deployment's `.env`. Generate new secrets for this project. Set Production and Preview scopes separately in the Vercel dashboard. Whether variables can be scoped per service in the new `services` model is not documented [U], so assume project variables are visible to both services' builds.

**backend**

| Variable | Production | Preview | Notes |
|---|---|---|---|
| `DOCUCHAIN_ENV` | `production` | `production` (until C5/C7) | Needed for the Mongo guard to accept a remote URI and for the receipt and default-secret refusals |
| `MONGO_URI` | production Atlas URI | **a separate cluster** (the DB name is hard-coded, H2) | Never shown. Atlas network access must allow Vercel's dynamic egress IPs. |
| `JWT_SECRET_KEY` | new, at least 32 characters | different value | H4 |
| `DOCUCHAIN_RECEIPT_KEY` | new, at least 32 characters | different value | Not in any `.env.example` template [V] |
| `JWT_COOKIE_SECURE` | `true` | `true` | Default is `false` without `RENDER` (H1) |
| `JWT_COOKIE_SAMESITE` | `Lax` | `Lax` | Same-origin now. `None` is no longer needed. |
| `JWT_COOKIE_CSRF_PROTECT` | `true` (recommended, test first) | `true` | Same-origin means axios now sends `X-CSRF-TOKEN` automatically [U, test] |
| `CORS_ORIGINS` | `https://docuchain-revamp.vercel.app` (and the custom domain, if any) | same | Must be set, or the default adds the localhost origins. Same-origin calls do not need CORS. **Do not add preview origins.** |
| `ALLOW_EXTERNAL_OCR` | `false` | `false` | Default |
| `DOCUCHAIN_ENABLE_MODEL_LAB` | `false` | `false` | Default |
| `MAX_UPLOAD_MB` | `4` | `4` | H3 |
| `DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS` | `1` | `1` | Per instance only |
| `ENABLE_HWR` / `HF_HUB_OFFLINE` | per OCR decision; `HF_HUB_OFFLINE=1` | same | No torch in the prod profile |
| `TESSERACT_CMD`, `TESSDATA_PREFIX` | only with the bundled-binary option | same | B1 |
| `RENDER` or `DOCUCHAIN_LOW_RESOURCE` | per C5 decision | same | H1 |
| `GEMINI_API_KEY` | unset | unset | Only with institutional authorization |

**frontend**

| Variable | Value |
|---|---|
| `VITE_API_URL` | **Unset** after C1 (relative `/api`). Before C1, unset falls back to Render (B2). |
| `VITE_ALLOW_REMOTE_API` | Unset. It is development-only. |

Vite embeds only `VITE_*` variables that the code references, so backend secrets do not enter `dist/` unless someone gives a secret a `VITE_` prefix. Check the build output (§9 step 4).

## 7. Build and runtime requirements

| | frontend | backend |
|---|---|---|
| Install | `npm ci` (lock file present) | pip/uv from the lean manifest (C4) |
| Build | `npm run build` (`vite build`) | none |
| Output / entry | `dist/` | `app.py` → `app` (WSGI) |
| Runtime | static CDN | Python 3.12 default; 3.13 and 3.14 available [D]. The local venvs use 3.14 bytecode. Pin a version explicitly. |
| Limits [D] | — | Bundle 500 MB uncompressed. Request body 4.5 MB. Duration up to 300 s (Hobby) or 800 s (Pro). Memory 2 GB (Hobby) or up to 4 GB (Pro), set in the dashboard. `/tmp` up to 500 MB. Read-only filesystem otherwise. |
| Suggested `maxDuration` | — | 120 s, matching the current gunicorn timeout |
| System binaries | — | **Tesseract 5 with `eng` data is required for OCR (B1)** |
| Unused by the API | — | `CV/Images/**` except the references, `CV/research*`, `CV/training/**`, `CV/weights/**`, `CV/fonts/**`, tests, venvs |

Concurrency note: the extraction semaphore in `api/cv/service.py` limits one instance only. On Vercel several instances can run at once, so it is not a global limit.

## 8. Security risks and compatibility issues

1. **Original-backend fallback (B2).** A build without `VITE_API_URL` points at Render production. Fix with C1, then verify the built bundle contains no `onrender.com`.
2. **Student images in the function bundle (B3, B4).** Even if the build fits, uploading `CV/Images/` to a hosted function distributes real academic records. Excluding it is mandatory. The six reference photos remain an open decision.
3. **CORS.** The exact-origin allowlist stays valid. With same-origin routing the browser does not need CORS at all, so the list can shrink to the production origin. **Preview URLs must not be added**, and patterns cannot be added anyway (rejected by `parse_cors_origins`). Same-origin preview calls already work without them.
4. **Cookies.** Over HTTPS on one origin, `Secure=true` with `SameSite=Lax` is correct. This removes the need for `SameSite=None`, which the cross-site Render setup required. Cookies set by the Render backend for `onrender.com` do not carry over, so users log in again.
5. **CSRF.** When sending to another origin, axios leaves out the `X-CSRF-TOKEN` header by default. That is likely why `.env.example` recommends `CSRF_PROTECT=false` for production. Under same-origin the header is sent automatically, so `true` becomes feasible. Note that a Bearer header from `localStorage` is also accepted, and header tokens are not CSRF-protected.
6. **Production detection (H1).** If `DOCUCHAIN_ENV` is missing on Vercel, three things happen: the Mongo guard refuses an Atlas URI (startup fails safely), cookies are not Secure, and the receipt module accepts the development key. The last two fail silently.
7. **Preview to production data (H2).** Previews with the production `MONGO_URI` write to `docuchaindb-v2` in production. Scope `MONGO_URI` to Production only, and use a separate cluster for Preview, or no backend for Preview.
8. **Receipts across backends.** A receipt issued by Render does not verify on Vercel unless both use the same key. Do not share keys. Users just re-run extraction after cut-over (drafts are created right after extraction anyway).
9. **Secrets in deploy uploads (C10).** Git-based deploys are safe. `vercel deploy` from this working copy is not, until a `.vercelignore` exists.
10. **Public route map (H5)** and the **`print("CORS_ORIGINS:")`** startup log. The latter prints origins only, no secrets, which is acceptable.
11. **The repo already holds photographs in Git history** (root `IMG_19xx.HEIC`, `CV/Images/**`). Vercel clones the repository for every build. This is not new exposure, but it is another copy on a third-party platform. Remediation remains the authorized-administrator task described in the Phase 0 report.

## 9. Recommended deployment and testing sequence

1. **Decide** the questions in §10 (OCR runtime, reference images, project and domain).
2. **Implement** C1, C3, C4, C5, C6, C10 (and C8, C9) on a branch that is not deployed. Run the existing backend tests and `node --test` for `apiBaseUrl`.
3. **Create a new Vercel project** from the repo root, using the `services` model. The existing project probably uses Root Directory `frontend/`, where a root `vercel.json` is ignored [U]. Do not repoint `docuchain-revamp` yet. Add a root `vercel.json` (§11) on the branch only.
4. **Preview deploy, frontend checks:**
   - `dist/` contains no `onrender.com`, no `mongodb`, and no `JWT` or receipt values.
   - SPA deep links such as `/requestor/requests` load.
5. **Preview deploy, backend checks** (with the preview database, or no `MONGO_URI` set, to confirm the guard fails closed):
   - The function bundle is under 500 MB and contains no `CV/Images` files except the agreed references.
   - Import succeeds, `/api/landing` returns 200, `/api/auth/me` returns 401 without a token, and `/api` is not routed.
   - Login sets `Secure; SameSite=Lax` cookies.
6. **OCR smoke test** with a synthetic or dummy page only, never a student record: the Tesseract path, duration under `maxDuration`, memory, and a 4.5 MB upload boundary.
7. **Security checks:**
   - A cross-origin request from an unlisted origin gets no `Access-Control-Allow-Origin` header.
   - A receipt from another environment is rejected.
   - CSRF behaves as configured.
8. **Production:** set Production-scope variables (new secrets), deploy, then repeat steps 4–7 against the production URL.
9. **Cut over the domain** (`docuchain-revamp.vercel.app` or a custom domain) only after step 8. Keep Render running unchanged until the Vercel backend is confirmed, then decide on Render separately.

## 10. Open questions requiring your approval

1. **OCR runtime (B1).** Which option?
   - (a) Bundle a static Tesseract binary in the Python function. Free, but fragile; needs C2 and testing.
   - (b) Container service. Beta, needs Secure Compute or Static IPs.
   - (c) Keep OCR on a non-Vercel host and proxy `/api/form137/extract` to it. This needs a **new** host, not the original Render production, plus a shared receipt key.
   - (d) Deploy without OCR at first: records, review and auth only, with extraction returning 503.
2. **Reference images (B4).** May the six filled reference photographs be shipped in a Vercel function, or must structure-only references (Phase 1D) exist first?
3. **Which Vercel project and domain?** Is `docuchain-revamp.vercel.app` linked to *this* repository (`MALJDano/docuchain-GNHS`) or to the original team repository? Should the Services deployment be a new project? Pushing C1 to a branch that the existing frontend-only project builds would break it.
4. **Render.** Does Render build from this repository's `main`, and does it install `requirements.txt`? This determines whether C4 can change `requirements.txt` or must add a separate manifest.
5. **Plan tier.** Hobby or Pro? This sets memory (2 GB vs 4 GB), `maxDuration`, and access to the 20 MiB request-body beta.
6. **Preview database.** A separate Atlas cluster for previews, C7 (configurable DB name), or previews without a database?
7. **`RENDER` dependency (C5).** Refactor to a neutral flag (recommended), or set `RENDER=1` on Vercel as a stop-gap?
8. **CSRF.** Enable `JWT_COOKIE_CSRF_PROTECT=true` once same-origin is confirmed?

## 11. Proposed final `vercel.json` (repository root, not created)

The `services` and top-level `rewrites` syntax follow Vercel's docs. Three points are [U] and must be confirmed on the first preview:

- whether `functions` keys and globs inside a service resolve relative to that service's `root`;
- whether `includeFiles` re-includes files that `excludeFiles` removed;
- whether `"entrypoint": "app:app"` is accepted for a WSGI Flask app, or whether it should be omitted for auto-detection.

`includeFiles` assumes C3 has moved the references to `CV/references/`. Without C3, the exclusion of `CV/Images/**` breaks template registration.

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "services": {
    "frontend": {
      "root": "frontend/",
      "framework": "vite",
      "installCommand": "npm ci",
      "buildCommand": "npm run build",
      "outputDirectory": "dist",
      "rewrites": [
        { "source": "/(.*)", "destination": "/index.html" }
      ]
    },
    "backend": {
      "root": "backend/",
      "entrypoint": "app:app",
      "functions": {
        "app.py": {
          "maxDuration": 120,
          "excludeFiles": "{CV/Images/**,CV/research/**,CV/research_runs/**,CV/training/**,CV/weights/**,CV/fonts/**,CV/__pycache__/**,**/__pycache__/**,.venv*/**,**/*.HEIC,**/*.heic,test_*.py,CV/test_*.py,.env*,env.txt,.pytest_cache/**,requirements-research.txt,requirements-train.txt}",
          "includeFiles": "CV/references/**"
        }
      }
    }
  },
  "rewrites": [
    { "source": "/api/(.*)", "destination": { "service": "backend" } },
    { "source": "/(.*)", "destination": { "service": "frontend" } }
  ]
}
```

- `frontend/vercel.json` holds the same SPA fallback and can stay for the existing project. Whether a nested `vercel.json` inside a service root is read under `services` is [U].
- If the OCR strategy is (b) container, the backend gets `"runtime": "container"` with a Dockerfile `entrypoint`, and the `functions` block goes away.
- If the strategy is (c) external OCR host, a rewrite for `/api/form137/extract` to that host is added **before** `/api/(.*)`. Its URL must be the new host, never `docuchain-backend-v2.onrender.com`.
- No `bindings` are included (§4).
