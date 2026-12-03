"""
Shared helper: the leaked credential values, read from Git history IN MEMORY.
Never prints a value. Used by make_replacements.py and verify_credentials_removed.py.

Values: the Atlas password inside MONGO_URI, the full JWT_SECRET_KEY plus the
31-character prefix that an old test file embedded, and GEMINI_API_KEY, from
every historical version of backend/env.txt.
"""
import re
import subprocess

ENV_PATH = "backend/env.txt"
JWT_PREFIX_LEN = 31


def git(repo, *args, text=True):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if text else r.stdout


def leaked_values(repo):
    """{label: value}. Raises if backend/env.txt is no longer in this history."""
    values = {}
    for commit in git(repo, "log", "--all", "--format=%H", "--", ENV_PATH).split():
        blob = git(repo, "show", f"{commit}:{ENV_PATH}")
        for line in blob.splitlines():
            m = re.match(r"\s*(MONGO_URI|JWT_SECRET_KEY|GEMINI_API_KEY)\s*=\s*(\S+)", line)
            if not m:
                continue
            name, value = m.group(1), m.group(2).strip("\"'")
            if name == "MONGO_URI":
                pm = re.match(r"mongodb(?:\+srv)?://[^:@/]+:([^@]+)@", value)
                if pm:
                    values[f"atlas_password_{len(values)}"] = pm.group(1)
            elif name == "JWT_SECRET_KEY":
                values[f"jwt_secret_{len(values)}"] = value
                values[f"jwt_prefix_{len(values)}"] = value[:JWT_PREFIX_LEN]
            else:
                values[f"gemini_key_{len(values)}"] = value
    unique = {}
    for label, value in values.items():
        if value and value not in unique.values():
            unique[label] = value
    if not unique:
        raise SystemExit(f"{ENV_PATH} not found in this history: run against the ORIGINAL repository.")
    return unique
