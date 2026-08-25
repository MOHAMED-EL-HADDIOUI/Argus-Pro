"""Run each test module in its own subprocess with a hard timeout.

A single hanging async test otherwise swallows the entire suite run with no
output; this reports PASS/FAIL/TIMEOUT per module and keeps going.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_S = 120


def main() -> int:
    modules = sorted((ROOT / "tests").glob("test_*.py"))
    failures: list[str] = []
    for mod in modules:
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", str(mod), "-q", "--tb=short"],
                capture_output=True,
                text=True,
                timeout=TIMEOUT_S,
                cwd=ROOT,
            )
        except subprocess.TimeoutExpired:
            print(f"TIMEOUT {mod.name} (> {TIMEOUT_S}s)", flush=True)
            failures.append(mod.name)
            continue
        dt = time.monotonic() - t0
        ok = proc.returncode == 0
        print(f"{'PASS' if ok else 'FAIL'} {mod.name} ({dt:.1f}s)", flush=True)
        if not ok:
            tail = "\n".join(proc.stdout.strip().splitlines()[-12:])
            print(tail, flush=True)
            failures.append(mod.name)
    print("", flush=True)
    if failures:
        print(f"{len(failures)} problem module(s): {', '.join(failures)}", flush=True)
        return 1
    print("all modules passed", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
