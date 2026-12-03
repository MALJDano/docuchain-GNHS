#!/usr/bin/env python3
"""
Masked scan of repository files for REAL student-record values and leaked secrets.

Coverage (repo_files.py): tracked files, staged additions, and untracked files
that are not git-ignored, each once; plus the staged version of a file when it
is a real staged change (differs from HEAD) that the working tree no longer
shows (reported as "path (staged):line"). Use
--tracked-only for the earlier tracked-files-only behaviour. Symlinks that
resolve outside the repository, or to a protected path, are not followed.

The values to look for are never stored in this repository and never printed.
They are loaded, in memory only, from:

  --history         every historical version of */ground_truth.json and
                    */json_out/*.json still present in the LOCAL git history
                    (versions marked "_synthetic": true are ignored), and the
                    secret-bearing keys of historical env.txt / .env files.
                    After the history rewrite these sources are gone, which
                    is the point; use --denylist instead.
  --denylist FILE   operator-held file OUTSIDE the repository: one value per
                    line, optionally "class<TAB>value". Never commit it.

Matching:
  * record values (>= 4 chars) and 12-digit LRNs: case-insensitive, with
    OCR-confusable characters (0/O, 1/I/l, 5/S, 6/G, 8/B, 2/Z) and flexible
    whitespace, so misread spellings are caught too            -> FAIL
  * 12-character runs that read as an LRN within edit distance 2 -> FAIL
  * secrets: the value or any 20-character fragment of it       -> FAIL
  * single name tokens (>= 5 letters, confusables allowed) and
    institution-level values (school names)                     -> REVIEW
    (tokens alone are often ordinary words or common surnames; the
    deploying school's own name may appear in product configuration)

Output is "path:line  LEVEL  CLASS_n" only. Exit status 1 when any FAIL.

Protected files are classified by PATH alone and never opened: student
photograph formats (*.heic / *.heif), anything under backend/CV/Images/, and
the quarantined backend/CV/check.png. They are reported as EXCLUDED with the
reason (and whether they are listed in pending_removal.txt): a summary line
always, one line per file with --verbose. Other binary formats are skipped
silently as before.

    python tools/privacy/scan_record_values.py --history
    python tools/privacy/scan_record_values.py --denylist /secure/denylist.txt --paths docs/
"""
import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

# Per-student identifiers: any match FAILS.
FAIL_FIELDS = {
    "student_name", "student_name_full", "lrn", "date_of_birth", "date_of_entrance",
    "elementary_school", "place_of_birth", "parent_name", "guardian", "address",
}
# Institution-level values (the deploying school's own name may legitimately
# appear in product configuration): reported for REVIEW, not failed.
REVIEW_FIELDS = {"school"}
RECORD_FIELDS = FAIL_FIELDS | REVIEW_FIELDS
SECRET_KEYS = re.compile(r"(?i)(MONGO_URI|SECRET|API_KEY|TOKEN|PASSWORD|PASSWD)")
TEXT_SKIP = re.compile(r"(?i)\.(heic|heif|png|jpe?g|gif|webp|bmp|tiff?|ico|svg|pkl|pt|pth|onnx|"
                       r"safetensors|npy|npz|xlsx|pdf|zip|woff2?|ttf|otf)$")
CONFUSABLE = {
    "0": "0Oo", "o": "0Oo", "1": "1IilL|", "i": "1IilL|", "l": "1IilL|",
    "5": "5Ss", "s": "5Ss", "6": "6Gg", "g": "6Gg", "8": "8Bb", "b": "8Bb",
    "2": "2Zz", "z": "2Zz",
}
FRAGMENT = 20
HERE = Path(__file__).resolve().parent
PENDING_FILE = HERE / "pending_removal.txt"

sys.path.insert(0, str(HERE))
import repo_files  # noqa: E402
from repo_files import (  # noqa: E402,F401  (re-exported: tests and callers use these names)
    PROTECTED_DIR, PROTECTED_FILE, PROTECTED_SUFFIX, protected_reason,
)


def load_pending():
    if not PENDING_FILE.exists():
        return []
    return [l.strip() for l in PENDING_FILE.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith("#")]


def git(*args, cwd=None) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=False, cwd=cwd).stdout


