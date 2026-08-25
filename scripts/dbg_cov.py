"""Probe: what does coverage.json say about specific functions?"""

import json
from pathlib import Path

data = json.loads(Path("coverage.json").read_text(encoding="utf-8"))
cov = {fn: set(fd.get("executed_lines", [])) for fn, fd in data["files"].items()}
print("sample keys:", list(cov)[:3])

f = Path("src/argus/store/repo.py")
print("str(f)          :", str(f))
print("key match       :", str(f) in cov)
lines = cov.get(str(f)) or cov.get(f.name)
print("lines via name  :", f.name in cov)

# _claim_relations per CRAP report is at repo.py:71
code = f.read_text().splitlines()
start, end = 71, 90
for ln in range(start, end + 1):
    print(f"{ln:>4} {'X' if ln in (lines or set()) else ' '} {code[ln - 1]}")
