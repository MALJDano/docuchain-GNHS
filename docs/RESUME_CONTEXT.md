# RESUME CONTEXT — Phase 1A–1C (paused 2026-12-01 to conserve usage)

Nothing is committed or pushed. All Phase 0 and Phase 1A–1C changes are uncommitted in the working tree.
The report is at `docs/PHASE_1A_1C_IMPLEMENTATION_REPORT.md`. Placeholders in it are explained below.

## Status

| Item | Status |
|---|---|
| 1A environments (`backend/.venv-prod`, `backend/.venv-research`, Tesseract 5.4 machine install) | done |
| 1A engine checks (Tesseract, TrOCR small/base; EasyOCR not installed) | done, recorded in report §4 |
| 1A baseline, Phase 0 code, no HWR (local + render) | done: `backend/CV/research_runs/baseline_phase0_nohwr/` |
| 1B Model Lab isolation + startup memory | done, report §6–7 |
| 1C dual resolution (`CV/geometry.py`, `CV/document_image.py`, `form137_ocr.process_image`) | done |
| 1C benchmark, no HWR (local + render) | done (before handwritten guard): `backend/CV/research_runs/phase1c_nohwr/` |
| Handwritten acceptance guard | done; unit tests pass (2) |
| HWR baseline, Phase 0 code, TrOCR base, local | DONE 8/8 — do not repeat: `backend/CV/research_runs/baseline_phase0_hwr/` |
| HWR Phase 1C, TrOCR base, local | queued in the same background shell; output goes to `backend/CV/research_runs/phase1c_hwr/` |
| Report §5.4 (HWR) | partially filled with Phase 0 HWR data (7 pages) — `PENDING` markers remain |
| Visual crop artifacts (`docs/artifacts/phase1/`) | NOT generated |
| Concurrency probe (report §11) | NOT run |
| Full regression suite (report §10) | NOT run after the final changes (the individual groups passed earlier, see report) |
| Weights hash check | NOT run |
| Memory note update | NOT done |

## Remaining tasks with exact commands (Git Bash, from repo root)

```bash
R=backend; PY=$R/.venv-research/Scripts/python
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1

# 0. If the HWR runs were killed, re-run only the missing one(s) (≈150 s/page, ≈2.3 GB RSS):
#    Phase 0 tree was in the session scratchpad (phase0_tree); if it is gone, rebuild it from
#    the stash object bd5d7a49c7c0d1d78663ac04a85dbae921163ad6 or skip the Phase 0 HWR rerun.
(cd $R/CV && ../.venv-research/Scripts/python -m research.benchmark --dataset research_runs/datasets/synthetic_v1 \
   --configs local --hwr --label phase1c_hwr --out research_runs/phase1c_hwr)

# 1. Aggregate HWR results (per-field exact/CER, published, incorrect, time, RSS)
backend/.venv-research/Scripts/python backend/CV/research/hwr_compare.py \
  backend/CV/research_runs/baseline_phase0_hwr/local.jsonl backend/CV/research_runs/phase1c_hwr/local.jsonl

# 2. Visual crop artifacts (synthetic only)
(cd $R/CV && ../.venv-research/Scripts/python -m research.crop_comparison --dataset research_runs/datasets/synthetic_v1 --out ../../docs/artifacts/phase1)
(cd $R/CV && ../.venv-research/Scripts/python -m research.crop_comparison --dataset research_runs/datasets/synthetic_v1 --out ../../docs/artifacts/phase1 --render)

# 3. Concurrency probe (OCR mocked) -> report §11
(cd $R/CV && ../.venv-research/Scripts/python -m research.concurrency_probe --dataset research_runs/datasets/synthetic_v1 --concurrency 1,2,4)
(cd $R/CV && ../.venv-research/Scripts/python -m research.concurrency_probe --dataset research_runs/datasets/synthetic_v1 --concurrency 1,2,4 --render)
(cd $R/CV && ../.venv-research/Scripts/python -m research.concurrency_probe --dataset research_runs/datasets/synthetic_v1 --concurrency 1,2,4 --cv-threads 1)

# 4. Full regression suite -> report §10
$PY -m pytest -q backend/test_auth_login.py backend/test_landing.py backend/test_cv_resilience.py \
  backend/test_phase0_security.py backend/test_phase1_model_lab_isolation.py backend/test_phase1_resources.py \
  backend/CV/test_pipeline.py backend/CV/test_historical_enhancement.py backend/CV/test_phase0_integrity.py \
  backend/CV/test_dual_resolution.py backend/CV/test_template_registry.py backend/CV/test_model_lab.py
# (test_model_lab.py uses its own temp-dir isolation; never run model-lab code outside it)

# 5. Weights unchanged: compare against the pre-change hashes (scratchpad probe/weights_before.sha, if still present)
(cd backend/CV/weights && sha256sum * 2>/dev/null)

# 6. Production venv startup still imports cleanly
(cd backend && .venv-prod/Scripts/python -c "import app; print('ok')")

# 7. git status: confirm no student data / research_runs / venvs are staged or untracked-unignored
git status --short
```

