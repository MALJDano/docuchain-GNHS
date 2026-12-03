# Credential history cleanup plan (`backend/env.txt`)

| | |
|---|---|
| Status | **Plan only.** Nothing has been rewritten, force-pushed or deleted. Prepared 2026-12-03. |
| Scope | Remove `backend/env.txt` from every commit, and replace the same leaked values wherever else they occur in history. Leave every other file, including the reference images, byte-for-byte unchanged. |
| Relation to the main plan | A narrow, earlier subset of `docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md` §5 (which also removes images and is still gated by G1–G9). Rotation (§4 there) is what neutralizes the credentials; this rewrite reduces further exposure. |
| Approvals still needed | Run the rewrite (§4); force-push (§6); delete old local copies (§7). Each separately. |

Never paste a credential value into chat, an issue, a commit, a PR or this document.

## 1. Findings (masked; verified 2026-12-03)

| Item | Where it occurs in history |
|---|---|
| `backend/env.txt` | 3 versions: added `1217fa2` (2026-09-12), changed `5f96e34` and `b5a618d`, deleted `85e8462` (2026-10-24). Not in any current tree; ignored since `85e8462`. |
| Atlas password (inside `MONGO_URI`) | `backend/env.txt` **and `backend/test_auth_login.py`** (versions from `85e8462` until `b9d3241` removed it) |
| Gemini API key | `backend/env.txt` **and `backend/test_auth_login.py`** (same versions) |
| JWT secret | full value: `backend/env.txt` only; its 31-character prefix: also `backend/test_auth_login.py` |
| Commit messages | none contain any of the values |
| Branches affected | all: `main` and `privacy/content-fix`, local and on `origin`. No tags. |

**Consequence:** removing `backend/env.txt` alone is not enough. The same values must also be replaced in
the old versions of `backend/test_auth_login.py`. No other path contains them, so the images are not
touched by the replacement.

Gitleaks (8.30.1, pinned and checksum-verified, `--redact=100`, repository `.gitleaks.toml`):

| Scan | Findings |
|---|---|
| Current tree (`HEAD` export without images) | 9, all **false positives** in `backend/startup_checks.py` and `backend/test_staging_readiness.py` (a local variable whose name matched the secret-assignment rule, and synthetic test values). The CI Gitleaks step on every push fails because of them until they are fixed (§3). |
| Full history | 14: 4 in `backend/env.txt` (`1217fa2`, `5f96e34`), the 9 false positives above (`c1eca56`), and 1 synthetic test value in `backend/test_landing.py` (`2003fa6`, reviewed: not a real secret). |
| Not detected by Gitleaks | the copies in `backend/test_auth_login.py`. Gitleaks alone cannot verify this cleanup; the exact-value check (§5 V1) is required. |

## 2. `.gitignore` protection

Already in place: `env.txt` is ignored in every directory (root `.gitignore`, and `backend/.gitignore`),
as are `.env`, `.env.*` and `*.env`. Proposed addition to the root `.gitignore` (no tracked file matches it):

```gitignore
# Secret-bearing files (any directory)
env*.txt
*.env.txt
*.pem
*.key
*.p12
*.pfx
credentials*.json
service-account*.json
```

`.gitignore` does not stop `git add -f`. The CI Gitleaks step catches that; optionally add a local
pre-commit hook: `"$GL" git --pre-commit --staged --config .gitleaks.toml --redact`.

## 3. Before the rewrite (normal, reviewable commits on `privacy/content-fix`)

1. **Gitleaks false positives** (prepared, not applied): rename the local variable `jwt_secret` in
   `backend/startup_checks.py`, and in `backend/test_staging_readiness.py` pass setting names as dictionary
   keys and use a `<user>:<password>` placeholder URI. Verified on a scratch copy: tree scan "no leaks found",
   20/20 tests pass.
2. The `.gitignore` addition (§2).
3. Commit both, so the rewritten history already contains them.

## 4. Rewrite (on a fresh mirror; never in the working copy)

Gates, all required:

- [ ] **K1** You have rotated and verified: the Atlas user/password (old one rejected), the Gemini key (deleted), the JWT secret (and a separate receipt key).
- [ ] **K2** Collaborators told to stop pushing (`Whiplink`, `Cj22500`, `Ddrew11`, `paul.bermudez`); no open PRs.
- [ ] **K3** No uncommitted or unpushed work anywhere you care about (today: none locally).
- [ ] **K4** §3 committed and pushed normally.
- [ ] **K5** Decision recorded: this rewrite now, and the image rewrite later as a second force-push (collaborators re-clone twice); or wait and fold this into the main plan's rewrite.

