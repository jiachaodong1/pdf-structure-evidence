#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""复现入口：把参数原样转交给 scripts/run_case.py。

用法：
  python3 src/reproduce.py --input /input --output /app/output --work /app/work
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    args = sys.argv[1:]
    if not args:
        args = ["--input", "/input", "--output", "/app/output", "--work", "/app/work"]
    cmd = [sys.executable, str(ROOT / "scripts" / "run_case.py")] + args
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
