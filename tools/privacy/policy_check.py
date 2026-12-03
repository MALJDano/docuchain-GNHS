#!/usr/bin/env python3
"""
Repository privacy policy check. Needs NO real values, so it is safe for CI.

Checks every repository file (repo_files.py): tracked files, staged additions
and untracked files that are not git-ignored, each once; content rules (P4/P5)
also run on the staged version of a file when it is a real staged change
(differs from HEAD) that the working tree no longer shows (reported as
"path (staged)"). --tracked-only restores the earlier
tracked-files-only coverage. Protected paths (*.heic/*.heif, backend/CV/Images/,
backend/CV/check.png) are never opened, and symlinks that resolve outside the
repository or to a protected path are not followed; path rules still apply:
  P1 forbidden content   student photographs (HEIC/HEIF), backend/CV/Images/,
                         json_out/, crop_*.png, env files (env.txt, .env,
                         .env.* other than *.example), model weights
                         (.pkl/.pt/.pth/.ckpt/.onnx/.safetensors)
  P2 binaries/images     only under approved directories
  P3 file size           > 1 MB only under approved directories
  P4 12-digit numbers    LRN-shaped values must be visibly synthetic
                         (six or more leading zeros) or listed, by SHA-256
                         only, in allowed_12digit.sha256 after review
  P5 ground truth        every ground_truth*.json must declare "_synthetic": true

Paths in pending_removal.txt are reported as WARN instead of FAIL: they are
already scheduled for removal by the approved history rewrite
(docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md) and must not be deleted or opened
before it. NEW files matching a forbidden rule always FAIL.

An entry in pending_removal.txt that is an EXACT path (no wildcard) is never
opened: its contents are not read, so P4/P5 cannot apply to it, but its
path-based results (P1/P2/P3) are still reported as WARN. Wildcard entries
and directories are never skipped this way.

Output never contains file contents or matched values (12-digit numbers are
shown as a short hash). Exit status 1 when any FAIL.

    python tools/privacy/policy_check.py [--verbose] [--tracked-only] [--repo PATH]
"""
import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import repo_files  # noqa: E402
MAX_BYTES = 1_000_000

FORBIDDEN = [
    (re.compile(r"(?i)\.(heic|heif)$"), "student photograph format (HEIC/HEIF)"),
    (re.compile(r"^backend/CV/Images/"), "reference/student image folder"),
    (re.compile(r"(^|/)json_out/"), "extraction output folder"),
    (re.compile(r"(^|/)crop_[^/]*\.png$"), "field crop image"),
    (re.compile(r"(^|/)env\.txt$"), "environment file"),
    (re.compile(r"(^|/)\.env$"), "environment file"),
    (re.compile(r"(^|/)\.env\.(?!example$)[^/]+$"), "environment file"),
    (re.compile(r"(?i)\.(pkl|pickle|pt|pth|ckpt|onnx|safetensors)$"), "model weights"),
]
BINARY = re.compile(r"(?i)\.(png|jpe?g|gif|webp|bmp|tiff?|ico|heic|heif|pdf|xlsx?|docx?|zip|7z|"
                    r"npy|npz|h5|pkl|pt|pth|onnx|safetensors|mp4|mov|wav|mp3)$")
APPROVED_BINARY_DIRS = (
    "frontend/public/",
    "frontend/src/assets/",
    "docs/artifacts/",          # generated from the synthetic dataset only
    "backend/CV/Form137 Template/",  # blank output template workbook
)
APPROVED_LARGE_DIRS = ("docs/artifacts/", "frontend/src/assets/")
TEXT_SKIP = re.compile(r"(?i)(package-lock\.json|\.lock)$")
SYNTHETIC_12 = re.compile(r"0{6}\d{6}")


def tracked(repo):
    """Tracked paths only (the behaviour before untracked coverage)."""
    return repo_files.list_files(repo, include_untracked=False)


