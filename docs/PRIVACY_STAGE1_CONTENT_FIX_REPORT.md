# Privacy cleanup, Stage 1: content-fix change set (report)

| | |
|---|---|
| Date | 2026-12-02 |
| Branch | `privacy/content-fix` (local). **Uncommitted working-tree changes: no commit, push, merge or deploy.** |
| Plan | [REPOSITORY_PRIVACY_CLEANUP_PLAN.md](REPOSITORY_PRIVACY_CLEANUP_PLAN.md), Phase C (§5.2) |
| Not done (outside Stage 1) | History rewrite, file deletion, credential rotation, Atlas or Google Cloud access, backups. No student image or `check.png` was opened or processed. |

No real value appears in this report.

## 1. What changed

### 1.1 Credentials in current source (plan C4)

`backend/test_auth_login.py` embedded the **leaked Atlas password, the leaked Gemini key and the first 31 characters of the leaked JWT secret**. It did this to assert that `.env.example` did not contain them.

- **Replaced** with a shape check, `env_example_problems()`. Every secret-bearing key in an `.env.example` must be empty or an obvious placeholder. A URI may carry credentials only if both they and the host are placeholders, or the host is local. Problems name the key and the reason, never the value.
- **New tests** give the checker clearly synthetic fake credentials, assembled at runtime so secret scanners do not flag the file. One test proves the checker rejects them; another proves it accepts real placeholders.
- `backend/test_landing.py:15` holds a test placeholder secret. It is now marked `# gitleaks:allow` (unchanged value).

### 1.2 Missing reference images → manual entry, not HTTP 500

| File | Change |
|---|---|
| `backend/api/cv/service.py` | A missing reference directory no longer raises HTTP 500. It logs a warning (no path) and continues. |
| `backend/CV/template_selection.py` | When **no** reference is installed, `classify_template` returns `status: unknown`, `references_available: false` and a reason saying registration is unavailable and the record must be entered manually. Behaviour with references installed is unchanged. |

**Resulting behaviour** (tested on a synthetic page):
- **`auto` mode:** document status `unknown_template`. Every field is empty, the page preview is returned, and the existing Review page creates an empty draft for manual entry (`ReviewPage.jsx:298-320`, unchanged).
- **Explicit template:** document status `unregistered`, as before. Values are flagged `unaligned` and forced to review. Whether to drop those readings entirely is plan question **Q-O12**, so this was deliberately **not** changed.

### 1.3 Synthetic ground truth (D3)

`backend/CV/ground_truth.json` now holds 5 synthetic records:
- the same keys, the same `IMG_09xx` ids and the same pattern of blank (null) fields;
- `"_synthetic": true`;
- no `_comment_*` fields (they could hold descriptive record details);
- names `SYNTHETIC, STUDENT ALPHA…ECHO` and LRN `000000000001`.

### 1.4 Redaction of current source and documentation (D4, D5)

Real values were replaced with the **same record's** synthetic value, so the documents stay internally consistent. OCR outputs of names became `REDACTED`.

| File | What was replaced |
|---|---|
| `ARCHITECTURE_IMPROVEMENTS.md`, `IMPROVEMENTS_SUMMARY.md`, `backend/CV/RESULTS.md`, `backend/CV/THESIS_CV_OCR_REPORT.md` | Names, the LRN and its OCR misreads, school, school year in record rows, and OCR-garbled names. Each has a privacy notice under its title. |
| `backend/CV/README.md`, `backend/CV/EXPERIMENT_3_SYNTHETIC.md`, `backend/CV/form137_ocr.py` (comment), `backend/CV/composite_pages.py` (comments) | Name examples and garbled-name fragments. |
| `backend/CV/experiment_decoding.py`, `backend/CV/validate_accuracy_improvements.py`, `backend/CV/training/train_arbitrator.py` | Per-record "truth" dictionaries and candidates. |
| `backend/CV/training/train_ocr_corrector.py` | The confusion corpus is rewritten with synthetic values that **keep the confusion patterns** (O/0, I/1, Z/2, B/8, S/5, G/6, punctuation). |
| `backend/CV/training/generate_yolo_dataset.py` | Rendering vocabulary: the LRN, 4 dates of birth, the students' schools and the school years. LRN-like entries are now `00000000000n`. |
| `backend/CV/validators.py` | `DEPED_GAZETTEER` keeps only the deploying institution and public district and division names. The students' other high schools and all 4 elementary schools were removed. Docstring dates of birth were replaced, including one real date of birth reformatted as ISO. |
| `backend/CV/test_historical_enhancement.py` | The gazetteer fuzzy-match test now patches a **synthetic** gazetteer instead of depending on a student's school. |

