"""
Write the git-filter-repo --replace-text file. Run it against the ORIGINAL
history, writing to encrypted storage outside every repository; delete the
file securely after the rewrite. Prints only labels and lengths.

    python make_replacements.py <original-repo-or-mirror> <output-file>
"""
import sys
from pathlib import Path

from credential_values import leaked_values

repo, output = sys.argv[1], Path(sys.argv[2])
values = leaked_values(repo)
# Longest first, so a full secret is replaced before its prefix.
ordered = sorted(values.items(), key=lambda kv: -len(kv[1]))
lines = [f"literal:{v}==>***REMOVED-CREDENTIAL***" for _, v in ordered]
output.write_text("\n".join(lines) + "\n", encoding="utf-8")
for label, v in ordered:
    print(f"{label}: length {len(v)}")
print(f"wrote {len(lines)} replacement rules (values not shown)")
