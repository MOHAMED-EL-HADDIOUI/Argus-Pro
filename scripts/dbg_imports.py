"""Dump true intra-package import edges (incl. function-level imports) via AST."""

import ast
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src"

edges = defaultdict(set)
for f in sorted(ROOT.rglob("*.py")):
    rel = f.relative_to(ROOT).with_suffix("").parts  # ('argus', 'verification', 'mesh')
    src_mod = rel[1]
    try:
        tree = ast.parse(f.read_text())
    except SyntaxError:
        continue
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module]
        for n in names:
            if n.startswith("argus."):
                dst = n.split(".")[1]
                if dst != src_mod:
                    edges[src_mod].add(dst)

for src in sorted(edges):
    print(f"{src}: {', '.join(sorted(edges[src]))}")
sys.exit(0)
