# Hardening Stage: CORS, Environment-Independent Tests, First-Admin Bootstrap

**Date:** 2026-12-01
**Status:** implemented and tested locally. All changes are uncommitted. Nothing was pushed or deployed, git remotes and deployment settings are unchanged, and Atlas was never contacted. Only synthetic accounts were used.

## 1. CORS security fix

**Implementations found [M]:**
1. `flask_cors.CORS(app, resources={"/api/*": {origins: CORS_ORIGINS, supports_credentials: True}})`;
2. `app.ensure_cors_headers` (`after_request`), which **also** trusted every origin ending in `.vercel.app` plus a hard-coded localhost pair, with credentials.

There is no other CORS code in the backend (searched for `Access-Control`, `flask_cors`, `cross_origin` and `after_request`).

**A second latent bypass:** flask-cors 6.0.5 treats any `CORS_ORIGINS` entry containing `* \ ] ? $ ^ [ ( )` as a **regular expression with prefix matching**, and a bare `*` as *every origin*. A deployment value such as `https://*.vercel.app` or `*` would therefore have reopened the hole through the extension, even with the hook fixed.

**Changes:**

| File | Change |
|---|---|
| `backend/config.py` | New `DEFAULT_CORS_ORIGINS` (production default, unchanged value) and `parse_cors_origins()`. Only exact `http(s)://host[:port]` origins are accepted; they are normalized (lower case, no trailing slash) and de-duplicated. Wildcard, pattern, path and other entries are **rejected** with a startup warning listing them. Results: `Config.CORS_ORIGINS` and `CORS_REJECTED_ORIGINS`. |
| `backend/app.py` | `ensure_cors_headers`: **exact** (case-insensitive) match against `CORS_ORIGINS` only; the `.vercel.app` suffix rule and the hard-coded localhost pair are removed, so local origins come only from configuration. flask-cors: `always_send: False`, so no CORS headers are sent on requests without an `Origin`; previously such responses carried `Access-Control-Allow-Origin` for the last configured origin. Credentials (`Allow-Credentials: true`) are sent only together with an allowed origin. |

**Tests:** `backend/test_cors_policy.py` (new, 10). They exercise **actual responses of the real app** (both layers) in a child process with an explicit `CORS_ORIGINS`, covering:
- `GET /api`, a preflight on `/api/form137/records`, an unauthenticated `POST` (401), and an error response (404);
- the trusted production Vercel origin (allowed with credentials, including on errors);
- local development origins (allowed);
- an untrusted Vercel origin and a Vercel preview origin (denied);
- a look-alike `docuchain-revamp.vercel.app.evil.example`, an arbitrary origin, `localhost:5174` and `null` (denied);
- a case variant (the same origin);
- no `Origin` (no headers);
- a wildcard / regex / path configuration (rejected; nothing opened);
- the production default allowlist;
- the absence of any suffix or pattern rule in `app.py`.

**Live check against the running backend** (`curl`, local `.env` allowlist = the two local origins) → `verification/cors_live_hardening.txt`:

| Origin | Preflight `Access-Control-Allow-Origin` | GET |
|---|---|---|
| `http://localhost:5173` | echoed | echoed + credentials |
| `http://127.0.0.1:5173` | echoed | echoed + credentials |
| `https://docuchain-revamp.vercel.app` | **none** | **none** (not in this local allowlist) |
| `https://evil.vercel.app` | **none** | **none** |
| `https://docuchain-revamp.vercel.app.evil.example` | **none** | **none** |
| `https://evil.example` | **none** | **none** |

## 2. Environment-independent regression tests

Three tests depended on `backend/.env`, not two. The third passed **only because of** the wildcard bug.

| Test | Problem | Fix (assertions kept or strengthened) |
|---|---|---|
| `test_auth_login.py::test_config_loads_env_and_sets_safe_cookie_defaults` | Asserted the production frontend is in the *effective* `CORS_ORIGINS` | Now asserts that the effective allowlist **equals** what `parse_cors_origins` yields from its actual source (env, `.env` or default), and that every entry is an exact origin. A new **`test_production_default_cors_origins`** checks the production defaults explicitly. |
| `test_cv_resilience.py::test_extract_form137_uses_configured_hwr_model` | Assumed `ENABLE_HWR=true` | `Config.ENABLE_HWR` is pinned to `True` for the default and override cases, and a **new case** asserts that `ENABLE_HWR=false` disables HWR even when the request asks for it |
| `test_cv_resilience.py::test_ensure_cors_headers_on_vercel_origin_and_errors` | Relied on the effective allowlist (and on the wildcard) | Uses the real-app probe with an explicit production allowlist: production origin allowed on 200 and 404 with credentials; **an unlisted Vercel origin is denied** |

**Proof:** the full suite passes both **with** the development `.env` present and **without** it (§4).

## 3. Safe first-Admin bootstrap

**`backend/bootstrap_admin.py`**, a local CLI only (no HTTP endpoint):

```bash
cd backend
.venv-prod/Scripts/python bootstrap_admin.py --email admin@school.test            # hidden prompt, entered twice
<secret source> | .venv-prod/Scripts/python bootstrap_admin.py --email admin@school.test --password-stdin
```

