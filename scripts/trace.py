#!/usr/bin/env python3
"""Print the requirement -> tests traceability table (markdown) from docs/spec.md and tests/."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = (ROOT / "docs" / "spec.md").read_text()
ids = re.findall(r"^\| ([A-Z]{3}-\d+) \|", spec, re.M)
tests = {}
for f in sorted((ROOT / "tests").glob("test_*.py")):
    for name in re.findall(r"^def (test_[a-z]+\d+_\w+)", f.read_text(), re.M):
        key = re.match(r"test_([a-z]+\d+)_", name).group(1)
        tests.setdefault(key, []).append(f"`{f.name}::{name}`")
extra = {"OPS-1": "scripts/check.sh (live)", "OPS-3": "scripts/check.sh (live)",
         "OPS-4": "scripts/persistence.sh (live)", "ING-6": "scripts/persistence.sh (live)"}
print("| Вимога | Тести | Живий стек |\n|---|---|---|")
for i in ids:
    ts = tests.get(i.replace("-", "").lower(), [])
    print(f"| {i} | {'<br>'.join(ts) or '—'} | {extra.get(i, '')} |")
