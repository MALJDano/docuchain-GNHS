# Repository Privacy Cleanup Plan, revision 2 (prepared, NOT executed)

| | |
|---|---|
| Date | 2026-12-02 |
| Repository | `MALJDano/docuchain-GNHS`. Local clone at `main` = `origin/main` = `1daea46`. 147 commits, one branch, no tags, no stash. |
| Status | **Preparation only.** Nothing has been rewritten, deleted, force-pushed or published. Remotes are unchanged. No upstream repository or fork was modified. Atlas was not contacted. No quarantined image was opened, decoded or displayed. `backend/CV/check.png` was not opened. |
| Approval | **Cleanup direction approved by the owner, 2026-12-02 (§1.0, D12–D22).** It covers updating this plan and preparing the cleanup only. No rewrite, force-push, remote deletion, backup destruction, deployment, commit or push has been authorized yet. |
| Supersedes | Revision 1 of this document (same date). The revision 1 questions answered by the owner are in §1. |
| Stage 1 (Phase C, §5.2) | **Prepared as uncommitted changes on the local branch `privacy/content-fix` (2026-12-02). Not committed, pushed or merged.** See [PRIVACY_STAGE1_CONTENT_FIX_REPORT.md](PRIVACY_STAGE1_CONTENT_FIX_REPORT.md). The history rewrite (§5.3 onward) has **not** started. |
| Values | **No personal value, secret value or contributor email address appears in this document.** All scans compared values in memory and reported only field types, masked IDs (for example `STUDENT_NAME_3`), short hashes, counts and paths. |

