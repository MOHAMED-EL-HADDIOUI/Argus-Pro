"""Count mutable operator sites per file to plan mutation-test runs."""

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(".claude/skills/code-quality-gauntlet/scripts").resolve()))
from mutation_test import find_sites  # noqa: E402

targets = [
    "src/argus/domain",
    "src/argus/verification",
    "src/argus/alerts",
    "src/argus/vectors/dedup.py",
    "src/argus/store/repo.py",
]
for t in targets:
    p = Path(t)
    files = [p] if p.is_file() else sorted(p.rglob("*.py"))
    total = 0
    detail = []
    for f in files:
        if "test" in f.name:
            continue
        n = len(find_sites(ast.parse(f.read_text(encoding="utf-8"))))
        if n:
            detail.append(f"{f.name}:{n}")
            total += n
    print(f"{t} -> {total} sites [{', '.join(detail)}]")