**Kept on purpose:**
- The deploying institution's own name in product branding, the landing API, the gazetteer and its tests (plan **Q-O6**).
- Public district and division names.
- Bare grade values.
- Frontend mock records with placeholder names. Their 12-digit numbers are 8–11 edits from the real LRN.

### 1.5 Synthetic name generator (task 5)

The name pools in `backend/CV/generate_synthetic.py` contained **all 10** real name tokens (4 surnames, 4 given-name entries and 2 middle names). They were replaced with common placeholder names. A test confirms that no pool entry matches a real record token, exactly or as an OCR-confusable or near variant. It loads the real values only from local history, in memory, and skips once that history is gone. A second test confirms that `make_name()` draws only from the pools.

### 1.6 Automated checks (task 6)

| Added | Purpose |
|---|---|
| `tools/privacy/policy_check.py` | CI-safe; **needs no real values**. Flags forbidden files, binaries outside approved folders, files > 1 MB, LRN-shaped numbers that are not visibly synthetic, and a ground truth not marked synthetic. Paths in `pending_removal.txt` are WARN until the history rewrite. Output shows no values. |
| `tools/privacy/scan_record_values.py` | Local, operator-run. Compares tracked files with real values loaded in memory from local history or an off-repo denylist. Matches **OCR-confusable spellings**, LRN variants and 20-character secret fragments. Output is masked IDs only. |
| `tools/privacy/pending_removal.txt`, `allowed_12digit.sha256`, `README.md` | Pending list (empty it after the rewrite), reviewed number allowlist (hashes only, no values) and usage notes. |
| `.gitleaks.toml` | Gitleaks default rules plus DocuChain secret names, URIs with credentials, JWT literals, Render/Vercel tokens, and a placeholder allowlist. |
| `.github/workflows/privacy-checks.yml` | On push and PR: the policy check, then Gitleaks 8.30.1 (pinned, SHA-256 verified, downloaded inside the job) on the current tree and the pushed or PR commit range. It does **not** scan full history, which still contains the leaks until the rewrite. |
| `.gitignore` | Crops, `check*.png`, model weight formats, `ground_truth*.json` except the synthetic file, and operator denylist/replacement files. |

Nothing was installed globally and no project dependency was added. Gitleaks and `git-filter-repo` exist only in the session scratchpad.

### 1.7 Tests (task 7)

New file `backend/test_privacy_cleanup.py` (13 tests):
- the missing-reference fallback, unit and end to end on a synthetic page;
- the explicit-template registration report;
- the classifier reason;
- the synthetic ground truth;
- the name pools;
- the policy check on this repository and on a synthetic violating repository;
- the record scanner (confusables, LRN variants, secret fragments, masked output).

Every reference lookup in these tests is patched to "not found" under both module import names, and a tripwire fails the test if a reference image would be loaded.

## 2. Verification

**How the tests were run:**
- The backend suite ran in a **copy of the repository without student images**: a `git archive` of `HEAD` excluding `*.HEIC`, `backend/CV/Images/` and `check.png`, with the working-tree changes overlaid.
- `git archive` never reads excluded blobs, so no student image was read, opened or processed. This copy also reproduces the post-cleanup state (no reference photos).
- The new privacy tests also ran in the main working copy, with all reference lookups patched and the tripwire armed.
- Mongo-dependent tests skip themselves: `DOCUCHAIN_TEST_MONGO_URI` was not set, and Atlas was never contacted. Hugging Face ran offline.