## Rules to keep while resuming
- Synthetic data only; do not process real student documents without institutional authorization.
- Do not lower the 400-match threshold or change alignment acceptance; no new DL preprocessing; no training.
- Tag every figure [M]/[E]/[P]/[U]; do not claim OCR improvement without recognition-test evidence.
- Do not commit, push or deploy. Stop for team review after the report is complete.

## Form 137 dataset assessment (requested after Phase 1A–1C; started 2026-12-01)

The user confirmed local pixel analysis is authorized (answer recorded in the session on 2026-12-01). This does not cover training. OCR of personal fields is not done; Tesseract OSD is used for page orientation only.

| Item | Status |
|---|---|
| Discovery (metadata only) | DONE. 230 HEIC in `backend/CV/Images/sf10`, 23 in `backend/CV/Images`, 18 at repo root; 271 files, 235 unique by sha256. Private inventory: `backend/CV/research_runs/dataset_inventory/inventory_private.json` (git-ignored; contains paths) |
| Git exposure | 271 HEIC student photos are TRACKED in git history (ignored now, but committed earlier). Blocker for the report; do not rewrite history without team decision |
| Pixel metrics | script `backend/CV/research/dataset_assessment.py` (smoke-tested on 2 images) — full run PENDING |
| Aggregation + provisional partition | script `backend/CV/research/dataset_summary.py` — PENDING after the metrics run |
| Report `docs/FORM137_DATASET_ASSESSMENT.md` | NOT written |

```bash
cd backend/CV
../.venv-research/Scripts/python -m research.dataset_assessment --workers 4   # ~235 images, ~5-10 min
../.venv-research/Scripts/python -m research.dataset_summary                  # prints aggregate counts only
```
Run these AFTER the Phase 1C TrOCR benchmark finishes, so CPU contention doesn't skew its timings.

## Checkpoint at session stop (2026-12-01, usage limit)

- The Phase 1C TrOCR benchmark was still running as a background shell of the agent session. It may or may not survive the session ending. It writes one JSON line per page to `backend/CV/research_runs/phase1c_hwr/local.jsonl`, plus `summary.md` at the end.
  - **Complete** if `local.jsonl` has 9 lines (header + 8 pages) and `summary.md` exists. Then run the comparison (task 1 above) and do NOT re-run.
  - **Incomplete** otherwise. Before re-running, rename the partial file to `local.partial.jsonl` so it is not overwritten, then run the step-0 command for `phase1c_hwr` only. **Never re-run `baseline_phase0_hwr`** (complete, 8/8).
- Report §5.4 still contains only the Phase 0 HWR figures (from 7 pages). Rewrite it using `research/hwr_compare.py` output. Phase 0 final over 8 pages, all [M]:
  - 7/8 pages registered.
  - Handwritten fields: 56 in total. Outcomes:
    - 43 correct
    - 5 incorrect recognition
    - 1 validation rejection
    - 7 registration failure

    Coverage was 48/56, manual review 56/56, and 0 values were accepted.
  - Printed field: 7/7 correct on registered pages.
  - Time 121–198 s/page (mean 158.8); peak RSS 2,125–2,361 MB.
- Not started this session (by instruction): dataset pixel analysis, regression suite, concurrency probe, crop artifacts.
- Order on resume: (1) HWR comparison and report §5.4 → (2) regression suite + prod startup + weights hash (§10) → (3) concurrency probe (§11) → (4) crop artifacts → (5) dataset pixel analysis + summary → write `docs/FORM137_DATASET_ASSESSMENT.md` → stop for review.
- New untracked files this session: `docs/RESUME_CONTEXT.md`, `backend/CV/research/hwr_compare.py`, `backend/CV/research/dataset_assessment.py`, `backend/CV/research/dataset_summary.py`. Private outputs are in the git-ignored `backend/CV/research_runs/dataset_inventory/`. The current `metrics.jsonl` there is only a 2-image smoke test and will be overwritten by the full run.
- Nothing committed or pushed.

- UPDATE: the Phase 1C TrOCR benchmark finished with exit code 0 before the session closed (local.jsonl lines: 9; summary: backend/CV/research_runs/phase1c_hwr/summary.md). Do NOT re-run it; go straight to the comparison.

