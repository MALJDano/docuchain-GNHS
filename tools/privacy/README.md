# Privacy checks

Guards against putting student records or credentials into this repository again.
Background: [docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md](../../docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md).
These are plain Python scripts with no third-party dependencies. They are **not** project dependencies, and nothing here is installed.

| Check | Needs real values? | Where it runs | Fails on |
|---|---|---|---|
| `policy_check.py` | no | CI and locally | Student photo formats, `backend/CV/Images/`, `json_out/`, crops, env files and model weights. Binaries outside approved folders, files > 1 MB outside approved folders, LRN-shaped numbers that are not visibly synthetic, and a ground truth not marked `"_synthetic": true`. |
| `.gitleaks.toml` (repo root) | no | CI (`.github/workflows/privacy-checks.yml`) and locally | Credentials: Gitleaks default rules plus DocuChain keys and URIs with embedded passwords. |
| `scan_record_values.py` | **yes**, loaded in memory only | locally, by an authorized operator | Real names, LRNs, dates of birth and elementary schools, **including OCR-confusable spellings** (`0/O`, `1/I/l`, `5/S`, `6/G`, `8/B`, `2/Z`), plus leaked secrets and any 20-character fragment of one. |

## Usage

```bash
python tools/privacy/policy_check.py            # summary; --verbose lists pending files
python tools/privacy/scan_record_values.py --history
python tools/privacy/scan_record_values.py --denylist /secure/location/denylist.txt
gitleaks dir . --config .gitleaks.toml --redact   # run on a clean checkout (ignores nothing local)
```

`scan_record_values.py --history` reads real values from the **local** Git history: old versions of `ground_truth.json` and `json_out/`, and old env files. After the approved history rewrite those sources are gone. From then on, use `--denylist` with a file the operator keeps **outside** the repository (one value per line, optionally `class<TAB>value`, where `class` is for example `student_name`, `lrn` or `secret`).

## What is covered

Both scripts examine the same set of files, chosen by `repo_files.py`, and examine each file once:

- **Tracked files.** This includes staged additions.
- **Untracked files that are not Git-ignored.** For example, a new report, script, fixture or configuration file that has not been added yet.
- **Staged versions of files**, but only for a real staged change: the staged content differs from both HEAD and the working tree. These are reported as `path (staged)`. If the staged content equals HEAD, it is committed history; `--history` covers that.

Use `--tracked-only` to check tracked files only, as the scripts did before.

Some files are never opened, by the scripts or by Git on their behalf: `*.heic`/`*.heif` files, anything under `backend/CV/Images/`, and `backend/CV/check.png`. They are recognised by path alone. Symlinks that point outside the repository, or at a protected file, are not followed. `scan_record_values.py` reports all of these as `EXCLUDED` with the reason; `--verbose` lists each one. `policy_check.py` still applies its path rules to them.

**Output never contains a value.** It shows only `path:line LEVEL CLASS_n`. LRN-shaped numbers appear only as a hash prefix.

## Levels

- **FAIL:** a per-student identifier or a secret. Fix it before merging.
- **REVIEW** (`scan_record_values.py`): a single name token or an institution-level value (a school name). Tokens are often ordinary words or common surnames. The deploying school's own name legitimately appears in the product (plan question Q-O6). Each REVIEW hit needs a human decision.
- **WARN** (`policy_check.py`): the path is listed in `pending_removal.txt`. That means it is already scheduled for removal by the approved history rewrite and must not be deleted, opened or processed before then.

## Files

- `pending_removal.txt`: paths awaiting the history rewrite. **Empty it after the rewrite.**
- `allowed_12digit.sha256`: SHA-256 hashes (not values) of 12-digit numbers reviewed as unrelated to any real record. Add an entry only after checking that the number is not an LRN.
- `credential_values.py`, `make_replacements.py`, `verify_credentials_removed.py`: the credential history cleanup (`docs/CREDENTIAL_HISTORY_CLEANUP_PLAN.md`). They read the leaked `backend/env.txt` values from an **original** (pre-rewrite) history in memory and print only labels, lengths and counts. `make_replacements.py` writes the `git filter-repo --replace-text` rules; run it only with an output path on encrypted storage outside every repository. `verify_credentials_removed.py <original> <rewritten>` exits 0 only when no value, no commit message hit and no `env.txt` path remains.

## Writing tests and fixtures

- Use only synthetic values: names starting with `SYNTHETIC`, LRNs `000000xxxxxx`.
- Never assert that a real secret or name is *absent* by writing it into the test. That publishes it. Check by shape (see `env_example_problems` in `backend/test_auth_login.py`).
- Assemble realistic-looking fake credentials at runtime (string concatenation) so secret scanners do not flag the test file.