| Check | Result |
|---|---|
| Backend suite, change set (image-free copy) | **259 passed, 0 failed, 13 skipped** (4 need the reference photos, which are absent by design; Mongo-only tests; the history-based pool test, which skips without history) |
| Backend suite, **unmodified `HEAD`** (same image-free copy) | 243 passed, **4 failed**, 8 skipped. The 4 failures are the HTTP 500 for a missing `backend/CV/Images/` (`test_cv_resilience` ×2, `test_h1_records` receipt, `test_phase1_resources` concurrency). This confirms the break that §1.2 fixes. |
| Per-test comparison, before → after | No previously passing test changed outcome. Changes: those 4 tests now pass, plus 15 new tests (2 in `test_auth_login.py`, 13 in `test_privacy_cleanup.py`). |
| New privacy and auth tests, main working copy (real history present) | **19 passed, 0 skipped.** The name-pool check ran against real values in memory. |
| Frontend `node --test` | **22/22 passed.** No frontend file changed. |
| Production venv: `import app` without `backend/CV/Images/` | OK |
| `scan_record_values.py --history` (real values plus OCR-confusable variants plus secret fragments), tracked files **and** new files | **FAIL 0.** REVIEW hits: the institution's name in 9 files (Q-O6) and one CSS/HTML keyword (false positive). |
| `policy_check.py`, main tree / copy with new files tracked | **FAIL 0** / **FAIL 0** (main tree: 825 WARN for files pending the rewrite) |
| Gitleaks 8.30.1, project config and default rules, on the copy (new files included) | **0 findings** each |
| Exact search for every leaked credential value and fragment | 0 in current files |

**Diff review:**
- Production code changes: `api/cv/service.py` (the 500 replaced by a warning) and `template_selection.py` (a new branch only when no reference is installed).
- `validators.py`: gazetteer entries and docstrings only. `form137_ocr.py`: one comment line. Every other change is data, documentation, test fixtures, new tests and new tooling.
- No change to OCR, HWR, registration thresholds, record or verification logic, or the frontend.
- One redaction-induced inconsistency (an LRN misread row) was found during review and corrected.

## 3. Remaining sensitive data and unresolved risks

1. **Git history is unchanged.** Every removed value, the 271 photographs, `env.txt`, the crops, `json_out/` and the `.pkl` weights remain in history and in every clone, fork and upstream copy until the approved rewrite (§5.3). This change set only cleans the **current tree**.
2. **Credentials are still live until rotated.** The test no longer contains them, but they were public in history and in `HEAD` until now. Rotation is **not** done (it is outside Stage 1). It needs:

   | Credential | Rotated by (account owner) |
   |---|---|
   | Atlas database user (password, and the user itself) | MongoDB Atlas project owner |
   | `JWT_SECRET_KEY`, **both** values that appeared in `env.txt` | Render/Vercel deployment owner |
   | Gemini API key | Google Cloud / AI Studio project owner |
   | `DOCUCHAIN_RECEIPT_KEY` (falls back to the JWT secret when unset) | Render deployment owner |

   Coordinate with `Whiplink` (who committed `env.txt`), `Cj22500` (who untracked it and wrote the test) and every other clone holder (plan §4, R1–R9).
3. **Files still tracked, pending the rewrite** (not deleted, per instructions): 271 HEIC, `backend/CV/Images/` placeholders, `backend/CV/weights/*.pkl` (3) and `backend/CV/check.png`. **`check.png` is unresolved (U1):** not opened, awaiting institutional review.
4. **Institution name** (Q-O6): still present in branding, the landing API, the gazetteer and tests.
5. **Unregistered pages** (Q-O12): with an explicit template, readings are still shown, flagged `unaligned`.
6. **Measured results can no longer be reproduced.** The benchmark scripts reference photographs that are being destroyed.
7. **Training data changed.** `train_ocr_corrector.py`, `train_arbitrator.py` and `generate_yolo_dataset.py` now train on synthetic values. The tracked `.pkl` weights were trained on the old data and are scheduled for removal (D6). Retraining is deprioritized per agents.md.
8. **Local copies outside Git:** `backend/.env`, `backend/.env.atlas.disabled` (old Atlas credentials), `backend/CV/research_runs/` and this working copy's images (plan Q-O10).
9. **Detection limits.** `scan_record_values.py` finds values it knows about and close variants (confusables, edit distance ≤ 2). It cannot find personal data that never appeared in `ground_truth.json`, `json_out/` or env files. Example: details read from a photograph and typed only into a document. REVIEW-level hits still need human judgement.
10. **The first CI run on GitHub is unverified.** The workflow was written and its commands were run locally, but no GitHub Actions run has happened (nothing was pushed).