## Resume session 2 (2026-12-01) — progress log
- [done] HWR comparison run; output saved: `backend/CV/research_runs/verification/hwr_compare.txt`
- [done] Regression suite: 118 passed, 29 subtests, 338 s, exit 0 → `verification/regression.txt`
- [done] Prod startup (`.venv-prod`, `import app`): ok, exit 0 → `verification/prod_startup.txt`
- [done] Weights: 7/7 files byte-identical to pre-change hashes → `verification/weights_after.sha`. (`active_config.json` shows `M` vs HEAD but matches the pre-change hash, so the edit predates Phase 1.)
- [done] Concurrency probe (local / render / cv-threads 1) → `verification/concurrency.txt`
- [done] Crop artifacts: 34 files in `docs/artifacts/phase1/` (crops/overlay × local/render × 8 + 2 summaries)
- [done] Report finalized: §5.4 rewritten (both phases, 8/8 each), §10, §11, §8 artifacts, §2/§5.5 file lists. No PENDING markers remain.
- NEXT: dataset pixel analysis (`research.dataset_assessment --workers 4`) → `research.dataset_summary` → `docs/FORM137_DATASET_ASSESSMENT.md`
- [done] Dataset assessment: `research.dataset_assessment --group sf10` (new `--group` flag) → 230/230 measured, 0 errors. `dataset_summary.py` now re-keys metrics to the canonical anon_id via sha256 (needed for group-filtered runs). Outputs git-ignored in `research_runs/dataset_inventory/`.
- [done] `docs/FORM137_DATASET_ASSESSMENT.md` written. Key findings: 0/230 match existing templates (classifier positive control passes); OSD unreliable (median conf 1.0); page boundary unreliable (152 no quad, 191 touch frame); red-hue content on 190; 3 layout families; dHash partition unusable → needs record-level manifest.
- OPEN, URGENT for team: 271 student HEIC photos are on `origin/main` history; repo visibility not verified (`gh` not installed). No history rewrite done.
- STATUS: all tasks in the resume list complete. STOPPED for team review. Not started (by instruction): Phase 1D, training, further TrOCR experiments.

## Resume session 3 (2026-12-01)
- Checked saved outputs only, no re-runs: phase1c_hwr and baseline_phase0_hwr 9/9 lines each; verification/ has hwr_compare, regression (118 passed), prod_startup (ok), weights, concurrency, crop_comparison; 34 artifacts; metrics.jsonl 230 lines; both reports have no placeholders left. research_runs is git-ignored.
- STATUS unchanged: STOPPED for team review.

## Existing OCR path review (2026-12-01)
- [done] `docs/EXISTING_OCR_PATH_REVIEW.md`: a read-only trace with no code changes, no runs, and no dataset processing.
- Switching is per field, from the template's declared `type`; no handwriting detector exists. Table cells never use the handwriting path. On Render, handwriting is read by Tesseract.
- Every handwritten field escalates to Stage 2. Proposed next steps are in §8 of the review (gate Stage 2, cell-level routing, in-cell ruling removal).
- STOPPED for review. Phase 1D not started.

## OCR path optimization (2026-12-01, review §8 items 1-3 + model precedence)
- [done] Task 1: Stage 2 trigger = recognition failure only (`form137_ocr._stage2_trigger`). Per-field `recognition` counters and `document.recognition_summary` added. Adoption rule unchanged.
- [done] Task 2: table cells route by `cell_content` / `content` (`region_content_type`). Handwritten cells go through `extract_field_ensemble`. `table_extract.extract_subjects(..., recognize_grade=)` keeps cells in colour and adds per-row evidence.
- [done] Task 3: `ruling_line_mask` / `clean_cell_rulings` (horizontal + edge-band vertical; protects crossing strokes and red pixels). `suppress_horizontal_rulings` is now a wrapper with unchanged behaviour.
- [done] Task 4: `hwr_trocr.resolve_model_selection` sets precedence override > field routing > default. API passes `HWR_MODEL` as the default; `HWR_MODEL_OVERRIDE` is the explicit override. `test_cv_resilience` test updated to the new precedence.
- [done] Tests: `CV/test_ocr_path_optimization.py` (30). Full suite 148 passed, exit 0 → `verification/regression_ocr_opt.txt`. Prod startup ok → `verification/prod_startup_ocr_opt.txt`.
- [done] Synthetic TrOCR benchmark → `research_runs/ocr_opt_hwr/` (9 lines; do NOT re-run). 64/64 field outcomes identical to phase1c_hwr; mean 164.5 → 46.7 s/page; 13 retries, 10 adopted. Report: `docs/OCR_PATH_OPTIMIZATION_REPORT.md`. STOPPED for review.