| Rule | How |
|---|---|
| Refuses production | `RENDER` or `DOCUCHAIN_ENV=production`, checked **before** any database import (exit 2) |
| Local MongoDB only | Importing `mongodb` runs the fail-closed guard; plus an explicit `is_local_mongo_uri` check and a server ping (exit 2) |
| One time only | Refuses if **any** user has role Admin (exit 3); later accounts are created by an Admin through `/api/users/create` |
| Password | Hidden prompt (entered twice) or the first line of stdin. There is **no** `--password` argument, so it can't appear in the process list or shell history, and no default. At least 12 characters, not repetitive, not the email. Never printed. |
| Account logic | `api.users.service.create_user` (werkzeug hash, standard fields, duplicate-email check) |
| Audit | One append-only event in a **new `security_events` collection**: type `admin_bootstrapped`, time, user id, email, method, OS user, host, `mongo_target: local`, database. It contains no secret. **The codebase had no account-level audit log**; record audits are embedded per record, so this collection is new. |

**Tests:** `backend/test_bootstrap_admin.py` (new, 7):
- **Without a database:** refusal in production (both markers); refusal of a remote SRV target in a fresh process (credentials not echoed); `--password` rejected as an argument; password rules.
- **On a throw-away database** (`docuchain_test_*`, dropped afterwards; the app's `db` handles are patched to it): creation through the app's logic, with a hashed password, one event, and no password in the output or the event; refusal when an Admin exists; refusal of a weak, empty or missing password and of a bad email, with nothing written.

**Live run** against the development database (where an Admin already exists): `REFUSED: an Admin account already exists`, **exit 3**. Still 1 Admin, 4 users and 0 events, so nothing was written.

## 4. Results [M]

| Run | Result | Output |
|---|---|---|
| CORS policy (focused) | **10/10** | — |
| Formerly environment-sensitive files (`test_auth_login`, `test_cv_resilience`) | **16/16** | — |
| Bootstrap (focused; throw-away database) | **7/7** | — |
| **Full backend suite (23 files), development `.env` PRESENT**, integration tests enabled | **259 passed, 0 failed, 0 skipped**, 29 subtests | `verification/regression_hardening_env_present.txt` |
| **Full backend suite, `.env` ABSENT** (moved aside for the run, restored afterwards) | **259 passed, 0 failed, 0 skipped**, 29 subtests | `verification/regression_hardening_env_absent.txt` |
| Frontend `node --test` | **22/22** | `verification/frontend_tests_hardening.txt` |
| Live CORS against the restarted backend | §1 table | `verification/cors_live_hardening.txt` |
| MongoDB still local | effective `MONGO_URI` host `localhost`, no production markers; backend connections to `127.0.0.1` only; listeners on `127.0.0.1:27017`, `:5001`, `:5173` | — |

## 5. Files changed (uncommitted)

| File | Change |
|---|---|
| `backend/config.py` | `DEFAULT_CORS_ORIGINS`, `parse_cors_origins`, validated `CORS_ORIGINS` / `CORS_REJECTED_ORIGINS` (`import re`) |
| `backend/app.py` | `ensure_cors_headers` exact-match only; flask-cors `always_send: False` |
| `backend/bootstrap_admin.py` | **New:** local-only first-Admin CLI |
| `backend/test_cors_policy.py` | **New** (10 tests) |
| `backend/test_bootstrap_admin.py` | **New** (7 tests) |
| `backend/test_auth_login.py` | Effective-config assertion made source-independent; new production-defaults test |
| `backend/test_cv_resilience.py` | HWR test pins `ENABLE_HWR` and adds the disabled case; CORS test uses an explicit allowlist and asserts denial of an unlisted Vercel origin |
| `docs/HARDENING_REPORT.md`, `docs/RESUME_CONTEXT.md` | Report and checkpoint |

`backend/.env` was moved aside only for the "absent" run and restored; its content is unchanged.

## 6. Limitations and remaining risks

1. **Deployment impact of the CORS fix (must check before deploying):**
   - If the production environment sets `CORS_ORIGINS` **without** `https://docuchain-revamp.vercel.app`, the production frontend stops working after deployment. The old wildcard masked such a gap.
   - If production does not set `CORS_ORIGINS`, the default still includes the production frontend.
   - **Vercel preview deployments** (`*-git-*.vercel.app`) are no longer trusted. List them explicitly if needed.
   - Any wildcard or pattern entry in a deployment value is now ignored, with a startup warning.
2. **Bootstrap concurrency:** two simultaneous first runs could both pass the "no Admin" check (there is no lock). This is acceptable for a manual local one-time command. A unique bootstrap marker could close it if required.
3. **Development Admin from the previous stage:** created before this command existed, so it has no `security_events` entry.
4. **`security_events` is new and minimal:** there is no reader endpoint, retention policy or index. It is not yet a general account audit log, which would need its own design (user creation, role changes and deactivation by Admins are still not audited).
5. **Template gap:** `.env.example` templates still lack `DOCUCHAIN_RECEIPT_KEY` (not changed in this stage).
6. **Browser testing:** still not performed (no browser automation); the manual checklist is in `LOCAL_INTEGRATION_TEST_REPORT.md` §6. The servers keep running only while this session lives.
