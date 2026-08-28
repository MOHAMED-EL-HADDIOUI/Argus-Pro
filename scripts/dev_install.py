"""Dev bootstrap: install argus (editable) + dev tooling into the venv.

Usage: .venv/Scripts/python scripts/dev_install.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        *sys.argv[1:],
        "-r",
        str(ROOT / "requirements-dev.txt"),
    ]
    print("+", " ".join(cmd))
    return subprocess.check_call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