## Phase 1D (2026-12-01) - IN PROGRESS, privacy issue found
- Script: `backend/CV/research/phase1d_structure.py` (survey / affinity / reconstruct / evaluate). Outputs are git-ignored in `research_runs/phase1d/`.
- Finding: descriptor groups A/B/C are capture effects. The registration graph shows one dominant page type (DECS "Secondary School Permanent Cumulative Record", landscape, mostly photographed sideways) plus a smaller second page type (only 5 distinct-session dev members, so it is BLOCKED).
- Session split: whole capture sessions (gap <= 45 s) go to dev or test, seed 2026 → 133 dev / 97 test images.
- PRIVACY ISSUE: the consensus reconstruction `ref_p1.png` (and `ref_p1_binary.png`, `ref_p1_view.png`, `ref_p1_upright_view.png`) still contains handwriting-like residue in fillable cells. Two of these renders were viewed in-session. Do NOT integrate, commit or view them. Deleting them is a user decision.
- Evaluation of ref_p1 on 97 test images is running in the background → `eval_p1.json`.
- [done] Evaluation: text-bearing reconstruction registers 69/97 test images structurally correctly (median line recall 0.97, anchor error 1.1 px). Unchanged thresholds accept 35 (classifier) / 61 (registration, 2 of them wrong). Lines-only reference: 6/97, passes nothing.
- RESULT: Phase 1D BLOCKED for integration (no clean reference). Report: `docs/PHASE_1D_STRUCTURAL_REFERENCE_REPORT.md`. Nothing was added to the production registry. Awaiting team decision (blank form / staff-assisted reconstruction / deletion of the affected files). STOPPED.

## Phase 1D remediation (2026-12-01)
- [done] Quarantine: 4 contaminated files + `ref_p1_linesonly.png` moved to `research_runs/phase1d/quarantine/` (QUARANTINE.md, sha256.txt). NOT deleted; deletion awaits team authorization. Never view, open or process them.
- [done] Incident record for institutional review: report §8.
- [done] `phase1d_structure.reconstruct` disabled without an approved `--privacy-config` (fillable mask, by construction). `guarded_read_reference` refuses quarantine content (by location and hash) and references without a clean provenance sidecar.
- [done] `research/structural_spec.py`: renders a reference from a template spec only (new optional `drawing` in the schema) and checks fillable areas are empty. Synthetic feasibility: same typeface 7/8 pass registration ≥400; a different typeface or lines only pass 0/8 → an exact typeface and wording are required. No DECS spec was created (it would be fabrication).
- [done] `research/acceptance_policy.py` (isolated): policies P0/P1/P2 with floors never lowered; synthetic true-H labels (≤8 px at field corners). The structural check is lenient (6/8 agreement), so the "69/97" figure overstates crop accuracy.
- [done] Splits frozen: exploratory 97 / calibration dev 124 / final test 9 images in 5 untouched sessions (too small; needs the record manifest and fresh captures).
- [done] Tests: `CV/test_phase1d_guards.py` 15 pass; `test_template_registry` passes with the schema change.
- STATUS: BLOCKED. Waiting on staff: an authentic blank form or a verified spec (report §10), the quarantine deletion decision, and the institutional review. Phase 1E not started. STOPPED.

## Direction change (2026-12-01): human-in-the-loop first
- DocuChain is semi-automated: the registrar verifies and corrects. Perfect OCR is not required.
- Roadmap: `docs/GAP_ANALYSIS_AND_PLAN.md` §9 (H1–H6). Priority: `backend/CV/agent must read/agents.md` (last section).
- NEXT (not started): H1 verified-record API → H2 ReviewPage wiring → H3 tables → H4 source crops → H5 manual mode → H6 Excel.
- On hold: Phase 1D (blocked), acceptance calibration, recognition work, training.
- Existing review UI facts: `ReviewPage.jsx` edits, confirmations and approval are client state only, with no persistence or audit; subject rows cannot be added or removed; there is no Excel export anywhere.

## H1 verified-record API (2026-12-01) - DONE, stopped for review
- Code: `backend/api/records/` (model, repository, service, schema, routes, receipt). The extraction response now carries a server-signed `extraction_receipt` (api/cv/service.py, routes.py, schema.py). Blueprint registered in app.py.
- Endpoints: `/api/form137/records` create/list, `/<id>` get/patch, `/<id>/approve`, `/<id>/reject`, `/<id>/audit`.
- Tests: `backend/test_h1_records.py` 19 pass (in-memory repo fake). Full regression 182 passed, exit 0 → `verification/regression_h1.txt`. Prod `import app` ok.
- Report: `docs/H1_VERIFIED_RECORD_REPORT.md` (§8 = H2 integration requirements).
- Not done: live-Mongo test and indexes; revisions/amendments (design only); source crops (H4).
- NEXT (awaiting approval): H2 ReviewPage wiring.

## H2 persistent registrar review (2026-12-01) - DONE, stopped for review
- Backend:
  - receipt key safety (dev default refused in production; DOCUCHAIN_RECEIPT_KEY >= 32 chars);
  - idempotent draft creation (receipt signature or `client_request_id`), lazy indexes, `school_id`.
- Frontend: ReviewPage wired to `/api/form137/records` via `hooks/useRecords.js` + `lib/recordMapping.js`. "Approve Anyway" removed; approval is decided by the server only.
- Tests:
  - backend 189 passed / 5 skipped (Mongo integration skipped: no isolated DB) → `verification/regression_h2.txt`;
  - frontend mapping 7/7 (`node --test`), `vite build` ok.
