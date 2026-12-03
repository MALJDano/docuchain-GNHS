"""
Masked check that no leaked credential survives anywhere in a repository:
every reachable blob, every commit message, and the presence of backend/env.txt.
Values come from the ORIGINAL history (in memory); counts only are printed.

    python verify_credentials_removed.py <original-repo> <repo-to-check>
Exit code 0 only when every count is 0.
"""
import subprocess
import sys

from credential_values import ENV_PATH, git, leaked_values

original, target = sys.argv[1], sys.argv[2]
values = leaked_values(original)
needles = {label: v.encode() for label, v in values.items()}

objects = git(target, "rev-list", "--all", "--objects").splitlines()
paths = sum(1 for line in objects if line.endswith(" " + ENV_PATH) or line.endswith("/env.txt"))
blob_ids = [line.split()[0] for line in objects]
proc = subprocess.Popen(["git", "-C", target, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
counts = {label: 0 for label in needles}
for oid in blob_ids:
    proc.stdin.write(oid.encode() + b"\n"); proc.stdin.flush()
    header = proc.stdout.readline().split()
    size = int(header[2]) if len(header) == 3 else 0
    data = proc.stdout.read(size); proc.stdout.read(1)
    for label, needle in needles.items():
        if needle in data:
            counts[label] += 1
proc.stdin.close(); proc.wait()
messages = git(target, "log", "--all", "--format=%B").encode()
msg_hits = {label: messages.count(n) for label, n in needles.items()}

print(f"{ENV_PATH} paths in history: {paths}")
for label in needles:
    print(f"{label}: objects containing it = {counts[label]}, commit messages = {msg_hits[label]}")
sys.exit(0 if paths == 0 and not any(counts.values()) and not any(msg_hits.values()) else 1)
