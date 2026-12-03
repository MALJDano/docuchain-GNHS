"""
Which repository files the privacy tools look at, and which they must never open.
Shared by policy_check.py and scan_record_values.py. No third-party dependencies.

Coverage (each file once):
  * tracked files (the index, so staged additions are included) and
    untracked files that are not ignored: one `git ls-files --cached
    --others --exclude-standard` call, de-duplicated;
  * the STAGED version of a file, as an extra item, only when it is a real
    staged change (index differs from HEAD) AND differs from the working
    tree, i.e. content that exists nowhere else on disk. It is read from the
    index with `git show :path`, labelled "(staged)". An index entry equal
    to HEAD is committed content: that is history, covered by
    scan_record_values.py --history, not reported again here.

Never opened (decided from the path alone, before any read):
  * student photograph formats *.heic / *.heif, anywhere;
  * anything under backend/CV/Images/;
  * the quarantined backend/CV/check.png;
  * a path that resolves outside the repository (symlink), or whose
    resolved target is itself one of the protected paths above.
"""
import re
import subprocess
from pathlib import Path

PROTECTED_DIR = "backend/CV/Images/"
PROTECTED_FILE = "backend/CV/check.png"
PROTECTED_SUFFIX = re.compile(r"(?i)\.(heic|heif)$")


def git(args, cwd) -> bytes:
    return subprocess.run(["git", *args], capture_output=True, check=True, cwd=cwd).stdout


def protected_reason(path: str):
    """Why a repository path must never be opened, from the path alone; else None."""
    p = path.replace("\\", "/")
    if PROTECTED_SUFFIX.search(p):
        return "student photograph format (HEIC/HEIF)"
    if p.startswith(PROTECTED_DIR):
        return "under backend/CV/Images/ (class B photo folder)"
    if p == PROTECTED_FILE:
        return "quarantined check.png (U1)"
    return None


def list_files(repo: Path, roots=(), include_untracked=True):
    """Repository-relative paths, each once, in git's order."""
    args = ["ls-files", "-z", "--cached"]
    if include_untracked:
        args += ["--others", "--exclude-standard"]
    out = git([*args, "--", *roots], cwd=repo).decode("utf-8", "replace").split("\0")
    seen, files = set(), []
    for p in out:
        if p and p not in seen:
            seen.add(p)
            files.append(p)
    return files


# Pathspecs that keep git itself away from protected files: `git diff` may
# hash a working-tree file whose timestamp changed, so these are excluded
# before git compares anything. (ls-files reads only the index and directory
# listings, never file contents.)
PROTECTED_PATHSPECS = (
    ":(exclude,icase)*.heic",
    ":(exclude,icase)*.heif",
    f":(exclude){PROTECTED_DIR}",
    f":(exclude){PROTECTED_FILE}",
)


def _diff_names(repo: Path, extra, roots):
    out = git(["diff", *extra, "--name-only", "-z", "--", *(roots or ()), *PROTECTED_PATHSPECS],
              cwd=repo).decode("utf-8", "replace")
    return {p for p in out.split("\0") if p}


def staged_differs(repo: Path, roots=()):
    """Paths with a staged change (index != HEAD; every index entry when there
    is no commit yet) whose staged content also differs from the working tree.
    Protected paths are excluded, so git never reads their contents here."""
    worktree_vs_index = _diff_names(repo, [], roots)
    if not worktree_vs_index:
        return set()
    has_head = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"],
                              capture_output=True, cwd=repo).returncode == 0
    if has_head:
        index_vs_head = _diff_names(repo, ["--cached"], roots)
    else:
        index_vs_head = set(list_files(repo, roots, include_untracked=False))
    return worktree_vs_index & index_vs_head


def resolve_check(repo: Path, path: str):
    """None if the path may be opened; otherwise the reason it may not.
    Checks symlinks without following them outside the repository."""
    root = Path(repo).resolve()
    full = root / path
    try:
        resolved = full.resolve()
    except (OSError, RuntimeError):
        return "path cannot be resolved"
    if resolved != root and root not in resolved.parents:
        return "symlink outside the repository"
    if full.is_symlink() or resolved != full.absolute():
        target = resolved.relative_to(root).as_posix()
        reason = protected_reason(target)
        if reason:
            return f"symlink to a protected path ({reason})"
    return None


def read_staged(repo: Path, path: str) -> bytes:
    """Index version of a path. Callers check protected_reason() first."""
    return git(["show", f":{path}"], cwd=repo)


def items(repo: Path, roots=(), include_untracked=True):
    """(label, path, source) for every item to examine; source is "worktree"
    or "staged". The staged item exists only when it differs from the worktree."""
    differs = staged_differs(repo, roots)
    out = []
    for path in list_files(repo, roots, include_untracked):
        out.append((path, path, "worktree"))
        if path in differs:
            out.append((f"{path} (staged)", path, "staged"))
    return out