- Not done:
  - live MongoDB run (set `DOCUCHAIN_TEST_MONGO_URI` to a throw-away DB);
  - browser smoke test (needs a local backend + Mongo; set `VITE_API_URL`, since the default points to production).
- Report: `docs/H2_PERSISTENT_REVIEW_REPORT.md` (§8 = H3 requirements; §4 = proposed `source_unavailable` policy for registrar confirmation).
- frontend/node_modules installed from the existing lockfile (`npm ci`); no new dependencies.
- NEXT (awaiting approval): H3 editable academic tables.

## H3 editable academic tables (2026-12-01) - DONE, stopped for review
- Backend:
  - new change action `set_period_count` (refuses to drop periods holding a value, a confirmation, a note or OCR evidence; audited);
  - record responses carry `permissions {can_edit, can_approve, can_reject}` (UI hints; the server still authorizes).
- Frontend:
  - `recordMapping.js` rewritten around stable record paths: the view is `{fields, blocks, order}`; unsaved input is `edits {recordPath: value}`.
  - ReviewPage:
    - dynamic year blocks (add/remove, 2/3/4/6 periods, per-block school);
    - dynamic tables (period columns, units, remarks, add/remove rows);
    - per-cell confirm / enter / blank;
    - division and district shown; the school-year mirror removed;
    - explicit Keep mine / Use theirs conflict resolution (Save disabled until resolved);
    - Approve / Reject hidden without permission.
  - Bulk blank excludes unreadable cells.
- Dev safety: `frontend/src/shared/lib/axios/apiBaseUrl.js`. In dev, `VITE_API_URL` must be local, otherwise requests are blocked; `VITE_ALLOW_REMOTE_API=true` opts in to an isolated test server. Production default unchanged.
- Tests:
  - backend 203 passed / 5 skipped (Mongo) → `verification/regression_h3.txt`; `test_h3_academic_tables.py` 14;
  - frontend `node --test` 14/14; `vite build` ok; lint shows only the 2 HEAD findings;
  - prod import ok;
  - `test_auth_login` production-URL assertion moved to `apiBaseUrl.js`.
- Not done:
  - live MongoDB (no `DOCUCHAIN_TEST_MONGO_URI`, no local `mongod`);
  - browser smoke test.
- Report: `docs/H3_EDITABLE_ACADEMIC_TABLES_REPORT.md` (§7 = H4 requirements).
- NEXT (awaiting approval): H4 source-region comparison.

## Academic record structure update (2026-12-01) - DONE, stopped for review
- Request: 5 required entry fields (Curriculum Year, Subject, CS AVE., Action Taken, Credits Earned), dynamic subjects, separate summer/remedial sessions, and a source-to-record workspace. The 3 reference images were NOT received; assumptions marked [confirm] in `docs/ACADEMIC_RECORD_STRUCTURE.md` §1.
- Schema (`api/records/model.py`):
  - `block.session_type` (regular / summer / remedial / `other: <type>`; validated);
  - row fields `cs_ave`, `action_taken`, `credits_earned`;
  - `period_count` 0 allowed;
  - `block.source {document_sha256, page}`;
  - `add_block` accepts `session_type`;
  - `upgrade()` adds missing leaves to DRAFTS (served on read; persisted on the first save with a `record_schema_upgraded` audit event); approved and rejected records are untouched;
  - `academic_entries()` gives flat entries for H6.
- Curriculum Year = `block.grade_level` (relabelled) [confirm].
- OCR (`CV/table_extract.py`): the subject is kept as read; the gazetteer match is only `subject_suggestion` (flags review); 2-character subjects are kept. Benchmarks not re-run (impact [U]).
- ReviewPage:
  - "Academic Record Transcription"; source panel with pan, an evidence panel for the selected entry, and a highlight only for image-normalized regions;
  - session blocks with a Session Type selector;
  - the five-column table, plus collapsible other source columns;
  - per-column "not on this form";
  - Add academic year / summer / remedial.
- Tests:
  - backend 218 passed / 5 skipped → `verification/regression_structure.txt`; new `backend/test_h3_academic_structure.py` (15);
  - frontend 18/18; build ok; lint shows only the 2 HEAD findings; prod import ok.
- Roadmap §9 H4/H6 rows annotated.
- Still not done: live MongoDB, browser smoke test.
- NEXT (awaiting approval): H4.