def _harvest(obj, out: dict):
    if isinstance(obj, dict):
        if obj.get("_synthetic") is True:
            return
        for k, v in obj.items():
            if k in RECORD_FIELDS and isinstance(v, (str, int)) and str(v).strip():
                out.setdefault(k, set()).add(str(v).strip())
            else:
                _harvest(v, out)
    elif isinstance(obj, list):
        for x in obj:
            _harvest(x, out)


def load_history(repo: Path):
    records, secrets = {}, set()
    for line in git("rev-list", "--all", "--objects", cwd=repo).decode("utf-8", "replace").splitlines():
        parts = line.split(" ", 1)
        if len(parts) != 2:
            continue
        oid, path = parts
        name = path.rsplit("/", 1)[-1]
        if name == "ground_truth.json" or "/json_out/" in "/" + path:
            try:
                _harvest(json.loads(git("cat-file", "-p", oid, cwd=repo).decode("utf-8")), records)
            except (ValueError, UnicodeDecodeError):
                pass
        elif name in ("env.txt", ".env") or (name.startswith(".env.") and not name.endswith(".example")):
            for raw in git("cat-file", "-p", oid, cwd=repo).decode("utf-8", "replace").splitlines():
                if "=" not in raw or raw.lstrip().startswith("#"):
                    continue
                key, value = (p.strip() for p in raw.split("=", 1))
                value = value.strip("'\"")
                if not SECRET_KEYS.search(key) or len(value) < 8 or "<" in value:
                    continue
                uri = re.match(r"[a-z][a-z0-9+.-]*://([^:@/]+):([^@/]+)@([^/?#]+)", value)
                if uri:
                    secrets.update(g for g in uri.groups() if len(g) >= 6)
                else:
                    secrets.add(value)
    return records, secrets


def load_denylist(path: Path):
    records, secrets = {}, set()
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        cls, _, value = raw.partition("\t") if "\t" in raw else ("value", "", raw)
        if cls.lower() == "secret":
            secrets.add(value.strip())
        else:
            records.setdefault(cls.strip().lower(), set()).add(value.strip())
    return records, secrets


def confusable_regex(value: str) -> re.Pattern:
    parts = []
    for ch in value:
        low = ch.lower()
        if ch.isspace():
            parts.append(r"\s*")
        elif low in CONFUSABLE:
            parts.append("[" + re.escape(CONFUSABLE[low]) + "]")
        elif ch in ",.-/":
            parts.append(r"\s*" + re.escape(ch) + r"?\s*")
        else:
            parts.append(re.escape(ch))
    return re.compile("".join(parts), re.IGNORECASE)