```bash
# Git Bash. WORK: encrypted storage, outside the project and outside OneDrive or any synced folder.
WORK=/path/to/encrypted/cred-cleanup
FR=<isolated git-filter-repo 2.47.0>       # e.g. .../scratchpad/tools/fr-venv/Scripts/git-filter-repo.exe
GL=<isolated gitleaks 8.30.1>              # e.g. .../scratchpad/tools/gitleaks/bin/gitleaks.exe
mkdir -p "$WORK/inputs" && cd "$WORK"

git clone --mirror https://github.com/MALJDano/docuchain-GNHS.git original.git   # untouched reference
git clone --mirror https://github.com/MALJDano/docuchain-GNHS.git work.git       # gets rewritten

# Baseline (no values)
for r in original.git; do
  git -C $r for-each-ref --format='%(refname) %(objectname)' > inputs/refs_before.txt
  git -C $r rev-list --all --count > inputs/count_before.txt
  git -C $r rev-list --all --objects | sort > inputs/objects_before.txt
  git -C $r log --all --format='%H%x09%an%x09%ad%x09%s' > inputs/log_before.txt
done

# Replacement rules, written only to encrypted storage (prints labels and lengths only)
python make_replacements.py "$WORK/original.git" "$WORK/inputs/replacements.txt"

cd work.git
"$FR" --sensitive-data-removal \
      --invert-paths --path backend/env.txt \
      --replace-text ../inputs/replacements.txt \
      2>&1 | tee ../inputs/filter-repo.log
grep -A20 'First Changed Commit' ../inputs/filter-repo.log > ../inputs/first_changed_commits.txt
```

Expected: commit `5f96e34` ("+ env") changed only `backend/env.txt`, so it becomes empty and is pruned.
151 commits become 150, and all other authors, dates and messages stay the same.

## 5. Verification (on `work.git` before any push; repeat on a fresh clone from GitHub after it)

| # | Check | Pass condition |
|---|---|---|
| V1 | `python verify_credentials_removed.py original.git work.git` (exact values, every blob and commit message, counts only) | all counts 0, exit 0 (today on the original: 8 / 3 / 8 / 7 objects, exit 1) |
| V2 | `git -C work.git rev-list --all --objects \| grep -c 'env\.txt$'` | 0 |
| V3 | **Branch tips unchanged**: `git -C original.git rev-parse <branch>^{tree}` equals the same in `work.git`, for `main` and `privacy/content-fix` | identical tree ids (neither tip contains `env.txt` or any value) |
| V4 | **Nothing else changed**: compare `rev-list --all --objects` before/after | removed: only `backend/env.txt` blobs and the `backend/test_auth_login.py` blobs that held values; added: only the rewritten `backend/test_auth_login.py` blobs. Every image, HEIC and other blob id unchanged. |
| V5 | `"$GL" git work.git --config .gitleaks.toml --redact=100` | no finding in `env.txt`; only the reviewed synthetic false positives (`test_landing.py`, the §3 lines in older commits) |
| V6 | `"$GL" dir <image-free export of each branch tip> --config .gitleaks.toml --redact=100` | "no leaks found" (requires §3) |
| V7 | `git log --all --format='%an%x09%ad%x09%s'` diffed against `inputs/log_before.txt` | only the `5f96e34` line missing |
| V8 | `git -C work.git fsck --full --strict` | no errors |
| V9 | Fresh clone of `work.git` → backend suite (image-free export, per the privacy rules) and frontend tests | same results as before the rewrite |

## 6. Push (only after your explicit approval; never automatic)

1. Temporarily allow force-pushes on `main` (record the protection settings first).
2. Push named refs only (not `--mirror`, so nothing on GitHub is deleted by accident):
   `git -C work.git push --force origin refs/heads/main refs/heads/privacy/content-fix`
3. Restore branch protection.
4. Fresh clone from GitHub; repeat V1–V6.
5. Production impact: the tip trees are identical (V3), so a redeploy triggered by the push builds the same code. Pausing auto-deploy for the window is optional and your decision (no hosting change is part of this plan).

## 7. After the push

- **GitHub Support** (repository owner): ask to purge cached views and dereferenced commits for
  `MALJDano/docuchain-GNHS`; give the first changed commits and "rotated credentials"; no values.
- **Copies GitHub cannot clean:** upstream `Whiplink/docuchain-revamp` and the `Cj22500` fork(s) still
  contain `env.txt`; their owners must clean or delete them. Rotation already makes those copies useless.
- **Everyone re-clones.** Never `pull`/`merge` old history into the new one (that brings the commits back).
- **This working copy:** make a fresh clone in a new folder and copy the ignored local files
  (`backend/.env`, `frontend/.env`) by hand. Keep the old folder until V1–V9 pass on the new clone, then
  delete it securely (it still holds the old history and `backend/.env.atlas.disabled`), with your approval.
- Securely delete `$WORK` (including `original.git` and `replacements.txt`) once verified.

## 8. Helper scripts (masked; no values are printed)

`credential_values.py`, `make_replacements.py` and `verify_credentials_removed.py` are prepared in the
session scratchpad (`proposed/`). They read values from the original history in memory, print only labels,
lengths and counts, and were tested read-only against the current history. Proposed home: `tools/privacy/`,
in the §3 commit.