## H3 review and H4 readiness (2026-12-01) - DONE (review only, no code changes), stopped for review
- Report: `docs/H3_REVIEW_AND_H4_READINESS.md`.
- The reference images were still not received. Evidence used instead: the destination workbook labels and positions (`Form137-1page-Template.xlsx`, read with the standard library only; 4 panels; per-row Curriculum Year; GRADING PERIOD 1-4; CS AVE.; Action Taken; Credits Earned; REMARKS; no Final Rating or Units).
- Findings:
  - F1 HIGH: Curriculum Year must be a row field; `block.grade_level` = "Classified as".
  - F2 HIGH: the OCR grade goes into `final_rating`, which is collapsed by default.
  - F3 MED: `blankColumn` should use `isEmptyInSource`.
  - F4 MED: adviser, attendance, advanced/lacking units and other workbook fields are not modelled (scope decision).
  - F6 LOW: the "other" session type uses a browser prompt.
  - F7 MED: multi-panel pages are extracted as one block (template `academic_blocks` is unused by `form137_ocr`).
  - "Not on this form" is block-scoped (OK).
- Backward compatibility OK. C1: F1 changes the meaning of `grade_level`; no deployed data exists, so fix it before deploying.
- H4 plan in §5:
  - `source_region` from `crop_meta.box_frame` (frame-normalized; the frame preview needs no new transform);
  - cell boxes from `table_extract`;
  - `_field_metadata` passthrough;
  - GridFS page storage bound by the signed `source_sha256`;
  - pages endpoint; multi-page append; frontend page viewer and highlight.
- NEXT: team decides F1–F4, the meaning of CS AVE., image retention; then fix F1–F3, then H4.

## Pre-H4 corrections (2026-12-01) - DONE, stopped for review
- Report: `docs/PRE_H4_CORRECTIONS_REPORT.md` (§6 = updated H4 plan + image-storage evaluation).
- F1: `row.curriculum_year` (per entry, never derived); `block.grade_level` = "Classified as (Year Level)".
- F2:
  - the table "grade" reading with an unknown column becomes an immutable `row.ocr_readings[]` entry with `source_column` (grid index, row index, semantic null), NOT `final_rating`;
  - new `assign_reading` action (same row; reading unchanged);
  - `form137_ocr` table field emits `columns`, passed through `export_form137`; a template may declare `grade_semantic`;
  - other columns auto-open.
- F3: `confirm_blank.reason` ∈ blank / unreadable / not_on_form / source_unavailable (`fv.blank_reason`); `not_on_form` is refused where OCR saw writing; the column action is block-scoped and skips cells with writing.
- Hierarchy:
  - `record.source_documents[].pages[]`; `block.placements[]` (`panel_label` only if given);
  - new actions `add_document`, `add_page`, `set_block_placement`;
  - the interim `block.source` is migrated by `upgrade()`.
- Tests:
  - backend 232 passed / 5 skipped (Mongo) → `verification/regression_preh4.txt`; new `test_pre_h4_corrections.py` (14); H1 / H3 assertions updated for the intended change;
  - frontend 22/22; build ok; lint shows only the 2 HEAD findings; prod import ok.
- No live Mongo or browser test.
- DECISION NEEDED before H4: image persistence. MongoDB is Atlas (cloud), so storing page images there means sending student images externally and needs institutional authorization. Recommended option A: no server image storage; the local file is re-selected and verified by SHA-256 against `document_sha256`.
- Registrar confirmations pending: report §5.
- NEXT (awaiting approval): H4 per report §6.2.

## PRE-H4 SESSION HANDOFF (2026-12-01) - READ THIS FIRST WHEN RESUMING
Status: pre-H4 corrections are complete. H4 has NOT started. Nothing is committed or pushed.
Details: `docs/PRE_H4_CORRECTIONS_REPORT.md` (implementation, §5 open questions, §6 H4 plan), `docs/H3_REVIEW_AND_H4_READINESS.md`, `docs/ACADEMIC_RECORD_STRUCTURE.md`.

### Completed corrections
- **F1:** `row.curriculum_year` is a per-entry FieldValue (never derived). `block.grade_level` is displayed as "Classified as (Year Level)".
- **F2:**
  - a table "grade" reading whose printed column is not declared by the template becomes an immutable `row.ocr_readings[]` entry: `{reading_id, value|null, confidence, method, validation_status, raw, needs_review, source_column{extracted_as, index, label, semantic, row_index}, source_region}`;
  - it is never auto-mapped to `final_rating` or `cs_ave`;
  - if a template declares `grade_semantic`, the reading becomes that field's `machine` evidence only.
- **F3:** `confirm_blank.reason` ∈ `blank` | `unreadable` | `not_on_form` | `source_unavailable`, stored as `fv.blank_reason`. The server refuses `not_on_form` where OCR saw writing. The UI's column action is block-scoped and skips cells with writing.

### Record hierarchy (current)
```
record.source_documents[] {document_id, label, document_sha256, origin, pages[] {page_id, page_number|null, label, registered, template}}
record.academic_blocks[]  {block_id, period_count (0/2/3/4/6), grade_level ("Classified as"), school_year, school, session_type, general_average,
                           placements[] {document_id, page_id, panel_label|null}  (<= 4; several blocks may share a page),
                           rows[] {row_id, curriculum_year, subject, cs_ave, action_taken, credits_earned, final_rating, units, remarks,
                                   periods{n}, ocr_readings[]}}
```
- **Actions:**
  - `add_document`, `add_page`, `set_block_placement`;
  - `assign_reading {path, reading_id}`;
  - plus the H1–H3 actions.