def load_patterns(name):
    path = HERE / name
    if not path.exists():
        return []
    return [l.strip() for l in path.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith("#")]


def load_hashes(name):
    return {l.split()[0] for l in load_patterns(name)}


def pending(path, patterns):
    return any(fnmatch.fnmatchcase(path, pat) for pat in patterns)


def exact_paths(patterns):
    """Entries without wildcards and not naming a directory: files whose
    contents must not be read."""
    return {p for p in patterns if not any(c in p for c in "*?[") and not p.endswith("/")}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    repo = Path(argv[argv.index("--repo") + 1]).resolve() if "--repo" in argv else REPO
    verbose = "--verbose" in argv
    tracked_only = "--tracked-only" in argv
    pend = load_patterns("pending_removal.txt")
    do_not_read = exact_paths(pend)
    allowed12 = load_hashes("allowed_12digit.sha256")
    fails, warns = [], []

    def report(path, rule, why, line=None, label=None):
        loc = label or path
        loc = f"{loc}:{line}" if line else loc
        (warns if pending(path, pend) else fails).append(f"{rule}  {loc}  {why}")

    items = repo_files.items(repo, include_untracked=not tracked_only)
    if tracked_only:
        items = [it for it in items if it[2] == "worktree"]
    for label, path, source in items:
        full = repo / path
        if source == "worktree":  # path rules: once per file
            for rx, why in FORBIDDEN:
                if rx.search(path):
                    report(path, "P1", why)
                    break
            if BINARY.search(path) and not path.startswith(APPROVED_BINARY_DIRS):
                report(path, "P2", "binary file outside approved directories")
            if repo_files.resolve_check(repo, path):
                continue  # symlink leaving the repository or to a protected path: not followed
            try:
                size = full.stat().st_size
            except OSError:
                continue  # deleted in the working tree
            if size > MAX_BYTES and not path.startswith(APPROVED_LARGE_DIRS):
                report(path, "P3", f"file larger than {MAX_BYTES // 1_000_000} MB")
            if size > 5 * MAX_BYTES:
                continue
        if BINARY.search(path) or TEXT_SKIP.search(path):
            continue
        if path in do_not_read:
            continue  # scheduled for removal and listed exactly: never opened
        if repo_files.protected_reason(path):
            continue  # protected path: never opened (path rules above still apply)
        try:
            data = full.read_bytes() if source == "worktree" else repo_files.read_staged(repo, path)
        except (OSError, subprocess.CalledProcessError):
            continue
        if len(data) > 5 * MAX_BYTES or b"\0" in data[:4096]:
            continue
        text = data.decode("utf-8", "replace")
        for n, line in enumerate(text.splitlines(), 1):
            for num in re.findall(r"(?<!\d)\d{12}(?!\d)", line):
                if SYNTHETIC_12.fullmatch(num):
                    continue
                digest = hashlib.sha256(num.encode()).hexdigest()
                if digest not in allowed12:
                    report(path, "P4", f"12-digit number not visibly synthetic (sha256 {digest[:12]})", n, label)
        if re.search(r"(^|/)ground_truth[^/]*\.json$", path):
            try:
                ok = json.loads(text).get("_synthetic") is True
            except (ValueError, AttributeError):
                ok = False
            if not ok:
                report(path, "P5", 'ground truth must declare "_synthetic": true', label=label)

    if verbose:
        for w in warns:
            print("WARN  " + w + "  (pending approved history rewrite)")
    elif warns:
        by_rule = {}
        for w in warns:
            by_rule[w.split()[0]] = by_rule.get(w.split()[0], 0) + 1
        print("WARN  pending approved history rewrite (tools/privacy/pending_removal.txt): "
              + ", ".join(f"{r} x{n}" for r, n in sorted(by_rule.items())) + "  (--verbose lists them)")
    for f in fails:
        print("FAIL  " + f)
    print(f"\nFAIL: {len(fails)}   WARN (pending removal): {len(warns)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
