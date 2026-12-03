# Vercel frontend project: setup record and OCR compatibility

Date: 2026-12-03. Companion to `docs/VERCEL_SERVICES_AUDIT.md`. Scope: the **frontend only**. The backend stays on Render.

## 1. Project as created

| Setting | Value |
|---|---|
| Team | GELI (`team_YZUoBxOGQPN1HaNlVGzAUFm1`) |
| Project | `docuchain-gnhs` (`prj_tJEEcQs9odBwsJXAAiCxCS1vLnIU`) |
| Git | GitHub `MALJDano/docuchain-GNHS`, production branch `main` |
| Root directory | `frontend` |
| Framework | Vite |
| Install / build / output | `npm ci` / `npm run build` / `dist` |
| Node.js | 24.x (matches the local v24.13.0; Vercel's default was 26.x) |
| Deployment Protection | Vercel Authentication, all deployments except custom domains (team default) |
| Ignored Build Step | Skips every **production** build until production is approved. Remove it in Settings → Git when approved. |
| Environment variables | none |
| Deployments | none |

## 2. Findings that affect deployment

1. **`main` still has the Render production fallback.** On `origin/main` (`a6b2113`), `frontend/src/shared/lib/axios/apiBaseUrl.js` defaults to `https://docuchain-backend-v2.onrender.com` when `VITE_API_URL` is unset. The build guard that refuses a build without `VITE_API_URL` exists only on `privacy/content-fix`. Until that change reaches `main`, a production build from `main` would silently call the production Render backend. The Ignored Build Step stops this for now.
2. **The GitHub repository is public**, and its default branch is `privacy/content-fix`. Both branch tips still track student photographs: 18 `IMG_19xx.HEIC` files at the root, 254 images under `backend/CV/`, and 32 under `docs/artifacts/`. Every Git-based Vercel build clones the full repository onto Vercel's build machine, whatever the root directory. The deployed output (`frontend/dist`) contains only the frontend's own assets: `gulodBG.jpg`, `gulodLogo.png`, `favicon.svg` and `icons.svg`. The clone adds little exposure beyond the public repository, but it is another copy. Removing the photos from Git history remains the separate privacy-cleanup task.
3. **No credentials or env files are tracked** on either remote tip. Only `.env.example`, `backend/.env.example` and `frontend/.env.example` are tracked. The local untracked `frontend/.env` is ignored by `frontend/.gitignore`. No `.vercelignore` exists, so a CLI deploy from this working copy is **not** safe. Use Git deploys, or `vercel deploy --prebuilt` with only the build output.

## 3. Environment variables still required

| Variable | Scope | Value | Status |
|---|---|---|---|
| `VITE_API_URL` | Preview | https URL of the **staging** Render backend (new service, separate Atlas cluster) | Needed. Without it, a build of `privacy/content-fix` is refused. |
| `VITE_API_URL` | Production | https URL of the production backend | Needs your review before it is set |
| `VITE_ALLOW_REMOTE_API` | — | leave unset (development only) | — |

Backend variables (`CORS_ORIGINS`, cookie flags and so on) belong to the Render services. The staging backend's `CORS_ORIGINS` must list the exact frontend origin it serves. Vercel preview URLs change per deployment, and patterns are rejected, so a preview needs a stable origin: either a branch alias or the staging domain `docuchain-staging.vercel.app` named in the docs.

## 4. OCR on Vercel

**Nothing about OCR changes with this project.** OCR runs in the Flask backend (`backend/CV/form137_ocr.py` via `api/cv/service.py`), which stays on Render. The frontend only uploads images and shows results. Hosting the frontend on Vercel removes no OCR functionality, provided `VITE_API_URL` points to a backend that has Tesseract installed.

### Browser-side Tesseract.js: assessment (not measured)

No benchmark was run. The points below come from reading the code and are not measured accuracy or speed figures. A decision should wait for a test on synthetic pages.

| Aspect | Assessment |
|---|---|
| Engine | Tesseract.js is a WebAssembly build of the same Tesseract 5 LSTM engine, so per-crop recognition should be close. It does support `psm`, `tessedit_char_whitelist` and word confidences, which `run_ocr` uses. Other differences would need a test. |
| Pipeline parity | **The engine is the small part.** Accuracy depends on the pre-processing around it: OpenCV deskew and boundary warp (`document_boundary`), alignment to reference (`align_to_reference`), template selection, CLAHE, adaptive thresholds, morphology, line removal, orientation via `image_to_osd`, and region crops from `regions_*.json`. All of this would have to be ported to the browser, for example with OpenCV.js (about 8–10 MB of WASM), and re-validated. A partial port would silently lower accuracy, which conflicts with the no-silent-degradation rule in `agents.md`. |
| HEIC input | The backend decodes HEIC with `pillow_heif`. Only Safari decodes HEIC natively; other browsers would need a WASM decoder such as libheif-js. |
| Reference images: **blocker** | Template registration aligns each scan to reference photographs. In a browser those references would have to be downloaded by every client, which makes them public. The current references are real filled Form 137 photos, so this is not acceptable. It would need the structure-only references from Phase 1D. |
| Privacy | Better for the scan itself, because the image never leaves the device. But the extracted values still go to the backend to be saved, and receipts are HMAC-signed by the server. Browser-produced values could not carry a trustworthy server receipt unless the server re-verifies them. This weakens the audit trail. |
| Performance | Runs on the registrar's device. The first load downloads the engine and `eng.traineddata` (several MB, cacheable). Many region crops per page on low-end school hardware could be slow. Not measured. |
| Effort | A port of the CV pipeline, not a library swap. |

### Functionality that cannot be preserved on Vercel (backend-on-Vercel option only)

These apply only if the backend were moved to Vercel, which is not planned:

- Tesseract binary: not installable on Vercel's Python runtime (audit B1).
- Shipping the six filled reference photos in a function (audit B4).
- Uploads over 4.5 MB (audit H3).
- A global extraction-concurrency limit: the semaphore is per instance.

**Recommendation:** keep OCR in the Render backend. Revisit Tesseract.js only after Phase 1D structure-only references exist and a synthetic-page benchmark compares it with the server pipeline.

## 5. Before the first preview

1. Provide the staging backend URL, then set `VITE_API_URL` for **Preview** only.
2. Push or redeploy `privacy/content-fix` (or another non-`main` branch). Vercel builds it from Git, with no local upload.
3. Check `dist/` in the deployment for `onrender.com` (expect only the staging host), `mongodb`, `JWT` and receipt strings.

## 6. Before production

1. Merge the staging-readiness frontend changes (build guard, no fallback) into `main`.
2. Review and set the Production `VITE_API_URL`.
3. Remove the Ignored Build Step and deploy.