Tags: **[V]** verified in the local repository or with a read-only public API call. **[U]** unverifiable from here (private GitHub settings, dashboards, other people's clones).

---

## 1. Confirmed decisions (owner, 2026-12-02)

| # | Decision | Consequence in this plan |
|---|---|---|
| D1 | Remove **all 271** historical HEIC images, **including the five registration references** (`backend/CV/Images/IMG_0958/0961/0965/0971/0981.HEIC`). | Path removal list in §5.3. The whole `backend/CV/Images/` tree is removed. |
| D2 | **Do not** recreate image-based registration from synthetic or invented layouts. Registration stays unavailable until **verified blank structural references** exist. | §7. Before the rewrite, a code change makes "no reference" a handled state (manual-assisted mode) instead of an HTTP 500. |
| D3 | Replace the real contents of `backend/CV/ground_truth.json` with **synthetic records**. | Phase C commit (§5.2), and **every historical version** is swapped for the synthetic file during the rewrite (§5.3 step 6). |
| D4 | Redact real student-identifying details in **current** source and documentation and use clearly synthetic placeholders. | Phase C file list in §2.3. History is handled by text replacement. |
| D5 | Redact school details and school years **wherever they are associated with identifiable student records**. | Applied per file in §2.3 (column "associated school data"). Generic years and the institution name in non-record contexts are kept (Q-O6). |
| D6 | Remove the trained `.pkl` weights from history, pending authorization and provenance review. | `backend/CV/weights/*.pkl` (3 files) in the removal list. Metrics JSON and `active_config.json` are kept. |
| D7 | Prune commits that become empty; keep meaningful history. | 23 commits become empty (§5.6). All are uploads, deletions of sensitive files, or the `env.txt` commit. |
| D8 | **Rotate all exposed credentials before any history rewrite.** Never print or reproduce their values. | §4. A gate in §5.1 blocks the rewrite until rotation is confirmed. |
| D9 | `git-filter-repo` and Gitleaks approved **in an isolated environment** only. | Installed outside the project (§3.5). No global tool and no project dependency was changed. |
| D10 | **No backup** containing expired records until its location, custodian, encryption, access restrictions and disposal period are confirmed. | No backup was made. §8 describes rollback with and without an approved backup. |
| D11 | **Do not open** `backend/CV/check.png`. Record it as unresolved pending authorized institutional review. | Unresolved item U1 (§6). It is a **blocking gate**: the rewrite runs once, so its outcome must be known first. |

### 1.0 Cleanup direction approved (owner, 2026-12-02)

The repository owner approved the recommended decisions and the overall cleanup direction. These decisions **add to D1–D11 and override them where they conflict**.

| # | Decision | Consequence in this plan |
|---|---|---|
| D12 | The **36 byte-identical copies** of confirmed `sf10/` images are **class A**: the 18 root `IMG_1976…1994.HEIC` and the 18 `Images/IMG_1866…1883.HEIC`. | §1.2 mapping. Q-D1 resolved. Identity was established by Git blob ID only; no image was opened. |
| D13 | **Preserve all class A data** until system testing is formally complete (D18) **and** written deletion confirmation is obtained. | Gate R-T (§1.3) and gate G9 (§5.1). Class A is not "expired" (Q-D6). |
| D14 | **All other historical documents stay class B** unless separately verified. | §1.2. |
| D15 | Class B **must not be used for training or testing**. | §1.2. Three existing CV tests still load the class B references when present (§2.6). They must be changed before the Phase C commit. |
| D16 | **Reference-only structural research is permitted.** **Production template registration** needs **verified blank forms and registrar approval**. | Q-D4 resolved. §7.3 adds a registrar approval step. Layout coordinates calibrated on class B photos (`regions_*.json`) may inform research but are not approved for production registration until they are recalibrated on verified blank forms (§7.3 step 4). |
| D17 | **Remove old reference-derived weights, YOLO training data, crops and other unauthorized derived training artifacts** through the approved cleanup process. | §5.3: `backend/CV/weights/*.pkl`, `crop_*.png`, `json_out/`, historical `ground_truth.json` values, and **`backend/CV/training/dataset_yolo/`** (newly added). `tools/privacy/pending_removal.txt` is updated to match. Removal happens only in the approved rewrite, not by deleting files now. Class A-derived research outputs (`research_runs/phase1d/`) are **not** covered by D17; they follow D13. Synthetic crops (`docs/artifacts/phase1/crops_*_synthetic_*.png`) are class C and are kept. |
| D18 | **System testing is complete** when documented acceptance tests have passed **and the owner has signed off**. | Q-D5 resolved. Gate R-T1 (§1.3). |
| D19 | **`check.png` stays quarantined** until an authorized reviewer classifies it. | U1 and G3 are unchanged. |
| D20 | **Git history cleanup is approved in principle**, subject to the preservation requirements (D13, G9) and coordination with the repository owners. | S1 is approved in principle **for `MALJDano/docuchain-GNHS` by its owner**. It is **not** approval from `Whiplink` (upstream) or the data controller. Execution still needs the explicit approvals in §11 (rewrite, then push). |
| D21 | **Coordinate** backup deletion, fork and clone cleanup, and third-party service cleanup **with their respective custodians**. | S2, S3 and S4: the direction is approved. Each custodian or account owner still has to agree before anything in their scope is deleted. |
| D22 | **Credential rotation is urgent and independent.** | §4 and Q-O2 are unchanged. Rotation does not wait for any other item. |

**Execution limits attached to this approval (owner, 2026-12-02).**
- The approval covers **updating this plan and preparing the cleanup** only.
- It does **not** replace approval from external repository owners, backup custodians or account owners.
- No class A image is deleted before testing is complete and confirmed in writing.
- `check.png` is not opened or processed.
- No history rewrite, force-push, remote deletion, backup destruction or deployment yet.
- No commit or push without separate approval.

### 1.1 Institutional authorization (recorded 2026-12-02)

| | |
|---|---|
| Authorized by | The **school principal** (as reported by the repository owner, 2026-12-02). |
| Scope as recorded | **Necessary work concerning the historical Form 137 records supplied for the DocuChain project.** This is recorded as an authorization covering the **supplied records generally**. Since the owner's clarification of 2026-12-02 (§1.2), the "supplied records" are the **school year 1994–1995 Form 137 images (class A)** only. Reference-only documents (class B) are **not** supplied training data, and this authorization does not cover using them for training. |
| Stated rationale | Graduates from 1994–1995 are unlikely to need their documents again. |
| Form | Reported verbally through the repository owner. A written copy (date, signatory, wording) has not been attached to this plan (Q-O1). |

**Not covered.** This authorization is **not** recorded as explicit authorization for any of the following. Each needs **separate scope confirmation** with the repository owners and the data controller named in §10 before it is carried out:

| # | Activity | Confirm with |
|---|---|---|
| S1 | Destroying **every historical Git copy**: rewriting this repository's history (§5.3–§5.5) and purging GitHub caches and PR refs, and the upstream repository `Whiplink/docuchain-revamp`. | Data controller; `MALJDano` for this repository; `Whiplink` for upstream |
| S2 | **Deleting backups**: any backup made under D10 / Q-O3, and any other existing copy kept as a backup. | Data controller and the backup custodian |
| S3 | **Deleting collaborators' forks and local clones**: `Cj22500`/`Cyril22500` forks, and clones held by `Whiplink`, `Ddrew11`, `paul.bermudez` and the owner, plus originals on contributors' devices. | Data controller and each holder |
| S4 | **Removal from third-party deployments or external services**: Render and Vercel builds and caches, GitHub Support purge requests, and any data sent to Gemini or Google Cloud. | Data controller and each account owner |

**Status after the owner's approval of 2026-12-02 (§1.0):**
- **S1:** approved **in principle** for `MALJDano/docuchain-GNHS` by its owner (D20), subject to D13 and G9. Still needed: the data controller (Q-O1 b), `Whiplink` for the upstream repository (Q-O4), and the explicit rewrite and push approvals (§11).
- **S2, S3, S4:** the direction is approved (D21). Each still needs agreement from its own custodian, holder or account owner. The owner's approval does not substitute for theirs.

**Year coverage (resolved by the owner's clarification, 2026-12-02).** The rationale names 1994–1995 graduates, and the only officially supplied student data are the 1994–1995 images (§1.2). The other school years in the repository (1983 to 2015) are reference-only documents, outside the supplied set. Their own provenance and authorization are open (Q-D3).

**Independent of this authorization: credential rotation (§4, R1–R9) remains an URGENT, separate security action.** It does not wait for the authorization, scope confirmation or any history rewrite. It is required whatever happens to the records or the history.

### 1.2 Data classification and permitted use (confirmed by the repository owner, 2026-12-02)

| Class | What | Permitted use | Not permitted | Retention |
|---|---|---|---|---|
| **A: Official training images** | The **only** officially supplied student data: Form 137 images from **school year 1994–1995**. Confirmed set: **all of `backend/CV/Images/sf10/`** (owner, 2026-12-02). | Authorized DocuChain **development, training and system testing**, locally and under access control (agents.md §13). | Any use outside DocuChain. Publication. Upload to external OCR or model services without separate institutional authorization. | Until **system testing is completed**. Deletion must then be **confirmed** with the school authority / data controller (gate R-T, §1.3). |
| **B: Reference-only documents** | **All other** historical Form 137 documents in the project (other school years and layouts). | **Reference-only structural research** (D16), e.g. understanding layouts. | **Must not** be classified as officially supplied training data. **Must not** be used for training **or testing** (D15). Not a production registration reference: production needs verified blank forms and registrar approval (D16). | Not covered by §1.1. Provenance, authorization and retention are open (Q-D3). |
| **C: Synthetic records** | Invented values and rendered pages that match no person (`backend/CV/ground_truth.json`, `research_runs/datasets/synthetic_v1`, `generate_synthetic.py` output, test fixtures). | Development and **automated tests**. | Mixing in real values. | No restriction. |
| **D: Derived artifacts** | Crops, OCR and extraction outputs (`json_out/`), annotations, labels, ground-truth transcriptions, derived datasets, research outputs (`research_runs/`), consensus images, and trained models and weights. | **Same class as their source.** An artifact derived from class A is class A; one derived from class B is class B. A model trained on any real image falls under the stricter of its sources. | As for the source class. | As for the source class. Every class D item from class A is part of the R-T review. |

**Owner confirmation, 2026-12-02 (Q-D1 resolved for `sf10/`).** The repository owner explicitly confirmed that **everything inside `backend/CV/Images/sf10/`** is verified, officially supplied and authorized 1994–1995 Form 137 documents. The **entire directory is class A**: all 230 HEIC files and the placeholder file `sf10/1994-95`, at every commit where they appear.
- This confirmation covers **that directory only**. It is **not extended** to any other directory or file, whatever its name, content or similarity. The 36 byte-identical copies elsewhere were classified **separately** by the owner as class A (D12).
- **Every other historical Form 137 document stays class B** unless separately verified (D14).
- Class A images are **preserved until system testing is complete and deletion is confirmed in writing** (gate R-T, §1.3). Nothing in this plan deletes, moves or copies them before that. Gate G9 (§5.1) still restricts the history rewrite.

**Mapping of repository items.** Apart from the confirmed `sf10/` row, this is based only on file paths, Git metadata (including Git blob IDs) and existing documentation; **no image was opened, processed or copied**:

| Item | Class | Basis |
|---|---|---|
| `backend/CV/Images/sf10/` (230 HEIC + placeholder `1994-95`) | **A (confirmed by the owner, 2026-12-02)** | Owner confirmation above. Consistent with `GAP_ANALYSIS_AND_PLAN.md:118` (a 1990s DECS Form 137-A) and the placeholder created just before the uploads (`bee64d9`). |
| 18 root `IMG_1976…1994.HEIC` | **A (D12, owner, 2026-12-02)** | Their Git blob IDs at `HEAD` are identical to blobs in `sf10/` (18 of 18), so they hold the **same bytes** as confirmed class A files. The numbers in the file names are camera sequence numbers, **not years**. |
| 18 `Images/IMG_1866…1883.HEIC` | **A (D12, owner, 2026-12-02)** | Their Git blob IDs at `HEAD` are also identical to blobs in `sf10/` (18 of 18). |
| 5 registration references `Images/IMG_0958/0961/0965/0971/0981` | **B** | Their school years / layout eras are 2015, 2007, 2010, 1983 and 2008 (template registry and the former ground truth), none of them 1994–1995. No blob is shared with `sf10/`. |
| `backend/CV/check.png` | unresolved (U1); handled as B (no training, no tests) until resolved | Not opened. Its blob is not in `sf10/`. |
| `Images/5 types`, `Images/Dummy data/*` | placeholders / not student data as far as recorded | Not covered by the `sf10/` confirmation. |
| History-only `crop_*.png`, `json_out/*`, former `ground_truth.json` values | **B** (class D of B) | Derived from `IMG_0958` / `IMG_0965` and the five references. |
| `backend/CV/weights/*.pkl` | **B** (class D of B), possibly mixed | The training scripts used the reference photos and values transcribed from them (§2.3). **This conflicts with "must not be used for training" (point 4).** The weights are already disabled in production (§3.2) and scheduled for removal (D6, **D17**). |
| `backend/CV/training/dataset_yolo/` (202 tracked files: labels, `manifest.json`, `data.yaml`) | **B** (class D of B) | Generated from augmentations of the five references (`generate_yolo_dataset.py` `TEMPLATE_CONFIGS`). Box coordinates only; no record values matched (§1.2 of revision 1). **Removed by the approved rewrite (D17).** |
| `regions_*.json` and `TEMPLATE_REGISTRY` | layout coordinates (no personal data), calibrated on class B photos | Permitted for reference-only structural research (D16). **Not approved for production registration** until recalibrated on verified blank forms with registrar approval (§7.3). |
| `backend/CV/research_runs/phase1d/` (local, ignored) | **A (class D of A)** | Classified by source provenance: `research/phase1d_structure.py:4` records that it processes `backend/CV/Images/sf10` only. Never committed. Part of the R-T inventory. |
| Other `backend/CV/research_runs/` outputs (local, ignored) | **by source**: A only where the recorded source is `sf10/`; C for `datasets/synthetic_v1`; otherwise B | Each output takes the class of its recorded source. An output with no recorded source is treated as B for use (no training) and as A for retention (not deleted before R-T) until its provenance is established (Q-O10). |

**Derived artifacts (class D) follow source provenance, not location.** An artifact is class A only when its recorded source is class A: `sf10/` or one of the 36 copies (D12). An artifact derived from class B, or from an unrecorded source used for training, is an **unauthorized derived training artifact** and is removed under D17. An artifact with mixed sources follows the stricter class for use (B: no training) and is kept until R-T for retention.

**How this interacts with earlier decisions:**
- **D1 (remove all 271 images from Git history)** concerns **Git copies** only. Removing class A from Git is **not** deletion of the official images. Git is not approved storage for them, but they must stay available, in **approved storage outside Git**, until system testing completes (§1.3). If Git is currently the **only** copy, the rewrite would destroy class A before testing ends (Q-D2, gate G9). The local working copy of `sf10/` is part of a Git clone, so it does **not** satisfy G9 on its own: checking out the rewritten history would remove it.
- **D6 (remove `.pkl` weights)** is reinforced and extended by D17: weights, YOLO training data, crops and other training artifacts derived from class B are removed.
- **"Expired" wording:** D10 and §5.5 describe the records as expired. That predates this clarification. Class A is **retained until testing completes**, not expired; whether class B is past retention is open (Q-D6).
- **This clarification is not authorization to delete all digital copies.** Git history cleanup (S1), backups (S2), collaborator copies (S3) and third-party deployments (S4) remain **separate scope decisions** (§1.1).

### 1.3 Gate R-T: post-testing retention review and deletion confirmation (class A)

Opens only when **system testing is formally complete** (D18: documented acceptance tests passed and owner sign-off). No deletion happens before every box is ticked **and** the school authority / data controller has confirmed in writing.

- [ ] **R-T1** System testing complete under D18: the documented acceptance tests (list, version, date, results) have passed **and** the owner has signed off in writing.
- [ ] **R-T2** Inventory of class A and **every class D item derived from it**, with location and holder:
  - the 1994–1995 images (every location, inside and outside Git);
  - **crops** and field and cell images;
  - **OCR / HWR outputs** (raw and normalized JSON, extraction receipts, logs that contain values);
  - **annotations**: labels, `labels.csv`, ground-truth transcriptions, registrar corrections and verification records;
  - **derived datasets**: YOLO or HWR training sets, augmentations, `research_runs/`, consensus or composite images;
  - **model artifacts**: trained weights and checkpoints, fine-tuned models, and metrics files that embed examples;
  - copies in databases (records stored by H1–H3 testing), caches and preview images.
- [ ] **R-T3** For each item, a recorded decision (delete, keep or anonymize) with its legal or institutional basis. Model artifacts get a memorization assessment if kept (D6).
- [ ] **R-T4** **Written confirmation** of the deletion list from the school authority / data controller (Q-O1).
- [ ] **R-T5** Deletion locations limited to what R-T4 confirms. Git history (S1), backups (S2), collaborator copies (S3) and third-party services (S4) are **only** included where their own scope confirmation has been given.
- [ ] **R-T6** Deletion carried out and recorded: what, where, when, by whom, method. The verification is repeated (§6) for any Git component.

Class B is **not** handled by R-T. Its handling depends on Q-D3 and Q-D6.

---

## 2. Findings (revision 2)

### 2.1 Images and record-derived files [V]

Unchanged from revision 1: 271 HEIC paths (235 distinct blobs, 498.7 MiB, about 90% of all history). They are in `backend/CV/Images/sf10/` (230), `backend/CV/Images/` (23) and the repository root (18), and every path is still tracked at `HEAD`.

Other files that hold or derive from real records:

| Item | Paths | At `HEAD` | Action |
|---|---|---|---|
| Field crops of real records | 14 `crop_*.png` at the root (`ff6b31d` → deleted `3e3c2ec`) | no | remove from history |
| Extraction outputs | `backend/CV/json_out/*.json` (5) | no | remove from history |
| Ground truth | `backend/CV/ground_truth.json`: 5 records with name, full name, LRN, date of birth, date of entrance, sex, school, elementary school, district, division, school year and general average, plus free-text `_comment_*` fields | yes | swap every version for the synthetic file (D3) |
| Trained weights | `backend/CV/weights/{ensemble_arbitrator,form137_detector,ocr_recognition_model}.pkl` | yes | remove (D6) |
| Placeholders inside `Images/` | `backend/CV/Images/5 types`, `Dummy`, `Dummy data/image`, `sf10/1994-95` | some | removed with `Images/` |
| `backend/CV/check.png` | added `b2f758d` | yes | **U1, unresolved; not opened** |

### 2.2 Commit messages and metadata [V]

- **Commit messages:** no real record value, LRN-like number or secret pattern was found in any of the 147 messages.
- **Paths:** no file or directory name contains a real record value. File names like `IMG_0958` are camera sequence numbers, not personal data.
- **Author and committer metadata** has 9 distinct identities. GitHub logins are listed here; emails are withheld.

| Identity (as in history) | Notes |
|---|---|
| `Ddrew11` | Uploaded all images through GitHub's web interface. Active 2026-09-12 to 2026-11-25. |
| `Cj22500` / `Cyril22500` | **Same account** (identical GitHub noreply ID). Also commits under a personal address. Author of PRs #1–#18 and of the `env.txt` untracking (`85e8462`). |
| `Jethro` / `Whiplink` | Same person (shared address). `Whiplink` is the GitHub login. Merged PRs #1–#18 and committed `env.txt` (`1217fa2`). |
| `Jethro Marcelo` | Two further address variants (one empty, one employer domain). Probably the same person [U]. |
| `paul.bermudez` | One commit (`08d9399`, 2026-09-11), **before** any record or secret entered history. |
| `Ma. Angelica Lynneth J. Daño` | Repository owner (`MALJDano`). |

These identities contain contributors' **own** personal email addresses (personal webmail and an employer domain). They are not student data, and this plan **keeps** commit authorship unchanged. Rewriting them with a mailmap is a separate choice (Q-O8).

### 2.3 Real record values in **current** files [V]

The method: take every value of the personal and school fields from **every historical version** of `ground_truth.json` and `json_out/*`, and search every blob in history for each one.

**Strong identifiers** (student name, full name, LRN, date of birth, date of entrance) at `HEAD`, in 12 files:

| File | Strong identifiers (masked count) | Associated school data (D5) |
|---|---|---|
| `backend/CV/ground_truth.json` | all (12 name forms, LRN, 4 dates of birth, 3 dates of entrance) | all; **replace the whole file (D3)** |
| `backend/CV/training/train_ocr_corrector.py` | 9 name forms, LRN, 4 dates of birth, **plus OCR misreads of names (lines 36–37)** | school, district, division, years |
| `backend/CV/experiment_decoding.py` | 9 name forms, LRN | school, years |
| `backend/CV/training/generate_yolo_dataset.py` | LRN, 4 dates of birth | school, district, division, years |
| `backend/CV/RESULTS.md` | 4 name forms, LRN, **OCR misreads (lines 44, 46)**, LRN misread | school, division, years |
| `ARCHITECTURE_IMPROVEMENTS.md` | 4 name forms, LRN, LRN misread | school, years |
| `IMPROVEMENTS_SUMMARY.md` | 4 name forms, LRN | school, years |
| `backend/CV/validate_accuracy_improvements.py` | 4 name forms, LRN | school, years |
| `backend/CV/THESIS_CV_OCR_REPORT.md` | 1 name, LRN | school, years |
| `backend/CV/training/train_arbitrator.py` | 2 name forms, LRN | school |
| `backend/CV/validators.py` | 2 dates of birth | **school, elementary-school, district and division vocabularies** (functional; see §7.4) |
| `backend/CV/composite_pages.py` | 1 name | — |

Further current-file findings that exact matching alone would miss:

1. **OCR misreads of real names**: `backend/CV/RESULTS.md:44,46`, `backend/CV/EXPERIMENT_3_SYNTHETIC.md:81`, a comment at `backend/CV/form137_ocr.py:1203`, and `backend/CV/training/train_ocr_corrector.py:36-37`. These need **regex or literal entries for the garbled strings** in the replacement file (§5.3 step 3).
2. **OCR misread of the real LRN**: hash `#94aef698`, edit distance 1 from the real LRN with the same 6-digit school prefix. It is in `ARCHITECTURE_IMPROVEMENTS.md`, `backend/CV/RESULTS.md` and `backend/CV/hwr_trocr.py`. Treat it as personal data.
3. **The "synthetic" name pool was seeded with real names.** `backend/CV/generate_synthetic.py` (lines ~57–72, added by `Ddrew11` uploads `f349f8a`, `e4a2757`, `d8698de`) contains **all 10** real name tokens of five or more letters. The generator can therefore reproduce real full names. Replace the pool with an independent list of placeholder names.
4. **History only:** older versions of `form137_ocr.py`, `hwr_trocr.py`, `test_pipeline.py` and `test_historical_enhancement.py` contained names, the LRN or dates of birth. The history text replacement handles these.

**Classified as not personal (kept):**
- Single name tokens on their own. Matches came from common words, a CSS keyword and the standard placeholder "Juan Dela Cruz". **Token-level replacement must not be used**, because it would corrupt code.
- Two short `name` values from the old `json_out`, which are generic OCR strings.
- Frontend mock records (`DashboardPage.jsx`, `DocumentsPage.jsx`, requestor and request-management pages) that use placeholder names. Their 12-digit numbers are **unrelated** to the real LRN (edit distance > 6, different prefix).
- Generic school years in tests, READMEs and phase reports that are not tied to a record.

### 2.4 Credentials: the three known items and a broader check [V]

**Method:**
1. Gitleaks 8.30.1 with its default rules over all history.
2. Gitleaks again with a DocuChain ruleset extending the defaults. It adds URIs with embedded credentials, project secret names, literal JWTs, Google keys, Render and Vercel tokens, and password literals.
3. An exact search of **every blob and every commit message** for each value from `env.txt`.
4. A review of every file ever matching `.env*`, `env.txt`, `*secret*`, `*credential*`, `*.pem` or `*.key`.

| # | Finding | Where | Status |
|---|---|---|---|
| C1 | Atlas `MONGO_URI` with user and password (real cluster host) | `backend/env.txt`, 3 versions (`1217fa2`, `5f96e34`, `b5a618d`; deleted `85e8462`) | known; rotate |
| C2 | `JWT_SECRET_KEY` | `backend/env.txt`, 3 versions | known; rotate |
| C3 | `GEMINI_API_KEY` | `backend/env.txt`, 2 versions | known; rotate |
| **C4 (new)** | **The Atlas password and the Gemini key as literals in a test** | **`backend/test_auth_login.py:85-86` at `HEAD`**, and in 4 earlier versions (`85e8462`, `f67d1b2`, `54d5ebb`, `1daea46`) | **Current source.** The test asserts that `.env.example` does **not** contain the leaked values, so it embeds them itself. Neither Gitleaks pass caught it, because the literal has no key name next to it. |
| C5 (derived) | `DOCUCHAIN_RECEIPT_KEY` falls back to `JWT_SECRET_KEY` when unset (`backend/api/records/receipt.py:42-48`) | runtime | If production ever ran without its own receipt key, receipts were signed with the leaked JWT secret. Rotate it and set it explicitly. |

**Checked and not secrets:**
- the 12 Gitleaks hits in root and backend `.env.example` (`dabc19c`, `c65e057`, `85e8462`): the placeholder password, host and JWT text match no real value;
- `receipt.py:43`, a code expression;
- `test_landing.py:15`, a test placeholder;
- `frontend/.env.example`, which has only `VITE_API_URL`.

No private keys, cloud tokens, JWTs or other connection strings were found. `CORS_ORIGINS` in `env.txt` reveals deployment URLs, which are not secret.

**Local, never committed [V]:**
- `backend/.env` and `backend/.env.atlas.disabled` (untracked, ignored). They hold live or older credentials and must be updated or destroyed after rotation.
- `backend/CV/research_runs/` (ignored). It probably holds outputs derived from the real images (Phase 1D). The rewrite does not reach it, so it needs its own retention decision (Q-O10).

### 2.5 Copies, collaborators and forks to coordinate [V/U]

| Copy | Evidence | Contains data? | Owner or contact |
|---|---|---|---|
| `origin` = `MALJDano/docuchain-GNHS` | The unauthenticated API returns 404, so it is **private** (or renamed) [V]. `git ls-remote`: only `HEAD` and `refs/heads/main`, **no `refs/pull/*`** [V]. | yes | `MALJDano` |
| **Upstream** `Whiplink/docuchain-revamp` | Merge `100ee30` ("Merge branch 'main' of https://github.com/Whiplink/docuchain-revamp"). PRs #1–#18 merged there by `Whiplink`. Not publicly visible [V]. | very likely: `env.txt` from 2026-09-12, images from `a526437` onward; later uploads depend on its sync state [U] | `Whiplink` (Jethro) |
| `Cj22500` fork(s) | PR source branches `Cj22500/main`, `fix/*`, `feat/*`, `enhance-*`. A second repository received PRs #1–#5, merged by `Cyril22500` (the same account), including PRs from `Whiplink/cyril`. | yes, up to each fork's last sync (`env.txt`, `json_out`, crops, `.pkl`, images through at least 2026-11-07) | `Cj22500` |
| `Ddrew11` | Uploader of all images; may hold the original photos outside Git. | yes (originals) [U] | `Ddrew11` |
| `paul.bermudez` clone | Last commit 2026-09-11, before any data. | only if pulled later [U] | `paul.bermudez` |
| This local clone `f:\MALJDano\GNHS\docuchain-GNHS` | Full history, plus dangling (unreachable) blobs that hold record values. | yes | `MALJDano` |
| Related **public** repositories: `parodez/docuchain-fe`, `Whiplink/docuchain-backend`, `Whiplink/docuchain-fe` | Public listing [V]. Last pushed 2026-07-25 / 07-01 / 01-12, all **before** the first data commit (2026-09-12). | unlikely; owners should confirm | `parodez`, `Whiplink` |
| Render and Vercel | `frontend/vercel.json` is tracked; Render is referenced in code. Build caches and source snapshots of old commits [U]. | possibly | deployment account owner |
| Google (Gemini) | `cv_external/service.py` and `ALLOW_EXTERNAL_OCR`. If it was ever enabled, **page images may have been sent to Gemini** [U]. | possibly (outside Git) | Google Cloud project owner |

No public fork of `docuchain-GNHS` or `docuchain-revamp` exists [V]. Private forks and the collaborator list of each repository are visible only to their owners [U].

---

### 2.6 Existing tests that use class B images (conflicts with D15) [V]

Found by reading test source only; no image was opened. These tests load the five class B registration references whenever the files are present, and skip otherwise:

| Test file | Lines | Class B image used |
|---|---|---|
| `backend/CV/test_phase0_integrity.py` | 240–245, 339–352 | `Images/IMG_0961.HEIC`, `Images/IMG_0958.HEIC` (reference directory `Images/`) |
| `backend/CV/test_pipeline.py` | 59–73 | `Images/IMG_0958.HEIC` |
| `backend/test_cv_resilience.py` | 185–194 | all five references |

They run in any working copy that still has the images, including this one. That is why Stage 1 ran the CV tests only in an image-free export, where they skip.
- **Required before the Phase C commit (§5.2):** remove these class B dependencies. Either replace them with synthetic rendered pages (class C), or remove the cases. They must not be made to run on class A instead unless that is a documented acceptance test (D18).
- **Interim rule:** do not run these tests in a working copy that contains `backend/CV/Images/`.
- **Done, uncommitted (Q-T1 approved by the owner, 2026-12-02).** The three tests now use generated synthetic references and pages (`backend/CV/synthetic_references.py`). That fixture removes the fallback to `backend/CV/Images` and makes any image load from that folder, of a HEIC file or of `check.png` fail the test. Verified with the photo folders present and absent.
- **Q-T2, completed subject to review (owner approval, 2026-12-02), uncommitted:** `backend/CV/test_model_lab.py::test_model_lab_engine_status_toggle_and_playground` used to load `Images/IMG_0958.HEIC` (class B) through registration whenever the photos were present. It now runs inside the same fixture. It asserts that every reference lookup returned the generated 2015 reference, that this reference was loaded and registration ran against it, and that no other image path (nothing under `Images/`, no HEIC) was loaded.
- **Audit after Q-T1 and Q-T2:** an instrumented run of the whole backend suite (266 passed, 0 failed, 9 skipped) found no test that queries `backend/CV/Images` or a HEIC path.

## 3. Production impact of the removals [V]

### 3.1 The five reference photos **are** required by production code paths

| Path | Behaviour once `backend/CV/Images/` no longer exists |
|---|---|
| `backend/api/cv/service.py:58,188-198` (`REFERENCE_DIR = CV/Images`) | **Every** API extraction returns **HTTP 500** ("reference image directory does not exist"). This is a hard break, not just a loss of registration. **Must be fixed in Phase C.** |
| `template_selection.classify_template` (`auto` mode) | All references are reported in `missing_references`, status `unknown`, document status `unknown_template`. Every field is empty and the page preview is returned (`form137_ocr.py:1729-1739`). This is a handled state, but the reason text ("best was None with 0 inliers") does not say that the references are missing. |
| Explicit template (`register_document`) | Alignment is not attempted. The document is `unregistered`, and each field is marked `unaligned` and forced to review (`form137_ocr.py:600-606, 1236-1240`). Values from unregistered crops still appear as review candidates. Agents.md says fields whose source association cannot be established must not be auto-populated, so Phase C should decide whether unregistered pages show readings at all (§7.2). |
| Tests | `test_pipeline.py:59` and `test_phase0_integrity.py:240,339` already **skip** when the references are missing. `test_cv_resilience.py` uses file names only. |
| Non-production scripts | `validate_accuracy_improvements.py`, `generate_yolo_dataset.py`, `research/dataset_summary.py`, `compare_crops.py`, `label_tool.py` and `composite_pages.py` stop working on real images. That is expected. |

### 3.2 The weights are **not** used in production

- The trained detector is disabled in production (`form137_ocr.py:1722-1725`), and `test_model_lab.py:212` asserts `use_trained_models_in_production == False`.
- Only Model Lab loads the `.pkl` files. It reports missing weights explicitly (`model_lab_engine.py:169-173`).

### 3.3 `ground_truth.json` is **not** used in production

`test_phase0_integrity.py:395-419` enforces this. Its readers are `research/dataset_summary.py` and `fill_labels.py`, both research or labelling tools, and the synthetic file keeps them working.

### 3.4 Pruning empty commits removes no meaningful history

All 23 commits are image uploads, placeholder files, the `env.txt` commit `5f96e34`, or `3e3c2ec`. That last one is titled "Enhance Form 137 OCR pipeline…" but only deletes `json_out` and crops (§5.6).

### 3.5 Isolated tooling (installed, nothing run against a mirror)

| Tool | Version | Location | Integrity |
|---|---|---|---|
| `git-filter-repo` | 2.47.0 (has `--sensitive-data-removal`, `--file-info-callback`, `--dry-run`) | dedicated venv in the session scratchpad (`…/scratchpad/tools/fr-venv`) | from PyPI over pip's HTTPS |
| Gitleaks | 8.30.1 `windows_x64` | `…/scratchpad/tools/gitleaks/bin` | SHA-256 `d29144deff3a68aa93ced33dddf84b7fdc26070add4aa0f4513094c8332afc4e`, equal to the published checksum |

The scratchpad is temporary. For execution, reinstall the same versions into the durable isolated folder chosen in Q-O9 and check the same checksum. Nothing was added to `PATH`, to a global site-packages, or to `requirements*.txt` or `package.json`.

---

## 4. Credential rotation checklist (gate: complete before §5)

Never paste a value into chat, an issue, a commit, a PR or this document. Record only **who rotated what, and when**.

| # | Item | Action | Done by / date | Verified |
|---|---|---|---|---|
| R1 | **Atlas database user** (C1, C4) | In Atlas (by the Atlas project owner, outside this assistant), **delete** the leaked database user and create a new user with a new strong password and least privilege. Restrict Network Access to the deployment egress. Review Atlas access and audit logs from **2026-09-12** onwards for unknown IPs and bulk reads. If unauthorized access is suspected, follow the institution's breach procedure. | | ☐ |
| R2 | **`JWT_SECRET_KEY`** (C2) | Generate a new value (≥ 64 random bytes) and set it in Render (and Vercel if used). All sessions become invalid; tell users to sign in again. | | ☐ |
| R3 | **Gemini API key** (C3, C4) | **Revoke** (delete) the key in Google Cloud or AI Studio; do not just restrict it. Review usage since 2026-10-05. Determine whether any request carried student page images (Q-O11). | | ☐ |
| R4 | **`DOCUCHAIN_RECEIPT_KEY`** (C5) | Set an explicit new value (≥ 32 characters) in production so it no longer falls back to the JWT secret. Decide whether receipts signed earlier must be re-issued. | | ☐ |
| R5 | Deployment variables | Update `MONGO_URI`, `JWT_SECRET_KEY`, `DOCUCHAIN_RECEIPT_KEY` and (if still used) `GEMINI_API_KEY` in Render and Vercel. Redeploy, and confirm login, records and extraction work. | | ☐ |
| R6 | Local copies | Update `backend/.env`. Securely delete `backend/.env.atlas.disabled` after confirming it is not needed (it holds old Atlas credentials). | | ☐ |
| R7 | Other people's copies | Ask `Whiplink`, `Cj22500`, `Ddrew11` and `paul.bermudez` to delete any local `env.txt` or `.env` holding the old values. | | ☐ |
| R8 | Remove the literals from current source (C4) | Phase C: rewrite `test_auth_login.py` so it checks `.env.example` **by pattern** (placeholders only: no `user:pass@` with a non-placeholder host, no key-shaped values), with no embedded real values. | | ☐ |
| R9 | Confirm | Check that the old Atlas user can no longer authenticate and the old Gemini key returns an auth error. Test this from the owner's console, not from this assistant, which must not connect to Atlas. | | ☐ |

Rotation is what actually neutralizes C1–C4. The history rewrite only removes old values that no longer work.

---

## 5. Exact history-rewrite procedure (**requires separate approval; not run**)

All commands are for Git Bash. `$WORK` is a new folder on **encrypted** storage, outside the project and outside any synced folder such as OneDrive (Q-O9). `$FR` is the isolated `git-filter-repo`, and `$GL` the isolated `gitleaks.exe`.

### 5.1 Gates (every box ticked before step 5.3)

- [ ] **G1** Authorization recorded. The principal's general authorization for the supplied records is in §1.1; a written copy is still to be attached (Q-O1). **Separate scope confirmation S1** (destroying historical Git copies) is also needed before §5.3. The owner approved it in principle for this repository (D20); the data controller's confirmation (Q-O1 b) and, for upstream, `Whiplink` (Q-O4) are still needed. S2–S4 must be confirmed before their own steps (§5.5 steps 5–7, §8.3–§8.4).
- [ ] **G2** Rotation checklist R1–R9 complete (D8).
- [ ] **G3** `check.png` reviewed by an authorized person. Outcome recorded as "remove" or "keep" (U1). If it is still unresolved, **do not rewrite**.
- [ ] **G4** Collaborators notified. Pushes and merges are frozen on `origin` **and upstream**. Open PRs merged or closed (GitHub recommends this).
- [ ] **G5** Auto-deploy on Render and Vercel paused for the window.
- [ ] **G6** Phase C commit (§5.2) merged to `main` on `origin`, with tests green.
- [ ] **G7** Backup decision recorded: either "no backup" (accepting §8.2) or an approved backup per D10.
- [ ] **G8** Publishing route chosen (Q-O7) and branch protection on `main` noted, so it can be restored.
- [ ] **G9** Class A protection (§1.2–§1.3). One of these holds before the rewrite removes the 1994–1995 images from Git: (a) an authorized copy of class A exists in **approved storage outside Git** until gate R-T closes, or (b) gate R-T has closed and its deletion confirmation covers the Git copies. The class mapping is settled: all of `backend/CV/Images/sf10/` plus the 36 byte-identical copies (D12; Q-D1 resolved). Still required: **Q-D2** (an approved copy outside Git, with a custodian). **Unchanged by the approval in principle (D20):** the rewrite may not run until (a) or (b) holds (D13).

### 5.2 Phase C: content fix as a normal, reviewable commit (before the rewrite)

On a branch `privacy/content-fix`:

1. **`ground_truth.json` → synthetic (D3).** Write 5 clearly synthetic records with the same keys and the same `IMG_09xx` ids. Use obviously fictional names (for example `SYNTHETIC, STUDENT ONE`), LRN `000000000001`–`000000000005`, dates such as `2000-01-01`, the school `SYNTHETIC NATIONAL HIGH SCHOOL` and the year `2000-2001`. Put a top-level `_note` that the records are synthetic. **Remove all `_comment_*` fields.** Keep this file; §5.3 step 6 reuses it.
2. **Strong identifiers (§2.3 table):**
   - Replace every name, full name, LRN, LRN misread, date of birth, date of entrance and associated school or year with **synthetic placeholders** (`SYNTHETIC_NAME_1`, `000000000001`, `SYNTHETIC_DOB_1`, `SYNTHETIC SCHOOL A`, `2000-2001`).
   - Update experiments and training scripts so they compare against the synthetic `ground_truth.json` or `research_runs/datasets/synthetic_v1`.
   - Update docs and reports so they state that result tables were **redacted** and their figures cannot be reproduced from this repository.
3. **OCR misreads (§2.3 items 1–2):** replace the garbled strings at the listed lines with `<redacted OCR output>`.
3a. **Remove class B test dependencies (D15, §2.6).** Done for the three tests (Q-T1) and `test_model_lab.py` (Q-T2), uncommitted, subject to review. Originally: prepared, not yet made: it needs approval with the Phase C review.
4. **`generate_synthetic.py` name pool (§2.3 item 3):** replace it with an independently written list of placeholder names that shares no token with the real records.
5. **`validators.py` (§7.4):** replace the two dates of birth with synthetic examples. Replace the elementary-school, district and division entries that came from student records with synthetic entries. Keep the deploying institution's own name **only if** Q-O6 allows it. Adjust and run its tests.
6. **`test_auth_login.py` (R8).**
7. **Registration (§7.2):** make a missing reference directory or file a handled state. Do not delete the folder yet; the rewrite does that.
8. **Weights (D6):** keep `backend/CV/weights/*.pkl` in this commit, because the rewrite removes them. Make sure Model Lab and its tests treat absent weights as "not trained". **No `.pkl` must exist after the rewrite.**
9. **Prevention (§9):** `.gitignore` entries and the CI workflow.
10. Run the backend tests (`pytest` in `backend/`) and the frontend tests. Record the counts in the PR. Run the masked scanner (§6) on the working tree: **0 strong identifiers** expected.

### 5.3 Rewrite on a fresh mirror (never in the working copy)

```bash
# 0. Workspace (encrypted, outside the project)
export WORK=/x/privacy-cleanup          # chosen per Q-O9
export FR=$WORK/tools/fr-venv/Scripts/git-filter-repo
export GL=$WORK/tools/gitleaks/bin/gitleaks.exe
mkdir -p "$WORK/inputs" && cd "$WORK"

# 1. Fresh mirror of origin AFTER the Phase C merge (G6)
git clone --mirror https://github.com/MALJDano/docuchain-GNHS.git work.git
git -C work.git rev-parse refs/heads/main > inputs/old_main.txt
git -C work.git rev-list --all --count     > inputs/old_count.txt
git -C work.git rev-list --all --objects | awk '$2 ~ /\.(heic|HEIC|heif|HEIF)$/ {print $1}' | sort -u > inputs/removed_heic_blob_ids.txt   # expect 235

# 2. Paths to remove: inputs/paths-to-remove.txt (contains no personal data)
cat > inputs/paths-to-remove.txt <<'EOF'
regex:(?i)\.hei[cf]$
backend/CV/Images/
regex:(^|/)crop_[^/]*\.png$
backend/CV/json_out/
backend/env.txt
regex:^backend/CV/weights/[^/]*\.pkl$
backend/CV/training/dataset_yolo/
EOF
# dataset_yolo/ (D17): labels derived from class B references. Adding it changes the
# empty-commit count in section 5.6; re-measure it in the dry run (step 5).
# Add the next line ONLY if G3 decided "remove":
# echo 'backend/CV/check.png' >> inputs/paths-to-remove.txt

# 3. Text replacements: inputs/replacements.txt  (SENSITIVE: contains real values)
#    Built by the authorized operator from the ORIGINAL ground_truth.json/json_out
#    blobs still in history (for example: git -C work.git show 1daea46:backend/CV/ground_truth.json).
#    Never committed, never shared, destroyed in §8.3. One rule per line, longest first:
#      <full student name / full name>          ==>SYNTHETIC_NAME_n
#      <real LRN>                               ==>000000000001
#      <LRN misread #94aef698>                  ==>000000000001
#      <each date of birth / date of entrance>  ==>SYNTHETIC_DATE
#      <each school / elementary school / district / division string tied to a record>
#                                               ==>SYNTHETIC SCHOOL A (etc.)
#      regex:<pattern for each OCR-garbled name string in section 2.3>==>REDACTED_OCR_OUTPUT
#      <Atlas password literal>                 ==>REDACTED_ROTATED_SECRET
#      <Gemini key literal>                     ==>REDACTED_ROTATED_SECRET
#    Do NOT add bare name tokens or bare school years: they also match ordinary
#    words and code (section 2.3, "classified as not personal").

# 4. Synthetic ground truth from the Phase C commit
git -C work.git show refs/heads/main:backend/CV/ground_truth.json > inputs/synthetic_ground_truth.json

# 5. Dry run first: inspect, nothing is changed
"$FR" --dry-run --sensitive-data-removal --invert-paths --paths-from-file inputs/paths-to-remove.txt
# (filter-repo writes the fast-export streams under work.git/filter-repo/ for review)

# 6. The rewrite (one invocation, inside the mirror)
cd work.git
"$FR" --sensitive-data-removal \
      --invert-paths --paths-from-file ../inputs/paths-to-remove.txt \
      --replace-text ../inputs/replacements.txt \
      --file-info-callback '
if filename == b"backend/CV/ground_truth.json":
    with open("../inputs/synthetic_ground_truth.json", "rb") as fh:
        blob_id = value.insert_file_with_contents(fh.read())
return (filename, mode, blob_id)
' 2>&1 | tee ../inputs/filter-repo.log
# (Identical contents hash to the same blob, so every historical version maps to one object.)
# Empty commits are pruned by default (D7): do NOT pass --prune-empty=never.
# If filter-repo rejects combining these options, run the same three parts as
# three sequential invocations, in this order, and keep every log.

# 7. Record what GitHub Support needs
grep -A20 'First Changed Commit' ../inputs/filter-repo.log > ../inputs/first_changed_commits.txt
grep -c '^refs/pull/.*/head$' filter-repo/changed-refs || true   # expected 0: origin has no refs/pull
grep -i 'LFS' ../inputs/filter-repo.log || true                   # expected: none
```

### 5.4 Expected result

| Measure | Before | After (expected) |
|---|---|---|
| Commits | 147 | 124 (147 − 23 pruned). The merge commits stay; any merge that becomes redundant is simplified by filter-repo. |
| HEIC blobs | 235 | 0 |
| Pack size | ~498 MiB | ~45–60 MiB |
| `main` tree vs Phase C `main` | — | only the removed paths differ (`Images/`, `*.pkl`, and `check.png` if G3 says so) |

### 5.5 Push (separate explicit approval, after §6 passes)

1. Turn off force-push protection on `main` temporarily (G8).
2. `git push --force --mirror origin` from `work.git`. GitHub rejects `refs/pull/*` as read-only; there are none here.
3. Restore branch protection, now with the CI check from §9 required.
4. **GitHub Support** ticket via the Support portal, filed by the repository owner. It must include:
   - `MALJDano/docuchain-GNHS`;
   - the **number of affected pull requests** (expected 0 on this repository);
   - the **First Changed Commit(s)** from `inputs/first_changed_commits.txt`;
   - any orphaned LFS note (expected none);
   - the **general type of data** ("expired student academic records: photographs and transcribed personal data; rotated credentials") and why it must be removed.

   **No values and no commit contents.** GitHub needs this step to purge **cached views and dereferenced commits**, which otherwise stay reachable by SHA. Support helps only where rotation cannot mitigate the risk. That applies to the personal data; the credentials are mitigated by §4.
5. **Upstream `Whiplink/docuchain-revamp`** is a separate repository. It has its own PR refs (#1–#18), which GitHub keeps read-only, so its owner must either run the same procedure there and file a separate Support ticket listing the affected PR count, or delete and recreate that repository. This plan does **not** modify it.
6. **Forks:** GitHub does not remove the data from forks and does not give out fork owners' contact details. `Cj22500` must delete their fork(s) or clean them the same way.
7. Remove old Render and Vercel deployments and build caches created from pre-cleanup commits, then redeploy from the new `main`.

### 5.6 Commits that become empty (pruned, D7)

`a526437`, `1a5bc4c`, `b54e653`, `32edff3`, `4a081c4`, `0bb0fbc`, `55af57a`, `c4806f4`, `34a7194`, `e2524c4`, `6ea0ccb`, `c60f186`, `30797c6`, `c6f5eff`, `0f2eb16`, `4933116` (image uploads); `aee57cf`, `e1e4364`, `c08cf54`, `75586c2`, `bee64d9` (placeholder files under `Images/`); `5f96e34` (`+ env`); `3e3c2ec` (deletion of `json_out` and crops only).

---

## 6. Verification procedure (on `work.git` before the push; repeat on a fresh clone after it)

| # | Check | Pass condition |
|---|---|---|
| V1 | `git rev-list --all --objects \| grep -icE '\.(heic\|heif)$'` | `0` |
| V2 | `git rev-list --all --objects \| grep -cE 'CV/Images/\|json_out/\|(^\| )crop_[^/]*\.png$\|env\.txt$\|CV/weights/[^/]*\.pkl$'` | `0` |
| V3 | `while read id; do git cat-file -e $id 2>/dev/null && echo PRESENT $id; done < inputs/removed_heic_blob_ids.txt` | no output |
| V4 | **Masked record-value scan**: every value and regex in `replacements.txt`, case-insensitive, over **every blob and every commit message**, reporting counts only | 0 matches |
| V5 | **Near-variant scan**: edit distance ≤ 2 of the real surname and given-name tokens of six or more letters, reporting masked context only; a reviewer classifies each hit | only known generic words (§2.3) |
| V6 | `"$GL" git --redact=100 .` (default rules) and `"$GL" git --config <docuchain ruleset> --redact=100 .` | 0 findings, except `.env.example` placeholders confirmed again as in §2.4 |
| V7 | Exact search for each **rotated** secret value (Atlas password, JWT, Gemini) over all blobs and messages | 0 |
| V8 | `git show main:backend/CV/ground_truth.json` and every historical version: `git log --all --format=%h -- backend/CV/ground_truth.json \| xargs -I{} git show {}:backend/CV/ground_truth.json \| sha256sum \| sort -u` | **one** hash, equal to the synthetic file |
| V9 | `git fsck --full --strict` | no errors |
| V10 | `git count-objects -vH` | pack about 45–60 MiB |
| V11 | `git rev-list --all --count` and `git log --format='%an%x09%ad%x09%s'` diffed against the old log | 124 commits. Only the 23 commits in §5.6 are missing; authors, dates and messages are otherwise identical. |
| V12 | In a scratch clone holding the old and new `main`: `git diff --stat <old main> <new main>` | only the removed paths |
| V13 | Fresh clone of `work.git`, then backend `pytest` and frontend tests | same pass and skip counts as the Phase C PR (the reference-image tests skip) |
| V14 | API smoke test on the fresh clone: upload a **synthetic** page | HTTP 200, `unknown_template` or `unregistered`, page preview present, empty editable record. **No 500.** |

**After the push:** repeat V1–V8 on a new clone from GitHub. Check that the web UI and code search no longer show the removed paths. After GitHub Support confirms the purge, check that an old blob URL (from the old commit list, never with content) returns 404.

**The scanners:** the masked scanners used for §2 read values from history in memory and print only masked IDs. They contain no data. They will be added under `tools/privacy/` in the Phase C commit, so the verification is reproducible.

---

## 7. Registration impact and recovery plan

### 7.1 Impact (accepted under D1/D2)

After the cleanup, **no** template reference image exists. Automatic template classification and image registration are unavailable for all five templates (2015, 2007, 2010, 1983, 2008). Today they work only for the five reference photos themselves; the 10 other real photographs measured 0–15 inliers (`template_selection.py:68-73`).

### 7.2 Required behaviour without references (Phase C, before the rewrite)

1. `api/cv/service.py`: a missing `REFERENCE_DIR` must **not** raise HTTP 500. The request continues with "no references available".
2. `auto` mode: `document.status = unknown_template`. The reason must state plainly: "no verified structural reference is installed; template registration is unavailable". Return the page preview and an **empty, editable record**. This is the manual-assisted mode in agents.md, priority 4.
3. Explicit template: the document is `unregistered`. Per agents.md ("fields whose source association cannot be established must not be automatically populated"), **do not offer readings from unregistered crops as values**. At most keep them as clearly labelled unaligned evidence, according to a policy the owner approves (Q-O12). The default proposed is **no automatic values**.
4. The frontend Review page shows the reason and opens manual entry. Tests cover: no reference directory, a reference file missing for one template, and the explicit-template path.
5. **No synthetic, rendered or invented layout is used as a registration reference (D2).**

### 7.3 Recovery: verified blank structural references

| Step | Requirement |
|---|---|
| 1. Source | An **authentic blank** printed Form 137 / SF10 for each template era, supplied by the registrar. Or a manual structural specification, the existing `CLEAN_REFERENCE_KINDS` in `research/phase1d_structure.py:234`. |
| 2. Provenance record | Who supplied it, its source, its date, and `contains_student_pixels: false`, checked by an authorized person. `phase1d_structure.py:274` already refuses references without this. |
| 2a. Registrar approval (D16) | The registrar approves each verified blank form **in writing** for production template registration. Record who approved it and when, next to the provenance JSON. Reference-only structural research on class B is not a substitute. |
| 3. Storage | Committed **only** after that check, as a PNG or PDF with no handwriting, stamps or signatures, under a new path such as `backend/CV/references/`, with the provenance JSON beside it. |
| 4. Recalibration | Re-calibrate the `regions_*.json` coordinates and `_reference_image` against each blank reference. The current coordinates were measured on filled photos. |
| 5. Re-measurement | Re-measure `MIN_CLASSIFY_INLIERS`, `AMBIGUITY_RATIO` and the homography sanity limits on blank references against real held-out pages (authorized, local). Report only measured values. |
| 6. Re-enable | Only after step 2a. Set the new reference paths in `TEMPLATE_REGISTRY`. Keep the §7.2 fallback for unmatched pages. |
| Interim | The manual-assisted workflow (H1–H3: editable record, editable academic tables, audit history) covers every page. |

### 7.4 Other functional effects to accept

- **`validators.py` vocabularies:** if the school, district and division lists are replaced (D5), fuzzy correction of those fields stops suggesting the real names. The registrar enters them manually. Correction lists must come from an authorized, non-record source such as an official DepEd school list.
- **Research reproducibility:** `RESULTS.md`, `THESIS_CV_OCR_REPORT.md` and the experiment scripts lose their per-record examples. Their aggregate figures stay, marked "measured on records since destroyed; not reproducible from this repository".
- **Model Lab:** shows "weights not trained" until the models are retrained on authorized or synthetic data (D6).

---

## 8. Rollback procedure

### 8.1 Before the force-push (any time up to §5.5 step 2)

Nothing outside `$WORK` has changed. Delete `$WORK/work.git` and `$WORK/inputs/replacements.txt` (secure delete), fix the procedure, and start again from §5.3 step 1. If the Phase C commit was merged, it is an ordinary commit; revert it with `git revert` if needed.

### 8.2 After the force-push **without** an approved backup (the D10 default)

The rewrite cannot be undone from this side; GitHub calls the push "irreversible". The old history survives only in uncleaned copies (upstream, forks, collaborator clones, this local clone) until they are destroyed. **Those must never be used to restore**, because that republishes the data.

Recovery is **fix-forward only**:
- for a code or functional defect, a new commit on the cleaned `main`;
- for wrongly removed legitimate content, restore it from the Phase C tree (still on the cleaned history) or re-add it as a new commit after a review confirms it holds no personal data.

This is why §6 (V1–V14) must pass **before** the push.

### 8.3 After the force-push **with** an approved backup (only if Q-O3 is answered)

- **Backup:** `git clone --mirror` of `origin` plus a `git bundle create pre-cleanup.bundle --all`. Stored at the approved location, encrypted, with access limited to the named custodian. SHA-256 and the old `main` (`inputs/old_main.txt`) recorded.
- **Restore** is for a **serious functional defect only**, never for convenience. It needs written approval from the data controller, because a restore **republishes** the expired records. The restore itself is `git push --force --mirror` from the backup, and after it §5 must be repeated.
- **Disposal:** at the end of the approved holding period, securely delete the backup mirror, the bundle, `replacements.txt` and `$WORK`, and record the deletion (who, when, method).

### 8.4 Always, after a successful cleanup

- Securely delete `$WORK` (the mirror held old objects during processing) and `inputs/replacements.txt`. Keep only `first_changed_commits.txt`, the logs and a commit map with no content.
- **Delete this local clone** (`f:\MALJDano\GNHS\docuchain-GNHS`) and re-clone. It still holds the full old history and dangling blobs with record values. **Only after** the approved class A copy outside Git has been confirmed intact (G9, D13). The clone's class A working files are not the approved copy.
- Ask every collaborator to **delete and re-clone**, never `git pull` (a merge reintroduces everything), and to confirm in writing. Work in progress moves over by `git format-patch` / rebase onto the new history, never by merge.

---

## 9. Prevention (part of the Phase C commit)

- **`.gitignore`:** add `crop_*.png`, `**/ground_truth*.json` (with an explicit allow rule for the synthetic file), `backend/CV/check.png`, `backend/CV/weights/*.pkl` and `backend/CV/research_runs/`. The rest is already ignored. `.gitignore` does **not** stop web uploads, which is how the images arrived.
- **CI workflow on push and PR (server side):**
  - fail on any HEIC, HEIF, JPG or PNG outside approved paths;
  - fail on any file > 1 MB outside approved paths;
  - fail on Gitleaks with the DocuChain ruleset;
  - fail on a 12-digit number outside an allowlist of synthetic values.
- **GitHub settings** [U]: branch protection on `main` (PRs only, CI required), secret scanning and push protection where the plan offers them.
- **Process:** real records and transcriptions never go into any repository, issue or PR. Test fixtures are synthetic only.

---

## 10. Remaining ownership and authorization questions

Blocking questions are marked ⛔. **Urgent** marks an action that must not wait for the others.

| # | Question | Who can answer |
|---|---|---|
| ⛔ Q-O1 | **Partly answered (2026-12-02):** the school principal has authorized necessary work concerning the supplied records generally (§1.1). Still open: (a) attach a **written** copy (date, signatory, wording); (b) confirm the principal acts as, or for, the **data controller** for these records. (c) Year coverage was **resolved** on 2026-12-02: the supplied records are the 1994–1995 images only (§1.2). | Principal / data controller |
| Q-D1 | **Resolved (owner, 2026-12-02).** Class A = all of `backend/CV/Images/sf10/` plus its 36 byte-identical copies (D12). Every other historical document is class B unless separately verified (D14). `check.png` stays under U1 (D19). | — |
| ⛔ Q-D2 | Does an **authorized copy of class A exist outside Git**, in approved storage, with a custodian? If Git is the only copy, the history rewrite (D1) would destroy the testing set before testing ends (gate G9). | Owner + data controller |
| ⛔ Q-D3 | **Class B provenance:** who supplied the reference-only documents (for example the five registration references, `IMG_1866…1883`), under what authorization, and what their retention and deletion is. They contain personal data and are not covered by §1.1. | Owner + data controller |
| Q-D4 | **Resolved (D16).** Reference-only structural research on class B is permitted. Production template registration needs verified blank forms and registrar approval (§7.3 steps 2a and 4). | — |
| Q-D5 | **Mostly resolved (D18).** Completion = documented acceptance tests passed + owner sign-off. **Still open:** which acceptance tests make up the documented set, and **who at the school authority / data controller signs the written deletion confirmation** (R-T4). | Owner + school authority |
| Q-D6 | **Retention status of class B**, and the "expired" wording in D10 and §5.5: which records are actually past retention? Class A is retained until testing completes (D13). | Data controller |
| ⛔ S1 | **Scope confirmation:** may every historical Git copy be destroyed? **Approved in principle by the owner for `MALJDano/docuchain-GNHS` (D20)**, subject to D13/G9. **Still open:** the data controller's confirmation, `Whiplink` for the upstream repository and its PR refs, and the explicit rewrite and push approvals (§11). | Data controller + `Whiplink` |
| ⛔ S2 | **Scope confirmation:** may backups be deleted (any D10 backup and any other retained copy)? Direction approved (D21); **each backup custodian must agree**. | Data controller + backup custodian |
| ⛔ S3 | **Scope confirmation:** may collaborators' forks and local clones be deleted, and originals on their devices? Direction approved (D21); **each holder must agree**. | Data controller + each holder |
| ⛔ S4 | **Scope confirmation:** may data be removed from third-party deployments and external services (Render, Vercel, GitHub Support purge, Gemini or Google Cloud)? Direction approved (D21); **each account owner must agree**. | Data controller + each account owner |
| ⛔ U1 | **`backend/CV/check.png`**: quarantined until an authorized reviewer classifies it (D19). Remove it from history or keep it? (Not opened by this assistant.) | Authorized institutional reviewer |
| Q-T1 | **Approved and done (owner, 2026-12-02), uncommitted.** The three CV tests use synthetic references and pages (§2.6). | — |
| Q-T2 | **Completed, subject to review (owner approval, 2026-12-02), uncommitted.** The `test_model_lab.py` playground test uses the synthetic-reference fixture and asserts that only the generated reference was used (§2.6). | — |
| ⛔ **Urgent** Q-O2 | Who performs credential rotation R1–R4, and who owns the **Atlas** project and the **Google Cloud** project? **Independent security action:** do it now, without waiting for Q-O1, S1–S4 or the rewrite. | Account owners |
| ⛔ Q-O3 | Backup: either "no backup" (accept §8.2 fix-forward only), or a location, custodian, encryption, access list and disposal period (D10). Deleting any backup also needs S2. | Owner + data controller |
| ⛔ Q-O4 | Who owns the private upstream **`Whiplink/docuchain-revamp`**, and will its owner clean or delete it? It has PRs #1–#18, whose refs only GitHub Support can purge. Needs S1. | `Whiplink` (Jethro) |
| ⛔ Q-O5 | Fork and clone holders: `Cj22500` (fork or forks plus the PR-target repository merged by `Cyril22500`), `Ddrew11` (original photos), `paul.bermudez`, and any collaborators listed only in repository settings. Who contacts them, and who records their written deletion confirmations? Needs S3. | Owner |
| Q-O6 | May the **deploying institution's own name** stay in product configuration or UI where it is not tied to a student record (D5 boundary)? | Owner + data controller |
| ⛔ Q-O7 | Publishing route: force-push plus a Support ticket (§5.5), or a new repository from the cleaned mirror and deletion of the old one? You said not to publish a new repository yet; this asks which route to prepare. | Owner |
| Q-O8 | Contributor email addresses in commit metadata: keep them (the default), or rewrite them with a mailmap? This is the contributors' own data, not students'. | Owner + contributors |
| Q-O9 | Location for `$WORK` and the isolated tools: an encrypted, non-synced folder. | Owner |
| Q-O10 | Local ignored data outside Git: `backend/CV/research_runs/`, the local working copy of the 271 images, and any originals on contributors' devices. Copies of the supplied records fall under §1.1 generally. Deleting contributors' copies needs S3. Classify each item by source provenance (§1.2): `research_runs/phase1d/` is class A (source `sf10/`); class A items go to gate R-T. The local working copy of `sf10/` is class A and must be kept until R-T. | Owner + data controller |
| Q-O11 | Was `ALLOW_EXTERNAL_OCR` or the Gemini path ever enabled with real pages? If so, student images left the institution; that needs institutional review separate from this cleanup. | Owner / `Cj22500` |
| Q-O12 | Unregistered pages: show no readings (proposed default), or show clearly labelled unaligned evidence (§7.2 point 3)? | Owner |
| Q-O13 | Which Render and Vercel accounts deploy this repository (or upstream), and who pauses auto-deploy and purges old builds? Purging needs S4. | Deployment owner |
| Q-O14 | Weights provenance review (D6): who reviews it, and does any retained copy of the `.pkl` files exist outside Git? Per §1.2 the weights appear to be derived from **class B**, which must not be used for training. Removal is decided (D17). **Still open:** does any copy outside Git exist (it falls under S2–S4), and is any class B-derived model used anywhere? | Owner |

---

## 11. Order of execution (each arrow is a stop for approval)

1. Answers to ⛔ questions →
2. rotation R1–R9 →
3. Phase C PR (content fix, registration fallback, prevention, `test_auth_login.py`, class B test removal from §2.6) reviewed, **commit approved separately**, and merged →
4. freeze and notifications (G4, G5) →
5. **approval to rewrite**: G9 holds (Q-D2), the data controller has confirmed S1, and `Whiplink` has agreed for upstream. D20 is approval in principle only →
6. mirror, dry run and rewrite (§5.3) →
7. verification V1–V14 →
8. **approval to push** →
9. push, then the GitHub Support ticket →
10. upstream and fork owners clean up, collaborators re-clone →
11. post-push verification →
12. disposal of `$WORK` and the local clone (and of any approved backup at the end of its holding period). **Class A images in the local clone or anywhere else are not disposed of here.** They wait for gate R-T (D13), and the clone is deleted only after the approved copy outside Git (G9) is confirmed intact.
