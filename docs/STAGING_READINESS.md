# Staging readiness: configuration and credential rotation

Status: prepared on branch `privacy/content-fix` (uncommitted), 2026-12-03. Nothing has been deployed.
Staging uses synthetic data only and must never connect to production MongoDB or real student records.

Never paste secret values into chat, tickets, commits or logs. Generate them on your own machine and
enter them directly in the hosting dashboards.

## 1. MongoDB Atlas (new, separate)

1. Create a **new Atlas project** (not the production project) and a new cluster in it.
2. Create a **new database user** with `readWrite` on the staging database only (e.g. `docuchain-staging`).
   Use a new random password. Do not reuse any production user or password.
3. Network access: Render's free tier has no static outbound IP, so `0.0.0.0/0` may be needed. If so,
   rely on the strong, staging-only password and keep only synthetic data in this cluster.
4. Do not import, restore or copy any production data.

## 2. Render: new staging web service (do not edit `docuchain-backend-v2`)

Copy the production service's build/start commands and runtime (they are not in the repository); expected
start command: `gunicorn -c gunicorn.conf.py app:app` with root directory `backend`.

| Variable | Value |
|---|---|
| `DOCUCHAIN_ENV` | `staging` |
| `MONGO_URI` | staging cluster URI with the staging database user (secret) |
| `DOCUCHAIN_DB_NAME` | `docuchain-staging` (must not be `docuchaindb-v2`; startup is refused otherwise) |
| `JWT_SECRET_KEY` | new random value, at least 32 characters (secret) |
| `DOCUCHAIN_RECEIPT_KEY` | another new random value, at least 32 characters, different from the JWT secret (secret) |
| `CORS_ORIGINS` | the exact staging frontend origin, e.g. `https://docuchain-staging.vercel.app` (no localhost, no production origin) |
| `JWT_COOKIE_SECURE` | `true` |
| `JWT_COOKIE_SAMESITE` | `None` |
| `JWT_COOKIE_CSRF_PROTECT` | `true` (startup is refused otherwise) |
| `DOCUCHAIN_REQUESTOR_LOGIN_ENABLED` | `false` until OTP email delivery has been verified |
| `RESEND_API_KEY` | staging-only Resend key with sending access only (secret) |
| `DOCUCHAIN_OTP_EMAIL_FROM` | e.g. `DocuChain Staging <no-reply@your-verified-domain>` (domain verified in Resend) |
| `ALLOW_EXTERNAL_OCR` | `false` (leave `GEMINI_API_KEY` unset) |
| `DOCUCHAIN_ENABLE_MODEL_LAB` | `false` |
| `ENABLE_HWR` | `false` on the free tier (or `true`, accepting a model download from Hugging Face) |

Generate a random value locally, without it appearing anywhere else:
`python -c "import secrets; print(secrets.token_hex(32))"`. Copy it straight into Render.

Optional: `DOCUCHAIN_MONGO_TIMEOUT_MS` (default 5000), `DOCUCHAIN_PROXY_HOPS` (default 1 on Render),
`DOCUCHAIN_OTP_TTL_MINUTES` (10), `DOCUCHAIN_OTP_RESEND_COOLDOWN_S` (60), `DOCUCHAIN_OTP_MAX_SENDS_PER_HOUR` (5).

## 3. Vercel: new staging project in your own account (do not edit `docuchain-revamp`)

- Import the repository, Root Directory `frontend`, framework Vite, build `npm run build`, output `dist`.
- Production branch: `privacy/content-fix` (or a dedicated staging branch).
- Environment variable `VITE_API_URL` = `https://<staging-backend>.onrender.com` for **Production and
  Preview**. Without it the build is refused (there is no fallback to the production backend).
- Do not set `VITE_ALLOW_REMOTE_API`.
- Turn on Deployment Protection (Vercel Authentication) so only invited people can open staging.

## 3a. First staging Admin (from your own machine)

`bootstrap_admin.py --staging` creates the first Admin in the staging database. It refuses unless
`DOCUCHAIN_ENV=staging`, `RENDER` is unset, `DOCUCHAIN_DB_NAME` contains "staging" and is not
`docuchaindb-v2`, `--confirm-database` repeats that name, the URI uses TLS, the credentials **cannot see
`docuchaindb-v2`**, and the database is empty or already marked as staging.

```bash
cd backend
# Set the three variables in this shell only (do not write them to a file):
#   DOCUCHAIN_ENV=staging  DOCUCHAIN_DB_NAME=docuchain-staging  MONGO_URI=<cluster connection string of the staging user>
python bootstrap_admin.py --email <admin email> --staging --confirm-database docuchain-staging
# The password is asked for twice, hidden. Close the shell afterwards.
```

## 4. Enabling requestor sign-in (later, after a delivery test)

1. An Admin creates a synthetic requestor: `POST /api/users/requestors` with an inbox you control.
2. Set `DOCUCHAIN_REQUESTOR_LOGIN_ENABLED=true`, redeploy, request a code, confirm it arrives and signs in once.
3. Check: wrong code x5 voids it; a second request within 60 s sends nothing; unknown addresses get the
   same message and no email.
4. If delivery fails, set the flag back to `false`.

## 5. Credential rotation (Atlas password, Gemini key, JWT secret found in Git history)

Treat all three as compromised. Rotating makes the copies in history useless; the history rewrite is a
separate, already-gated step.

1. **Atlas (production database user)**
   - In the production Atlas project, create a new database user (or set a new password) with the minimum
     role the app needs.
   - Put the new connection string into the production Render service's `MONGO_URI` yourself, redeploy,
     and confirm the app works.
   - Delete the old user or confirm its old password no longer works.
   - Review Atlas Network Access (remove unneeded entries) and the database access history for unknown
     sources.
   - The local file `backend/.env.atlas.disabled` then holds dead credentials; delete it when you choose.
2. **Gemini API key**
   - Delete or disable the key in Google AI Studio / Google Cloud.
   - External OCR is disabled (`ALLOW_EXTERNAL_OCR=false`); create a new key only if it is ever authorized.
   - Check the key's usage history for unexpected calls.
3. **JWT secret (production)**
   - Set a new `JWT_SECRET_KEY` (at least 32 random characters) on the production Render service.
   - Effect: every current session ends (users sign in again).
   - Receipts signed with a key derived from the old secret stop verifying (valid for up to 72 h). Rotate
     at a quiet time, when no extraction review is in progress.
   - Set a separate `DOCUCHAIN_RECEIPT_KEY` in production at the same time.
4. After each step, confirm the old value is rejected, and record the date of rotation (not the value).
5. Make sure no new secret was written to a tracked file:
   `python tools/privacy/policy_check.py` and `python tools/privacy/scan_record_values.py`.

## 6. Before this branch reaches production

Merging this branch changes production behaviour:
- The production frontend build needs `VITE_API_URL` set (otherwise the build is refused).
- Production refuses to start with a missing, default or short `JWT_SECRET_KEY`.
- Requestor sign-in becomes unavailable until `DOCUCHAIN_REQUESTOR_LOGIN_ENABLED=true` and Resend are
  configured, and requestor accounts must exist (created by an Admin). Sign-in looks addresses up in
  lower case, so existing requestor records stored with capital letters will not be found until their
  email field is normalized (a reviewed one-off migration).