def lev(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_TO_DIGIT = str.maketrans("OoIilL|SsBbZzGg", "011111155882266")


def build_matchers(records: dict, secrets: set):
    fail, review = [], []
    lrns = set()
    for cls in sorted(records):
        vals = sorted((v for v in records[cls] if len(v) >= 4), key=len, reverse=True)
        for i, v in enumerate(vals, 1):
            if cls == "lrn":
                if not re.fullmatch(r"\d{12}", v) or len(set(v)) <= 2:
                    continue
                lrns.add(v)
            (fail if cls not in REVIEW_FIELDS else review).append((f"{cls.upper()}_{i}", confusable_regex(v)))
    tokens = set()
    for cls in ("student_name", "student_name_full"):
        for v in records.get(cls, ()):
            tokens.update(t for t in re.split(r"[\s,.]+", v.upper()) if len(t) >= 5 and t.isalpha())
    for i, t in enumerate(sorted(tokens), 1):
        rx = confusable_regex(t)
        review.append((f"NAME_TOKEN_{i}", re.compile(r"(?<![A-Za-z0-9])" + rx.pattern + r"(?![A-Za-z0-9])", re.I)))
    secret_list = []
    for i, s in enumerate(sorted(secrets, key=len, reverse=True), 1):
        frags = {s} if len(s) <= FRAGMENT else {s[k:k + FRAGMENT] for k in range(0, len(s) - FRAGMENT + 1)}
        secret_list.append((f"SECRET_{i}", frags))
    return fail, review, lrns, secret_list


def scan_line(line, fail, review, lrns, secret_list):
    hits = []
    for mid, frags in secret_list:
        if any(f in line for f in frags):
            hits.append(("FAIL", mid))
    for mid, rx in fail:
        if rx.search(line):
            hits.append(("FAIL", mid))
    if lrns:
        for run in re.findall(r"(?<![0-9A-Za-z])[0-9OoIilL|SsBbZzGg]{11,13}(?![0-9A-Za-z])", line):
            digits = run.translate(_TO_DIGIT)
            if sum(c.isdigit() for c in run) >= 6 and any(lev(digits, r) <= 2 for r in lrns):
                hits.append(("FAIL", "LRN_VARIANT"))
                break
    if not any(level == "FAIL" for level, _ in hits):
        for mid, rx in review:
            if rx.search(line):
                hits.append(("REVIEW", mid))
    return hits


def scan_items(repo: Path, roots, include_untracked=True):
    """(label, path, source) items to scan, each file once (repo_files.items).
    Protected paths are NOT filtered here: main() reports them as EXCLUDED
    before anything is read. Other binary formats are skipped silently."""
    return [it for it in repo_files.items(repo, roots, include_untracked)
            if protected_reason(it[1]) or not TEXT_SKIP.search(it[1])]


def tracked_files(repo: Path, roots):
    """Tracked paths only (the behaviour before untracked coverage)."""
    return [p for label, p, src in scan_items(repo, roots, include_untracked=False) if src == "worktree"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--history", action="store_true", help="load values from local git history")
    ap.add_argument("--denylist", type=Path, help="operator-held value file outside the repository")
    ap.add_argument("--paths", nargs="*", default=[], help="limit to these repository paths")
    ap.add_argument("--tracked-only", action="store_true",
                    help="scan tracked files only (skip untracked files and staged versions)")
    ap.add_argument("--no-review", action="store_true", help="report FAIL level only")
    ap.add_argument("--verbose", action="store_true", help="list every EXCLUDED protected file")
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    args = ap.parse_args(argv)

    records, secrets = {}, set()
    if args.history:
        r, s = load_history(args.repo)
        for k, v in r.items():
            records.setdefault(k, set()).update(v)
        secrets |= s
    if args.denylist:
        r, s = load_denylist(args.denylist)
        for k, v in r.items():
            records.setdefault(k, set()).update(v)
        secrets |= s
    if not records and not secrets:
        print("No sensitive values loaded (history clean or no --denylist given); nothing to compare.")
        return 0
    fail, review, lrns, secret_list = build_matchers(records, secrets)
    print(f"Loaded {sum(len(v) for v in records.values())} record values in {len(records)} classes "
          f"and {len(secrets)} secrets (values not shown).")

    n_fail = n_review = 0
    pending = load_pending()
    excluded = {}
    items = scan_items(args.repo, args.paths, include_untracked=not args.tracked_only)
    if args.tracked_only:
        items = [it for it in items if it[2] == "worktree"]
    for label, path, source in items:
        reason = protected_reason(path)
        if reason is None and source == "worktree":
            reason = repo_files.resolve_check(args.repo, path)
        if reason:  # decided before reading: the file is never opened
            if source == "staged":
                continue  # already reported once for its worktree item
            if any(fnmatch.fnmatchcase(path, pat) for pat in pending):
                reason += "; pending removal"
            excluded[reason] = excluded.get(reason, 0) + 1
            if args.verbose:
                print(f"{label}  EXCLUDED  {reason}")
            continue
        try:
            if source == "staged":
                data = repo_files.read_staged(args.repo, path)
            else:
                data = (args.repo / path).read_bytes()
        except (OSError, subprocess.CalledProcessError):
            continue
        if b"\0" in data[:4096]:
            continue
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            for level, mid in scan_line(line, fail, review, lrns, secret_list):
                if level == "REVIEW" and args.no_review:
                    continue
                print(f"{label}:{n}  {level}  {mid}")
                n_fail += level == "FAIL"
                n_review += level == "REVIEW"
    if excluded:
        print("EXCLUDED (protected, never opened): "
              + ", ".join(f"{n} x {r}" for r, n in sorted(excluded.items()))
              + ("" if args.verbose else "  (--verbose lists them)"))
    print(f"\nFAIL: {n_fail}   REVIEW: {n_review}   EXCLUDED: {sum(excluded.values())}")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