- **Older drafts:** `model.upgrade()` handles them (draft-only; nothing derived). Approved and rejected records are never modified.

### OCR reading placement
- **UI:** under each entry, "OCR reading (not yet placed)" shows the value, confidence and `describeSourceColumn()` ("printed column not identified by the template (grid column N, table row M)").
- **Placing:** "Place in…" sends `assign_reading`. The cell becomes `automatic` and is verified by that user; `machine.assigned_from_reading` is set and the reading stays unchanged. The selected-cell panel shows "Read from: …".

### Test results [M]
- **Backend:** 232 passed, 5 skipped, exit 0 → `backend/CV/research_runs/verification/regression_preh4.txt`.
- **Frontend:**
  - `node --test` 22/22 → `frontend_tests_preh4.txt`;
  - `vite build` ok;
  - ESLint: only the 2 findings already in HEAD.
- **Production `import app`:** ok.
- **Not performed:**
  - live MongoDB integration: `backend/test_h2_mongo_integration.py` needs `DOCUCHAIN_TEST_MONGO_URI` pointing to a throw-away DB; there is no local `mongod`;
  - any browser smoke test: needs a local backend + MongoDB and `VITE_API_URL=http://localhost:5001`; dev blocks non-local APIs.

### Not yet supplied
- The cleaned historical Form 137 reference images (three images mentioned by the team) have **not been received**. Field definitions rest on the destination workbook's labels only (`Form137-1page-Template.xlsx`, labels read).
- There is no authentic blank DECS form, so Phase 1D and multi-panel template geometry remain blocked.

### Outstanding decisions
- **Registrar confirmations** (report §5):
  1. what is written in the Curriculum Year column on historical forms;
  2. what CS AVE. means;
  3. which printed column the OCR "grade" reads (then set `grade_semantic`);
  4. Units vs Credits Earned;
  5. whether unreadable / unavailable entries may be approved;
  6. which uncaptured workbook fields to add (adviser, attendance, advanced/lacking units, end-of-year Classified as, total years);
  7. panel naming.
- **Earlier open items:** the self-approval policy; deletion of the quarantined files; the incident review; the 271 HEIC photos in `origin/main` history.
- **IMAGE STORAGE:** pending institutional authorization. MongoDB is Atlas (cloud), so persisting page images = sending student images externally. **Recommended default (option A):** no server image storage. Store coordinates plus `document_sha256`; the registrar re-selects the local file, and the browser computes SHA-256 and displays it only on a match. Option B (GridFS) only with written authorization, retention covering backups, and API-only access.

### NEXT MILESTONE: H4 Source Comparison (option A unless authorization says otherwise)
**Must account for:**
- multiple documents per student;
- multiple pages per document;
- multiple academic panels per page;
- multiple source regions per block (`placements`);
- page-specific coordinates (`page_id` in every region);
- cell-level source evidence;
- local image re-selection with fingerprint verification;
- manual entry when extraction or registration fails (unchanged; every cell stays enterable).

**Reuse (exact):**

| Area | Reuse |
|---|---|
| Geometry | `backend/CV/geometry.py`: `region_box`, `box_quad`, `apply`, `rectify_region` (its `meta.box_frame`); add `frame_box_to_normalized`, `crop_box_to_frame` |
| Field crops | `backend/CV/form137_ocr.py`: `process_image` (field loop, `_crop`, `H_original_to_frame`, `frame_size`); `_frame_preview` (the frame-space preview, so frame boxes overlay it directly) |
| Table crops | `form137_ocr.py`: the table field branch (the `extract_subjects` call; `columns` output) |
| Cell boxes | `backend/CV/table_extract.py`: `extract_subjects`, `extract_subjects_open_grid`, `_row` (add `box_crop` and deskew angle to the evidence) |
| Signed passthrough | `backend/CV/export_form137.py`: `to_target_schema`, `_field_metadata` (pass `source_region`; `details` stays excluded from the signed payload, see `receipt.EXCLUDED_KEYS`) |
| Records | `backend/api/records/model.py`: `_machine_evidence` and `record_from_extraction` (already read `source_region`); `new_document` / `new_page`; `set_block_placement`; `upgrade()`. `service.py`: `create_draft`, plus a new `add_page_from_extraction` (receipt-verified, version-checked); `routes.py`: `POST /records/<id>/pages` |
| Frontend | `lib/recordMapping.js`: `evidenceOf` (extend to `frame_normalized` + `page_id` + `registered`), `describeSourceColumn`, `jumpTargets` / `domIdFor`. `pages/ReviewPage.jsx`: preview card (zoom/pan, overlay box), `selectedEvidence` panel, `pageOptions` / `placementText`; add local file re-select + `crypto.subtle.digest("SHA-256")` check against `document_sha256`. `hooks/useRecords.js`: `addPage`. |
| Tests (synthetic only) | `backend/test_pre_h4_corrections.py` patterns; new `backend/test_h4_source_regions.py` |

**Do not:** build a new OCR pipeline, process quarantined or unauthorized student images, invent page or panel layouts, or re-run benchmarks or training.

## Fork environment audit (2026-12-01) - DONE (read-only), awaiting approval
- Report: `docs/FORK_ENVIRONMENT_AUDIT.md`.
- **Current state:** no `.env` / `env.txt` files exist, and no relevant variable is set in the shell, so the working tree currently holds no inherited credentials.
- **Git:** `main` tracks `origin` = MALJDano/docuchain-GNHS; there is no `upstream` remote and no `.github/` workflows. Fork status and any Render/Vercel auto-deploy links are UNVERIFIED (dashboard-side).
- **Key risks:**
  - `mongodb.py` hard-codes the DB name `docuchaindb-v2`: any URI on the production cluster = the production DB;
  - a production build without `VITE_API_URL` falls back to the production API;
  - the default `CORS_ORIGINS` includes the production frontend;
  - `python app.py` binds 0.0.0.0 with debug, so use `flask --app app run --host 127.0.0.1`;
  - `DOCUCHAIN_RECEIPT_KEY` is not in the templates.
- **Missing:**
  - a disposable MongoDB (no `mongod`; Docker present, pull needs approval);
  - dev secrets;
  - a seed Admin (no script);
  - confirmation of the fork and its deploy links.
- **NEXT:** approval to set up an isolated Mongo, then integration tests + browser smoke test. H4 is still pending the image-storage decision.

## Local isolated integration testing (2026-12-01) - DONE, awaiting review
- Report: `docs/LOCAL_INTEGRATION_TEST_REPORT.md`.
- **Configuration:**
  - The Atlas `.env` was moved by the user to `backend/.env.atlas.disabled` (git-ignored; never read).
  - New development-only `backend/.env` (git-ignored): local Mongo, generated JWT/receipt secrets, local CORS, external OCR off, HWR off, HF offline.
  - `mongodb.py` now fails closed: outside production (`RENDER` / `DOCUCHAIN_ENV=production`), any non-local or SRV `MONGO_URI` is refused at import. New `backend/test_mongo_target_guard.py` (4).
- **Infrastructure:** container `docuchain-dev-mongo` (`mongo:7`, `127.0.0.1:27017`). Synthetic accounts `*@docuchain.test`; passwords in the scratchpad `devtest/dev_accounts.json`.
- **Results:**
  - Mongo integration: **5/5 passed** (first live run).
  - Regression: 239 passed, 2 failed. Both are environment-dependent (default-CORS / HWR assertions) and pass (15/15) with default values.
  - Frontend: 22/22; build ok.
  - API smoke: **36/37**. The failure is a real finding: `app.py` `ensure_cors_headers` allows any `*.vercel.app` origin with credentials (pre-existing; NOT changed).
  - Backend network connections: only 127.0.0.1.
- **NOT done:** in-browser testing (no browser automation). A manual checklist is in report §6.
- **NEXT:** the user's manual browser check; a decision on the CORS wildcard fix; H4 is still pending the image-storage decision.

## Hardening stage (2026-12-01) - DONE, awaiting review
- Report: `docs/HARDENING_REPORT.md`.
- **CORS:**
  - `app.ensure_cors_headers` is exact-match only (the `.vercel.app` suffix rule and the hard-coded localhost pair were removed);
  - `config.parse_cors_origins` accepts only exact origins (wildcard/regex entries would otherwise become flask-cors prefix regexes) and records rejects;
  - flask-cors `always_send: False`;
  - `backend/test_cors_policy.py` (10, real responses in a child process); live curl confirms.
- **Environment-independent tests:** THREE tests fixed (test_auth_login config, test_cv_resilience HWR, test_cv_resilience CORS, the last of which only passed because of the wildcard).
- **Bootstrap:** `backend/bootstrap_admin.py`:
  - local CLI; refuses production, non-local Mongo, or an existing Admin;
  - password via hidden prompt or stdin only;
  - uses `api.users.service.create_user`;
  - writes an event to the NEW `security_events` collection;
  - `backend/test_bootstrap_admin.py` (7).
- **Results:**
  - full suite 259 passed / 0 failed / 0 skipped with `.env` PRESENT and with `.env` ABSENT;
  - frontend 22/22;
  - Mongo still local.
- **DEPLOY RISK:** production `CORS_ORIGINS` must list the production frontend exactly; Vercel previews are no longer trusted.
- **NEXT:** the user's manual browser check; deployment review of `CORS_ORIGINS`; H4 still pending the image-storage decision.
